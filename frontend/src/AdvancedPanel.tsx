import { useCallback, useEffect, useRef, useState } from 'react'
import type { Dispatch, FormEvent, SetStateAction } from 'react'
import ReactMarkdown from 'react-markdown'
import { readPreference, savePreference } from './preferences'

import type { Task } from './hud-data'
type Weather = {place:string;temperature:number;humidity:number;wind:number;condition:string;time:string;source:string}
type DocumentResult = {reply:string;truncated:boolean;pages_read:number}
type Props = {
  token:string; tab:string; onExpired:()=>void;refreshKey?:number;userId:string;proactive:boolean
  taskSnapshot: Task[] | null; setTaskSnapshot: Dispatch<SetStateAction<Task[] | null>>
}
import { API } from './api-base'

function localDateInput(date: Date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

function reminderDate(value: string) {
  if (!value) return null
  const date = new Date(value)
  if (!Number.isFinite(date.getTime()) || localDateInput(date) !== value) {
    throw new Error('Choose a valid date and time on this device.')
  }
  return date.toISOString()
}

function reminderKey(task: Task) {
  return `${task.id}:${task.due_at}`
}

export function Markdown({text}:{text:string}) {
  return <div className="markdown"><ReactMarkdown skipHtml disallowedElements={['img']} components={{a:({href,children})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>}}>{text}</ReactMarkdown></div>
}

export default function AdvancedPanel({token,tab,onExpired,refreshKey,userId,proactive,taskSnapshot,setTaskSnapshot}:Props) {
  const tasks = taskSnapshot ?? []
  const [title,setTitle] = useState('')
  const [due,setDue] = useState('')
  const [editing, setEditing] = useState<{ id: number; due: string } | null>(null)
  const [city,setCity] = useState('')
  const [weather,setWeather] = useState<Weather|null>(null)
  const [file,setFile] = useState<File|null>(null)
  const [question,setQuestion] = useState('Summarize this document and list key points.')
  const [result,setResult] = useState<DocumentResult|null>(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [now, setNow] = useState(Date.now)
  const [notifications, setNotifications] = useState<NotificationPermission>(() =>
    typeof Notification === 'undefined' ? 'denied' : Notification.permission)
  const dismissedKey = `jarvis:${userId}:dismissed-reminders`
  const [dismissed, setDismissed] = useState<string[]>(() => {
    const saved = readPreference<unknown>(dismissedKey, [])
    return Array.isArray(saved) ? saved.filter((value): value is string => typeof value === 'string') : []
  })
  const announced = useRef(new Set<string>())
  const taskRevision = useRef(0)
  const operation = useRef<AbortController|null>(null)
  const call = useCallback(async (path:string,init:RequestInit={},signal?:AbortSignal) => {
    const headers=new Headers(init.headers); headers.set('Authorization',`Bearer ${token}`)
    const r=await fetch(API+path,{...init,headers,signal:signal ? AbortSignal.any([signal,AbortSignal.timeout(90000)]) : AbortSignal.timeout(90000)})
    if(r.status===401 && !signal?.aborted) onExpired()
    const data=await r.json().catch(()=>null)
    if(!r.ok) throw new Error(typeof data?.detail==='string'?data.detail:`HTTP ${r.status}`)
    return data
  }, [token, onExpired])
  const refresh = useCallback(async (signal?:AbortSignal) => {
    const revision = taskRevision.current
    const data=await call('/tasks',{},signal)
    if(!Array.isArray(data?.tasks)) throw new Error('Invalid task response.')
    if(!signal?.aborted && revision === taskRevision.current)setTaskSnapshot(data.tasks)
  }, [call,setTaskSnapshot])
  useEffect(()=>{
    const c=new AbortController()
    const timer=window.setTimeout(()=>{
      void refresh(c.signal).catch(e=>{if(!c.signal.aborted)setError(e instanceof Error?e.message:'Unable to load tasks.')})
    },0)
    return ()=>{window.clearTimeout(timer);c.abort()}
  },[refresh,refreshKey])
  useEffect(()=>()=>{operation.current?.abort()},[token])
  useEffect(() => {
    const update = () => setNow(Date.now())
    const timer = window.setInterval(update, 5000)
    document.addEventListener('visibilitychange', update)
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', update) }
  }, [])
  const reminders = tasks.filter(task => !task.completed && task.due_at && Date.parse(task.due_at) <= now && !dismissed.includes(reminderKey(task)))

  useEffect(() => {
    if (!proactive || notifications !== 'granted' || typeof Notification === 'undefined') return
    const due = (taskSnapshot ?? []).filter(task => !task.completed && task.due_at && Date.parse(task.due_at) <= now)
    const keys = due.map(reminderKey).filter(key => !dismissed.includes(key) && !announced.current.has(key))
    if (!keys.length) return
    try {
      new Notification('JARVIS reminder', { body: 'Open the JARVIS dashboard to review your due reminders.' })
      keys.forEach(key => announced.current.add(key))
    } catch {
      // Some browsers only allow notifications from a service worker.
    }
  }, [dismissed, notifications, now, proactive, taskSnapshot])

  useEffect(() => { savePreference(dismissedKey, dismissed) }, [dismissedKey, dismissed])

  function dismiss(task: Task) {
    const key = reminderKey(task)
    setDismissed(previous => [...previous.filter(value => value !== key), key].slice(-400))
  }

  async function enableNotifications() {
    if (typeof Notification === 'undefined') return
    try {
      setNotifications(await Notification.requestPermission())
    } catch {
      setError('Desktop notifications are unavailable in this browser.')
    }
  }
  async function run(work:(signal:AbortSignal)=>Promise<void>){
    if(operation.current) return
    const c=new AbortController();operation.current=c;setBusy(true);setError('')
    try{await work(c.signal)}catch(e){if(!c.signal.aborted)setError(e instanceof Error?e.message:'Request failed.')}
    finally{if(operation.current===c){operation.current=null;setBusy(false)}}
  }
  function add(e:FormEvent){e.preventDefault();if(!title.trim())return;void run(async signal=>{
    const due_at=reminderDate(due)
    const task=await call('/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:title.trim(),due_at})},signal)
    if(!signal.aborted){taskRevision.current++;setTaskSnapshot(old=>[task,...(old ?? []).filter(item=>item.id!==task.id)]);setTitle('');setDue('')}
  })}
  function reschedule(e: FormEvent) {
    e.preventDefault()
    if (!editing) return
    void run(async signal => {
      const updated: Task = await call(`/tasks/${editing.id}/schedule`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ due_at: reminderDate(editing.due) }),
      }, signal)
      if (signal.aborted) return
      taskRevision.current++
      setTaskSnapshot(old => old?.map(task => task.id === updated.id ? updated : task) ?? null)
      setEditing(null)
    })
  }
  function change(t:Task,remove=false){
    if(remove&&!window.confirm('Delete this task?'))return
    void run(async signal=>{
      const updated=await call(`/tasks/${t.id}`,remove?{method:'DELETE'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({completed:!t.completed})},signal)
      if (!signal.aborted) {
        taskRevision.current++
        setTaskSnapshot(old => !old ? null : remove ? old.filter(task=>task.id!==t.id) : old.map(task=>task.id===t.id?updated:task))
        if (remove) setEditing(old => old?.id === t.id ? null : old)
        if (remove || t.completed) {
          announced.current.delete(reminderKey(t))
          setDismissed(previous => previous.filter(key => !key.startsWith(`${t.id}:`)))
        }
      }
    })
  }
  function getWeather(e:FormEvent){e.preventDefault();if(!city.trim())return;void run(async signal=>{setWeather(null);const data=await call('/weather?city='+encodeURIComponent(city.trim()),{},signal);if(!signal.aborted)setWeather(data)})}
  function analyze(e:FormEvent){e.preventDefault();if(!file)return
    if(file.size>2*1024*1024||!file.size||! /\.(pdf|txt)$/i.test(file.name)){setError('Choose a nonempty PDF or TXT file up to 2 MiB.');return}
    if(!window.confirm('Send the extracted document text and your question to Groq for analysis? Do not send confidential documents.'))return
    void run(async signal=>{setResult(null);const bytes=new Uint8Array(await file.arrayBuffer());let raw='';for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const data=await call('/documents/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:file.name,data:btoa(raw),question})},signal);if(!signal.aborted)setResult(data)
    })
  }
  return <div className="advanced-panel">
    {proactive && reminders.length > 0 && <div className="reminder-banner" role="status">
      <strong>Reminder due</strong>
      {reminders.map(task => <div key={task.id}>{task.title} <button type="button" onClick={() => dismiss(task)}>Dismiss</button></div>)}
    </div>}
    {tab === 'tasks' && <section>
      <h3>MISSION PLANNER</h3>
      <p className="helper">Schedules are saved to Neon. Alerts appear while signed in. Overdue reminders are available after sign-in.</p>
      <form onSubmit={add} className="stack">
        <label>Task<input value={title} maxLength={200} onChange={e=>setTitle(e.target.value)} required placeholder="Finish my project"/></label>
        <label>Reminder (optional)<input type="datetime-local" value={due} onChange={e=>setDue(e.target.value)}/></label>
        <button disabled={busy||!title.trim()}>Add task</button>
      </form>
      <button type="button" disabled={busy} onClick={()=>void run(refresh)}>Refresh tasks</button>
      {notifications === 'default' && proactive && <button type="button" onClick={() => void enableNotifications()}>Enable desktop notifications</button>}
      <div className="task-list">{tasks.map(task => <div className="task" key={task.id}>
        <label><input type="checkbox" checked={task.completed} disabled={busy} onChange={()=>change(task)}/><span className={task.completed?'completed':''}>{task.title}</span></label>
        {task.due_at && <small>{new Date(task.due_at).toLocaleString()}</small>}
        <button type="button" disabled={busy} onClick={() => setEditing({ id: task.id, due: task.due_at ? localDateInput(new Date(task.due_at)) : '' })}>Edit reminder</button>
        <button type="button" className="danger" disabled={busy} onClick={()=>change(task,true)}>Delete</button>
        {editing?.id === task.id && <form className="stack" onSubmit={reschedule}>
          <label>Reminder date<input type="datetime-local" value={editing.due} onChange={event => setEditing({ id: task.id, due: event.target.value })}/></label>
          <small>Clear the date to remove the reminder.</small>
          <button disabled={busy}>Save reminder</button>
          <button type="button" disabled={busy} onClick={() => setEditing(null)}>Cancel</button>
        </form>}
      </div>)}{!tasks.length && <p className="helper">{taskSnapshot?'No tasks yet.':'Tasks not loaded.'}</p>}</div>
    </section>}
    {tab==='weather'&&<section><h3>WEATHER INTELLIGENCE</h3><form onSubmit={getWeather} className="stack"><label>City<input value={city} onChange={e=>setCity(e.target.value)} placeholder="Jaipur" maxLength={100} required/></label><button disabled={busy}>Get weather</button></form>{weather&&<div className="weather-card"><small>{weather.place}</small><strong>{weather.temperature}°C</strong><p>{weather.condition}</p><p>Humidity {weather.humidity}% · Wind {weather.wind} km/h</p><small>{weather.time.replace('T',' ')} local · Open-Meteo</small></div>}<p className="helper">Uses the first matching city and model-based current conditions. <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a> (non-commercial).</p></section>}
    {tab==='files'&&<section><h3>DOCUMENT INTELLIGENCE</h3><p className="helper">PDF / UTF-8 TXT, up to 2 MiB, first 25 pages / 18,000 characters. No OCR. Files and analysis are not saved in JARVIS history.</p><form onSubmit={analyze} className="stack"><label>Document<input type="file" accept=".pdf,.txt" onChange={e=>{setFile(e.target.files?.[0]||null);setResult(null)}} disabled={busy}/></label><label>Question<textarea value={question} onChange={e=>setQuestion(e.target.value)} maxLength={1000} required rows={3}/></label><button disabled={busy||!file||!question.trim()}>Analyze document</button></form>{result&&<div className="doc-result"><small>{result.pages_read?`${result.pages_read} page(s) inspected · `:''}{result.truncated?'Excerpt only (truncated)':'Extracted text'}</small><Markdown text={result.reply}/></div>}</section>}
    {busy&&<p role="status" className="helper">Working…</p>}{error&&<p role="alert" className="error-note">{error}</p>}
  </div>
}
