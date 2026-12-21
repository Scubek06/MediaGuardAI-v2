import { matchTerms } from '../lib/matchTerms'
import { DocumentReview, EvidenceTimeline } from './EvidenceReview'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  analyzeContract,
  confirmContract,
  listContracts,
  listMedia,
  listVerifications,
  retryContractKbSync,
  submitFlagDecision,
  uploadContract,
  verifyRights,
  type ContractRecord,
  type MediaAsset,
  type VerificationResult,
} from '../lib/api'
import { WorkflowStatus } from './WorkflowStatus'

interface RightsModulePanelProps {
  projectId: string
  userRole?: string
  onChanged?: () => void
}

function contractSyncMessage(contract: ContractRecord, prefix: string): string {
  if (contract.kb_sync_status === 'failed') {
    return `${prefix} Knowledge Base synchronization failed: ${
      contract.kb_sync_error ?? 'Retry synchronization from the contract or Knowledge Base panel.'
    }`
  }
  if (contract.kb_sync_status === 'synced') {
    return `${prefix} Approved clauses are synchronized with the Knowledge Base.`
  }
  return `${prefix} Review and approve clauses before they become Knowledge Base evidence.`
}

function parseList(value: FormDataEntryValue | null): string[] {
  return String(value ?? '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

function parseNullableBoolean(value: FormDataEntryValue | null): boolean | null {
  if (value === 'true') return true
  if (value === 'false') return false
  return null
}

export function RightsModulePanel({ projectId, userRole, onChanged }: RightsModulePanelProps) {
  const location = useLocation()
  const routeFocus = location.state as {
    focusAssetId?: string
    focusContractId?: string
    focusClauseId?: string
  } | null
  const focusAssetId = routeFocus?.focusAssetId
  const focusContractId = routeFocus?.focusContractId
  const focusClauseId = routeFocus?.focusClauseId
  const canReviewContracts = userRole === 'admin' || userRole === 'rights_officer'
  const canReviewRights = userRole === 'admin' || userRole === 'rights_officer'
  const [contracts, setContracts] = useState<ContractRecord[]>([])
  const [mediaAssets, setMediaAssets] = useState<MediaAsset[]>([])
  const [verifications, setVerifications] = useState<VerificationResult[]>([])
  const [selectedContract, setSelectedContract] = useState<ContractRecord | null>(null)
  const [selectedAssetId, setSelectedAssetId] = useState('')
  const [links, setLinks] = useState<Record<string, string[]>>({})
  const target = mediaAssets.find((a) => a.id === selectedAssetId)
  const approved = contracts.flatMap((contract) => contract.clauses
    .filter((c) => c.review_status === 'confirmed' || c.review_status === 'corrected')
    .map((clause) => ({ title: contract.title, clause })))
  const [title, setTitle] = useState('')
  const [confidential, setConfidential] = useState(true)
  const [contractFile, setContractFile] = useState<File | null>(null)
  const [loading, setLoading] = useState(false)
  const [contractsLoading, setContractsLoading] = useState(true)
  const [contractStage, setContractStage] = useState<'uploading' | 'extracting' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [decisionNotes, setDecisionNotes] = useState<Record<string, string>>({})
  const [selectedClauseId, setSelectedClauseId] = useState<string | null>(null)
  const selectedContractId = useRef<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setContractsLoading(true)
    setError(null)
    try {
      const [cList, mList, vList] = await Promise.all([
        listContracts(projectId),
        listMedia(projectId),
        listVerifications(projectId),
      ])
      setLinks({})
      setContracts(cList)
      setMediaAssets(mList)
      setVerifications(vList)
      if (cList.length > 0) {
        const selected = cList.find((contract) => contract.id === focusContractId) ??
          cList.find((contract) => contract.id === selectedContractId.current) ??
          cList[0]
        selectedContractId.current = selected.id
        setSelectedContract(selected)
        if (focusClauseId && selected.clauses.some((clause) => clause.clause_id === focusClauseId)) {
          setSelectedClauseId(focusClauseId)
        }
      } else {
        selectedContractId.current = null
        setSelectedContract(null)
      }
      if (mList.length > 0) {
        setSelectedAssetId((current) =>
          mList.find((asset) => asset.id === focusAssetId)?.id ?? current ?? mList[0].id,
        )
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load rights records')
    } finally {
      setLoading(false)
      setContractsLoading(false)
    }
  }, [focusAssetId, focusClauseId, focusContractId, projectId, setSelectedClauseId])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  useEffect(() => {
    if (!selectedClauseId || !selectedContract) return
    const clauseRow = document.getElementById(`clause-${selectedClauseId}`)
    clauseRow?.focus()
    clauseRow?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })
  }, [selectedClauseId, selectedContract])

  async function handleUploadContract(e: FormEvent) {
    e.preventDefault()
    if (!contractFile) return
    setLoading(true)
    setError(null)
    setSuccess(null)
    setContractStage('uploading')
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('title', title || contractFile.name)
      fd.append('confidential', String(confidential))
      fd.append('file', contractFile)
      const created = await uploadContract(fd)
      setSelectedContract(created)
      setContractStage('extracting')
      const analyzed = await analyzeContract(created.id)
      setSuccess(
        `Extracted ${analyzed.clauses.length} clause(s) from "${analyzed.title}". Review them before Knowledge Base synchronization.`,
      )
      setTitle('')
      setContractFile(null)
      await refresh()
      setSelectedContract(analyzed)
      onChanged?.()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Contract upload/analysis failed'
      await refresh()
      setError(message)
    } finally {
      setContractStage(null)
      setLoading(false)
    }
  }

  async function handleConfirmAll(contractId: string) {
    setLoading(true)
    setError(null)
    try {
      const confirmed = await confirmContract(contractId, {
        clauses: [],
        confirm_all_remaining: true,
      })
      setSelectedContract(confirmed)
      setSuccess(contractSyncMessage(confirmed, 'Extracted clauses confirmed for rights verification.'))
      await refresh()
      setSelectedContract(confirmed)
      if (confirmed.kb_sync_status === 'failed') {
        setError(confirmed.kb_sync_error ?? 'Knowledge Base synchronization failed.')
      }
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Clause confirmation failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleApproveClause(contractId: string, clauseId: string) {
    setLoading(true)
    setError(null)
    try {
      const updated = await confirmContract(contractId, {
        clauses: [{ clause_id: clauseId, review_status: 'confirmed' }],
        confirm_all_remaining: false,
      })
      setSelectedContract(updated)
      setSuccess(contractSyncMessage(updated, 'Clause review saved.'))
      await refresh()
      setSelectedContract(updated)
      if (updated.kb_sync_status === 'failed') {
        setError(updated.kb_sync_error ?? 'Knowledge Base synchronization failed.')
      }
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Clause confirmation failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleCorrectClause(
    e: FormEvent<HTMLFormElement>,
    contractId: string,
    clauseId: string,
  ) {
    e.preventDefault()
    const formData = new FormData(e.currentTarget)
    const nullableText = (name: string) => {
      const value = String(formData.get(name) ?? '').trim()
      return value || null
    }
    setLoading(true)
    setError(null)
    try {
      const updated = await confirmContract(contractId, {
        clauses: [
          {
            clause_id: clauseId,
            review_status: 'corrected',
            clause_type: String(formData.get('clause_type') ?? '').trim(),
            parties: parseList(formData.get('parties')),
            owner: nullableText('owner'),
            licence_type: nullableText('licence_type'),
            duration: nullableText('duration'),
            territory: nullableText('territory'),
            start_date: nullableText('start_date'),
            end_date: nullableText('end_date'),
            exclusivity: nullableText('exclusivity'),
            permitted_media: parseList(formData.get('permitted_media')),
            commercial_rights: parseNullableBoolean(formData.get('commercial_rights')),
            modification_rights: parseNullableBoolean(formData.get('modification_rights')),
            attribution: nullableText('attribution'),
            restrictions: nullableText('restrictions'),
            renewal_termination: nullableText('renewal_termination'),
            text_span: String(formData.get('text_span') ?? '').trim(),
          },
        ],
        confirm_all_remaining: false,
      })
      setSelectedContract(updated)
      setSuccess(contractSyncMessage(updated, 'Clause correction saved.'))
      await refresh()
      setSelectedContract(updated)
      if (updated.kb_sync_status === 'failed') {
        setError(updated.kb_sync_error ?? 'Knowledge Base synchronization failed.')
      }
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Clause correction failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleRetryKbSync(contractId: string) {
    setLoading(true)
    setError(null)
    try {
      const updated = await retryContractKbSync(contractId)
      setSelectedContract(updated)
      setSuccess(contractSyncMessage(updated, 'Knowledge Base synchronization retry completed.'))
      await refresh()
      setSelectedContract(updated)
      onChanged?.()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Knowledge Base retry failed'
      await refresh()
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  async function handleRunVerification() {
    if (!selectedAssetId) {
      setError('Select a media asset from Module 1/2 before running verification.')
      return
    }
    const targetAsset = mediaAssets.find((a) => a.id === selectedAssetId)
    setLoading(true)
    setError(null)
    setSuccess(null)
    try {
      await verifyRights({
        project_id: projectId,
        asset_id: selectedAssetId,
        element_clauses: links,
        territories: targetAsset?.project_metadata.territories ?? [],
        platforms: targetAsset?.project_metadata.platforms ?? [],
        publication_date: targetAsset?.project_metadata.release_date ?? null,
        commercial: targetAsset?.project_metadata.intended_use?.commercial,
        modification_planned: targetAsset?.project_metadata.intended_use?.modification_planned,
        distribution_channels:
          targetAsset?.project_metadata.intended_use?.distribution_channels ?? [],
      })
      setSuccess('Rights verification completed. Review evidence-backed flags below.')
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleFlagDecision(
    requestId: string,
    conflictId: string,
    decision: 'confirmed' | 'dismissed',
  ) {
    setLoading(true)
    setError(null)
    try {
      await submitFlagDecision(requestId, {
        conflict_id: conflictId,
        decision,
        note: decisionNotes[conflictId] ?? '',
      })
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Decision submission failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="module-stack">
      <DocumentReview contracts={contracts} />
      <div className="two-col">
        <form className="panel-card" onSubmit={handleUploadContract}>
          <p className="eyebrow">MODULE 3A · RIGHTS DOCUMENT EXTRACTION</p>
          <h3>Upload contract, licence, or release</h3>
          <div className="form-grid">
            <label className="field">
              <span>Document title</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Sync Music Licence Agreement"
              />
            </label>
            <label className="field">
              <span>Rights document (PDF, DOCX, JPG, PNG, WEBP)</span>
              <input
                type="file"
                required
                accept=".pdf,.docx,.jpg,.jpeg,.png,.webp"
                onChange={(e) => setContractFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <label className="check-item">
              <input
                type="checkbox"
                checked={confidential}
                onChange={(e) => setConfidential(e.target.checked)}
              />
              <span>Confidential document (blocks training-enabled cloud providers)</span>
            </label>
          </div>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {contractStage === 'uploading'
                ? 'Uploading contract...'
                : contractStage === 'extracting'
                  ? 'Extracting clauses...'
                  : 'Upload & extract clauses'}
            </button>
          </div>
        </form>

        <div className="panel-card">
          <p className="eyebrow">MODULE 3B · RIGHTS VERIFICATION</p>
          <h3>Verify media inventory against confirmed clauses</h3>
          <p className="muted-copy">
            Only human-confirmed clauses are evaluated. Findings raise flags with source page/span
            evidence for human review — never legal advice.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Target media asset</span>
              <select
                value={selectedAssetId}
                onChange={(e) => { setSelectedAssetId(e.target.value); setLinks({}) }}
              >
                <option value="">Select processed media asset...</option>
                {mediaAssets.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.project_metadata.title ?? m.filename} ({m.file_type})
                  </option>
                ))}
              </select>
            </label>
          </div>
          {target && <>
            <p className="muted-copy">
              Link only grants that apply to each element. Unlinked elements require review.
              {approved.length === 0 && ' Confirm contract clauses below to make them available.'}
            </p>
            {!target.content_profile.detected_elements?.length &&
              <p role="status">No detected elements. Review media processing before release.</p>}
            {target.content_profile.detected_elements?.map((element) => (
              <fieldset key={element.asset_id}>
                <legend>{element.asset_type} · {element.description} {element.timestamp_range}</legend>
                {approved.map(({ title, clause }) => (
                  <label key={clause.clause_id} style={{ display: 'block' }}>
                    <input type="checkbox" disabled={loading}
                      checked={links[element.asset_id]?.includes(clause.clause_id) ?? false}
                      onChange={(event) => {
                        const checked = event.target.checked
                        setLinks((prev) => {
                          const ids = prev[element.asset_id] ?? []
                          return { ...prev, [element.asset_id]: checked
                            ? [...ids, clause.clause_id] : ids.filter(id => id !== clause.clause_id) }
                        })
                      }} />
                    {matchTerms(element.description, clause).length > 0 &&
                      <span className="badge">Suggested by shared wording · {matchTerms(element.description, clause).join(', ')}</span>}
                    {title} · p. {clause.source_page} · {clause.owner ?? 'Unknown owner'} · {clause.text_span}
                  </label>
                ))}
              </fieldset>
            ))}
          </>}
          <div className="button-row">
            <button
              className="primary-button"
              type="button"
              disabled={loading || !selectedAssetId}
              onClick={() => void handleRunVerification()}
            >
              Run rights verification
            </button>
          </div>
        </div>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {success && <p className="alert-success">{success}</p>}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">EXTRACTED CLAUSES &amp; HUMAN CONFIRMATION</p>
            <h3>Contracts ({contracts.length})</h3>
          </div>
          {canReviewContracts &&
            selectedContract?.clauses.some((clause) => clause.review_status === 'extracted') && (
            <button
              type="button"
              className="primary-button"
              disabled={loading}
              onClick={() => void handleConfirmAll(selectedContract.id)}
            >
              Confirm all extracted clauses
            </button>
          )}
          {canReviewContracts && selectedContract?.kb_sync_status === 'failed' && (
            <button
              type="button"
              className="secondary-button"
              disabled={loading}
              onClick={() => void handleRetryKbSync(selectedContract.id)}
            >
              Retry Knowledge Base sync
            </button>
          )}
        </div>

        {contractsLoading && contracts.length === 0 ? (
          <p className="loading-state" role="status">Loading contracts and rights history...</p>
        ) : contracts.length === 0 && error ? (
          <div className="empty-state">
            <p>Contracts and rights history could not be loaded.</p>
            <button type="button" className="secondary-button" disabled={loading} onClick={() => void refresh()}>
              Retry
            </button>
          </div>
        ) : contracts.length === 0 ? (
          <p className="empty-state">No contracts uploaded yet.</p>
        ) : (
          <div className="split-list">
            <div className="item-list">
              {contracts.map((c) => (
                <button
                  type="button"
                  key={c.id}
                  className={`list-item ${selectedContract?.id === c.id ? 'selected' : ''}`}
                  onClick={() => {
                    selectedContractId.current = c.id
                    setSelectedContract(c)
                    setSelectedClauseId(null)
                  }}
                >
                  <strong>{c.title}</strong>
                  <span>
                    {c.document_type} · <WorkflowStatus status={c.status} /> · KB:{' '}
                    <WorkflowStatus status={c.kb_sync_status} /> · {c.clauses.length} clause(s)
                  </span>
                </button>
              ))}
            </div>

            {selectedContract && (
              <div className="detail-pane">
                <h4>Contract details</h4>
                <p className="muted-copy">
                  {selectedContract.filename} · {selectedContract.document_type} · {selectedContract.page_count} page(s)
                  {selectedContract.confidential && ' · Confidential'}
                </p>
                <p className="muted-copy">
                  Extraction status: <strong>{selectedContract.status}</strong> · Knowledge Base
                  sync: <strong>{selectedContract.kb_sync_status}</strong>
                  {selectedContract.kb_synced_at && (
                    <> · Last synced {new Date(selectedContract.kb_synced_at).toLocaleString()}</>
                  )}
                  {selectedContract.kb_sync_error && (
                    <span className="alert-error"> · {selectedContract.kb_sync_error}</span>
                  )}
                </p>
                {selectedContract.parties.length > 0 && (
                  <p className="muted-copy">
                    Parties:{' '}
                    {selectedContract.parties
                      .map((party) => `${party.party_name} (${party.party_role})`)
                      .join(', ')}
                  </p>
                )}
                <p className="muted-copy">
                  Extraction: <strong>{selectedContract.extraction_method ?? 'local'}</strong> ·
                  Provider: <strong>{selectedContract.audit.provider}</strong> (
                  {selectedContract.audit.model})
                  {selectedContract.audit.degraded && <>
                    <WorkflowStatus status="degraded" />
                    <span> Check every page against the original before confirming clauses.</span>
                  </>}
                  {selectedContract.extraction_method === 'python-docx' &&
                    <span> Word references follow explicit page breaks. Layout may vary.</span>}
                </p>
                {selectedContract.extracted_text_preview && (
                  <details className="contract-source-preview">
                    <summary>Extracted document text preview</summary>
                    <pre>{selectedContract.extracted_text_preview}</pre>
                  </details>
                )}
                <p className="notice-inline">
                  Extracted clauses are AI-assisted analysis and require human review. They are not
                  legal validation.
                </p>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Page</th>
                        <th>Type</th>
                        <th>Territory</th>
                        <th>Dates</th>
                        <th>Commercial / Mod</th>
                        <th>Source Span</th>
                        <th>Review &amp; correction</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedContract.clauses.map((cl) => (
                        <tr
                          key={cl.clause_id}
                          id={`clause-${cl.clause_id}`}
                          tabIndex={-1}
                          className={selectedClauseId === cl.clause_id ? 'clause-focused' : undefined}
                        >
                          <td>p.{cl.source_page}</td>
                          <td>{cl.clause_type}</td>
                          <td>{cl.territory ?? '—'}</td>
                          <td>
                            {cl.start_date ?? '?'} → {cl.end_date ?? '?'}
                          </td>
                          <td>
                            {cl.commercial_rights === null
                              ? '?'
                              : cl.commercial_rights
                                ? 'Comm: Yes'
                                : 'Comm: No'}{' '}
                            /{' '}
                            {cl.modification_rights === null
                              ? '?'
                              : cl.modification_rights
                                ? 'Mod: Yes'
                                : 'Mod: No'}
                          </td>
                          <td className="span-cell">{cl.text_span}</td>
                          <td>
                            <span
                              className={`badge ${
                                cl.review_status === 'confirmed' ? 'badge-sage' : 'badge-warn'
                              }`}
                            >
                              {cl.review_status === 'extracted'
                                ? 'AI extracted · review required'
                                : cl.review_status}
                            </span>
                            {canReviewContracts && cl.review_status !== 'confirmed' && (
                              <button
                                type="button"
                                className="secondary-button"
                                disabled={loading}
                                onClick={() =>
                                  void handleApproveClause(selectedContract.id, cl.clause_id)
                                }
                              >
                                Confirm clause
                              </button>
                            )}
                            {canReviewContracts && (
                              <details>
                                <summary>Review or correct</summary>
                              <form
                                className="form-grid"
                                onSubmit={(event) =>
                                  void handleCorrectClause(
                                    event,
                                    selectedContract.id,
                                    cl.clause_id,
                                  )
                                }
                              >
                                <label className="field">
                                  <span>Clause type</span>
                                  <input name="clause_type" required defaultValue={cl.clause_type} />
                                </label>
                                <label className="field">
                                  <span>Parties (comma-separated)</span>
                                  <input name="parties" defaultValue={cl.parties?.join(', ') ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Rights owner</span>
                                  <input name="owner" defaultValue={cl.owner ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Licence type</span>
                                  <input name="licence_type" defaultValue={cl.licence_type ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Duration</span>
                                  <input name="duration" defaultValue={cl.duration ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Territory</span>
                                  <input name="territory" defaultValue={cl.territory ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Start date</span>
                                  <input
                                    type="date"
                                    name="start_date"
                                    defaultValue={cl.start_date?.slice(0, 10) ?? ''}
                                  />
                                </label>
                                <label className="field">
                                  <span>End date</span>
                                  <input
                                    type="date"
                                    name="end_date"
                                    defaultValue={cl.end_date?.slice(0, 10) ?? ''}
                                  />
                                </label>
                                <label className="field">
                                  <span>Exclusivity</span>
                                  <input name="exclusivity" defaultValue={cl.exclusivity ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Permitted media (comma-separated)</span>
                                  <input
                                    name="permitted_media"
                                    defaultValue={cl.permitted_media?.join(', ') ?? ''}
                                  />
                                </label>
                                <label className="field">
                                  <span>Commercial rights</span>
                                  <select
                                    name="commercial_rights"
                                    defaultValue={
                                      cl.commercial_rights === null
                                        ? ''
                                        : String(cl.commercial_rights)
                                    }
                                  >
                                    <option value="">Unspecified</option>
                                    <option value="true">Allowed</option>
                                    <option value="false">Not allowed</option>
                                  </select>
                                </label>
                                <label className="field">
                                  <span>Modification rights</span>
                                  <select
                                    name="modification_rights"
                                    defaultValue={
                                      cl.modification_rights === null
                                        ? ''
                                        : String(cl.modification_rights)
                                    }
                                  >
                                    <option value="">Unspecified</option>
                                    <option value="true">Allowed</option>
                                    <option value="false">Not allowed</option>
                                  </select>
                                </label>
                                <label className="field">
                                  <span>Attribution</span>
                                  <input name="attribution" defaultValue={cl.attribution ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Restrictions</span>
                                  <textarea name="restrictions" defaultValue={cl.restrictions ?? ''} />
                                </label>
                                <label className="field">
                                  <span>Renewal / termination</span>
                                  <textarea
                                    name="renewal_termination"
                                    defaultValue={cl.renewal_termination ?? ''}
                                  />
                                </label>
                                <label className="field">
                                  <span>Source text span</span>
                                  <textarea name="text_span" required defaultValue={cl.text_span} />
                                </label>
                                <button className="primary-button" type="submit" disabled={loading}>
                                  Save corrections &amp; approve clause
                                </button>
                              </form>
                              </details>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="panel-card">
        <p className="eyebrow">HUMAN REVIEW WORKFLOW (&le; 3 ACTIONS PER FLAG)</p>
        <h3>Verification results &amp; flags ({verifications.length})</h3>
        {verifications.length === 0 ? (
          <p className="empty-state">Run rights verification above to inspect clearance flags.</p>
        ) : (
          verifications.map((ver) => (
            <div key={ver.request_id} className="verification-block">
              <div className="panel-header">
                <div>
                  <h4>Overall status: <WorkflowStatus status={ver.overall_status} /></h4>
                  <p className="muted-copy">{ver.explanation}</p>
                  <Link className="text-action" to={`/projects/${projectId}/reports`}
                    state={{ reportType: 'rights', assetId: ver.asset_id, verificationId: ver.request_id }}>
                    Export this verification
                  </Link>
                  {ver.release_plan?.index_status === 'failed' &&
                    <p role="status">Verification saved. Knowledge Base indexing failed.</p>}
                  {ver.release_plan?.elements?.map(element => (
                    <details key={element.asset_id}>
                      <summary>{element.description} · reviewed evidence</summary>
                      {ver.release_plan?.element_clauses?.[element.asset_id]?.length
                        ? ver.release_plan.grants?.filter(g =>
                          ver.release_plan?.element_clauses?.[element.asset_id]?.includes(g.clause_id)
                        ).map(g => <p key={g.clause_id}>{g.owner} · p. {g.source_page} · {g.text_span}</p>)
                        : 'No linked grant'}
                    </details>
                  ))}
                  <Link
                    className="text-action"
                    to={`/projects/${projectId}/media`}
                    state={{ focusAssetId: ver.asset_id }}
                  >
                    Open related media
                    {mediaAssets.find((asset) => asset.id === ver.asset_id)
                      ? ` · ${mediaAssets.find((asset) => asset.id === ver.asset_id)?.project_metadata.title ?? mediaAssets.find((asset) => asset.id === ver.asset_id)?.filename}`
                      : ` · ${ver.asset_id.slice(0, 8)}`}
                  </Link>
                </div>
                <span className="badge">
                  {ver.audit.provider} / {ver.audit.model}
                  {ver.audit.degraded ? ' · degraded' : ''}
                </span>
              </div>
              <p className="notice-inline">{ver.decision_support_notice}</p>

              <EvidenceTimeline run={ver} />
              <div className="flags-grid">
                {ver.flags.length === 0 && (
                  <p className="empty-state">
                    No flags were returned for this verification. This is not a legal clearance
                    guarantee.
                  </p>
                )}
                {ver.flags.map((flg) => (
                  <article key={flg.flag_id} className="flag-card">
                    <div className="flag-top">
                      <span className="badge badge-warn">
                        {flg.severity.toUpperCase()} · {flg.flag_type}
                      </span>
                      <WorkflowStatus status={flg.status} />
                    </div>
                    <p>{flg.explanation}</p>
                    <p className="evidence-quote">
                      <strong>Evidence:</strong>{' '}
                      {flg.evidence.page ? `Page ${flg.evidence.page} · ` : ''}
                      {flg.evidence.media_timestamp ? `Media ${flg.evidence.media_timestamp} · ` : ''}
                      {flg.evidence.span ?? 'No span'}
                    </p>
                    {flg.clause_ids.map((clauseId) => {
                      const sourceContract = contracts.find(
                        (contract) => contract.id === flg.evidence.document_id,
                      )
                      const sourceClause = sourceContract?.clauses.find(
                        (clause) => clause.clause_id === clauseId,
                      )
                      return sourceContract && sourceClause ? (
                        <button
                          key={clauseId}
                          type="button"
                          className="text-action"
                          onClick={() => {
                            selectedContractId.current = sourceContract.id
                            setSelectedContract(sourceContract)
                            setSelectedClauseId(clauseId)
                          }}
                        >
                          View referenced clause · page {sourceClause.source_page}
                        </button>
                      ) : null
                    })}
                    {flg.reviewer && (
                      <p className="muted-copy">
                        Reviewed by <strong>{flg.reviewer}</strong>
                        {flg.decision_note ? ` — "${flg.decision_note}"` : ''}
                      </p>
                    )}
                    {ver.outdated ? <p>Historical finding · original status {ver.original_status}</p> : canReviewRights ? (
                      <div className="flag-actions">
                        <label className="field">
                          <span>Reviewer note (optional)</span>
                          <input
                            type="text"
                            value={decisionNotes[flg.flag_id] ?? ''}
                            onChange={(e) =>
                              setDecisionNotes((prev) => ({ ...prev, [flg.flag_id]: e.target.value }))
                            }
                          />
                        </label>
                        <button
                          type="button"
                          className="primary-button"
                          disabled={loading || flg.status !== 'open'}
                          onClick={() =>
                            void handleFlagDecision(ver.request_id, flg.flag_id, 'confirmed')
                          }
                        >
                          Confirm flag
                        </button>
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={loading || flg.status !== 'open'}
                          onClick={() =>
                            void handleFlagDecision(ver.request_id, flg.flag_id, 'dismissed')
                          }
                        >
                          Dismiss
                        </button>
                      </div>
                    ) : (
                      <p className="muted-copy">Reviewer decisions require a rights officer or administrator.</p>
                    )}
                  </article>
                ))}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
