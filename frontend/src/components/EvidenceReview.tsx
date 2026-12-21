import { useState } from 'react'
import type { ContractRecord, VerificationResult } from '../lib/api'

export function DocumentReview({ contracts }: { contracts: ContractRecord[] }) {
  const [left, setLeft] = useState('')
  const [right, setRight] = useState('')
  const [days, setDays] = useState(30)
  const today = new Date().toISOString().slice(0, 10)
  const limit = new Date(Date.parse(today) + days * 86400000).toISOString().slice(0,10)
  const alerts = contracts.flatMap(c => c.clauses.filter(g =>
    g.review_status !== 'extracted' && g.end_date && g.end_date <= limit
  ).map(g => ({ title: c.title, grant: g })))
  const original = contracts.find(c => c.id === left)
  const revised = contracts.find(c => c.id === right)
  if (!contracts.length) return null
  return <section className="panel-card">
    <div className="panel-header">
      <h3>Licence renewal watch ({alerts.length})</h3>
      <label className="field">Expiry window
        <select value={days} onChange={e => setDays(Number(e.target.value))}>
          {[30,60,90].map(n => <option key={n} value={n}>{n} days</option>)}
        </select>
      </label>
    </div>
    {alerts.map(({title,grant}) => <p key={grant.clause_id}>
      <span className="badge badge-warn">{grant.end_date! < today ? 'Expired' : 'Expires'} {grant.end_date}</span> {title} · p. {grant.source_page} · {grant.owner || 'Owner unrecorded'}
    </p>)}
    {contracts.length > 1 && <details>
      <summary>Compare contract versions</summary>
      <div className="two-col">{[original,revised].map((doc,i) =>
        <div key={i}>
          <label className="field">{i ? 'Amendment' : 'Original document'}
            <select value={doc?.id ?? ''} onChange={e => (i ? setRight : setLeft)(e.target.value)}>
              <option value="">Choose document</option>
              {contracts.map(c => <option key={c.id} value={c.id} disabled={c.id === (i ? left : right)}>{c.title} · {c.filename}</option>)}
            </select>
          </label>
          {doc?.clauses.map(g => {
            const other = i ? original : revised
            const changed = other && !other.clauses.some(v => v.text_span === g.text_span)
            return <article key={g.clause_id} className="flag-card">
              <strong>Page {g.source_page} · {g.clause_type}</strong>
              {changed && <span className="badge badge-warn">{i ? 'New or revised' : 'Removed or revised'}</span>}
              <p>{g.text_span}</p>
              <small>{g.territory} · {g.permitted_media.join(', ')} · {g.end_date}</small>
            </article>
          })}
        </div>)}</div>
    </details>}
  </section>
}

function seconds(range?: string | null) {
  const value = range?.match(/^(\d+(?::\d+){0,2}(?:\.\d+)?)/)?.[1]
  return value ? value.split(':').reduce((total, part) => total * 60 + Number(part), 0) : Infinity
}

export function EvidenceTimeline({ run }: { run: VerificationResult }) {
  const [severity, setSeverity] = useState('')
  const [selected, setSelected] = useState('')
  if (!run.flags.length) return null
  const flags = [...run.flags].filter(f => !severity || f.severity === severity)
    .sort((a,b) => seconds(a.evidence.media_timestamp) - seconds(b.evidence.media_timestamp))
  const active = flags.find(f => f.flag_id === selected) ?? flags[0]
  const element = run.release_plan?.elements?.find(el => el.asset_id === active?.asset_id)
  return <section className="chart-box" aria-label="Evidence timeline">
    <h5>Flagged media timeline</h5>
    <div className="button-row">
      {['', ...new Set(run.flags.map(f => f.severity))].map(level =>
        <button key={level} type="button" className={severity === level ? 'primary-button' : 'secondary-button'}
          aria-pressed={severity === level} onClick={() => setSeverity(level)}>
          {level || 'All'} ({run.flags.filter(f => !level || f.severity === level).length})
        </button>)}
    </div>
    <div className="button-row">
      {flags.map((f,i) => <button key={f.flag_id} type="button" className="text-action"
        aria-pressed={active === f} onClick={() => setSelected(f.flag_id)}>
        {i+1}. {f.evidence.media_timestamp || 'Untimed'} · {f.severity}
      </button>)}
    </div>
    {active && <div className="two-col">
      <div><strong>{element?.description ?? active.asset_id}</strong><p>{active.flag_type.replaceAll('_',' ')}</p></div>
      <div><strong>Contract evidence {active.evidence.page && '· p. ' + active.evidence.page}</strong>
        <p>{active.evidence.span || 'No linked source span'}</p></div>
    </div>}
  </section>
}
