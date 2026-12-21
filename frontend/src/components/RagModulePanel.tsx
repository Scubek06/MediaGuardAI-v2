import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  askRagChat,
  indexKbSource,
  listContracts,
  listKbChunks,
  retryContractKbSync,
  type ContractRecord,
  type KBChunkItem,
  type RagChatResult,
} from '../lib/api'
import { WorkflowStatus } from './WorkflowStatus'

interface RagModulePanelProps {
  projectId: string
  userRole?: string
}

export function RagModulePanel({ projectId, userRole }: RagModulePanelProps) {
  const canRetryContractSync = userRole === 'admin' || userRole === 'rights_officer'
  const [query, setQuery] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [confidential, setConfidential] = useState(false)
  const [chatResult, setChatResult] = useState<RagChatResult | null>(null)
  const [chunks, setChunks] = useState<KBChunkItem[]>([])
  const [contracts, setContracts] = useState<ContractRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [chunksLoading, setChunksLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [chunksError, setChunksError] = useState<string | null>(null)
  const [syncMessage, setSyncMessage] = useState<string | null>(null)
  const [retryingContractId, setRetryingContractId] = useState<string | null>(null)
  const [chunkSearch, setChunkSearch] = useState('')
  const [chunkSourceFilter, setChunkSourceFilter] = useState('')
  const [indexSourceType, setIndexSourceType] = useState('project_doc')
  const [indexSourceId, setIndexSourceId] = useState('')
  const [indexDocumentType, setIndexDocumentType] = useState('')
  const [indexText, setIndexText] = useState('')
  const [indexConfidential, setIndexConfidential] = useState(false)
  const [indexLoading, setIndexLoading] = useState(false)

  const refreshChunks = useCallback(async () => {
    setChunksLoading(true)
    setChunksError(null)
    try {
      const [rows, contractRows] = await Promise.all([
        listKbChunks(projectId),
        listContracts(projectId),
      ])
      setChunks(rows)
      setContracts(contractRows)
    } catch (err) {
      setChunksError(err instanceof Error ? err.message : 'Failed to load Knowledge Base inventory')
    } finally {
      setChunksLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    void Promise.resolve().then(refreshChunks)
  }, [refreshChunks])

  async function handleAsk(e: FormEvent) {
    e.preventDefault()
    if (!query.trim()) return
    setLoading(true)
    setError(null)
    try {
      const res = await askRagChat({
        project_id: projectId,
        query: query.trim(),
        top_k: 5,
        source_type: sourceFilter || undefined,
        confidential,
      })
      setChatResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'RAG query failed')
    } finally {
      setLoading(false)
    }
  }

  async function retryAsk() {
    if (!query.trim()) return
    setLoading(true)
    setError(null)
    try {
      const res = await askRagChat({
        project_id: projectId,
        query: query.trim(),
        top_k: 5,
        source_type: sourceFilter || undefined,
        confidential,
      })
      setChatResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'RAG query failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleRetrySync(contractId: string) {
    setRetryingContractId(contractId)
    setChunksError(null)
    setSyncMessage(null)
    try {
      const contract = await retryContractKbSync(contractId)
      setSyncMessage(
        contract.kb_sync_status === 'synced'
          ? `Knowledge Base synchronization completed for "${contract.title}".`
          : `Synchronization status for "${contract.title}": ${contract.kb_sync_status}.`,
      )
      await refreshChunks()
    } catch (err) {
      setChunksError(err instanceof Error ? err.message : 'Knowledge Base synchronization retry failed')
    } finally {
      setRetryingContractId(null)
    }
  }

  async function handleIndexSource(e: FormEvent) {
    e.preventDefault()
    setIndexLoading(true)
    setChunksError(null)
    setSyncMessage(null)
    try {
      const result = await indexKbSource({
        project_id: projectId,
        source_type: indexSourceType,
        source_id: indexSourceId.trim(),
        document_type: indexDocumentType.trim() || undefined,
        text: indexText,
        confidential: indexConfidential,
      })
      setSyncMessage(`Indexed ${result.indexed_chunks} chunk(s)${result.embedding_model ? ` with ${result.embedding_model}` : ''}.`)
      setIndexSourceId('')
      setIndexText('')
      await refreshChunks()
    } catch (err) {
      setChunksError(err instanceof Error ? err.message : 'Knowledge Base indexing failed')
    } finally {
      setIndexLoading(false)
    }
  }

  const sourceTypes = Array.from(new Set(chunks.map((chunk) => chunk.source_type))).sort()
  const visibleChunks = chunks.filter((chunk) => {
    const sourceMatches = !chunkSourceFilter || chunk.source_type === chunkSourceFilter
    const search = chunkSearch.trim().toLowerCase()
    const textMatches = !search || [
      chunk.text,
      chunk.source_type,
      chunk.source_title ?? '',
      chunk.source_filename ?? '',
      chunk.text_span ?? '',
      chunk.review_status ?? '',
    ].some((value) => value.toLowerCase().includes(search))
    return sourceMatches && textMatches
  })

  return (
    <div className="module-stack">
      <div className="panel-card">
        <p className="eyebrow">MODULE 5 · KNOWLEDGE BASE &amp; GROUNDED RAG</p>
        <h3>Ask questions with verified evidence citations</h3>
        <p className="muted-copy">
          Uses pinned <code>BAAI/bge-m3</code> (1024-dim) hybrid SQL + pgvector retrieval. When no
          supporting evidence exists, the agent explicitly refuses to invent answers.
        </p>

        <form className="form-grid" onSubmit={handleAsk}>
          <div className="inline-fields">
            <label className="field">
              <span>Question about contracts, media, or audience insights</span>
              <input
                type="text"
                required
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Does our licence allow commercial YouTube distribution in India?"
              />
            </label>
            <label className="field">
              <span>Source filter</span>
              <select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
                <option value="">All project evidence</option>
                <option value="rights_verification">Rights verification runs</option>
                <option value="contract_clause">Contract clauses</option>
                <option value="media_transcript">Media transcripts &amp; OCR</option>
                <option value="audience_insight">Audience insights</option>
              </select>
            </label>
          </div>
          <label className="check-item">
            <input
              type="checkbox"
              checked={confidential}
              onChange={(e) => setConfidential(e.target.checked)}
            />
            <span>Confidential query (local/opt-out providers only)</span>
          </label>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {loading ? 'Searching KB...' : 'Ask grounded AI'}
            </button>
          </div>
        </form>

        {error && (
          <div className="alert-error" role="alert">
            <p>{error}</p>
            {query.trim() && <button className="secondary-button" type="button" disabled={loading} onClick={() => void retryAsk()}>Retry query</button>}
          </div>
        )}

        {chatResult && (
          <div className="rag-answer-card">
            <div className="panel-header">
              <span className={`badge ${chatResult.insufficient_evidence ? 'badge-warn' : 'badge-sage'}`}>
                {chatResult.insufficient_evidence ? 'Insufficient evidence' : 'Evidence grounded'}
              </span>
              <span className="muted-copy">
                Embed: {chatResult.retrieval_audit.embedding_model} ({chatResult.retrieval_audit.embedding_host}) ·
                Gen: {chatResult.generation_audit.provider}/{chatResult.generation_audit.model}
                {chatResult.generation_audit.degraded && <WorkflowStatus status="degraded" />}
              </span>
            </div>
            <p className="summary-box">{chatResult.answer}</p>

            {chatResult.cited_sources.length > 0 && (
              <>
                <h5>Verified DB Citations ({chatResult.cited_sources.length})</h5>
                <ul className="compact-list">
                  {chatResult.cited_sources.map((src) => {
                    const contractId = typeof src.metadata_json.contract_id === 'string'
                      ? src.metadata_json.contract_id
                      : null
                    const clauseId = typeof src.metadata_json.clause_id === 'string'
                      ? src.metadata_json.clause_id
                      : null
                    return (
                      <li key={src.chunk_id}>
                        <span className="badge">{src.source_type}</span>{' '}
                        <code>{src.chunk_id.slice(0, 8)}</code> · source <code>{src.source_id}</code> · score {src.score.toFixed(2)} —{' '}
                        {src.source_type === 'contract_clause' && (
                          <>
                            {String(src.metadata_json.contract_title ?? 'Contract')} · p.
                            {String(src.metadata_json.page_number ?? '?')} · review:{' '}
                            {String(src.metadata_json.review_status ?? 'unknown')} —{' '}
                          </>
                        )}
                        {src.confidential && <span className="badge badge-warn">Confidential</span>}{' '}
                        {src.text}
                        {contractId && clauseId && (
                          <Link
                            className="text-action"
                            to={`/projects/${projectId}/contracts`}
                            state={{ focusContractId: contractId, focusClauseId: clauseId }}
                          >
                            Open cited contract clause
                          </Link>
                        )}
                        {src.source_type === 'audience_insight' && src.content_id && (
                          <Link
                            className="text-action"
                            to={`/projects/${projectId}/audience`}
                            state={{ focusContentId: src.content_id }}
                          >
                            Open linked audience analysis
                          </Link>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </>
            )}

            {chatResult.recommendations.length > 0 && (
              <>
                <h5>Evidence-grounded recommendations</h5>
                <ul className="compact-list">
                  {chatResult.recommendations.map((recommendation) => (
                    <li key={recommendation.recommendation_id}>
                      {recommendation.text}
                      {recommendation.insufficient_evidence && (
                        <span className="badge badge-warn">Insufficient evidence</span>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </div>

      <form className="panel-card" onSubmit={handleIndexSource}>
        <p className="eyebrow">CONFIRMED KB INDEXING · POST /api/kb/index</p>
        <h3>Index project text or document notes</h3>
        <p className="muted-copy">
          Contract clauses remain excluded from manual indexing and must use the contract review/sync workflow.
        </p>
        <div className="form-grid">
          <div className="inline-fields">
            <label className="field"><span>Source type</span><select value={indexSourceType} onChange={(event) => setIndexSourceType(event.target.value)}><option value="project_doc">Project document</option><option value="media_transcript">Media transcript</option><option value="audience_insight">Audience insight</option><option value="project_note">Project note</option></select></label>
            <label className="field"><span>Source ID</span><input required value={indexSourceId} onChange={(event) => setIndexSourceId(event.target.value)} placeholder="Stable source or document identifier" /></label>
          </div>
          <label className="field"><span>Document type (optional)</span><input value={indexDocumentType} onChange={(event) => setIndexDocumentType(event.target.value)} placeholder="brief, meeting-note, transcript" /></label>
          <label className="field"><span>Text to index</span><textarea required minLength={1} rows={5} value={indexText} onChange={(event) => setIndexText(event.target.value)} /></label>
          <label className="check-item"><input type="checkbox" checked={indexConfidential} onChange={(event) => setIndexConfidential(event.target.checked)} /><span>Confidential source</span></label>
        </div>
        <div className="button-row"><button className="primary-button" type="submit" disabled={indexLoading}>{indexLoading ? 'Indexing...' : 'Index text'}</button></div>
      </form>

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">VECTOR INDEX INVENTORY</p>
            <h3>Indexed KB chunks ({visibleChunks.length})</h3>
          </div>
          <button
            type="button"
            className="secondary-button"
            disabled={chunksLoading}
            onClick={() => void refreshChunks()}
          >
            {chunksLoading ? 'Refreshing...' : 'Refresh index'}
          </button>
        </div>
        {chunksError && <p className="alert-error">{chunksError}</p>}
        {syncMessage && <p className="alert-success">{syncMessage}</p>}

        <div className="inline-fields audience-filters">
          <label className="field"><span>Search indexed evidence</span><input type="search" value={chunkSearch} onChange={(event) => setChunkSearch(event.target.value)} placeholder="Text, source, reference, or status" /></label>
          <label className="field"><span>Source type</span><select value={chunkSourceFilter} onChange={(event) => setChunkSourceFilter(event.target.value)}><option value="">All sources</option>{sourceTypes.map((source) => <option value={source} key={source}>{source}</option>)}</select></label>
        </div>

        <h4>Contract evidence</h4>
        {chunksLoading && contracts.length === 0 ? (
          <p className="muted-copy">Loading contract inventory...</p>
        ) : contracts.length === 0 ? (
          <p className="empty-state">No contracts are available for this project.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Contract</th>
                  <th>Review status</th>
                  <th>Knowledge Base status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {contracts.map((contract) => (
                  <tr key={contract.id}>
                    <td>
                      <strong>{contract.title}</strong>
                      <div className="muted-copy">{contract.filename}</div>
                    </td>
                    <td>
                      {contract.status} ·{' '}
                      {contract.clauses.filter((clause) =>
                        ['confirmed', 'corrected'].includes(clause.review_status),
                      ).length}{' '}
                      approved clause(s)
                    </td>
                    <td>
                      <WorkflowStatus status={contract.kb_sync_status} />
                      {contract.kb_sync_error && (
                        <div className="alert-error">{contract.kb_sync_error}</div>
                      )}
                    </td>
                    <td>
                      {contract.kb_sync_status === 'failed' && canRetryContractSync && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={retryingContractId !== null}
                          onClick={() => void handleRetrySync(contract.id)}
                        >
                          {retryingContractId === contract.id ? 'Retrying...' : 'Retry sync'}
                        </button>
                      )}
                      {contract.kb_sync_status === 'failed' && !canRetryContractSync && (
                        <span className="muted-copy">Retry requires a rights officer or admin.</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {chunksLoading && chunks.length === 0 ? (
          <p className="muted-copy">Loading indexed evidence...</p>
        ) : visibleChunks.length === 0 ? (
          <p className="empty-state">
            {chunks.length === 0
              ? 'No searchable chunks are currently indexed. Unreviewed contract clauses are not indexed as authoritative evidence.'
              : 'No indexed chunks match the current search or source filter.'}
          </p>
        ) : (
          <>
            <h4>Indexed project evidence ({visibleChunks.length})</h4>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Source &amp; reference</th>
                    <th>Embedding</th>
                    <th>Chunk text</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleChunks.slice(0, 15).map((ch) => (
                    <tr key={ch.id}>
                      <td>
                        <span className="badge">{ch.source_type}</span>
                        {ch.source_title && <div>{ch.source_title}</div>}
                        {ch.source_filename && <div className="muted-copy">{ch.source_filename}</div>}
                        {ch.page_number !== null && <div>Page {ch.page_number}</div>}
                        {ch.clause_id && (
                          <div className="muted-copy">Clause {ch.clause_id.slice(0, 8)}</div>
                        )}
                        {ch.review_status && <div>Review: {ch.review_status}</div>}
                        {ch.confidential && <span className="badge badge-warn">Confidential</span>}
                      </td>
                      <td>
                        {ch.embedding_model}
                        <div className="muted-copy">{ch.embedding_host}</div>
                      </td>
                      <td className="span-cell">{ch.text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
