import { Usage } from './AccountTools'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Activity, ArrowRight, CircleAlert, FileText, RefreshCw, ShieldCheck, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  getAdminProviders,
  listAdminAuditLogs,
  listAdminUsers,
  overrideAdminProvider,
  probeAdminProviders,
  updateAdminUser,
  type AdminAuditLogsResponse,
  type CapabilityHealth,
  type UserProfile,
  type UserRole,
} from '../lib/api'

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

function AdminStatus({ error, success }: { error: string | null; success?: string | null }) {
  return <>
    {error && <p className="alert-error" role="alert">{error}</p>}
    {success && <p className="alert-success" role="status">{success}</p>}
  </>
}

function AdminPageFrame({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return <div className="module-page">
    <div className="page-intro">
      <p className="eyebrow">PLATFORM ADMINISTRATION</p>
      <h2>{title}</h2>
      <p className="muted">{description}</p>
    </div>
    {children}
  </div>
}

export function AdminOverviewPage() {
  return <AdminPageFrame title="Administration" description="Review platform controls, provider readiness, user access, and security activity.">
    <div className="module-link-grid">
      <Link className="module-link-card" to="/admin/users"><Users size={21} /><strong>User management</strong><span>Manage roles and active status <ArrowRight size={15} /></span></Link>
      <Link className="module-link-card" to="/admin/providers"><Activity size={21} /><strong>Provider management</strong><span>Inspect readiness and overrides <ArrowRight size={15} /></span></Link>
      <Link className="module-link-card" to="/admin/audit-logs"><FileText size={21} /><strong>Audit logs</strong><span>Review security and action history <ArrowRight size={15} /></span></Link>
    </div>
    <div className="notice-card"><ShieldCheck size={19} /><span>Administrative data is loaded from protected backend endpoints. Secrets and provider credentials are never displayed.</span></div>
  </AdminPageFrame>
}

export function AdminUsersPage() {
  const [users, setUsers] = useState<UserProfile[]>([])
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const pageSize = 20

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await listAdminUsers(pageSize, offset)
      setUsers(result.items)
      setTotal(result.total)
    } catch (err) {
      setError(errorMessage(err, 'User list could not be loaded.'))
    } finally {
      setLoading(false)
    }
  }, [offset])

  useEffect(() => { void Promise.resolve().then(refresh) }, [refresh])

  async function changeUser(user: UserProfile, payload: { role?: UserRole; is_active?: boolean }) {
    if (payload.role && payload.role !== user.role && !window.confirm(`Change ${user.full_name}'s role to ${payload.role}?`)) return
    if (payload.is_active === false && !window.confirm(`Disable ${user.full_name}'s account?`)) return
    setSavingId(user.id)
    setError(null)
    setSuccess(null)
    try {
      const updated = await updateAdminUser(user.id, payload)
      setUsers((current) => current.map((item) => item.id === updated.id ? updated : item))
      setSuccess(`Updated ${updated.full_name}.`)
    } catch (err) {
      setError(errorMessage(err, 'User update failed.'))
    } finally {
      setSavingId(null)
    }
  }

  const visibleUsers = users.filter((user) => `${user.full_name} ${user.email} ${user.role}`.toLowerCase().includes(search.trim().toLowerCase()))

  return <AdminPageFrame title="User management" description="Review platform accounts and apply role or active-status changes supported by the backend.">
    <div className="panel-card">
      <div className="panel-header"><div><p className="eyebrow">USERS</p><h3>{total} registered account{total === 1 ? '' : 's'}</h3></div><button className="secondary-button" type="button" onClick={() => void refresh()} disabled={loading}><RefreshCw size={16} /> Refresh</button></div>
      <AdminStatus error={error} success={success} />
      <label className="field admin-search"><span>Search users</span><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name, email, or role" /></label>
      {loading ? <p className="loading-state" role="status">Loading users…</p> : visibleUsers.length === 0 ? <p className="empty-state">No matching users found.</p> : <><div className="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Created</th></tr></thead><tbody>
        {visibleUsers.map((user) => <tr key={user.id}>
          <td><strong>{user.full_name}</strong></td><td>{user.email}</td>
          <td><select aria-label={`Role for ${user.full_name}`} value={user.role} disabled={savingId === user.id} onChange={(event) => void changeUser(user, { role: event.target.value as UserRole })}><option value="producer">producer</option><option value="rights_officer">rights officer</option><option value="audience_analyst">audience analyst</option><option value="admin">admin</option></select></td>
          <td><button className="button button-secondary" type="button" disabled={savingId === user.id} aria-label={`${user.is_active ? 'Disable' : 'Enable'} ${user.full_name}`} onClick={() => void changeUser(user, { is_active: !user.is_active })}>{user.is_active ? 'Active' : 'Disabled'}</button></td>
          <td>{new Date(user.created_at).toLocaleDateString()}</td>
        </tr>)}
      </tbody></table></div><div className="pagination"><span>Users {offset + 1}–{Math.min(offset + pageSize, total)} of {total}</span><div className="button-row"><button className="button button-secondary" type="button" disabled={offset === 0} onClick={() => setOffset((value) => Math.max(0, value - pageSize))}>Previous</button><button className="button button-secondary" type="button" disabled={offset + pageSize >= total} onClick={() => setOffset((value) => value + pageSize)}>Next</button></div></div></>}
    </div>
  </AdminPageFrame>
}

export function AdminProvidersPage() {
  const [capabilities, setCapabilities] = useState<CapabilityHealth[]>([])
  const [probeResults, setProbeResults] = useState<Array<{ capability: string; provider: string; model: string; healthy: boolean; detail: string }>>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await getAdminProviders()
      setCapabilities(result.capabilities)
    } catch (err) {
      setError(errorMessage(err, 'Provider configuration could not be loaded.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void Promise.resolve().then(refresh) }, [refresh])

  async function runProbe() {
    setLoading(true); setError(null); setSuccess(null)
    try {
      const result = await probeAdminProviders()
      setProbeResults(result.results)
      setSuccess('Provider probes completed.')
      await refresh()
    } catch (err) { setError(errorMessage(err, 'Provider probe failed.')) } finally { setLoading(false) }
  }

  async function toggleProvider(capability: CapabilityHealth, provider: string, enabled: boolean) {
    if (enabled && !window.confirm(`Disable ${provider} for ${capability.capability}?`)) return
    setError(null); setSuccess(null)
    try {
      await overrideAdminProvider(capability.capability, enabled ? { disable_providers: [provider] } : { enable_providers: [provider] })
      setSuccess(`${provider} ${enabled ? 'disabled' : 'enabled'} for ${capability.capability}.`)
      await refresh()
    } catch (err) { setError(errorMessage(err, 'Provider override failed.')) }
  }

  return <AdminPageFrame title="Provider management" description="Inspect provider availability and apply supported enable/disable overrides. Credentials and API keys are not displayed.">
    <div className="panel-card"><div className="panel-header"><div><p className="eyebrow">AI CAPABILITIES</p><h3>Provider chains</h3></div><div className="button-row"><button className="secondary-button" type="button" onClick={() => void refresh()} disabled={loading}><RefreshCw size={16} /> Refresh</button><button className="primary-button" type="button" onClick={() => void runProbe()} disabled={loading}><Activity size={16} /> Probe providers</button></div></div>
      <AdminStatus error={error} success={success} />
      {loading && capabilities.length === 0 ? <p className="loading-state" role="status">Loading provider status…</p> : capabilities.length === 0 ? <p className="empty-state">No provider capability data was returned.</p> : <div className="module-stack">{capabilities.map((capability) => <section className="chart-box" key={capability.capability}><div className="panel-header"><div><h4>{capability.capability}</h4><p className="muted-copy">Active provider: {capability.active_provider ?? 'None configured'}</p></div><span className={`badge ${capability.degraded ? 'badge-warn' : 'badge-sage'}`}>{capability.degraded ? 'Degraded' : 'Ready'}</span></div><div className="chip-row">{capability.providers.map((provider) => <button className={`button ${provider.enabled ? 'button-secondary' : 'secondary-button'}`} type="button" key={provider.name} disabled={loading} aria-pressed={provider.enabled} aria-label={`${provider.enabled ? 'Disable' : 'Enable'} ${provider.name} for ${capability.capability}`} onClick={() => void toggleProvider(capability, provider.name, provider.enabled)}>{provider.name}: {provider.enabled ? 'enabled' : 'disabled'}</button>)}</div>{capability.providers.map(p=><Usage key={p.name} provider={p}/>)}</section>)}</div>}
    </div>
    {probeResults.length > 0 && <div className="panel-card"><div className="panel-header"><div><p className="eyebrow">LATEST PROBE</p><h3>Provider probe results</h3></div></div><div className="table-wrap"><table><thead><tr><th>Capability</th><th>Provider</th><th>Status</th><th>Detail</th></tr></thead><tbody>{probeResults.map((result) => <tr key={`${result.capability}-${result.provider}`}><td>{result.capability}</td><td>{result.provider}</td><td><span className={`badge ${result.healthy ? 'badge-sage' : 'badge-warn'}`}>{result.healthy ? 'Healthy' : 'Unavailable'}</span></td><td>{result.detail}</td></tr>)}</tbody></table></div></div>}
  </AdminPageFrame>
}

export function AdminAuditLogsPage() {
  const [result, setResult] = useState<AdminAuditLogsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const pageSize = 50

  const [version, setVersion] = useState(0)
  const refresh = () => setVersion(v => v+1)
  useEffect(() => {
    let active = true
    const timer = setTimeout(async () => {
      setLoading(true)
      setError(null)
      try {
        const data = await listAdminAuditLogs(pageSize, offset, search)
        if (active) setResult(data)
      } catch (err) {
        if (active) setError(errorMessage(err, 'Audit logs could not be loaded.'))
      } finally {
        if (active) setLoading(false)
      }
    }, search ? 200 : 0)
    return () => { active=false; clearTimeout(timer) }
  }, [offset, search, version])

  const visibleLogs = result?.items ?? []
  return <AdminPageFrame title="Audit logs" description="Review recent authentication, administration, and platform actions recorded by the backend.">
    <div className="panel-card"><div className="panel-header"><div><p className="eyebrow">SECURITY ACTIVITY</p><h3>{result?.total ?? 0} recorded event{result?.total === 1 ? '' : 's'}</h3></div><button className="secondary-button" type="button" onClick={() => void refresh()} disabled={loading}><RefreshCw size={16} /> Refresh</button></div>
      {error && <p className="alert-error" role="alert"><CircleAlert size={16} /> {error}</p>}
      <label className="field admin-search"><span>Filter audit logs</span><input type="search" value={search} onChange={(event) => {setOffset(0); setSearch(event.target.value)}} placeholder="Action, resource, or user" /></label>
      {loading ? <p className="loading-state" role="status">Loading audit logs…</p> : visibleLogs.length === 0 ? <p className="empty-state">{result?.total === 0 ? 'No audit events have been recorded.' : 'No audit events match this filter.'}</p> : <><div className="table-wrap"><table><thead><tr><th>Time</th><th>Action</th><th>Resource</th><th>User</th><th>Details</th></tr></thead><tbody>{visibleLogs.map((item) => <tr key={item.id}><td>{new Date(item.created_at).toLocaleString()}</td><td><strong>{item.action}</strong></td><td>{item.resource_type}{item.resource_id ? ` · ${item.resource_id}` : ''}</td><td>{item.user_id ?? 'System'}</td><td><code>{item.details ? JSON.stringify(item.details) : '—'}</code></td></tr>)}</tbody></table></div><div className="pagination"><span>Events {offset + 1}–{Math.min(offset + pageSize, result?.total ?? 0)} of {result?.total ?? 0}</span><div className="button-row"><button className="button button-secondary" type="button" disabled={offset === 0} onClick={() => setOffset((value) => Math.max(0, value - pageSize))}>Previous</button><button className="button button-secondary" type="button" disabled={offset + pageSize >= (result?.total ?? 0)} onClick={() => setOffset((value) => value + pageSize)}>Next</button></div></div></>}
    </div>
  </AdminPageFrame>
}
