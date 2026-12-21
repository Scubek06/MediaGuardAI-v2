import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import {
  analyzeAudienceFile,
  analyzeAudienceJson,
  listAudienceInsights, getAudienceHistory, type AudienceSnapshot,
  listMedia, type MediaAsset,
  type AudienceInsight,
} from '../lib/api'
import { WorkflowStatus } from './WorkflowStatus'

interface AudienceModulePanelProps {
  projectId: string
  onChanged?: () => void
}

function AudienceComparison({ insight }: { insight: AudienceInsight }) {
  const [history, setHistory] = useState<AudienceSnapshot[]>([])
  const [failed, setFailed] = useState(false)
  const [metric, setMetric] = useState('positive')
  useEffect(() => {
    let active = true
    getAudienceHistory(insight.content_id).then(data => { if (active) setHistory(data) })
      .catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [insight.content_id])
  const stats = insight.engagement
  const value = (row: AudienceSnapshot) => metric === 'like_rate'
    ? row.engagement?.like_rate : row.sentiment[metric]
  const delta = history.length > 1 && value(history[0]) != null && value(history[1]) != null
    ? Number(value(history[0])) - Number(value(history[1])) : null
  return <section className="chart-box" aria-label="Audience comparisons">
    <h5>Engagement for this import</h5>
    {stats ? <div className="kv-grid">
      <div><span>Video views</span><strong>{stats.video_views?.toLocaleString() ?? 'Unavailable'}</strong></div>
      <div><span>Video likes</span><strong>{stats.video_likes?.toLocaleString() ?? 'Unavailable'}</strong></div>
      <div><span>Likes on valid comments</span><strong>{stats.comment_likes.toLocaleString()}</strong></div>
      <div><span>Video likes per view</span><strong>{stats.like_rate == null ? 'Unavailable' : stats.like_rate + '%'}</strong></div>
    </div> : <p>Engagement totals are not provided for this import.</p>}
    {failed && <p role="alert">Import history unavailable.</p>}
    {history.length > 1 && <>
      <label className="field">Compare distinct imports
        <select value={metric} onChange={e => setMetric(e.target.value)}>
          <option value="positive">Positive comments</option>
          <option value="negative">Negative comments</option>
          <option value="neutral">Neutral comments</option>
          <option value="like_rate">Video likes per view</option>
        </select>
      </label>
      {delta != null && <p>Latest change {delta > 0 ? '+' : ''}{delta.toFixed(1)} percentage points</p>}
      {history.map(row => <div className="bar-row" key={row.content_id}
        title={row.dataset_size + ' comments · ' + row.topics.join(', ')}>
        <span>{new Date(row.date).toLocaleDateString()}</span>
        <div className="bar-track"><div className="bar-fill bar-sage"
          style={{width: Math.min(100,value(row) ?? 0)+'%'}} /></div>
        <strong>{value(row) == null ? '—' : value(row)+'%'}</strong>
      </div>)}
    </>}
  </section>
}

export function AudienceModulePanel({ projectId, onChanged }: AudienceModulePanelProps) {
  const location = useLocation()
  const focusContentId = (location.state as { focusContentId?: string } | null)?.focusContentId
  const insightsRequestId = useRef(0)
  const analysisRequestId = useRef(0)
  const [insights, setInsights] = useState<AudienceInsight[]>([])
  const [insightsProjectId, setInsightsProjectId] = useState<string | null>(null)
  const [selected, setSelected] = useState<AudienceInsight | null>(null)
  const [assets, setAssets] = useState<MediaAsset[]>([])
  const [selectedAsset, setSelectedAsset] = useState('')
  const assetId = assets.find(a => a.project_id === projectId && a.id === selectedAsset)?.id
  const [title, setTitle] = useState('')
  const [youtubeUrl, setYoutubeUrl] = useState('')
  const [inlineCommentsState, setInlineCommentsState] = useState({ projectId, value: '' })
  const inlineComments = inlineCommentsState.projectId === projectId ? inlineCommentsState.value : ''
  const setInlineComments = (value: string) => setInlineCommentsState({ projectId, value })
  const [datasetFile, setDatasetFile] = useState<File | null>(null)
  const [latestAnalysisState, setLatestAnalysisState] = useState<{
    projectId: string
    insight: AudienceInsight
  } | null>(null)
  const latestAnalysis =
    latestAnalysisState?.projectId === projectId ? latestAnalysisState.insight : null
  const setLatestAnalysis = (insight: AudienceInsight | null) => {
    setLatestAnalysisState(insight ? { projectId, insight } : null)
  }
  const [fileLoading, setFileLoading] = useState(false)
  const [youtubeLoading, setYoutubeLoading] = useState(false)
  const [inlineLoading, setInlineLoading] = useState(false)
  const [insightsLoading, setInsightsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [sourceFilter, setSourceFilter] = useState('')
  const [dateFilter, setDateFilter] = useState('')

  const refresh = useCallback(async () => {
    const requestId = ++insightsRequestId.current
    setInsightsLoading(true)
    setError(null)
    try {
      const list = await listAudienceInsights(projectId)
      if (requestId !== insightsRequestId.current) return
      setInsights(list)
      setInsightsProjectId(projectId)
      if (list.length > 0) {
        setSelected((prev) =>
          list.find((insight) => insight.content_id === focusContentId) ??
          list.find((insight) => insight.content_id === prev?.content_id) ??
          list[0],
        )
      } else {
        setSelected(null)
      }
    } catch (err) {
      if (requestId === insightsRequestId.current) {
        setError(err instanceof Error ? err.message : 'Failed to load audience insights')
      }
    } finally {
      if (requestId === insightsRequestId.current) setInsightsLoading(false)
    }
  }, [focusContentId, projectId])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  useEffect(() => {
    let active = true
    void listMedia(projectId).then(items => { if (active) setAssets(items) })
      .catch(() => { if (active) setError('Media unavailable. Retry before linking an import.') })
    analysisRequestId.current += 1
    return () => { active = false }
  }, [projectId])

  async function handleFileSubmit(e: FormEvent) {
    e.preventDefault()
    if (!datasetFile) return
    const requestId = ++analysisRequestId.current
    setFileLoading(true)
    setError(null)
    setSuccess(null)
    setLatestAnalysis(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      if (assetId) fd.append('asset_id', assetId)
      fd.append('title', title || datasetFile.name)
      fd.append('period', 'uploaded-batch')
      fd.append('file', datasetFile)
      const res = await analyzeAudienceFile(fd)
      if (requestId !== analysisRequestId.current) return
      setLatestAnalysis(res)
      setSuccess(`Analyzed ${res.dataset_size} valid comment(s) across EN/TE/HI.`)
      setTitle('')
      setDatasetFile(null)
      await refresh()
      if (requestId !== analysisRequestId.current) return
      setSelected(res)
      onChanged?.()
    } catch (err) {
      if (requestId === analysisRequestId.current) {
        setError(err instanceof Error ? err.message : 'Audience file analysis failed')
      }
    } finally {
      setFileLoading(false)
    }
  }

  async function handleYouTubeSubmit(e: FormEvent) {
    e.preventDefault()
    if (!youtubeUrl.trim()) return
    const requestId = ++analysisRequestId.current
    setYoutubeLoading(true)
    setError(null)
    setSuccess(null)
    setLatestAnalysis(null)
    try {
      const res = await analyzeAudienceJson({
        asset_id: assetId,
        project_id: projectId,
        title: title || undefined,
        source: 'youtube',
        youtube_url_or_id: youtubeUrl.trim(),
      })
      if (requestId !== analysisRequestId.current) return
      setLatestAnalysis(res)
      const retrievedCount = res.retrieved_comment_count ?? res.dataset_size
      setSuccess(
        `Fetched ${retrievedCount} YouTube comment(s); analyzed ${res.dataset_size} valid comment(s).`,
      )
      setYoutubeUrl('')
      await refresh()
      if (requestId !== analysisRequestId.current) return
      setSelected(res)
      onChanged?.()
    } catch (err) {
      if (requestId === analysisRequestId.current) {
        setError(err instanceof Error ? err.message : 'YouTube import failed')
      }
    } finally {
      setYoutubeLoading(false)
    }
  }

  async function handleInlineSubmit(e: FormEvent) {
    e.preventDefault()
    const comments = inlineComments
      .split(/\r?\n/)
      .map((text) => text.trim())
      .filter(Boolean)
    if (comments.length === 0) {
      setError('Paste at least one non-empty comment to analyze.')
      return
    }
    if (comments.length > 500) {
      setError('Submit no more than 500 comments at a time.')
      return
    }
    const requestId = ++analysisRequestId.current
    setInlineLoading(true)
    setError(null)
    setSuccess(null)
    setLatestAnalysis(null)
    try {
      const res = await analyzeAudienceJson({
        project_id: projectId,
        asset_id: assetId,
        title: title.trim() || 'Pasted YouTube comments',
        source: 'inline',
        comments: comments.map((text, index) => ({ id: `pasted-${index + 1}`, text })),
      })
      if (requestId !== analysisRequestId.current) return
      setLatestAnalysis(res)
      setSuccess(`Analyzed ${res.dataset_size} valid comment(s).`)
      setInlineComments('')
      await refresh()
      if (requestId !== analysisRequestId.current) return
      setSelected(res)
      onChanged?.()
    } catch (err) {
      if (requestId === analysisRequestId.current) {
        setError(err instanceof Error ? err.message : 'Comment analysis failed')
      }
    } finally {
      setInlineLoading(false)
    }
  }

  const projectInsights = insightsProjectId === projectId ? insights : []
  const visibleInsights = projectInsights.filter((insight) => {
    const sourceMatches = !sourceFilter || insight.platform === sourceFilter || insight.source === sourceFilter
    const dateMatches = !dateFilter || insight.created_at.slice(0, 10) >= dateFilter
    return sourceMatches && dateMatches
  })
  const sourceOptions = Array.from(new Set(projectInsights.map((insight) => insight.platform))).sort()
  const selectedVisible = selected && visibleInsights.some((insight) => insight.content_id === selected.content_id)
    ? selected
    : visibleInsights[0] ?? null
  const sourceCounts = visibleInsights.reduce<Record<string, number>>((counts, insight) => {
    counts[insight.platform] = (counts[insight.platform] ?? 0) + 1
    return counts
  }, {})
  const latestTotal = latestAnalysis
    ? latestAnalysis.total_comments ?? latestAnalysis.dataset_size
    : 0
  const currentInsightsLoading = insightsLoading || insightsProjectId !== projectId

  return (
    <div className="module-stack">
      <label className="field">
        <span>Media for this audience import</span>
        <select value={assetId ?? ''} onChange={event => setSelectedAsset(event.target.value)}>
          <option value="">Project only</option>
          {assets.filter(a => a.project_id === projectId).map(a =>
            <option key={a.id} value={a.id}>{a.filename}</option>)}
        </select>
      </label>
      <div className="two-col">
        <form className="panel-card" onSubmit={handleFileSubmit}>
          <p className="eyebrow">MODULE 4 · CSV / JSON COMMENT IMPORT</p>
          <h3>Upload audience comment export</h3>
          <p className="muted-copy">
            Supports English, Telugu, Hindi, and mixed-language text with automatic spam removal,
            deduplication, and local multilingual sentiment scoring.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Dataset title</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Trailer Launch Comments"
              />
            </label>
            <label className="field">
              <span>CSV or JSON file</span>
              <input
                type="file"
                required
                accept=".csv,.json"
                onChange={(e) => setDatasetFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={fileLoading}>
              {fileLoading ? 'Analyzing...' : 'Upload & analyze comments'}
            </button>
          </div>
        </form>

        <form className="panel-card" onSubmit={handleYouTubeSubmit}>
          <p className="eyebrow">MODULE 4 · YOUTUBE DATA API V3</p>
          <h3>Import live YouTube video comments</h3>
          <p className="muted-copy">
            Requires <code>YOUTUBE_API_KEY</code> on backend. Private videos, disabled comments,
            and quota limits surface clear guidance.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>YouTube video URL or 11-char ID</span>
              <input
                type="text"
                required
                value={youtubeUrl}
                onChange={(e) => setYoutubeUrl(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=dQw4w9WgXcQ"
              />
            </label>
          </div>
          <div className="button-row">
            <button className="secondary-button" type="submit" disabled={youtubeLoading}>
              {youtubeLoading ? 'Fetching & analyzing...' : 'Fetch YouTube comments'}
            </button>
          </div>
        </form>

        <form className="panel-card" onSubmit={handleInlineSubmit}>
          <p className="eyebrow">MODULE 4 · PASTED COMMENT ANALYSIS</p>
          <h3>Analyze YouTube comments</h3>
          <p className="muted-copy">
            Paste one comment per line. Empty lines are ignored; duplicate comments are handled by
            the backend analysis pipeline.
          </p>
          <label className="field">
            <span>Comments (up to 500)</span>
            <textarea
              rows={7}
              maxLength={500 * 5000}
              value={inlineComments}
              onChange={(event) => setInlineComments(event.target.value)}
              placeholder={'The visuals are amazing!\nI hope the next video explains the story.'}
            />
          </label>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={inlineLoading}>
              {inlineLoading ? 'Analyzing...' : 'Analyze pasted comments'}
            </button>
          </div>
        </form>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button type="button" className="text-action" onClick={() => void refresh()}>
            Retry loading analyses
          </button>
        </div>
      )}
      {success && <p className="alert-success">{success}</p>}

      {latestAnalysis && (
        <section className="panel-card" aria-label="Latest audience analysis">
          <div className="panel-header">
            <div>
              <p className="eyebrow">LATEST COMMENT ANALYSIS</p>
              <h3>{latestAnalysis.title ?? 'Audience insights'}</h3>
            </div>
            <span className="badge">
              {latestAnalysis.overall_sentiment ?? 'Sentiment unavailable'}
            </span>
          </div>
          <p className="muted-copy">
            {latestAnalysis.source === 'youtube'
              ? `${latestAnalysis.retrieved_comment_count ?? latestTotal} comments retrieved · `
              : `${latestAnalysis.retrieved_comment_count ?? latestTotal} comments submitted · `}
            {latestTotal} valid {latestTotal === 1 ? 'comment' : 'comments'} analyzed
            {latestAnalysis.audit.degraded ? ' · Degraded analysis' : ''}
          </p>
          {latestAnalysis.summary && <p className="summary-box">{latestAnalysis.summary}</p>}
          <div className="charts-grid">
            {(['positive', 'negative', 'neutral'] as const).map((sentiment) => {
              const percentage = latestAnalysis.sentiment_distribution[sentiment] ?? 0
              const count = latestAnalysis.sentiment_counts?.[sentiment]
              return (
                <div className="chart-box" key={sentiment}>
                  <h5>{sentiment[0].toUpperCase() + sentiment.slice(1)}</h5>
                  <div className="bar-row">
                    <span>{count ?? '—'} {count === 1 ? 'comment' : 'comments'}</span>
                    <div className="bar-track">
                      <div
                        className={`bar-fill bar-${sentiment}`}
                        style={{ width: `${Math.min(100, Math.max(0, percentage))}%` }}
                      />
                    </div>
                    <strong>{percentage}%</strong>
                  </div>
                </div>
              )
            })}
          </div>
          <div className="charts-grid">
            {([
              ['Positive themes', latestAnalysis.positive_themes],
              ['Negative themes', latestAnalysis.negative_themes],
              ['Trending topics', latestAnalysis.trending_topics ?? latestAnalysis.topics],
              ['Common questions', latestAnalysis.common_questions],
              ['Audience interests', latestAnalysis.audience_interests],
              ['Recommendations', latestAnalysis.recommendations],
            ] as const).map(([heading, items]) => (
              <div className="chart-box" key={heading}>
                <h5>{heading}</h5>
                {items?.length ? (
                  <ul className="compact-list">
                    {items.map((item, index) => <li key={`${heading}-${index}`}>{item}</li>)}
                  </ul>
                ) : <p className="muted-copy">No items returned.</p>}
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">AUDIENCE DASHBOARD &amp; SENTIMENT CHARTS</p>
            <h3>Analyzed datasets ({visibleInsights.length})</h3>
          </div>
        </div>

        <div className="inline-fields audience-filters">
          <label className="field">
            <span>Source / platform</span>
            <select value={sourceFilter} onChange={(event) => setSourceFilter(event.target.value)}>
              <option value="">All sources</option>
              {sourceOptions.map((source) => <option value={source} key={source}>{source}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Created on or after</span>
            <input type="date" value={dateFilter} onChange={(event) => setDateFilter(event.target.value)} />
          </label>
        </div>

        {!currentInsightsLoading && visibleInsights.length > 0 && (
          <>
            <div className="metric-grid audience-metrics">
              <article className="metric-card"><span className="metric-icon">+</span><p>Positive summaries</p><strong>{selectedVisible ? selectedVisible.sentiment_distribution.positive ?? 0 : 0}%</strong><small>Backend-reported distribution</small></article>
              <article className="metric-card"><span className="metric-icon">~</span><p>Neutral summaries</p><strong>{selectedVisible ? selectedVisible.sentiment_distribution.neutral ?? 0 : 0}%</strong><small>Backend-reported distribution</small></article>
              <article className="metric-card"><span className="metric-icon">−</span><p>Negative summaries</p><strong>{selectedVisible ? selectedVisible.sentiment_distribution.negative ?? 0 : 0}%</strong><small>Backend-reported distribution</small></article>
            </div>
            {selectedVisible && <AudienceComparison key={selectedVisible.content_id} insight={selectedVisible} />}
            <div className="source-breakdown" aria-label="Source breakdown">
              {Object.entries(sourceCounts).map(([source, count]) => (
                <span className="badge" key={source}>{source}: {count} dataset{count === 1 ? '' : 's'}</span>
              ))}
            </div>
          </>
        )}

        {currentInsightsLoading ? (
          <p className="loading-state" role="status">Loading audience analyses...</p>
        ) : visibleInsights.length === 0 ? (
          <p className="empty-state">
            {error
              ? 'Audience analyses are unavailable. Retry loading before starting a new analysis.'
              : projectInsights.length === 0
                ? 'Import a CSV/JSON file or YouTube video to view insights.'
                : 'No datasets match the selected source or date.'}
          </p>
        ) : (
          <div className="split-list">
            <div className="item-list">
              {visibleInsights.map((ins) => (
                <button
                  type="button"
                  key={ins.content_id}
                  className={`list-item ${selectedVisible?.content_id === ins.content_id ? 'selected' : ''}`}
                  onClick={() => setSelected(ins)}
                >
                  <strong>{ins.title ?? ins.external_content_id}</strong>
                  <span>{ins.platform.toUpperCase()} · {ins.dataset_size} valid comments</span>
                </button>
              ))}
            </div>

            {selectedVisible && (
              <div className="detail-pane">
                <div className="panel-header">
                  <div>
                    <h4>{selectedVisible.title ?? selectedVisible.external_content_id}</h4>
                    <p className="muted-copy">
                      Valid dataset: <strong>{selectedVisible.dataset_size}</strong> comments · Provider:{' '}
                      <strong>{selectedVisible.audit.provider}</strong> ({selectedVisible.audit.model})
                      {selectedVisible.audit.degraded && <WorkflowStatus status="degraded" />}
                    </p>
                  </div>
                  <Link
                    className="text-action"
                    to={`/projects/${projectId}/reports`}
                    state={{ reportType: 'audience', assetId: selectedVisible.asset_id, insightId: selectedVisible.insight_id }}
                  >
                    Generate audience report <ArrowRight size={15} />
                  </Link>
                </div>

                {selectedVisible.summary && <p className="summary-box">{selectedVisible.summary}</p>}

                <div className="charts-grid">
                  <div className="chart-box">
                    <h5>Sentiment Distribution (%)</h5>
                    {(['positive', 'neutral', 'negative'] as const).map((key) => {
                      const pct = selectedVisible.sentiment_distribution[key] ?? 0
                      return (
                        <div className="bar-row" key={key}>
                          <span>{key}</span>
                          <div className="bar-track"><div className={`bar-fill bar-${key}`} style={{ width: `${pct}%` }} /></div>
                          <strong>{pct}%</strong>
                        </div>
                      )
                    })}
                  </div>
                  <div className="chart-box">
                    <h5>Language Mix (EN / TE / HI / Mixed)</h5>
                    {Object.entries(selectedVisible.language_mix).map(([lang, pct]) => (
                      <div className="bar-row" key={lang}>
                        <span>{lang.toUpperCase()}</span>
                        <div className="bar-track"><div className="bar-fill bar-sage" style={{ width: `${pct}%` }} /></div>
                        <strong>{pct}%</strong>
                      </div>
                    ))}
                  </div>
                </div>

                {selectedVisible.trend.length > 0 && (
                  <div className="chart-box">
                    <h5>Sentiment Trend Over Time</h5>
                    <div className="trend-strip">
                      {selectedVisible.trend.map((point) => (
                        <div className="trend-col" key={point.date}>
                          <div className="trend-counts"><span className="pos">+{point.positive}</span><span className="neu">={point.neutral}</span><span className="neg">-{point.negative}</span></div>
                          <small>{point.date}</small>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="kv-grid">
                  <div><span>Topics</span><strong>{selectedVisible.topics.join(', ') || 'None reported'}</strong></div>
                  <div><span>Evidence comment IDs</span><strong>{selectedVisible.sample_comment_ids.join(', ') || 'None'}</strong></div>
                </div>

                {selectedVisible.aspects.length > 0 && (
                  <div className="chart-box">
                    <h5>Common Aspects</h5>
                    <div className="table-wrap"><table><thead><tr><th>Aspect</th><th>Sentiment</th><th>Mentions</th></tr></thead><tbody>
                      {selectedVisible.aspects.map((aspect, index) => (
                        <tr key={`${aspect.aspect ?? 'aspect'}-${index}`}><td>{aspect.aspect ?? 'Not specified'}</td><td><span className={`badge ${aspect.sentiment === 'positive' ? 'badge-sage' : aspect.sentiment === 'negative' ? 'badge-warn' : ''}`}>{aspect.sentiment ?? 'unknown'}</span></td><td>{aspect.mention_count ?? 0}</td></tr>
                      ))}
                    </tbody></table></div>
                  </div>
                )}

                {(selectedVisible.complaints.length > 0 || selectedVisible.suggestions.length > 0) && (
                  <div className="charts-grid">
                    {selectedVisible.complaints.length > 0 && <div className="chart-box"><h5>Reported Complaints</h5><ul className="compact-list">{selectedVisible.complaints.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></div>}
                    {selectedVisible.suggestions.length > 0 && <div className="chart-box"><h5>Audience Suggestions</h5><ul className="compact-list">{selectedVisible.suggestions.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></div>}
                  </div>
                )}

                {selectedVisible.limitations && <p className="muted-copy"><strong>Limitations:</strong> {selectedVisible.limitations}</p>}

                {selectedVisible.comments_preview.length > 0 && (
                  <>
                    <h5>Sample Normalized Comments</h5>
                    <div className="table-wrap"><table><thead><tr><th>ID</th><th>Lang</th><th>Sentiment</th><th>Likes</th><th>Text</th></tr></thead><tbody>
                      {selectedVisible.comments_preview.slice(0, 12).map((comment) => <tr key={comment.id}><td><code>{comment.id}</code></td><td>{comment.language}</td><td><span className="badge">{comment.sentiment}</span></td><td>{comment.likes}</td><td>{comment.text}</td></tr>)}
                    </tbody></table></div>
                  </>
                )}
              </div>
            )}
          </div>
        )}

      </div>
    </div>
  )
}
