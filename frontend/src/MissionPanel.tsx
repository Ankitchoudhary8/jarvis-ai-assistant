import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Markdown } from './AdvancedPanel'
import './Mission.css'
import { API } from './api-base'

type Mode = 'copilot'|'autonomous'
type Step = {tool:string;arg:string;status:string;result:string;attempts:number;step_token:string}
type Mission = {id:string;goal:string;mode:Mode;live_enabled:boolean;steps:Step[];state:string;running:boolean}
type Props = {token:string; liveEnabled:boolean; city:string; prefill:{text:string;seq:number}; onExpired:()=>void; onBusy:(busy:boolean)=>void; onTaskAdded:()=>void; stopRef:{current:(()=>void)|null}; blocked:boolean}
const writes = new Set(['open_app','open_site','open_folder','add_task'])
const active = (m:Mission) => ['ready','active'].includes(m.state)
const labels:Record<string,string>={research:'Research web',news:'Find news',weather:'Check weather',world_time:'World time',health:'Health information',system_status:'System status',list_tasks:'Read tasks',open_app:'Open app',open_site:'Open website',open_folder:'Open folder',add_task:'Create task',draft:'Prepare draft'}
export default function MissionPanel({token,liveEnabled,city,prefill,onExpired,onBusy,onTaskAdded,stopRef,blocked}:Props){
  const [goal,setGoal]=useState(''),[mode,setMode]=useState<Mode>('copilot'),[mission,setMission]=useState<Mission|null>(null),[busy,setBusy]=useState(false),[notice,setNotice]=useState('')
  const current=useRef<Mission|null>(null),running=useRef(false),stopped=useRef(false),mounted=useRef(true),generation=useRef(0)
  function update(m:Mission){current.current=m;if(mounted.current)setMission(m)}
  function working(value:boolean){running.current=value;if(mounted.current){setBusy(value);onBusy(value)}}
  const call=useCallback(async (path:string,body?:unknown,method='POST')=>{
    const r=await fetch(API+path,{method,headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json','X-Jarvis-Confirm':'yes'},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(125000)})
    if(r.status===401&&mounted.current)onExpired()
    const data=await r.json().catch(()=>null)
    if(!r.ok)throw new Error(typeof data?.detail==='string'?data.detail:`HTTP ${r.status}`)
    return data
  },[token,onExpired])
  async function cancel(){
    stopped.current=true;generation.current++
    const m=current.current
    if(!m){setNotice('Planning stopped locally. No action was started.');return}
    try{const next=await call(`/agent/${m.id}/cancel`);if(mounted.current&&current.current?.id===m.id){update(next);setNotice('Mission stopped. Any already-started action may still finish; check its result.')}}catch{if(mounted.current)setNotice('Stop requested locally; server cancellation not confirmed. No additional steps will be submitted.')}
  }
  const unmount=useEffectEvent(()=>{
    mounted.current=false
    stopped.current=true
    generation.current++
    onBusy(false)
    const m=current.current
    if(m&&active(m))void call(`/agent/${m.id}/cancel`).catch(()=>{})
  })
  useEffect(()=>{mounted.current=true;return ()=>unmount()},[])
  useEffect(()=>{stopRef.current=()=>{void cancel()};return()=>{stopRef.current=null}})
  useEffect(()=>{if(prefill.seq&&!running.current){if(!current.current)setGoal(prefill.text);else setNotice('Clear the previous mission before creating a new one.')}},[prefill])
  async function plan(e:FormEvent){
    e.preventDefault();if(running.current||current.current||blocked||!goal.trim())return
    stopped.current=false;const gen=++generation.current;working(true);setNotice('Planning with Groq. No tools will run yet.')
    try{const m=await call('/agent/plan',{goal:goal.trim(),mode,live_enabled:liveEnabled,city});if(stopped.current||gen!==generation.current||!mounted.current){await call(`/agent/${m.id}/cancel`).catch(()=>{});await call(`/agent/${m.id}`,undefined,'DELETE').catch(()=>{});return}update(m);setNotice('Review every step. Nothing has executed.')}
    catch(e){if(mounted.current&&gen===generation.current)setNotice(e instanceof Error?e.message:'Planning failed.')}
    finally{working(false)}
  }
  async function run(){
    let m=current.current;if(!m||running.current||blocked||!active(m)||m.running)return
    if(m.live_enabled&&!liveEnabled){setNotice('Live lookup permission is off. Enable it again or clear and create a local-only mission.');return}
    stopped.current=false;const gen=++generation.current;working(true);setNotice('Running approved mission steps…')
    try{
      while(active(m)&&!stopped.current&&gen===generation.current&&mounted.current){
        const index=m.steps.findIndex(s=>s.status==='pending');if(index<0)break
        const step=m.steps[index];const approval=m.mode==='copilot'||writes.has(step.tool)
        if(approval&&!window.confirm(`Approve step ${index+1}: ${labels[step.tool]||step.tool}\n\n${step.arg||'(no argument)'}\n\nThis authorizes only this step.`)){setNotice('Step not approved. Mission paused.');break}
        if(stopped.current||gen!==generation.current)break
        const next:Mission=await call(`/agent/${m.id}/step`,{index,step_token:step.step_token,approved:approval})
        if(!mounted.current||current.current?.id!==m.id)break
        m=next;update(m)
        if(step.tool==='add_task'&&m.steps[index].status==='done')onTaskAdded()
        if(m.state==='blocked'){setNotice('A step failed. Remaining steps were not run. Review the result and create a revised mission.');break}
        if(m.state==='complete'){setNotice('Mission complete. Review the results below.');break}
        if(m.state==='cancelled'||stopped.current){setNotice('Mission stopped. Review any completed action.');break}
        if(m.mode==='copilot'){setNotice('Step complete. Approve the next step when ready.');break}
      }
    }catch(e){if(mounted.current){setNotice((e instanceof Error?e.message:'Step request failed.')+' Refresh status before continuing; do not repeat an uncertain action.');try{const s=await call(`/agent/${m.id}`,undefined,'GET');if(current.current?.id===m.id)update(s)}catch{/* The original request error is already displayed. */}}}
    finally{working(false)}
  }
  async function refresh(){const m=current.current;if(!m||running.current)return;working(true);try{update(await call(`/agent/${m.id}`,undefined,'GET'));setNotice('Mission status refreshed.')}catch(e){setNotice(e instanceof Error?e.message:'Status unavailable.')}finally{working(false)}}
  async function clear(){const m=current.current;if(!m||running.current||m.running)return;working(true);try{await call(`/agent/${m.id}`,undefined,'DELETE');current.current=null;setMission(null);setNotice('Mission cleared. Existing tasks and memories are unchanged.')}catch(e){setNotice(e instanceof Error?e.message:'Unable to clear mission.')}finally{working(false)}}
  function report(){if(!mission)return;const text=`JARVIS V8 mission\n${mission.goal}\nState: ${mission.state}\n\n`+mission.steps.map((s,i)=>`${i+1}. ${labels[s.tool]}: ${s.arg}\n${s.status} (${s.attempts} attempts)\n${s.result}`).join('\n\n');const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='jarvis-mission-report.txt';a.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000)}
  return <section className="mission-panel advanced-panel" aria-label="Mission Center"><h3>MISSION CENTER · V8</h3><p className="helper">Plan a goal, review the tools, then run. Groq receives your goal; public lookups use existing providers only if enabled. No secrets or private medical details. Missions are temporary (15 minutes of inactivity).</p>
    {!mission?<form className="stack" onSubmit={plan}><label>Mission goal<textarea rows={4} maxLength={1500} value={goal} onChange={e=>setGoal(e.target.value)} placeholder="Research Python interview topics, prepare a draft and open VS Code." disabled={busy}/></label><label>Autonomy<select className="voice-select" value={mode} onChange={e=>setMode(e.target.value as Mode)} disabled={busy}><option value="copilot">Copilot · approve each step</option><option value="autonomous">Autonomous · read-only steps run automatically</option></select></label><p className="helper">Live lookups: {liveEnabled?'Enabled':'Off — enable in Settings for web, news, weather and health.'} All app launches and task creation require approval.</p><button disabled={busy||blocked||!goal.trim()} type="submit">{busy?'Planning…':'Create mission plan'}</button></form>:<><div className="mission-summary"><strong>{mission.state.toUpperCase()}</strong><p>{mission.goal}</p><small>{mission.steps.filter(s=>s.status==='done').length}/{mission.steps.length} steps complete · {mission.mode}</small></div><ol className="mission-steps">{mission.steps.map((s,i)=><li key={s.step_token}><strong>{i+1}. {labels[s.tool]||s.tool}</strong><small>{s.arg}</small><span className={'mission-state '+s.status}>{s.status.toUpperCase()}{writes.has(s.tool)?' · approval required':''}{s.attempts>1?` · ${s.attempts} attempts`:''}</span>{s.result&&<div className="mission-result">{['research','news','weather','world_time','health'].includes(s.tool)?<Markdown text={s.result}/>:<pre>{s.result}</pre>}</div>}</li>)}</ol><div className="mission-actions"><button type="button" onClick={()=>void run()} disabled={busy||blocked||mission.running||!active(mission)}>{mission.mode==='copilot'?'Run next step':'Run / resume mission'}</button><button type="button" className="danger" onClick={()=>void cancel()} disabled={!active(mission)}>Stop mission</button><button type="button" onClick={()=>void refresh()} disabled={busy}>Refresh status</button><button type="button" onClick={report}>Download report</button><button type="button" onClick={()=>void clear()} disabled={busy||mission.running}>Clear mission</button></div></>}
    {busy&&!mission&&<button type="button" className="danger" onClick={()=>void cancel()}>Cancel planning</button>}
    {notice&&<p role="status" className="mission-notice">{notice}</p>}<p className="helper">Stop prevents further steps, not actions already started. Reports are downloaded only when you click Download report.</p>
  </section>
}
