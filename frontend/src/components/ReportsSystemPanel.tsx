import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ArrowRight } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import {
  downloadReportFile,
  generateReport,
  getProjectHistory,
  getReport,
  listReports, listMedia, type MediaAsset,
  type ProjectHistory,
  type ReportItem,
  type SystemHealth,
} from '../lib/api'
import { WorkflowStatus } from './WorkflowStatus'
import { useNotifications } from './notificationContext'

interface ReportsSystemPanelProps {
  projectId: string
  health: SystemHealth | null
  healthError: boolean
  healthLoading: boolean
  onRefreshHealth: () => void
}

function taskWorkspace(projectId: string, taskType: string): string {
  const type = taskType.toLowerCase()
  const suffix = type.includes('rights')
    ? 'rights'
    : type.includes('audience')
      ? 'audience'
      : type.includes('contract')
        ? 'contracts'
        : type.includes('media') || type.includes('process')
          ? 'media'
          : type.includes('report')
            ? 'reports'
            : null
  return suffix ? `/projects/${projectId}/${suffix}` : `/projects/${projectId}`
}

export function ReportsSystemPanel({
  projectId,
  health,
  healthError,
  healthLoading,
  onRefreshHealth,
}: ReportsSystemPanelProps) {
  const location = useLocation()
  const { notify } = useNotifications()
  const requestedReportType = (location.state as { reportType?: string } | null)?.reportType
  const initialReportType = requestedReportType === 'rights' || requestedReportType === 'audience'
    ? requestedReportType
    : 'combined'
  const origin = location.state as { assetId?: string; verificationId?: string; insightId?: string } | null
  const [assets, setAssets] = useState<MediaAsset[]>([])
  const [assetId, setAssetId] = useState(origin?.assetId ?? '')
  const [useOrigin, setUseOrigin] = useState(Boolean(origin?.verificationId || origin?.insightId))
  const [reports, setReports] = useState<ReportItem[]>([])
  const [history, setHistory] = useState<ProjectHistory | null>(null)
  const [reportType, setReportType] = useState<'rights' | 'audience' | 'combined'>(initialReportType)
  const [format, setFormat] = useState<'pdf' | 'docx'>('pdf')
  const [title, setTitle] = useState('')
  const [loading, setLoading] = useState(false)
  const [reportsLoading, setReportsLoading] = useState(true)
  const [downloadLoadingId, setDownloadLoadingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [reportTypeFilter, setReportTypeFilter] = useState('')
  const [formatFilter, setFormatFilter] = useState('')
  const [selectedReport, setSelectedReport] = useState<ReportItem | null>(null)
  const [reportDetailState, setReportDetailState] = useState<{
    reportId: string
    report: ReportItem | null
    error: string | null
  } | null>(null)
  const [reportDetailRetry, setReportDetailRetry] = useState(0)

  const refresh = useCallback(async () => {
    setError(null)
    setReportsLoading(true)
    try {
      const [repList, hist, media] = await Promise.all([
        listReports(projectId),
        getProjectHistory(projectId), listMedia(projectId),
      ])
      setAssets(media)
      setReports(repList)
      setSelectedReport((current) => repList.find((report) => report.id === current?.id) ?? repList[0] ?? null)
      setHistory(hist)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load reports')
    } finally {
      setReportsLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  const selectedReportId = selectedReport?.id
  const currentReportDetail = reportDetailState?.reportId === selectedReportId
    ? reportDetailState
    : null
  const reportDetail = currentReportDetail?.report ?? null
  const reportDetailLoading = Boolean(selectedReportId && !currentReportDetail)
  const reportDetailError = currentReportDetail?.error ?? null

  useEffect(() => {
    if (!selectedReportId) return
    const reportId = selectedReportId
    let active = true
    void getReport(reportId).then((detail) => {
      if (!active) return
      if (detail.id !== reportId || detail.project_id !== projectId) {
        throw new Error('Report details did not match the selected project report.')
      }
      setReportDetailState({ reportId, report: detail, error: null })
    }).catch((err: unknown) => {
      if (active) {
        setReportDetailState({
          reportId,
          report: null,
          error: err instanceof Error ? err.message : 'Failed to load report details',
        })
      }
    })
    return () => { active = false }
  }, [projectId, reportDetailRetry, selectedReportId])

  async function handleGenerate(e: FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    try {
      const rep = await generateReport({
        project_id: projectId,
        asset_id: assetId || undefined,
        insight_id: useOrigin && reportType !== 'rights' ? origin?.insightId : undefined,
        verification_request_id: useOrigin && reportType !== 'audience' ? origin?.verificationId : undefined,
        report_type: reportType,
        format,
        title: title.trim() || undefined,
      })
      notify(`Generated ${rep.format.toUpperCase()} report "${rep.title}".`, 'success')
      setTitle('')
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Report generation failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleDownload(report: ReportItem) {
    setDownloadLoadingId(report.id)
    setError(null)
    try {
      await downloadReportFile(
        report.id,
        `${report.title.replace(/[<>:"/\\|?*]/g, '_').replace(/\s+/g, '_')}.${report.format}`,
      )
      notify(`Download started for "${report.title}".`, 'success')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Report download failed')
    } finally {
      setDownloadLoadingId(null)
    }
  }

  const visibleReports = reports.filter((report) =>
    (!reportTypeFilter || report.report_type === reportTypeFilter) &&
    (!formatFilter || report.format === formatFilter),
  )

  return (
    <div className="module-stack">
      <div className="two-col">
        <form className="panel-card" onSubmit={handleGenerate}>
          <p className="eyebrow">MODULE 6 · PDF &amp; DOCX REPORT EXPORT</p>
          <h3>Generate review-ready report</h3>
          <p className="muted-copy">
            Includes decision-support non-legal-advice disclaimer, cited evidence, and provider/model
            audit appendix.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Media included</span>
              <select value={assetId} onChange={event => {
                setAssetId(event.target.value)
                setUseOrigin(false)
              }}>
                <option value="">All project media, separated by asset</option>
                {assets.map(a => <option key={a.id} value={a.id}>{a.filename}</option>)}
              </select>
            </label>
            {useOrigin && <button type="button" className="text-action" onClick={() => setUseOrigin(false)}>
              Selected analysis pinned · use latest instead
            </button>}
            <label className="field">
              <span>Report title (optional)</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Pre-Publication Clearance & Audience Summary"
              />
            </label>
            <div className="inline-fields">
              <label className="field">
                <span>Report scope</span>
                <select
                  value={reportType}
                  onChange={(e) =>
                    setReportType(e.target.value as 'rights' | 'audience' | 'combined')
                  }
                >
                  <option value="combined">Combined (Rights + Audience)</option>
                  <option value="rights">Rights Clearance Report</option>
                  <option value="audience">Audience Insights Report</option>
                </select>
              </label>
              <label className="field">
                <span>Export format</span>
                <select value={format} onChange={(e) => setFormat(e.target.value as 'pdf' | 'docx')}>
                  <option value="pdf">PDF (ReportLab)</option>
                  <option value="docx">Word DOCX</option>
                </select>
              </label>
            </div>
          </div>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {loading ? 'Generating...' : 'Generate & store report'}
            </button>
          </div>
        </form>

        <div className="panel-card">
          <div className="panel-header">
            <div>
              <p className="eyebrow">STORED REPORTS &amp; AUDIT TRAIL</p>
              <h3>Available downloads ({reports.length})</h3>
            </div>
            <button className="secondary-button" type="button" disabled={reportsLoading || loading} onClick={() => void refresh()}>
              {reportsLoading ? 'Refreshing...' : 'Refresh'}
            </button>
          </div>
          {reportsLoading ? (
            <p className="loading-state" role="status">Loading reports...</p>
          ) : reports.length === 0 ? (
            <p className="empty-state">No reports generated for this project yet.</p>
          ) : (
            <>
              <div className="inline-fields audience-filters">
                <label className="field"><span>Report type</span><select value={reportTypeFilter} onChange={(event) => setReportTypeFilter(event.target.value)}><option value="">All types</option><option value="rights">Rights</option><option value="audience">Audience</option><option value="combined">Combined</option></select></label>
                <label className="field"><span>Format</span><select value={formatFilter} onChange={(event) => setFormatFilter(event.target.value)}><option value="">All formats</option><option value="pdf">PDF</option><option value="docx">DOCX</option></select></label>
              </div>
              {visibleReports.length === 0 ? (
                <p className="empty-state">No reports match the selected filters.</p>
              ) : (
                <>
                  <ul className="compact-list">
                    {visibleReports.map((rep) => (
                      <li key={rep.id} className={`report-row ${selectedReport?.id === rep.id ? 'selected' : ''}`}>
                        <button type="button" className="report-select" onClick={() => setSelectedReport(rep)}><strong>{rep.title}</strong><span className="muted-copy">{rep.report_type} · {rep.format.toUpperCase()}</span></button>
                        <button type="button" className="secondary-button" disabled={downloadLoadingId !== null} onClick={() => void handleDownload(rep)}>{downloadLoadingId === rep.id ? 'Preparing...' : 'Download'}</button>
                      </li>
                    ))}
                  </ul>
                  {selectedReport && (
                    <div className="detail-pane report-detail">
                      {reportDetailLoading && <p className="loading-state" role="status">Loading report details...</p>}
                      {reportDetailError && (
                        <div className="alert-error" role="alert">
                          <span>{reportDetailError}</span>
                          <button type="button" className="secondary-button" onClick={() => setReportDetailRetry((value) => value + 1)}>
                            Retry details
                          </button>
                        </div>
                      )}
                      <h4>{reportDetail?.title ?? selectedReport.title}</h4>
                      <p className="muted-copy">
                        {reportDetail?.report_type ?? selectedReport.report_type} · {(reportDetail?.format ?? selectedReport.format).toUpperCase()} · Created {new Date(reportDetail?.created_at ?? selectedReport.created_at).toLocaleString()}
                      </p>
                      <dl className="report-trace">
                        <div><dt>Report ID</dt><dd><code>{reportDetail?.id ?? selectedReport.id}</code></dd></div>
                        <div><dt>Project ID</dt><dd><code>{reportDetail?.project_id ?? projectId}</code></dd></div>
                      </dl>
                      <p className="muted-copy">
                        The report API does not include specific source analysis IDs. The summary below is the backend-returned report metadata.
                      </p>
                      <p className="muted-copy">Provider: {reportDetail?.audit.provider ?? selectedReport.audit.provider ?? 'Not reported'} / {reportDetail?.audit.model ?? selectedReport.audit.model ?? 'Model not reported'}{(reportDetail?.audit.degraded ?? selectedReport.audit.degraded) && <WorkflowStatus status="degraded" />}</p>
                      {Object.keys((reportDetail ?? selectedReport).summary_json).length > 0
                        ? <pre className="report-summary">{JSON.stringify((reportDetail ?? selectedReport).summary_json, null, 2)}</pre>
                        : <p className="muted-copy">No report summary metadata was returned.</p>}
                      <Link className="text-action" to={`/projects/${projectId}`}>View originating project <ArrowRight size={15} /></Link>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {history && (
        <div className="panel-card">
          <p className="eyebrow">PROJECT ANALYSIS HISTORY (FR-M6-10)</p>
          <h3>Recent tasks &amp; executions ({history.tasks.length})</h3>
          {history.tasks.length === 0 ? (
            <p className="empty-state">No analysis tasks recorded yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Task Type</th>
                    <th>Status</th>
                    <th>Progress</th>
                    <th>Task ID &amp; summary</th>
                  </tr>
                </thead>
                <tbody>
                  {history.tasks.slice(0, 10).map((t) => (
                    <tr key={t.id}>
                      <td><Link to={taskWorkspace(projectId, t.task_type)}>{t.task_type}</Link></td>
                      <td>
                          <WorkflowStatus status={t.status} />
                      </td>
                      <td>{t.progress}%</td>
                        <td><code>{t.id}</code>{t.status_message ? <div>{t.status_message}</div> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">SYSTEM HEALTH &amp; PROVIDER ROUTER</p>
            <h3>Subsystems &amp; failover readiness</h3>
          </div>
          <button type="button" className="secondary-button" onClick={onRefreshHealth}>
            Refresh health
          </button>
        </div>

        {healthLoading ? (
          <p className="loading-state" role="status">Loading subsystem status...</p>
        ) : healthError || !health ? (
          <div className="empty-state" role={healthError ? 'alert' : undefined}>
            <p>Subsystem health is unavailable.</p>
            <button type="button" className="secondary-button" onClick={onRefreshHealth}>Retry health check</button>
          </div>
        ) : (
          <div className="kv-grid">
          {health.subsystems.map((sub) => (
            <div key={sub.name}>
              <span>{sub.name}</span>
              <WorkflowStatus status={sub.status} />
              {sub.detail && <p>{sub.detail}</p>}
            </div>
          ))}
          </div>
        )}

        {(health?.capabilities ?? []).length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Capability</th>
                  <th>Active Provider</th>
                  <th>Capability status</th>
                  <th>Chain</th>
                </tr>
              </thead>
              <tbody>
                {(health?.capabilities ?? []).map((cap) => (
                  <tr key={cap.capability}>
                    <td>{cap.capability}</td>
                    <td>{cap.active_provider ?? 'None configured'}</td>
                    <td>
                      <WorkflowStatus status={cap.degraded ? 'degraded' : cap.active_provider ? 'healthy' : 'unavailable'} />
                    </td>
                    <td>{cap.providers.map((p) => p.name).join(' → ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

    </div>
  )
}
