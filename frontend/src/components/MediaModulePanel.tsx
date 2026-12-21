import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import {
  getMediaAsset,
  getMediaSimilarity,
  getTaskStatus,
  listMedia,
  listReferenceAssets,
  processMedia, cancelMediaTask,
  uploadMedia,
  uploadReferenceAsset,
  type MediaAsset,
  type MediaSimilarityResponse,
  type ReferenceAsset,
  type TaskStatus,
} from '../lib/api'
import { Link, useLocation } from 'react-router-dom'
import { WorkflowStatus } from './WorkflowStatus'
import { useNotifications } from './notificationContext'
import {
  MEDIA_FILE_EXTENSIONS,
  MAX_MEDIA_UPLOAD_SIZE_MB,
  REFERENCE_FILE_EXTENSIONS,
  validateMediaSelection,
  validateReferenceSelection,
} from '../lib/mediaValidation'

interface MediaModulePanelProps {
  projectId: string
  onChanged?: () => void
}

interface UploadedMediaPreview {
  projectId: string
  assetId: string
  filename: string
  mimeType: string
  url: string
}

function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return 'Unavailable'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let value = bytes / 1024
  let unitIndex = 0
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024
    unitIndex += 1
  }
  return `${value.toFixed(1)} ${units[unitIndex]}`
}

function formatDuration(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return null
  const minutes = Math.floor(value / 60)
  const seconds = Math.floor(value % 60)
  return `${minutes}:${seconds.toString().padStart(2, '0')}`
}

export function MediaModulePanel({ projectId, onChanged }: MediaModulePanelProps) {
  const location = useLocation()
  const { notify } = useNotifications()
  const requestedAssetId = (location.state as { focusAssetId?: string } | null)?.focusAssetId
  const [assets, setAssets] = useState<MediaAsset[]>([])
  const [references, setReferences] = useState<ReferenceAsset[]>([])
  const [selectedAssetRecord, setSelectedAssetRecord] = useState<MediaAsset | null>(null)
  const [similarity, setSimilarity] = useState<MediaSimilarityResponse | null>(null)
  const [taskStatus, setTaskStatus] = useState<TaskStatus | null>(null)
  const [taskStatusAssetId, setTaskStatusAssetId] = useState<string | null>(null)
  const [inventoryProjectId, setInventoryProjectId] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)
  const [operation, setOperation] = useState<'media' | 'reference' | 'processing' | null>(null)
  const [mediaSearch, setMediaSearch] = useState('')
  const [inventoryError, setInventoryError] = useState<string | null>(null)
  const [inventoryErrorProjectId, setInventoryErrorProjectId] = useState<string | null>(null)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [similarityError, setSimilarityError] = useState<string | null>(null)
  const [taskStatusError, setTaskStatusError] = useState<string | null>(null)
  const [mediaError, setMediaError] = useState<string | null>(null)
  const [referenceError, setReferenceError] = useState<string | null>(null)
  const [detailRevision, setDetailRevision] = useState(0)
  const listRequestId = useRef(0)
  const detailRequestId = useRef(0)
  const taskRequestId = useRef(0)
  const selectedAssetId = useRef<string | null>(null)
  const detailAssetId =
    selectedAssetRecord?.project_id === projectId ? selectedAssetRecord.id : null

  const loadTaskStatus = useCallback(async (asset: MediaAsset) => {
    const requestId = ++taskRequestId.current
    setTaskStatusAssetId(asset.id)
    setTaskStatus(null)
    setTaskStatusError(null)
    if (!asset.task_id) return

    try {
      const result = await getTaskStatus(asset.task_id)
      if (requestId === taskRequestId.current) {
        setTaskStatusError(null)
        setTaskStatus(result)
      }
    } catch (err) {
      if (requestId === taskRequestId.current) {
        setTaskStatusError(err instanceof Error ? err.message : 'Task status is unavailable')
      }
    }
  }, [])

  const [title, setTitle] = useState('')
  const [producer, setProducer] = useState('')
  const [territories, setTerritories] = useState('IN, US')
  const [platforms, setPlatforms] = useState('YouTube, Web')
  const [releaseDate, setReleaseDate] = useState('')
  const [usePeriod, setUsePeriod] = useState('2026-2028')
  const [commercial, setCommercial] = useState(true)
  const [modificationPlanned, setModificationPlanned] = useState(false)
  const [confidential, setConfidential] = useState(false)
  const [sourceUrl, setSourceUrl] = useState('')
  const [mediaFile, setMediaFile] = useState<File | null>(null)
  const [mediaFileInputKey, setMediaFileInputKey] = useState(0)
  const [uploadedPreview, setUploadedPreview] = useState<UploadedMediaPreview | null>(null)
  const previewUrlRef = useRef<string | null>(null)

  const [refName, setRefName] = useState('')
  const [refFile, setRefFile] = useState<File | null>(null)
  const [refFileInputKey, setRefFileInputKey] = useState(0)

  const refresh = useCallback(async () => {
    const requestId = ++listRequestId.current
    setLoading(true)
    setInventoryError(null)
    setInventoryErrorProjectId(projectId)
    try {
      const [mList, rList] = await Promise.all([
        listMedia(projectId),
        listReferenceAssets(projectId),
      ])
      if (requestId !== listRequestId.current) return
      setAssets(mList)
      setReferences(rList)
      setInventoryProjectId(projectId)
      const nextAsset =
        mList.find((asset) => asset.id === requestedAssetId) ??
        mList.find((asset) => asset.id === selectedAssetId.current) ??
        mList[0] ??
        null
      selectedAssetId.current = nextAsset?.id ?? null
      setSelectedAssetRecord(nextAsset)
      setDetailLoading(Boolean(nextAsset))
      setDetailError(null)
      setSimilarityError(null)
      setSimilarity(null)
      setDetailRevision((revision) => revision + 1)
      if (nextAsset?.task_id) void loadTaskStatus(nextAsset)
    } catch (err) {
      if (requestId === listRequestId.current) {
        setInventoryErrorProjectId(projectId)
        setInventoryError(err instanceof Error ? err.message : 'Failed to load project media')
      }
    } finally {
      if (requestId === listRequestId.current) setLoading(false)
    }
  }, [loadTaskStatus, projectId, requestedAssetId])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  useEffect(() => {
    return () => {
      if (previewUrlRef.current && typeof URL.revokeObjectURL === 'function') {
        URL.revokeObjectURL(previewUrlRef.current)
      }
    }
  }, [])

  useEffect(() => {
    if (!detailAssetId) return
    const assetId = detailAssetId
    const requestId = ++detailRequestId.current

    async function loadDetails() {
      try {
        const detail = await getMediaAsset(assetId)
        if (requestId === detailRequestId.current) setSelectedAssetRecord(detail)
      } catch (err) {
        if (requestId === detailRequestId.current) {
          setDetailError(err instanceof Error ? err.message : 'Failed to load media details')
        }
      }

      try {
        const result = await getMediaSimilarity(assetId)
        if (requestId === detailRequestId.current) setSimilarity(result)
      } catch (err) {
        if (requestId === detailRequestId.current) {
          setSimilarityError(err instanceof Error ? err.message : 'Failed to load similarity indicators')
        }
      } finally {
        if (requestId === detailRequestId.current) setDetailLoading(false)
      }
    }

    void loadDetails()
    return () => {
      detailRequestId.current += 1
    }
  }, [detailAssetId, detailRevision])

  useEffect(() => {
    if (
      taskStatusAssetId !== selectedAssetRecord?.id ||
      !taskStatus?.id ||
      !['pending', 'running'].includes(taskStatus.status)
    ) return

    let active = true
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const result = await getTaskStatus(taskStatus.id)
        if (!active) return
        setTaskStatusError(null)
        setTaskStatus(result)
        if (result.status === 'pending' || result.status === 'running') {
          timer = setTimeout(() => void poll(), 2000)
        } else {
          void refresh()
        }
      } catch (err) {
        if (!active) return
        setTaskStatusError(err instanceof Error ? err.message : 'Task status is unavailable')
        timer = setTimeout(() => void poll(), 5000)
      }
    }
    timer = setTimeout(() => void poll(), 2000)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [refresh, selectedAssetRecord?.id, taskStatus?.id, taskStatus?.status, taskStatusAssetId])

  async function handleMediaUpload(e: FormEvent) {
    e.preventDefault()
    const fileToUpload = mediaFile
    const validationError = validateMediaSelection(fileToUpload, sourceUrl)
    if (validationError) {
      setMediaError(validationError)
      return
    }
    if (previewUrlRef.current && typeof URL.revokeObjectURL === 'function') {
      URL.revokeObjectURL(previewUrlRef.current)
    }
    listRequestId.current += 1
    detailRequestId.current += 1
    previewUrlRef.current = null
    setUploadedPreview(null)
    selectedAssetId.current = null
    setSelectedAssetRecord(null)
    setSimilarity(null)
    setTaskStatusAssetId(null)
    setDetailLoading(false)
    setLoading(false)
    setOperation('media')
    setMediaError(null)
    setTaskStatus(null)
    setTaskStatusError(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('title', title)
      if (producer) fd.append('producer', producer)
      fd.append('territories', territories)
      fd.append('platforms', platforms)
      if (releaseDate) fd.append('release_date', releaseDate)
      if (usePeriod) fd.append('intended_use_period', usePeriod)
      fd.append('commercial', String(commercial))
      fd.append('modification_planned', String(modificationPlanned))
      fd.append('distribution_channels', platforms)
      fd.append('confidential', String(confidential))
      fd.append('auto_process', String(Boolean(fileToUpload)))
      if (fileToUpload) fd.append('file', fileToUpload)
      if (sourceUrl.trim()) fd.append('source_url', sourceUrl.trim())

      const created = await uploadMedia(fd)
      const assetTitle = created.project_metadata.title ?? created.filename
      if (fileToUpload) {
        const visualSummary = created.content_profile.summary ?? created.summary
        const summaryStatus = created.content_profile.summary_status ?? created.summary_status
        const hasPendingTask =
          Boolean(created.task_id) &&
          ['uploaded', 'pending', 'queued', 'processing', 'running'].includes(created.status)
        const processingFailed =
          created.status === 'failed' ||
          summaryStatus === 'failed' ||
          visualSummary?.toLowerCase().startsWith('media summary unavailable') === true ||
          Boolean(
            (created.file_type === 'image' || created.file_type === 'video') &&
            !visualSummary &&
            !hasPendingTask,
          )
        if (processingFailed) {
          const message = `Upload saved for "${assetTitle}", but its media summary could not be generated.`
          setMediaError(message)
          notify(message, 'error')
        } else if (visualSummary) {
          notify(`Uploaded "${assetTitle}" and generated its media summary.`, 'success')
        } else {
          notify(`Upload saved for "${assetTitle}". Media analysis is queued.`, 'success')
        }
        if (created.file_type === 'image' || created.file_type === 'video') {
          const previewUrl = typeof URL.createObjectURL === 'function'
            ? URL.createObjectURL(fileToUpload)
            : null
          if (previewUrl) {
            if (previewUrlRef.current && typeof URL.revokeObjectURL === 'function') {
              URL.revokeObjectURL(previewUrlRef.current)
            }
            previewUrlRef.current = previewUrl
            setUploadedPreview({
              projectId,
              assetId: created.id,
              filename: created.filename,
              mimeType: created.mime_type || fileToUpload.type,
              url: previewUrl,
            })
          }
        }
      } else {
        notify(
          `URL registered for "${assetTitle}". The backend stored URL metadata only; it did not download or analyze the video.`,
          'success',
        )
      }
      setTitle('')
      setMediaFile(null)
      setMediaFileInputKey((key) => key + 1)
      setSourceUrl('')
      selectedAssetId.current = created.id
      setAssets((current) => [created, ...current.filter((asset) => asset.id !== created.id)])
      setInventoryProjectId(projectId)
      setSelectedAssetRecord(created)
      setTaskStatusAssetId(created.id)
      setTaskStatus(null)
      setTaskStatusError(null)
      await refresh()
      selectedAssetId.current = created.id
      setSelectedAssetRecord(created)
      setDetailLoading(true)
      setDetailError(null)
      setSimilarityError(null)
      setSimilarity(null)
      setDetailRevision((revision) => revision + 1)
      onChanged?.()
    } catch (err) {
      setMediaError(err instanceof Error ? err.message : 'Media upload failed')
    } finally {
      setOperation(null)
    }
  }

  async function handleReferenceUpload(e: FormEvent) {
    e.preventDefault()
    if (!refFile) {
      setReferenceError('Choose a reference image or audio file.')
      return
    }
    const selectedFile = refFile
    const validationError = validateReferenceSelection(selectedFile)
    if (validationError) {
      setReferenceError(validationError)
      return
    }
    setOperation('reference')
    setReferenceError(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('name', refName.trim() || selectedFile.name)
      fd.append('file', selectedFile)
      await uploadReferenceAsset(fd)
      setRefName('')
      setRefFile(null)
      setRefFileInputKey((key) => key + 1)
      notify('Reference asset added. Existing media was not reprocessed.', 'success')
      await refresh()
    } catch (err) {
      setReferenceError(err instanceof Error ? err.message : 'Reference upload failed')
    } finally {
      setOperation(null)
    }
  }

  async function handleReprocess(assetId: string) {
    setOperation('processing')
    setMediaError(null)
    setTaskStatus(null)
    setTaskStatusError(null)
    try {
      const updated = await processMedia(assetId)
      selectedAssetId.current = updated.id
      setSelectedAssetRecord(updated)
      await refresh()
      selectedAssetId.current = updated.id
      setSelectedAssetRecord(updated)
      setDetailLoading(true)
      setDetailError(null)
      setSimilarityError(null)
      setSimilarity(null)
      setDetailRevision((revision) => revision + 1)
      await loadTaskStatus(updated)
      const message =
        `Processing request returned (asset status: ${updated.status}). ` +
        `${updated.task_id ? 'Task progress is shown below.' : 'No background task ID was returned.'}`
      notify(message, updated.status === 'failed' ? 'error' : 'success')
    } catch (err) {
      setMediaError(err instanceof Error ? err.message : 'Processing failed')
    } finally {
      setOperation(null)
    }
  }

  const projectAssets = inventoryProjectId === projectId ? assets : []
  const projectReferences = inventoryProjectId === projectId ? references : []
  const selectedAsset =
    inventoryProjectId === projectId && selectedAssetRecord?.project_id === projectId
      ? selectedAssetRecord
      : null
  const selectedPreview =
    uploadedPreview?.projectId === projectId &&
    uploadedPreview.assetId === selectedAsset?.id
      ? uploadedPreview
      : null
  const mediaDuration = selectedAsset
    ? formatDuration(selectedAsset.technical_metadata.duration_seconds)
    : null
  const mediaResolution = selectedAsset?.technical_metadata.resolution
  const mediaSummary = selectedAsset
    ? selectedAsset.content_profile.summary ?? selectedAsset.summary
    : null
  const summaryStatus =
    selectedAsset?.content_profile.summary_status ?? selectedAsset?.summary_status
  const summaryFailed =
    summaryStatus === 'failed' ||
    (summaryStatus !== 'completed' && taskStatus?.status === 'failed') ||
    mediaSummary?.toLowerCase().startsWith('media summary unavailable') === true
  const summaryPending =
    summaryStatus === 'pending' ||
    (summaryStatus !== 'completed' &&
      (['pending', 'running'].includes(taskStatus?.status ?? '') ||
        ['uploaded', 'queued', 'processing'].includes(selectedAsset?.status ?? '')))
  const summaryStatusLabel = summaryFailed
    ? 'Failed'
    : summaryStatus ?? (mediaSummary ? 'completed' : summaryPending ? 'pending' : 'unavailable')
  const currentInventoryError =
    inventoryErrorProjectId === projectId ? inventoryError : null
  const inventoryLoading = loading || (inventoryProjectId !== projectId && !currentInventoryError)
  const visibleProjectAssets = projectAssets.filter((asset) => {
    const search = mediaSearch.trim().toLowerCase()
    if (!search) return true
    return [
      asset.project_metadata.title ?? '',
      asset.filename,
      asset.file_type,
      asset.status,
      ...(asset.project_metadata.territories ?? []),
      ...(asset.project_metadata.platforms ?? []),
    ].some((value) => value.toLowerCase().includes(search))
  })

  return (
    <div className="module-stack">
      <div className="two-col">
        <form className="panel-card" onSubmit={handleMediaUpload}>
          <p className="eyebrow">MODULE 1 · CONTENT INPUT &amp; METADATA</p>
          <h3>Upload media or public video URL</h3>
          <div className="form-grid">
            <label className="field">
              <span>Content title *</span>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Launch Teaser Cut v2"
              />
            </label>
            <label className="field">
              <span>Producer / Editor</span>
              <input
                type="text"
                value={producer}
                onChange={(e) => setProducer(e.target.value)}
                placeholder="Studio Media Team"
              />
            </label>
            <label className="field">
              <span>Intended territories (comma-separated)</span>
              <input
                type="text"
                value={territories}
                onChange={(e) => setTerritories(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Distribution platforms</span>
              <input
                type="text"
                value={platforms}
                onChange={(e) => setPlatforms(e.target.value)}
              />
            </label>
            <div className="inline-fields">
              <label className="field">
                <span>Target release date</span>
                <input
                  type="date"
                  value={releaseDate}
                  onChange={(e) => setReleaseDate(e.target.value)}
                />
              </label>
              <label className="field">
                <span>Intended use period</span>
                <input
                  type="text"
                  value={usePeriod}
                  onChange={(e) => setUsePeriod(e.target.value)}
                />
              </label>
            </div>
            <label className="field">
              <span>Media file (up to {MAX_MEDIA_UPLOAD_SIZE_MB} MB)</span>
              <input
                key={mediaFileInputKey}
                type="file"
                accept={MEDIA_FILE_EXTENSIONS.join(',')}
                onChange={(e) => setMediaFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <label className="field">
              <span>Or public HTTP(S) video URL (registered, not downloaded or analyzed)</span>
              <input
                type="url"
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=..."
              />
            </label>
            <div className="checkbox-row">
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={commercial}
                  onChange={(e) => setCommercial(e.target.checked)}
                />
                <span>Commercial use</span>
              </label>
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={modificationPlanned}
                  onChange={(e) => setModificationPlanned(e.target.checked)}
                />
                <span>Modification planned</span>
              </label>
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={confidential}
                  onChange={(e) => setConfidential(e.target.checked)}
                />
                <span>Confidential (local/opt-out providers only)</span>
              </label>
            </div>
          </div>
          {mediaError && <p className="alert-error" role="alert">{mediaError}</p>}
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={operation !== null}>
              {operation === 'media'
                ? mediaFile
                  ? 'Uploading and analyzing...'
                  : 'Registering URL...'
                : 'Upload or register media'}
            </button>
          </div>
        </form>

        <form className="panel-card" onSubmit={handleReferenceUpload}>
          <p className="eyebrow">MODULE 2 · REFERENCE SIMILARITY</p>
          <h3>Reference assets (indicator only)</h3>
          <p className="muted-copy">
            Upload reference images or audio tracks for perceptual hashing and fingerprint checks.
            Matches are review indicators only, never proof of ownership or infringement.
            Adding a reference does not automatically reprocess existing media; select an asset
            below and explicitly rerun processing to compare it.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Reference label</span>
              <input
                type="text"
                value={refName}
                onChange={(e) => setRefName(e.target.value)}
                placeholder="Brand watermark or stock track"
              />
            </label>
            <label className="field">
              <span>Reference image or audio</span>
              <input
                key={refFileInputKey}
                type="file"
                required
                accept={REFERENCE_FILE_EXTENSIONS.join(',')}
                onChange={(e) => setRefFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
          {referenceError && <p className="alert-error" role="alert">{referenceError}</p>}
          <div className="button-row">
            <button className="secondary-button" type="submit" disabled={operation !== null}>
              {operation === 'reference' ? 'Adding reference...' : 'Add reference asset'}
            </button>
          </div>
          {projectReferences.length > 0 && (
            <ul className="compact-list">
              {projectReferences.map((r) => (
                <li key={r.id}>
                  <strong>{r.name}</strong> ({r.asset_type}) ·{' '}
                  {r.perceptual_hash || r.audio_fingerprint ? (
                    <code>{r.perceptual_hash?.slice(0, 12) ?? r.audio_fingerprint?.slice(0, 14)}</code>
                  ) : (
                    <span>fingerprint unavailable</span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </form>
      </div>

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">PROJECT MEDIA INVENTORY</p>
            <h3>Project assets ({projectAssets.length})</h3>
          </div>
          <div className="button-row">
            {inventoryLoading && <span className="badge">Loading...</span>}
            <button
              type="button"
              className="secondary-button"
              disabled={inventoryLoading}
              onClick={() => void refresh()}
            >
              Refresh
            </button>
          </div>
        </div>

        {currentInventoryError && (
          <div className="alert-error" role="alert">
            <p>{currentInventoryError}</p>
            <button
              type="button"
              className="secondary-button"
              disabled={inventoryLoading}
              onClick={() => void refresh()}
            >
              Retry loading project media
            </button>
          </div>
        )}

        {inventoryLoading && projectAssets.length === 0 ? (
          <p className="empty-state">Loading project media...</p>
        ) : !currentInventoryError && projectAssets.length === 0 ? (
          <p className="empty-state">No media assets uploaded for this project yet.</p>
        ) : projectAssets.length === 0 ? null : (
          <>
            <label className="search-field"><span className="sr-only">Search project media</span><input type="search" value={mediaSearch} onChange={(event) => setMediaSearch(event.target.value)} placeholder="Search title, filename, type, status, territory, or platform" /></label>
            {visibleProjectAssets.length === 0 ? <p className="empty-state">No media assets match the current search.</p> : <div className="split-list">
            <div className="item-list">
              {visibleProjectAssets.map((a) => (
                <button
                  type="button"
                  key={a.id}
                  className={`list-item ${selectedAsset?.id === a.id ? 'selected' : ''}`}
                  onClick={() => {
                    selectedAssetId.current = a.id
                    setSelectedAssetRecord(a)
                    void loadTaskStatus(a)
                    setDetailLoading(true)
                    setDetailError(null)
                    setSimilarityError(null)
                    setSimilarity(null)
                    setDetailRevision((revision) => revision + 1)
                  }}
                >
                  <strong>{a.project_metadata.title || a.filename}</strong>
                  <span>
                    {a.file_type.toUpperCase()} · <WorkflowStatus status={a.status} />
                    {a.confidential ? ' · Confidential' : ''}
                    {a.source_url && !a.file_path ? ' · URL registered only' : ''}
                  </span>
                </button>
              ))}
            </div>

            {selectedAsset && (
              <div className="detail-pane">
                <div className="panel-header">
                  <div>
                    <h4>{selectedAsset.project_metadata.title || selectedAsset.filename}</h4>
                    <p className="muted-copy">Asset status: <WorkflowStatus status={selectedAsset.status} /></p>
                  </div>
                  <div className="button-row">
                    <Link
                      className="text-action"
                      to={`/projects/${projectId}/rights`}
                      state={{ focusAssetId: selectedAsset.id }}
                    >
                      Verify rights
                    </Link>
                    {detailLoading && <span className="badge">Loading details...</span>}
                    {operation === 'processing' && <span className="badge">Processing request...</span>}
                    {selectedAsset.file_path && (
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={operation !== null}
                        onClick={() => void handleReprocess(selectedAsset.id)}
                      >
                        {operation === 'processing'
                          ? 'Processing...'
                          : taskStatus?.status === 'failed'
                            ? 'Retry processing'
                            : 'Re-run Module 2'}
                      </button>
                    )}
                  </div>
                </div>

                {detailError && <p className="alert-error" role="alert">{detailError}</p>}
                {selectedAsset.source_url && !selectedAsset.file_path && (
                  <p className="notice-inline">
                    This public URL is registered with its available metadata. The backend does not
                    download or analyze the video, so media processing is unavailable for this entry.
                  </p>
                )}
                {selectedPreview && selectedAsset.file_type === 'image' && (
                  <div className="media-preview">
                    <p className="muted-copy">{selectedPreview.filename}</p>
                    <img
                      src={selectedPreview.url}
                      alt={`Preview of ${selectedPreview.filename}`}
                      style={{ maxWidth: '100%', maxHeight: 420, objectFit: 'contain' }}
                    />
                  </div>
                )}
                {selectedPreview && selectedAsset.file_type === 'video' && (
                  <div className="media-preview">
                    <p className="muted-copy">{selectedPreview.filename}</p>
                    <video
                      controls
                      preload="metadata"
                      src={selectedPreview.url}
                      aria-label={`Preview of ${selectedPreview.filename}`}
                      style={{ maxWidth: '100%', maxHeight: 420 }}
                    />
                  </div>
                )}
                {selectedAsset.file_path && (
                  <div className="kv-grid">
                    <div><span>Uploaded file</span><strong>{selectedAsset.filename}</strong></div>
                    <div><span>File type</span><strong>{selectedAsset.mime_type || selectedAsset.file_type}</strong></div>
                    <div><span>File size</span><strong>{formatFileSize(selectedAsset.file_size_bytes)}</strong></div>
                    {selectedAsset.file_type === 'video' && mediaDuration && (
                      <div><span>Duration</span><strong>{mediaDuration}</strong></div>
                    )}
                    {typeof mediaResolution === 'string' && (
                      <div><span>Resolution</span><strong>{mediaResolution}</strong></div>
                    )}
                  </div>
                )}
                {['image', 'video'].includes(selectedAsset.file_type) && (
                  <p className="muted-copy">
                    Visual summary status: <strong>{summaryStatusLabel}</strong>
                  </p>
                )}
                {selectedAsset.content_profile?.review_warnings?.map((warning) => (
                  <p key={warning} className="muted-copy" role="status">{warning}</p>
                ))}
                {mediaSummary && !summaryFailed && (
                  <div className="summary-box">
                    <h5>AI media summary</h5>
                    <p>{mediaSummary}</p>
                    {selectedAsset.content_profile.summary_basis === 'sampled_frames' && (
                      <p className="muted-copy">
                        {selectedAsset.content_profile.sampled_frames_notice ??
                          selectedAsset.sampled_frames_notice ??
                          `Video summary based on ${selectedAsset.content_profile.sampled_frame_count ?? 'representative'} sampled frame(s); the full video was not analyzed.`}
                      </p>
                    )}
                  </div>
                )}
                {['image', 'video'].includes(selectedAsset.file_type) &&
                  (!mediaSummary || summaryFailed) && (
                    <p
                      className={
                        summaryFailed ? 'alert-error' : 'muted-copy'
                      }
                      role={summaryFailed ? 'alert' : 'status'}
                    >
                      {summaryFailed
                        ? 'Visual summary could not be generated. Check vision-provider configuration and retry processing.'
                        : summaryPending
                          ? 'Visual summary is being processed.'
                          : 'No visual summary is available for this asset.'}
                    </p>
                  )}
                {selectedAsset.audit?.provider && (
                  <p className="muted-copy">
                    Provider: <strong>{selectedAsset.audit.provider}</strong>
                    {selectedAsset.audit.model ? ` (${selectedAsset.audit.model})` : ''}
                    {selectedAsset.audit.degraded && (
                      <WorkflowStatus status="degraded" />
                    )}
                  </p>
                )}

                {taskStatusAssetId === selectedAsset.id && taskStatus && (
                  <div
                    className={taskStatus.status === 'failed' ? 'task-status task-status-failed' : 'task-status'}
                    role={taskStatus.status === 'failed' ? 'alert' : 'status'}
                  >
                    <div className="task-status-row">
                      <span>Task status: <WorkflowStatus status={taskStatus.status} /></span>
                      <strong>{taskStatus.progress}%</strong>
                    </div>
                    <div
                      className="task-progress"
                      role="progressbar"
                      aria-label="Media processing progress"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={taskStatus.progress}
                    >
                      <span style={{ width: `${Math.min(100, Math.max(0, taskStatus.progress))}%` }} />
                    </div>
                    {taskStatus.status_message && <p>{taskStatus.status_message}</p>}
                    {['pending', 'running'].includes(taskStatus.status) && (
                      <button type="button" className="secondary-button" onClick={async () => {
                        try {
                          await cancelMediaTask(taskStatus.id)
                          await refresh()
                        } catch (err) {
                          setTaskStatusError(err instanceof Error ? err.message : 'Cancellation failed')
                        }
                      }}>Cancel processing</button>
                    )}
                    {taskStatus.error_message && <p>{taskStatus.error_message}</p>}
                  </div>
                )}
                {taskStatusAssetId === selectedAsset.id && taskStatusError && (
                  <p className="alert-error" role="alert">Task status unavailable: {taskStatusError}</p>
                )}

                {Object.entries(selectedAsset.technical_metadata ?? {}).some(([, value]) =>
                  value !== null && value !== undefined && value !== '',
                ) && (
                  <>
                    <h5>Technical Metadata</h5>
                    <div className="kv-grid">
                      {Object.entries(selectedAsset.technical_metadata ?? {})
                        .filter(([key, value]) =>
                          !['duration_seconds', 'resolution'].includes(key) &&
                          value !== null &&
                          value !== undefined &&
                          value !== '',
                        )
                        .map(([key, value]) => (
                          <div key={key}>
                            <span>{key.replaceAll('_', ' ')}</span>
                            <strong>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</strong>
                          </div>
                        ))}
                    </div>
                  </>
                )}

                {selectedAsset.project_metadata?.territories?.length ? (
                  <p className="muted-copy">
                    Territories: {selectedAsset.project_metadata.territories.join(', ')}
                  </p>
                ) : null}
                {selectedAsset.project_metadata?.producer && (
                  <p className="muted-copy">Producer: {selectedAsset.project_metadata.producer}</p>
                )}
                {selectedAsset.project_metadata?.platforms?.length ? (
                  <p className="muted-copy">
                    Platforms: {selectedAsset.project_metadata.platforms.join(', ')}
                  </p>
                ) : null}
                {selectedAsset.project_metadata?.release_date && (
                  <p className="muted-copy">Release date: {selectedAsset.project_metadata.release_date}</p>
                )}
                {selectedAsset.project_metadata?.intended_use_period && (
                  <p className="muted-copy">Intended use period: {selectedAsset.project_metadata.intended_use_period}</p>
                )}

                {(selectedAsset.content_profile?.detected_elements ?? []).length > 0 && (
                  <>
                    <h5>Detected Elements Needing Review</h5>
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Type</th>
                            <th>Window</th>
                            <th>Source</th>
                            <th>Description</th>
                            <th>Confidence</th>
                          </tr>
                        </thead>
                        <tbody>
                          {selectedAsset.content_profile.detected_elements?.map((el, index) => (
                            <tr key={`${el.asset_id}-${index}`}>
                              <td><span className="badge">{el.asset_type}</span></td>
                              <td>{el.timestamp_range ?? '—'}</td>
                              <td>{el.source_module}</td>
                              <td>{el.description}</td>
                              <td>{Math.round(el.confidence * 100)}%</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}

                {(selectedAsset.transcripts ?? []).length > 0 && (
                  <>
                    <h5>Timestamped Transcript</h5>
                    <ul className="compact-list">
                      {selectedAsset.transcripts?.map((t) => (
                        <li key={t.id}>
                          <code>
                            [{t.start_seconds.toFixed(1)}s–{t.end_seconds.toFixed(1)}s]
                          </code>{' '}
                          {t.text}{' '}
                          <span className="badge">
                            {t.provider}
                            {t.degraded ? ' (degraded)' : ''}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                {(selectedAsset.scenes ?? []).length > 0 && (
                  <>
                    <h5>Scenes</h5>
                    <ul className="compact-list">
                      {selectedAsset.scenes?.map((scene) => (
                        <li key={scene.id}>
                          <strong>Scene {scene.scene_index + 1}</strong>{' '}
                          <code>
                            {scene.start_seconds.toFixed(1)}s–{scene.end_seconds.toFixed(1)}s
                          </code>
                          {scene.ocr_text ? ` · On-screen text: ${scene.ocr_text}` : ''}
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                {similarityError && <p className="alert-error" role="alert">{similarityError}</p>}
                {((similarity?.asset_id === selectedAsset.id
                  ? similarity.matches
                  : selectedAsset.similarity_matches) ?? []).length > 0 ? (
                  <div className="notice-inline">
                    <strong>Similarity indicators for human review only:</strong>
                    <p>{similarity?.asset_id === selectedAsset.id
                      ? similarity.disclaimer
                      : 'Similarity indicators are not proof of ownership or infringement.'}</p>
                    <ul>
                      {(similarity?.asset_id === selectedAsset.id
                        ? similarity.matches
                        : selectedAsset.similarity_matches ?? []).map((m) => (
                        <li key={m.id}>
                          Ref <code>{m.reference_asset_id.slice(0, 8)}</code> · Score{' '}
                          <strong>{Math.round(m.score * 100)}%</strong> ({m.method})
                          {m.timestamp_range ? ` · ${m.timestamp_range}` : ''} — {m.disclaimer}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : !similarityError && !detailLoading ? (
                  <p className="muted-copy">No similarity indicators are available for this asset.</p>
                ) : null}
              </div>
            )}
          </div>}
          </>
        )}
      </div>
    </div>
  )
}
