import { useState, type FormEvent } from 'react'
import { apiRequest, type UserProfile, type ProviderStatusSnapshot } from '../lib/api'

function message(error: unknown) {
  return error instanceof Error ? error.message : 'Request failed. Please retry.'
}

export function Recovery() {
  const [email,setEmail]=useState('')
  const [sent,setSent]=useState(false)
  const [busy,setBusy]=useState(false)
  const [notice,setNotice]=useState('')
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form=event.currentTarget
    setBusy(true)
    try {
      const data=Object.fromEntries(new FormData(form))
      const result=await apiRequest<{message:string}>(sent?'/auth/reset-password':'/auth/forgot-password',
        {method:'POST',body:JSON.stringify({...data,email})},{refreshOnUnauthorized:false})
      setNotice(result.message)
      if(sent) { form.reset(); setEmail('') }
      setSent(!sent)
    } catch(error) { setNotice(message(error)) } finally { setBusy(false) }
  }
  return <details><summary>Forgot password?</summary>
    <form className="module-stack" onSubmit={submit}>
      <label className="field">Account email<input type="email" required readOnly={sent} value={email} onChange={e=>setEmail(e.target.value)}/></label>
      {sent && <><label className="field">Reset code<input name="otp" autoComplete="one-time-code" required pattern="[0-9]{6}"/></label>
        <label className="field">New password<input name="password" type="password" autoComplete="new-password" minLength={8} maxLength={128} required/></label>
        <button type="button" disabled={busy} onClick={()=>{setSent(false);setNotice('')}}>Request another code</button></>}
      <button className="primary-button" disabled={busy}>{sent?'Reset password':'Send reset code'}</button>
      <p role="status">{notice}</p>
    </form></details>
}

type Summary={id:string;name:string;flags:number;clearance:string;note:string|null;sentiment:Record<string,number>|null}
type Reviewer={id:string;email:string;note:string|null}

export function ProfileTools({user,update}:{user:UserProfile;update:(user:UserProfile)=>void}) {
  const [items,setItems]=useState<Summary[]>()
  const [notice,setNotice]=useState('')
  return <div className="module-stack">
    <form onSubmit={async e=>{
      e.preventDefault()
      try {
        update(await apiRequest<UserProfile>('/auth/me',{method:'PATCH',body:JSON.stringify(Object.fromEntries(new FormData(e.currentTarget)))}))
        setNotice('Profile saved.')
      } catch(error){setNotice(message(error))}
    }}>
      <label className="field">Display name<input name="full_name" required minLength={2} maxLength={255} defaultValue={user.full_name}/></label>
      <button className="secondary-button">Save profile</button>
    </form>
    <button className="secondary-button" onClick={async()=>{
      try { setItems(await apiRequest<Summary[]>('/shared-summaries')); setNotice('') }
      catch(error){ setNotice(message(error)) }
    }}>View summaries shared with me</button>
    {items?.length===0 && <p>No shared summaries.</p>}
    {items?.map(item=><form key={item.id} onSubmit={async e=>{
      e.preventDefault()
      try { await apiRequest('/shared-summaries/'+item.id,{method:'PUT',body:JSON.stringify(Object.fromEntries(new FormData(e.currentTarget)))})
        setNotice('Note saved for '+item.name)
      } catch(error){setNotice(message(error))}
    }}>
      <h3>{item.name}</h3><p>{item.clearance} · {item.flags} open flags</p>
      <p>{item.sentiment?Object.entries(item.sentiment).map(([label,value])=>label+' '+value).join(' · '):'No audience analysis'}</p>
      <label className="field">Note to project owner<textarea name="note" maxLength={1000} defaultValue={item.note??''}/></label>
      <button className="secondary-button">Save review note</button>
    </form>)}
    <p role="status">{notice}</p>
  </div>
}

export function ShareSummary({id}:{id:string}) {
  const [items,setItems]=useState<Reviewer[]>([])
  const [notice,setNotice]=useState('')
  const path='/projects/'+id+'/shares'
  async function refresh(recipient?:string,email?:FormDataEntryValue|null) {
    try {
      if(recipient) await apiRequest(path+'/'+recipient,{method:'DELETE'})
      if(email) await apiRequest(path,{method:'POST',body:JSON.stringify({email})})
      setItems(await apiRequest<Reviewer[]>(path))
      setNotice(email?'Shared. Reviewers can open the summary from their profile.':recipient?'Access revoked.':'')
    } catch(error){setNotice(message(error))}
  }
  return <details className="panel-card" onToggle={e=>{if(e.currentTarget.open) void refresh()}}>
    <summary>Share project summary</summary>
    <p>Verified reviewers see the name, clearance, flag count and sentiment. Revoking access removes their note.</p>
    <form className="button-row" onSubmit={e=>{e.preventDefault();void refresh(undefined,new FormData(e.currentTarget).get('email'))}}>
      <label className="field">Reviewer email<input name="email" type="email" required/></label>
      <button className="secondary-button">Share summary</button>
    </form>
    {items.map(item=><p key={item.id}>{item.email} · {item.note||'No note yet'} <button onClick={()=>void refresh(item.id)}>Revoke access</button></p>)}
    <p role="status">{notice}</p>
  </details>
}

export function Usage({provider:p}:{provider:ProviderStatusSnapshot}) {
  const [rate,setRate]=useState('')
  return <div className="chart-box"><strong>{p.name} · {p.cost_tier}</strong>
    <p>Today · {p.requests_today} requests · {p.remaining_requests_estimate??'Unknown'} remaining · {p.tokens_today} tokens · {p.audio_seconds_today}s audio · {p.neurons_today} neurons</p>
    <label className="field">Blended USD per million tokens<input type="number" min="0" step="any" value={rate} onChange={e=>setRate(e.target.value)}/></label>
    <output>{rate!=='' && Number(rate)>=0?'Estimated token cost $'+(Number(rate)*p.tokens_today/1000000).toFixed(5):'Enter a rate to estimate token cost'}</output>
  </div>
}
