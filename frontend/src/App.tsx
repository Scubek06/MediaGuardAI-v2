import { Recovery, ShareSummary, ProfileTools } from './components/AccountTools'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  BookOpen,
  ChartNoAxesCombined,
  CircleAlert,
  ChevronDown,
  ChevronRight,
  Clapperboard,
  FileText,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  ShieldCheck,
  ShieldX,
  Users,
  X,
} from 'lucide-react'
import {
  BrowserRouter,
  Link,
  Navigate,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useOutletContext,
  useParams,
} from 'react-router-dom'
import './App.css'
import { AudienceModulePanel } from './components/AudienceModulePanel'
import { AdminAuditLogsPage, AdminOverviewPage, AdminProvidersPage, AdminUsersPage } from './components/AdminPages'
import { AuthPanel } from './components/AuthPanel'
import { PublicLandingPage } from './components/PublicLandingPage'
import { MediaModulePanel } from './components/MediaModulePanel'
import { RagModulePanel } from './components/RagModulePanel'
import { ReportsSystemPanel } from './components/ReportsSystemPanel'
import { RightsModulePanel } from './components/RightsModulePanel'
import { SessionProvider } from './components/SessionProvider'
import { NotificationProvider } from './components/NotificationProvider'
import { DashboardPage, ProjectLanding, ProjectsPage, type AppShellContextValue } from './components/WorkspacePages'
import { useSession } from './components/useSession'
import {
  ApiError,
  getProject,
  getSystemHealth,
  type ProjectSummary,
  type SystemHealth,
} from './lib/api'

const projectNavigation = [
  { label: 'Media Library', suffix: 'media', icon: Clapperboard },
  { label: 'Contracts', suffix: 'contracts', icon: FileText },
  { label: 'Rights Management', suffix: 'rights', icon: ShieldCheck },
  { label: 'Audience Insights', suffix: 'audience', icon: ChartNoAxesCombined },
  { label: 'Knowledge Base', suffix: 'knowledge-base', icon: BookOpen },
  { label: 'Reports', suffix: 'reports', icon: FolderKanban },
]

const pageTitles: Record<string, string> = {
  '/dashboard': 'Dashboard',
  '/projects': 'Projects',
  '/admin': 'Administration',
  '/admin/users': 'User management',
  '/admin/providers': 'Provider management',
  '/admin/audit-logs': 'Audit logs',
  '/profile': 'Profile & settings',
}

interface ProjectLoadState {
  projectId: string
  phase: 'loading' | 'ready' | 'error'
  project?: ProjectSummary
  error?: unknown
}

function App() {
  return (
    <SessionProvider>
      <NotificationProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </NotificationProvider>
    </SessionProvider>
  )
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<PublicLandingPage />} />
      <Route path="/login" element={<PublicAuthPage mode="login" />} />
      <Route path="/register" element={<PublicAuthPage mode="register" />} />
      <Route element={<RequireAuthentication />}>
        <Route element={<AppShell />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/projects" element={<ProjectsPage />} />
          <Route path="/projects/:projectId" element={<ProjectLanding />} />
          <Route path="/projects/:projectId/media" element={<MediaPage />} />
          <Route path="/projects/:projectId/contracts" element={<RightsPage title="Contracts & clause review" />} />
          <Route path="/projects/:projectId/rights" element={<RightsPage title="Rights management" />} />
          <Route path="/projects/:projectId/audience" element={<AudiencePage />} />
          <Route path="/projects/:projectId/knowledge-base" element={<KnowledgeBasePage />} />
          <Route path="/projects/:projectId/reports" element={<ReportsPage />} />
          <Route path="/admin" element={<RequireAdmin><AdminOverviewPage /></RequireAdmin>} />
          <Route path="/admin/users" element={<RequireAdmin><AdminUsersPage /></RequireAdmin>} />
          <Route path="/admin/providers" element={<RequireAdmin><AdminProvidersPage /></RequireAdmin>} />
          <Route path="/admin/audit-logs" element={<RequireAdmin><AdminAuditLogsPage /></RequireAdmin>} />
          <Route path="/profile" element={<ProfilePage />} />
        </Route>
      </Route>
      <Route path="/403" element={<ForbiddenPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}

function RequireAuthentication() {
  const { state, sessionError, retrySession } = useSession()
  const location = useLocation()
  if (state === 'loading') return <FullPageStatus title="Restoring your session" />
  if (state === 'anonymous') return <Navigate to="/login" replace state={{ from: location }} />
  if (state === 'error') {
    return (
      <main className="standalone-page">
        <section className="standalone-card" role="alert">
          <CircleAlert size={30} />
          <h1>Session could not be verified</h1>
          <p className="muted">{sessionError ?? 'Please retry or sign in again.'}</p>
          <div className="button-row">
            <button className="button button-secondary" type="button" onClick={retrySession}>
              Retry session check
            </button>
            <Link className="button button-primary" to="/login">Sign in</Link>
          </div>
        </section>
      </main>
    )
  }
  return <Outlet />
}

function RequireAdmin({ children }: { children: ReactNode }) {
  const { user } = useSession()
  if (user?.role !== 'admin') return <Navigate to="/403" replace />
  return <>{children}</>
}

function PublicAuthPage({ mode }: { mode: 'login' | 'register' }) {
  const { user, acceptUser } = useSession()
  const navigate = useNavigate()
  const location = useLocation()
  const verificationSuccess = (location.state as { verificationSuccess?: boolean } | null)?.verificationSuccess
  if (user) return <Navigate to="/dashboard" replace />
  const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname
  return (
    <main className="auth-page">
      <div className="auth-brand"><span className="brand-symbol">M</span><span>MediaGuard <strong>AI</strong></span></div>
      <section className="auth-card" aria-labelledby="auth-heading">
        <p className="eyebrow">SECURE WORKSPACE</p>
        <h1 id="auth-heading">{mode === 'login' ? 'Welcome back' : 'Create your account'}</h1>
        <p className="auth-intro">Sign in to manage projects, rights evidence, and audience insights.</p>
        {mode === 'login' && verificationSuccess && (
          <p className="muted-copy" role="status">Email verified successfully. You can now log in.</p>
        )}
        <AuthPanel
          user={null}
          initialMode={mode}
          onAuthenticated={(profile) => {
            acceptUser(profile)
            navigate(from || '/dashboard', { replace: true })
          }}
          onLogout={() => undefined}
          onVerificationSuccess={() => navigate('/login', { replace: true, state: { verificationSuccess: true } })}
          onModeChange={(nextMode) => navigate(nextMode === 'login' ? '/login' : '/register', { replace: true })}
        />
        {mode==='login' && <Recovery/>}
      </section>
      <p className="auth-footnote">AI outputs support human review and are not legal advice.</p>
    </main>
  )
}

function AppShell() {
  const { user, logout } = useSession()
  const location = useLocation()
  const params = useParams()
  const navigate = useNavigate()
  const [health, setHealth] = useState<SystemHealth | null>(null)
  const [healthError, setHealthError] = useState(false)
  const [healthLoading, setHealthLoading] = useState(true)
  const [projectState, setProjectState] = useState<ProjectLoadState>({ projectId: '', phase: 'loading' })
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const mobileTriggerRef = useRef<HTMLButtonElement>(null)
  const mobileCloseRef = useRef<HTMLButtonElement>(null)
  const profileTriggerRef = useRef<HTMLButtonElement>(null)
  const wasMobileOpen = useRef(false)
  const projectRequestId = useRef(0)
  const projectId = params.projectId ?? location.pathname.match(/^\/projects\/([^/]+)/)?.[1]
  const title = useMemo(() => {
    if (projectId) {
      if (location.pathname === `/projects/${projectId}`) return 'Project overview'
      const suffix = location.pathname.split('/').at(-1)
      return projectNavigation.find((item) => item.suffix === suffix)?.label ?? 'Project workspace'
    }
    return pageTitles[location.pathname] ?? 'MediaGuard AI'
  }, [location.pathname, projectId])

  const refreshHealth = useCallback(async (signal?: AbortSignal) => {
    if (!signal) setHealthLoading(true)
    setHealthError(false)
    try {
      const result = await getSystemHealth(signal)
      if (!signal?.aborted) setHealth(result)
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'AbortError') && !signal?.aborted) setHealthError(true)
    } finally {
      if (!signal?.aborted) setHealthLoading(false)
    }
  }, [])

  const refreshProject = useCallback(async (requestedProjectId: string) => {
    const requestId = ++projectRequestId.current
    setProjectState({ projectId: requestedProjectId, phase: 'loading' })
    try {
      const result = await getProject(requestedProjectId)
      if (requestId === projectRequestId.current) {
        setProjectState({ projectId: requestedProjectId, phase: 'ready', project: result })
      }
    } catch (error) {
      if (requestId === projectRequestId.current) {
        setProjectState({ projectId: requestedProjectId, phase: 'error', error })
      }
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => refreshHealth(controller.signal))
    return () => controller.abort()
  }, [refreshHealth])

  useEffect(() => {
    if (!projectId) return
    void Promise.resolve().then(() => refreshProject(projectId))
  }, [projectId, refreshProject])

  useEffect(() => {
    if (mobileOpen) mobileCloseRef.current?.focus()
    else if (wasMobileOpen.current) mobileTriggerRef.current?.focus()
    wasMobileOpen.current = mobileOpen
  }, [mobileOpen])

  const projectMatchesRoute = Boolean(projectId && projectState.projectId === projectId)
  const selectedProject = projectMatchesRoute ? projectState.project ?? null : null
  const projectLoading = Boolean(projectId && (!projectMatchesRoute || projectState.phase === 'loading'))
  const projectError = projectMatchesRoute && projectState.phase === 'error' ? projectState.error : null
  const refreshCurrentProject = useCallback(() => {
    if (projectId) void refreshProject(projectId)
  }, [projectId, refreshProject])
  const shellContext = useMemo<AppShellContextValue>(() => ({
    health,
    healthError,
    healthLoading,
    refreshHealth: () => { void refreshHealth() },
    project: selectedProject,
    projectLoading,
    projectError,
    refreshProject: refreshCurrentProject,
  }), [health, healthError, healthLoading, refreshHealth, selectedProject, projectLoading, projectError, refreshCurrentProject])
  const projectPath = (suffix: string) => projectId ? `/projects/${projectId}/${suffix}` : '/projects'
  const healthStatus = healthError ? 'unavailable' : health?.status ?? 'checking'
  const providerStatus = health?.subsystems.find((item) => item.name === 'provider_router')
  const criticalProjectError = projectError instanceof ApiError && [403, 404].includes(projectError.status)

  return (
    <div
      className={`workspace ${collapsed ? 'sidebar-collapsed' : ''}`}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && profileOpen) {
          setProfileOpen(false)
          profileTriggerRef.current?.focus()
        }
      }}
    >
      <a className="skip-link" href="#main-content">Skip to main content</a>
      {mobileOpen && <button className="mobile-scrim" type="button" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
      <aside
        className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}
        id="app-sidebar"
        aria-label="Main navigation"
        role={mobileOpen ? 'dialog' : undefined}
        aria-modal={mobileOpen || undefined}
        onKeyDown={(event) => {
          if (event.key === 'Escape' && mobileOpen) {
            setMobileOpen(false)
            return
          }
          if (event.key === 'Tab' && mobileOpen) {
            const focusable = Array.from(
              event.currentTarget.querySelectorAll<HTMLElement>('a[href], button:not(:disabled)'),
            )
            const first = focusable[0]
            const last = focusable[focusable.length - 1]
            if (event.shiftKey && event.currentTarget.ownerDocument.activeElement === first) {
              event.preventDefault()
              last?.focus()
            } else if (!event.shiftKey && event.currentTarget.ownerDocument.activeElement === last) {
              event.preventDefault()
              first?.focus()
            }
          }
        }}
      >
        <div className="sidebar-brand">
          <Link to="/dashboard" className="brand-link" aria-label="MediaGuard AI dashboard" onClick={() => setMobileOpen(false)}><span className="brand-symbol">M</span><span className="brand-name">MediaGuard <strong>AI</strong></span></Link>
          <button ref={mobileCloseRef} className="icon-button mobile-close" type="button" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X size={19} /></button>
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="side-nav" aria-label="Workspace">
          <SideLink to="/dashboard" label="Dashboard" icon={<LayoutDashboard size={18} />} />
          <SideLink to="/projects" label="Projects" icon={<FolderKanban size={18} />} />
        </nav>
        {projectId ? (
          <>
            <div className="nav-caption section-caption">PROJECT MODULES</div>
            <nav className="side-nav" aria-label="Project modules">
              {projectNavigation.map(({ label, suffix, icon: Icon }) => (
                <NavLink
                  key={suffix}
                  to={projectPath(suffix)}
                  title={label}
                  aria-label={label}
                  className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}
                  onClick={() => setMobileOpen(false)}
                >
                  <Icon size={18} aria-hidden="true" /><span>{label}</span>
                </NavLink>
              ))}
            </nav>
          </>
        ) : (
          <div className="nav-caption section-caption">
            <Link to="/projects" onClick={() => setMobileOpen(false)}>Open a project to access its modules</Link>
          </div>
        )}
        {user?.role === 'admin' && <>
          <div className="nav-caption section-caption">PLATFORM</div>
          <nav className="side-nav" aria-label="Administration">
            <SideLink to="/admin" label="Administration" icon={<Settings size={18} />} onClick={() => setMobileOpen(false)} />
          </nav>
        </>}
        <div className="sidebar-bottom">
          <div className="workspace-status"><span className={`status-dot ${healthStatus}`} /><span><strong>Backend</strong><small>{healthLoading ? 'checking' : healthStatus}</small></span></div>
          <button className="collapse-button" type="button" onClick={() => setCollapsed((value) => !value)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
            {collapsed ? <PanelLeftOpen size={18} /> : <><PanelLeftClose size={18} /><span>Collapse menu</span></>}
          </button>
        </div>
      </aside>

      <div className="workspace-main" inert={mobileOpen}>
        <header className="app-header">
          <div className="header-heading">
            <button ref={mobileTriggerRef} className="icon-button mobile-menu" type="button" aria-label="Open navigation" aria-expanded={mobileOpen} aria-controls="app-sidebar" onClick={() => setMobileOpen(true)}><Menu size={20} /></button>
            <div><div className="breadcrumbs"><span>MediaGuard AI</span>{projectId && <><ChevronRight size={13} /><Link to={`/projects/${projectId}`}>{selectedProject?.name ?? 'Project'}</Link></>}<ChevronRight size={13} /><span aria-current="page">{title}</span></div><h1>{title}</h1></div>
          </div>
          <div className="header-actions">
            {projectId && <Link className="project-context" to={`/projects/${projectId}`}><FolderKanban size={16} /><span>{selectedProject?.name ?? `Project ${projectId.slice(0, 8)}`}</span></Link>}
            <div className="health-group" aria-label="Service status">
              <span className={`health-pill ${healthError ? 'unavailable' : health?.status ?? 'checking'}`}><Activity size={14} />{healthLoading ? 'checking' : healthError ? 'unavailable' : health?.status ?? 'unavailable'}</span>
              {providerStatus && <span className={`provider-pill ${providerStatus.status}`} title={providerStatus.detail ?? undefined}>AI providers · {providerStatus.status}</span>}
            </div>
            <div className="profile-menu-wrap">
              <button ref={profileTriggerRef} className="profile-trigger" type="button" aria-haspopup="menu" aria-expanded={profileOpen} aria-controls={profileOpen ? 'profile-menu' : undefined} onClick={() => setProfileOpen((open) => !open)}>
                <span className="avatar">{user?.full_name.split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toUpperCase()}</span>
                <span className="profile-label"><strong>{user?.full_name}</strong><small>{user?.role.replaceAll('_', ' ')}</small></span><ChevronDown size={16} />
              </button>
              {profileOpen && <div className="profile-menu" id="profile-menu" role="menu"><Link to="/profile" role="menuitem" onClick={() => setProfileOpen(false)}><Users size={16} /> Profile & settings</Link><button type="button" role="menuitem" onClick={() => { setProfileOpen(false); logout(); navigate('/login', { replace: true }) }}><LogOut size={16} /> Sign out</button></div>}
            </div>
          </div>
        </header>
        <main className="page-content" id="main-content" tabIndex={-1}>
          {projectId && selectedProject?.id===projectId && <ShareSummary id={projectId} key={projectId}/>}
          {projectLoading ? <ProjectSkeleton /> : projectError ? (
            criticalProjectError ? <ProjectUnavailable error={projectError} /> : <RetryPanel title="Project could not be loaded" message={errorMessage(projectError)} onRetry={refreshCurrentProject} />
          ) : <Outlet context={shellContext} />}
        </main>
      </div>
    </div>
  )
}

function SideLink({ to, label, icon, onClick }: { to: string; label: string; icon: ReactNode; onClick?: () => void }) {
  return <NavLink to={to} title={label} aria-label={label} onClick={onClick} className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}><span className="nav-icon">{icon}</span><span>{label}</span></NavLink>
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'The request could not be completed. Please try again.'
}

function ProjectSkeleton() {
  return <div className="workspace-loading" role="status" aria-label="Loading project workspace"><span /><span /><span /><span /></div>
}

function ProjectUnavailable({ error }: { error: unknown }) {
  const status = error instanceof ApiError ? error.status : 0
  const notFound = status === 404
  return <section className="project-unavailable surface-card"><CircleAlert size={26} /><p className="eyebrow">{notFound ? 'PROJECT NOT FOUND' : 'ACCESS DENIED'}</p><h2>{notFound ? 'This project does not exist' : 'You do not have access to this project'}</h2><p className="muted">{notFound ? 'Check the project link or return to your project list.' : 'Project access is restricted to its owner and administrators.'}</p><Link className="button button-primary" to="/projects">Back to projects</Link></section>
}

function RetryPanel({ title, message, onRetry }: { title: string; message: string; onRetry: () => void }) {
  return <div className="retry-panel"><CircleAlert size={20} /><div><strong>{title}</strong><p>{message}</p></div><button className="button button-secondary" type="button" onClick={onRetry}>Retry</button></div>
}

function ProjectModuleFrame({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return <div className="module-page"><div className="page-intro"><p className="eyebrow">PROJECT WORKSPACE</p><h2>{title}</h2><p className="muted">{description}</p></div>{children}</div>
}

function MediaPage() {
  const { projectId = '' } = useParams()
  return <ProjectModuleFrame title="Media library" description="Upload and review project media, metadata, processing outputs, and reference assets."><MediaModulePanel projectId={projectId} /></ProjectModuleFrame>
}

function RightsPage({ title }: { title: string }) {
  const { projectId = '' } = useParams()
  const { user } = useSession()
  const isContracts = title.startsWith('Contracts')
  return <ProjectModuleFrame title={title} description={isContracts ? 'Extract clauses from project contracts and review evidence before confirming them.' : 'Run rights checks and review evidence-backed flags with a human decision workflow.'}><RightsModulePanel projectId={projectId} userRole={user?.role} /></ProjectModuleFrame>
}

function AudiencePage() {
  const { projectId = '' } = useParams()
  return <ProjectModuleFrame title="Audience insights" description="Import audience data and review multilingual sentiment, topics, trends, and limitations."><AudienceModulePanel projectId={projectId} /></ProjectModuleFrame>
}

function KnowledgeBasePage() {
  const { projectId = '' } = useParams()
  const { user } = useSession()
  return <ProjectModuleFrame title="Knowledge base & AI chat" description="Ask project-grounded questions and inspect the indexed source excerpts used to answer them."><RagModulePanel projectId={projectId} userRole={user?.role} /></ProjectModuleFrame>
}

function ReportsPage() {
  const { projectId = '' } = useParams()
  const { health, healthError, healthLoading, refreshHealth } = useOutletContext<AppShellContextValue>()
  return <ProjectModuleFrame title="Reports" description="Generate review-ready project reports and download previous exports."><ReportsSystemPanel projectId={projectId} health={health} healthError={healthError} healthLoading={healthLoading} onRefreshHealth={refreshHealth} /></ProjectModuleFrame>
}

function ProfilePage() {
  const { user, logout, acceptUser } = useSession()
  const navigate = useNavigate()
  return (
    <section className="surface-card profile-card" aria-labelledby="profile-heading">
      <div className="profile-card-avatar" aria-hidden="true">
        {user?.full_name.split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toUpperCase()}
      </div>
      <div>
        <p className="eyebrow">ACCOUNT</p>
        <h2 id="profile-heading">{user?.full_name}</h2>
        <p className="muted">{user?.email}</p>
        <span className="role-badge">{user?.role.replaceAll('_', ' ')}</span>
      </div>
      <dl className="profile-details">
        <div><dt>Account status</dt><dd>{user?.is_active ? 'Active' : 'Disabled'}</dd></div>
        <div><dt>Account ID</dt><dd><code>{user?.id}</code></dd></div>
        <div><dt>Created</dt><dd>{user?.created_at ? new Date(user.created_at).toLocaleString() : 'Unavailable'}</dd></div>
      </dl>
      {user && <ProfileTools user={user} update={acceptUser}/>}

      <button className="button button-secondary" type="button" onClick={() => { logout(); navigate('/login', { replace: true }) }}>
        <LogOut size={16} /> Sign out
      </button>
    </section>
  )
}

function ForbiddenPage() {
  return <main className="standalone-page"><div className="standalone-card"><ShieldX size={34} /><p className="eyebrow">ACCESS RESTRICTED</p><h1>Administrator access required</h1><p className="muted">Your account does not have permission to view this area.</p><Link className="button button-primary" to="/dashboard">Return to dashboard</Link></div></main>
}

function NotFoundPage() {
  return <main className="standalone-page"><div className="standalone-card"><p className="eyebrow">404 · NOT FOUND</p><h1>We couldn’t find that page</h1><p className="muted">The link may be incorrect or the page may have moved.</p><Link className="button button-primary" to="/dashboard">Go to dashboard</Link></div></main>
}

function FullPageStatus({ title }: { title: string }) {
  return <main className="standalone-page"><div role="status" className="loading-state">{title}…</div></main>
}

export default App
