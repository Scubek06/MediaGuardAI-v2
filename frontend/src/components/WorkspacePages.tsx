import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity,
  ArrowRight,
  BookOpen,
  ChartNoAxesCombined,
  ChevronRight,
  CircleAlert,
  Clapperboard,
  FileText,
  FolderKanban,
  Search,
  ShieldCheck,
} from 'lucide-react'
import { Link, useLocation, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import {
  createProject,
  getProjectHistory,
  getTaskStatus,
  listProjects,
  type ProjectHistory,
  type ProjectSummary,
  type SystemHealth,
} from '../lib/api'
import { useSession } from './useSession'
import { WorkflowStatus } from './WorkflowStatus'

export interface AppShellContextValue {
  health: SystemHealth | null
  healthError: boolean
  healthLoading: boolean
  refreshHealth: () => void
  project: ProjectSummary | null
  projectLoading: boolean
  projectError: unknown
  refreshProject: () => void
}

const moduleLinks = [
  { label: 'Media Library', suffix: 'media', icon: Clapperboard },
  { label: 'Contracts', suffix: 'contracts', icon: FileText },
  { label: 'Rights Management', suffix: 'rights', icon: ShieldCheck },
  { label: 'Audience Insights', suffix: 'audience', icon: ChartNoAxesCombined },
  { label: 'Knowledge Base', suffix: 'knowledge-base', icon: BookOpen },
  { label: 'Reports', suffix: 'reports', icon: FolderKanban },
]

type ActivityKind = 'task' | 'verification' | 'audience' | 'report'

interface RecentActivity {
  id: string
  projectId: string
  projectName: string
  kind: ActivityKind
  title: string
  status: string
  createdAt: string
  detail?: string | null
  degraded?: boolean
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'The request could not be completed. Please try again.'
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function historyActivities(project: ProjectSummary, history: ProjectHistory): RecentActivity[] {
  return [
    ...history.tasks.map((task) => ({
      id: task.id,
      projectId: project.id,
      projectName: project.name,
      kind: 'task' as const,
      title: task.task_type.replaceAll('_', ' '),
      status: task.status,
      createdAt: task.created_at,
      detail: task.status_message,
    })),
    ...history.verifications.map((item) => ({
      id: item.id,
      projectId: project.id,
      projectName: project.name,
      kind: 'verification' as const,
      title: 'Rights verification',
      status: item.overall_status,
      createdAt: item.created_at,
      detail: `${item.provider} · ${item.model}`,
      degraded: item.degraded,
    })),
    ...history.audience_insights.map((item) => ({
      id: item.id,
      projectId: project.id,
      projectName: project.name,
      kind: 'audience' as const,
      title: 'Audience analysis',
      status: `${item.dataset_size} comments`,
      createdAt: item.created_at,
      detail: item.degraded ? 'Completed in degraded mode' : 'Analysis available',
      degraded: item.degraded,
    })),
    ...history.reports.map((item) => ({
      id: item.id,
      projectId: project.id,
      projectName: project.name,
      kind: 'report' as const,
      title: item.title,
      status: item.format.toUpperCase(),
      createdAt: item.created_at,
      detail: `${item.report_type} report`,
    })),
  ].sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
}

async function hydrateTaskActivity(items: RecentActivity[]): Promise<RecentActivity[]> {
  const taskItems = items.filter((item) => item.kind === 'task')
  const results = await Promise.allSettled(taskItems.map((item) => getTaskStatus(item.id)))
  const current = new Map<string, { status: string; message: string | null }>()
  results.forEach((result) => {
    if (result.status === 'fulfilled') current.set(result.value.id, { status: result.value.status, message: result.value.status_message })
  })
  return items.map((item) => {
    const task = current.get(item.id)
    return task ? { ...item, status: task.status, detail: task.message ?? item.detail } : item
  })
}

function activityHref(item: RecentActivity): string {
  const project = `/projects/${item.projectId}`
  if (item.kind === 'verification') return `${project}/rights`
  if (item.kind === 'audience') return `${project}/audience`
  if (item.kind === 'report') return `${project}/reports`
  if (item.kind === 'task') {
    const type = item.title.toLowerCase()
    if (type.includes('rights')) return `${project}/rights`
    if (type.includes('audience')) return `${project}/audience`
    if (type.includes('report')) return `${project}/reports`
    if (type.includes('media') || type.includes('process')) return `${project}/media`
  }
  return project
}

export function DashboardPage() {
  const { user } = useSession()
  const { health, healthError, healthLoading, refreshHealth } = useOutletContext<AppShellContextValue>()
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [projectTotal, setProjectTotal] = useState(0)
  const [projectState, setProjectState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [projectError, setProjectError] = useState<string | null>(null)
  const [activity, setActivity] = useState<RecentActivity[]>([])
  const [activityState, setActivityState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [activityError, setActivityError] = useState<string | null>(null)
  const dashboardRequestId = useRef(0)

  const refreshDashboard = useCallback(async () => {
    const requestId = ++dashboardRequestId.current
    setProjectState('loading')
    setProjectError(null)
    setActivityState('loading')
    setActivityError(null)
    try {
      const result = await listProjects(50, 0)
      if (requestId !== dashboardRequestId.current) return
      setProjects(result.items)
      setProjectTotal(result.total)
      setProjectState('ready')
      if (result.items.length === 0) {
        setActivity([])
        setActivityState('ready')
        return
      }

      const histories = await Promise.allSettled(result.items.slice(0, 4).map(async (project) => ({
        project,
        history: await getProjectHistory(project.id),
      })))
      if (requestId !== dashboardRequestId.current) return
      const loaded = histories.flatMap((entry) => entry.status === 'fulfilled' ? [entry.value] : [])
      const failed = histories.some((entry) => entry.status === 'rejected')
      const latest = loaded.flatMap(({ project, history }) => historyActivities(project, history))
        .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
        .slice(0, 8)
      setActivity(await hydrateTaskActivity(latest))
      setActivityState(failed && loaded.length === 0 ? 'error' : 'ready')
      setActivityError(failed ? 'Some recent project history could not be loaded.' : null)
    } catch (error) {
      if (requestId !== dashboardRequestId.current) return
      setProjectState('error')
      setProjectError(errorMessage(error))
      setActivity([])
      setActivityState('error')
      setActivityError('Activity is unavailable until projects can be loaded.')
    }
  }, [])

  useEffect(() => {
    void Promise.resolve().then(refreshDashboard)
  }, [refreshDashboard])

  return <>
    <div className="welcome-row">
      <div><p className="eyebrow">YOUR WORKSPACE</p><h2>Good to see you, {user?.full_name.split(' ')[0]}.</h2><p className="muted">Review service readiness, recent activity, and your project workspaces.</p></div>
      <div className="button-row"><Link className="button button-secondary" to="/projects">Browse projects <ArrowRight size={16} /></Link><Link className="button button-primary" to="/projects#new-project">Create project <ArrowRight size={16} /></Link></div>
    </div>
    <div className="dashboard-status-grid">
      <HealthCard health={health} loading={healthLoading} error={healthError} onRetry={refreshHealth} />
      <ProviderCard health={health} loading={healthLoading} error={healthError} onRetry={refreshHealth} />
    </div>
    <section className="surface-card dashboard-projects-section">
      <div className="section-head"><div><p className="eyebrow">PROJECT OVERVIEW</p><h3>Your projects</h3></div><div className="section-actions">{projectState === 'ready' && <span className="count-badge">{projectTotal} total</span>}<Link className="text-action" to="/projects">All projects <ChevronRight size={15} /></Link></div></div>
      {projectState === 'loading' ? <ProjectCardsSkeleton /> : projectState === 'error' ? <RetryPanel title="Projects could not be loaded" message={projectError ?? 'Please try again.'} onRetry={() => { void refreshDashboard() }} /> : projects.length === 0 ? <EmptyState title="No projects yet" description="Create a project to organize media, contracts, audience insights, and reports." action={<Link className="button button-primary" to="/projects#new-project">Create your first project</Link>} /> : <ProjectGrid projects={projects.slice(0, 4)} ownerId={user?.id} />}
    </section>
    <section className="surface-card activity-section">
      <div className="section-head"><div><p className="eyebrow">RECENT ACTIVITY</p><h3>Project history</h3></div></div>
      {activityState === 'loading' ? <ActivitySkeleton /> : activityState === 'error' && activity.length === 0 ? <RetryPanel title="Activity could not be loaded" message={activityError ?? 'Please retry.'} onRetry={() => { void refreshDashboard() }} /> : activity.length === 0 ? <EmptyState title="No recent project activity" description="Tasks, rights verifications, audience analyses, and reports will appear here when available." /> : <>
        {activityError && <p className="inline-warning" role="status">{activityError}</p>}
        <ActivityList items={activity} />
      </>}
    </section>
  </>
}

export function ProjectsPage() {
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [total, setTotal] = useState(0)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [saving, setSaving] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const listRequestId = useRef(0)
  const navigate = useNavigate()
  const { user } = useSession()
  const pageSize = 20

  const refresh = useCallback(async () => {
    const requestId = ++listRequestId.current
    setLoadState('loading')
    setLoadError(null)
    try {
      const result = await listProjects(pageSize, offset)
      if (requestId !== listRequestId.current) return
      setProjects(result.items)
      setTotal(result.total)
      setLoadState('ready')
    } catch (error) {
      if (requestId !== listRequestId.current) return
      setLoadError(errorMessage(error))
      setLoadState('error')
    }
  }, [offset])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  const visibleProjects = projects.filter((project) => {
    const query = search.trim().toLocaleLowerCase()
    if (!query) return true
    return [project.name, project.description ?? '', project.owner_id, project.status, project.clearance_status]
      .some((item) => item.toLocaleLowerCase().includes(query))
  })

  async function submit(event: FormEvent) {
    event.preventDefault()
    const normalizedName = name.trim()
    if (normalizedName.length < 2) {
      setFormError('Project name must contain at least 2 non-space characters.')
      return
    }
    if (description.trim().length > 2000) {
      setFormError('Description must be 2,000 characters or fewer.')
      return
    }
    setSaving(true)
    setFormError(null)
    try {
      const created = await createProject({ name: normalizedName, description: description.trim() || undefined })
      navigate(`/projects/${created.id}`, { state: { createdProjectName: created.name } })
    } catch (error) {
      setFormError(errorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  const filteredPageLabel = projects.length > 0 ? `Showing ${visibleProjects.length} of ${projects.length} projects on this page` : ''
  return <>
    <div className="page-intro"><p className="eyebrow">PROJECT WORKSPACES</p><h2>Projects</h2><p className="muted">Search and open project workspaces, or create a new one.</p></div>
    <div className="projects-layout">
      <section className="surface-card">
        <div className="section-head"><div><p className="eyebrow">WORKSPACES</p><h3>Projects</h3></div><span className="count-badge">{loadState === 'ready' ? `${total} total` : '—'}</span></div>
        <label className="search-field"><Search size={17} /><span className="sr-only">Search projects on this page</span><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name, description, owner, or status" disabled={loadState !== 'ready' || projects.length === 0} /></label>
        {loadState === 'loading' ? <ProjectCardsSkeleton /> : loadState === 'error' ? <RetryPanel title="Projects could not be loaded" message={loadError ?? 'Please try again.'} onRetry={() => { void refresh() }} /> : projects.length === 0 ? <EmptyState title="Your project list is empty" description="Create your first project to organize its media, contracts, and analysis." action={<a className="text-action" href="#new-project">Create project <ArrowRight size={15} /></a>} /> : visibleProjects.length === 0 ? <EmptyState title="No matching projects" description="Try another term or clear the search." action={<button className="button button-secondary" type="button" onClick={() => setSearch('')}>Clear search</button>} /> : <>
          <p className="results-label">{filteredPageLabel}</p><ProjectGrid projects={visibleProjects} ownerId={user?.id} />
          {total > pageSize && <div className="pagination"><span>Projects {offset + 1}–{Math.min(offset + pageSize, total)} of {total}</span><div className="button-row"><button className="button button-secondary" type="button" onClick={() => setOffset((current) => Math.max(0, current - pageSize))} disabled={offset === 0}>Previous</button><button className="button button-secondary" type="button" onClick={() => setOffset((current) => current + pageSize)} disabled={offset + pageSize >= total}>Next</button></div></div>}
        </>}
      </section>
      <section className="surface-card create-project-card" id="new-project">
        <p className="eyebrow">GET STARTED</p><h3>Create a project</h3><p className="muted">Project names must be 2–255 characters. Descriptions are optional.</p>
        <form onSubmit={submit} className="stack-form" noValidate>
          <label className="field"><span>Project name</span><input required minLength={2} maxLength={255} value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Spring campaign" aria-describedby="project-name-help" /><small id="project-name-help">2–255 characters</small></label>
          <label className="field"><span>Description <small>(optional)</small></span><textarea maxLength={2000} rows={4} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="What is this project for?" /><small>{description.length}/2000</small></label>
          {formError && <InlineError message={formError} />}
          <button className="button button-primary" type="submit" disabled={saving}>{saving ? 'Creating project…' : 'Create project'}</button>
        </form>
      </section>
    </div>
  </>
}

function ProjectGrid({ projects, ownerId }: { projects: ProjectSummary[]; ownerId?: string }) {
  return <div className="project-grid">{projects.map((project) => <Link className="project-card" to={`/projects/${project.id}`} key={project.id}>
    <div className="project-card-top"><span className="project-icon"><FolderKanban size={19} /></span><WorkflowStatus status={project.status} /></div>
    <h4>{project.name}</h4><p>{project.description || 'No description added.'}</p>
    <div className="project-card-meta"><span>{project.media_count} media</span><span>{project.contract_count} contracts</span><span>{project.open_flags_count} open flags</span></div>
    <div className="project-card-footer"><span>Owner: {ownerId && ownerId === project.owner_id ? 'You' : project.owner_id}</span><span>Updated {formatDate(project.updated_at)}</span></div>
    <span className="project-clearance">Clearance: {project.clearance_status}</span>
    {project.audience_summary && <span className="audience-summary">Audience: {project.audience_summary.dataset_size} comments{project.audience_summary.degraded ? ' · degraded analysis' : ''}</span>}
  </Link>)}</div>
}

export function ProjectLanding() {
  const { project, projectLoading } = useOutletContext<AppShellContextValue>()
  const { projectId = '' } = useParams()
  const location = useLocation()
  const [history, setHistory] = useState<ProjectHistory | null>(null)
  const [historyState, setHistoryState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [retryCount, setRetryCount] = useState(0)
  const [recentActivity, setRecentActivity] = useState<RecentActivity[]>([])
  const routeNotice = location.state as { createdProjectName?: string } | null
  const createdProjectName = routeNotice?.createdProjectName
  const workflowStages = project ? [
    { label: 'Media', suffix: 'media', count: project.media_count },
    { label: 'Contracts', suffix: 'contracts', count: project.contract_count },
    { label: 'Rights checks', suffix: 'rights', count: history?.verifications.length ?? null },
    { label: 'Audience analyses', suffix: 'audience', count: history?.audience_insights.length ?? null },
    { label: 'Reports', suffix: 'reports', count: history?.reports.length ?? null },
  ] : []
  const recordedStages = workflowStages.filter((stage) => stage.count !== null && stage.count > 0).length

  useEffect(() => {
    let active = true
    async function loadHistory() {
      setHistoryState('loading')
      setHistoryError(null)
      try {
        const result = await getProjectHistory(projectId)
        if (active) {
          setHistory(result)
          setHistoryState('ready')
        }
      } catch (error) {
        if (active) {
          setHistoryError(errorMessage(error))
          setHistoryState('error')
        }
      }
    }
    void Promise.resolve().then(loadHistory)
    return () => { active = false }
  }, [projectId, retryCount])

  useEffect(() => {
    if (!project || !history || project.id !== projectId) return
    let active = true
    const items = historyActivities(project, history).slice(0, 8)
    void hydrateTaskActivity(items).then((updated) => { if (active) setRecentActivity(updated) })
    return () => { active = false }
  }, [project, history, projectId])

  if (projectLoading || !project) return <ProjectCardsSkeleton />
  return <>
    {createdProjectName && <p className="alert-success created-project-message" role="status">Project “{createdProjectName}” was created.</p>}
    <div className="project-overview-heading"><div><p className="eyebrow">PROJECT WORKSPACE</p><h2>{project.name}</h2><p className="muted">{project.description || 'No description added.'}</p></div><WorkflowStatus status={project.status} /></div>
    <div className="metric-grid project-metrics"><MetricCard label="Media assets" value={String(project.media_count)} detail="Registered in this project" icon={<Clapperboard />} /><MetricCard label="Contracts" value={String(project.contract_count)} detail="Uploaded for review" icon={<FileText />} /><MetricCard label="Open rights flags" value={String(project.open_flags_count)} detail="Awaiting human review" icon={<ShieldCheck />} /></div>
    <section className="surface-card">
      <div className="section-head"><h3>Release review</h3><WorkflowStatus status={project.clearance_status} /></div>
      <div className="two-col">
        <div><strong>{project.open_flags_count} unresolved findings</strong>
          <p className="muted">Check evidence and licence dates before distribution.</p>
          <Link className="text-action" to={`/projects/${project.id}/rights`}>Review evidence</Link>
        </div>
        <div><strong>Latest audience response</strong>
          {project.audience_summary ? <>
            {Object.entries(project.audience_summary.sentiment_distribution ?? {}).map(([key,pct]) =>
              <div className="bar-row" key={key}><span>{key}</span>
                <div className="bar-track"><div className={`bar-fill bar-${key}`} style={{width:pct+'%'}} /></div>
                <strong>{pct}%</strong></div>)}
            <p>{project.audience_summary.top_topics?.join(' · ')}</p>
          </> : <p className="muted">No feedback analyzed yet.</p>}
          <Link className="text-action" to={`/projects/${project.id}/audience`}>Explore audience trends</Link>
        </div>
      </div>
    </section>
    <section className="surface-card workflow-progress">
      <div className="section-head">
        <div><p className="eyebrow">WORKFLOW ACTIVITY</p><h3>Records by module</h3></div>
        <span className="count-badge">
          {historyState === 'ready'
            ? `${recordedStages} of ${workflowStages.length} areas have recorded activity`
            : historyState === 'error'
              ? 'Some activity data unavailable'
              : 'Loading activity counts'}
        </span>
      </div>
      <div className="workflow-stage-grid">
        {workflowStages.map((stage) => (
          <Link className="workflow-stage" to={`/projects/${projectId}/${stage.suffix}`} key={stage.suffix}>
            <strong>{stage.label}</strong>
            <span>{stage.count === null ? 'History unavailable' : `${stage.count} record${stage.count === 1 ? '' : 's'}`}</span>
          </Link>
        ))}
      </div>
      <p className="muted-copy">Counts reflect records returned by the backend; they do not imply clearance or human approval.</p>
    </section>
    <section className="surface-card"><div className="section-head"><div><p className="eyebrow">PROJECT MODULES</p><h3>Continue working</h3></div></div><div className="module-link-grid">{moduleLinks.map(({ label, suffix, icon: Icon }) => <Link key={suffix} to={`/projects/${projectId}/${suffix}`} className="module-link-card"><Icon size={21} /><strong>{label}</strong><span>Open workspace <ChevronRight size={15} /></span></Link>)}</div></section>
    <section className="surface-card activity-section"><div className="section-head"><div><p className="eyebrow">PROJECT HISTORY</p><h3>Recent activity</h3></div><span className="count-badge">{history?.tasks.length ?? 0} tasks</span></div>
      {historyState === 'loading' ? <ActivitySkeleton /> : historyState === 'error' ? <RetryPanel title="Project history could not be loaded" message={historyError ?? 'Please retry.'} onRetry={() => setRetryCount((value) => value + 1)} /> : recentActivity.length === 0 ? <EmptyState title="No activity yet" description="Tasks, rights verifications, audience analyses, and reports will appear here as work is completed." /> : <ActivityList items={recentActivity} />}
    </section>
  </>
}

function HealthCard({ health, loading, error, onRetry }: { health: SystemHealth | null; loading: boolean; error: boolean; onRetry: () => void }) {
  return <section className="surface-card service-card">
    <div className="service-card-heading"><span className="service-icon"><Activity size={19} /></span><div><p className="eyebrow">PLATFORM</p><h3>Backend health</h3></div></div>
    {loading ? <StatusSkeleton /> : error || !health ? <RetryPanel title="Health status unavailable" message="Backend health could not be retrieved." onRetry={onRetry} /> : <>
      <div className="service-status-row"><strong>Overall status</strong><StatusBadge status={health.status} /></div>
      <div className="service-details"><span>{health.app_name} · v{health.version}</span><span>{health.environment} environment</span></div>
      <ul className="subsystem-list">{health.subsystems.filter((item) => item.name !== 'provider_router').map((item) => <li key={item.name}><span>{humanize(item.name)}</span><StatusBadge status={item.status} /></li>)}</ul>
    </>}
  </section>
}

function ProviderCard({ health, loading, error, onRetry }: { health: SystemHealth | null; loading: boolean; error: boolean; onRetry: () => void }) {
  const router = health?.subsystems.find((item) => item.name === 'provider_router')
  return <section className="surface-card service-card">
    <div className="service-card-heading"><span className="service-icon provider-icon"><ChartNoAxesCombined size={19} /></span><div><p className="eyebrow">AI CAPABILITIES</p><h3>Provider availability</h3></div></div>
    {loading ? <StatusSkeleton /> : error || !health ? <RetryPanel title="Provider status unavailable" message="Provider availability could not be retrieved." onRetry={onRetry} /> : <>
      <div className="service-status-row"><strong>Provider router</strong><StatusBadge status={router?.status ?? 'unavailable'} /></div>
      <p className="service-details">{router?.detail ?? 'No provider-router detail was returned.'}</p>
      {health.capabilities?.length ? <ul className="subsystem-list capability-list">{health.capabilities.map((capability) => <li key={capability.capability}><span><strong>{humanize(capability.capability)}</strong><small>{capability.active_provider ?? 'No active provider'}</small></span><StatusBadge status={capability.degraded ? 'degraded' : capability.active_provider ? 'healthy' : 'unavailable'} /></li>)}</ul> : <p className="provider-note">No per-capability status details were returned.</p>}
    </>}
  </section>
}

function StatusBadge({ status }: { status: string }) {
  return <WorkflowStatus status={status} />
}

function humanize(value: string): string {
  return value.replaceAll('_', ' ')
}

function ActivityList({ items }: { items: RecentActivity[] }) {
  return <div className="activity-list">{items.map((item) => <Link className="activity-item" to={activityHref(item)} key={`${item.kind}-${item.id}`}>
    <span className={`activity-icon activity-${item.kind}`}>{item.kind === 'task' ? <Activity size={17} /> : item.kind === 'verification' ? <ShieldCheck size={17} /> : item.kind === 'audience' ? <ChartNoAxesCombined size={17} /> : <FileText size={17} />}</span>
    <span className="activity-copy"><strong>{item.title}</strong><small>{item.projectName}{item.detail ? ` · ${item.detail}` : ''}</small></span>
    <span className="activity-meta"><StatusBadge status={item.degraded ? 'degraded' : item.status} /><time dateTime={item.createdAt}>{formatDate(item.createdAt)}</time></span>
  </Link>)}</div>
}

function MetricCard({ label, value, detail, icon }: { label: string; value: string; detail: string; icon: ReactNode }) {
  return <article className="metric-card"><span className="metric-icon">{icon}</span><p>{label}</p><strong>{value}</strong><small>{detail}</small></article>
}

function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><span className="empty-icon"><FolderKanban size={21} /></span><h4>{title}</h4><p>{description}</p>{action}</div>
}

function InlineError({ message }: { message: string }) {
  return <p className="inline-error" role="alert">{message}</p>
}

function RetryPanel({ title, message, onRetry }: { title: string; message: string; onRetry: () => void }) {
  return <div className="retry-panel"><CircleAlert size={20} /><div><strong>{title}</strong><p>{message}</p></div><button className="button button-secondary" type="button" onClick={onRetry}>Retry</button></div>
}

function ProjectCardsSkeleton() {
  return <div className="project-grid" role="status" aria-label="Loading projects">{Array.from({ length: 3 }, (_, index) => <div className="project-card skeleton-card" key={index}><span /><span /><span /><span /></div>)}</div>
}

function ActivitySkeleton() {
  return <div className="activity-skeleton" role="status" aria-label="Loading recent activity">{Array.from({ length: 4 }, (_, index) => <span key={index} />)}</div>
}

function StatusSkeleton() {
  return <div className="status-skeleton" role="status" aria-label="Loading service status"><span /><span /><span /></div>
}

