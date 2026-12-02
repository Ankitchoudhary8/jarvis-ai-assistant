import { useEffect, useRef, useState } from 'react'
import {
  Activity, ArrowDownRight, ArrowUpRight, Battery, BatteryCharging, CalendarClock,
  Check, ChevronRight, CircleAlert, Clock, Copy, Cpu, Headphones, Maximize, Minimize, Radio, RefreshCw, X,
} from 'lucide-react'
import type { ActivityEntry, SystemMetrics, Task } from './hud-data'
import { modules } from './hud-modules'
import type { ModuleId } from './hud-modules'

export function HudBrand() {
  return <div className="hud-brand">
    <span className="brand-mark" aria-hidden="true"><i /><b /></span>
    <div><span className="brand-title">J.A.R.V.I.S.</span><span className="brand-subtitle">PERSONAL AI SYSTEM</span></div>
  </div>
}

export function PresentationControl() {
  const [active, setActive] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const update = () => setActive(Boolean(document.fullscreenElement))
    document.addEventListener('fullscreenchange', update)
    return () => document.removeEventListener('fullscreenchange', update)
  }, [])
  async function toggle() {
    try {
      setError('')
      if (document.fullscreenElement) await document.exitFullscreen()
      else await document.documentElement.requestFullscreen()
    } catch { setError('Fullscreen is unavailable in this browser window.') }
  }
  return <div className="presentation-control">
    <button type="button" className="hud-top-button" onClick={() => void toggle()} aria-pressed={active} aria-label={active ? 'Exit fullscreen presentation' : 'Fullscreen presentation'}>
      {active ? <Minimize size={16} /> : <Maximize size={16} />}<span>{active ? 'Exit fullscreen' : 'Presentation'}</span>
    </button>
    {error && <span className="presentation-error" role="status">{error}</span>}
  </div>
}

function Metric({label, value}: {label: string; value: number | null}) {
  return <div className="metric-row">
    <div><span>{label}</span><strong>{value === null ? '—' : `${value.toFixed(1)}%`}</strong></div>
    <div className="metric-track" aria-hidden="true"><i style={{width: `${value ?? 0}%`}} /></div>
  </div>
}

function shortTime(date: Date) {
  return new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(date)
}

function reminderDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date(value))
}

export function ActivityRows({entries, count = 4}: {entries: ActivityEntry[]; count?: number}) {
  if (!entries.length) return <p className="hud-empty">No activity in this session yet.</p>
  return <ul className="activity-rows">{entries.slice(0, count).map(entry => <li key={entry.id}>
    <span className="activity-icon" data-outcome={entry.outcome}>
      {entry.outcome === 'completed' ? <Check size={13}/> : entry.outcome === 'cancelled' ? <X size={13}/> : <CircleAlert size={13}/>}
    </span>
    <span className="activity-copy"><strong>{entry.title}</strong><small>{entry.detail}</small></span>
    <time dateTime={entry.time.toISOString()}>{shortTime(entry.time)}</time>
  </li>)}</ul>
}

export function Telemetry({metrics, metricsError, refreshing, onRefresh, online, model, configured, aiConnected, tasks, entries, now, proactive, openTasks}: {
  metrics: SystemMetrics | null; metricsError: string; refreshing: boolean; onRefresh: () => void
  online: boolean | null; model: string; configured: boolean | null; aiConnected: boolean
  tasks: Task[] | null; entries: ActivityEntry[]; now: Date; proactive: boolean; openTasks: () => void
}) {
  const upcoming = (tasks ?? []).flatMap(task => {
    const due = task.due_at
    const timestamp = due ? Date.parse(due) : NaN
    return !task.completed && due && timestamp > now.getTime() ? [{task, due, timestamp}] : []
  }).sort((first, second) => first.timestamp - second.timestamp).slice(0, 2)
  return <aside className="hud-telemetry" aria-label="System telemetry">
    <section className="hud-panel telemetry-panel">
      <div className="panel-heading"><span className="panel-heading-icon"><Activity size={16}/></span><h2>System telemetry</h2>
        <button className="hud-icon-button telemetry-refresh" title="Refresh system sensors" aria-label="Refresh system sensors" onClick={onRefresh} disabled={refreshing}><RefreshCw size={14}/></button>
      </div>
      <Metric label="CPU usage" value={metrics?.cpu ?? null} />
      <Metric label="RAM usage" value={metrics?.ram ?? null} />
      <div className="telemetry-battery">{metrics?.charging ? <BatteryCharging size={17}/> : <Battery size={17}/>}
        <span>Battery</span><strong>{metrics?.battery == null ? (metrics ? 'Not reported' : '—') : `${metrics.battery.toFixed(0)}%${metrics.charging ? ' · Plugged in' : ''}`}</strong>
      </div>
      {metricsError && <p className="telemetry-note">{metricsError}</p>}
      <div className="telemetry-links">
        <div><Radio size={15}/><span>Backend</span><strong data-link={online === true}>{online === null ? 'Checking' : online ? 'Connected' : 'Offline'}</strong></div>
        <div><Cpu size={15}/><span>Groq AI</span><strong data-link={online === true && aiConnected}>{!online ? 'Unavailable' : aiConnected ? 'Responding' : configured ? 'Configured' : 'Unverified'}</strong></div>
        {model && online && <small title={model}>{model}</small>}
      </div>
    </section>
    {proactive && <section className="hud-panel telemetry-panel reminders-preview">
      <div className="panel-heading"><span className="panel-heading-icon"><CalendarClock size={16}/></span><h2>Upcoming reminders</h2><button className="hud-icon-button" onClick={openTasks} title="Open reminders" aria-label="Open reminders"><ArrowUpRight size={16}/></button></div>
      {upcoming.length ? <ul>{upcoming.map(({task, due}) => <li key={task.id}><strong>{task.title}</strong><time dateTime={due}>{reminderDate(due)}</time></li>)}</ul> : <p className="hud-empty">{tasks === null ? 'Waiting for reminders' : 'No upcoming reminders'}</p>}
    </section>}
    <section className="hud-panel telemetry-panel recent-preview">
      <div className="panel-heading"><span className="panel-heading-icon"><Clock size={16}/></span><h2>Recent activity</h2></div>
      <ActivityRows entries={entries} count={2}/>
    </section>
  </aside>
}

export function TaskHistory({tasks, entries}: {tasks: Task[] | null; entries: ActivityEntry[]}) {
  const completed = (tasks ?? []).filter(task => task.completed).slice(0, 3)
  return <section className="hud-panel execution-panel" aria-label="Task execution history">
    <div className="panel-heading"><span className="panel-heading-icon"><Activity size={17}/></span><h2>Execution history</h2></div>
    <ActivityRows entries={entries} />
    {completed.length > 0 && <div className="completed-tasks"><h3>Completed tasks</h3><ul>{completed.map(task => <li key={task.id}><Check size={14}/> {task.title}</li>)}</ul></div>}
  </section>
}

export function QuickCommands({commands, disabled, onRun}: {commands: string[]; disabled: boolean; onRun: (command: string) => void}) {
  return <div className="quick-commands">{commands.map(command => <button type="button" key={command} disabled={disabled} onClick={() => onRun(command)}><span>{command}</span><ArrowDownRight size={14}/></button>)}</div>
}

function VoiceHandoff({command, detail}: {command: string; detail: string}) {
  const [copyState, setCopyState] = useState('')
  async function copy() {
    try { await navigator.clipboard.writeText(command); setCopyState('Command copied.') }
    catch { setCopyState('Clipboard unavailable. Select the command to copy it.') }
  }
  return <div className="voice-handoff">
    <Headphones size={23} aria-hidden="true" />
    <div><h3>Windows voice console</h3><p>{detail} Start it with <code>.\Start-Jarvis.cmd -Demo</code>.</p>
      <div className="copy-command"><code>{command}</code><button type="button" className="hud-icon-button" aria-label="Copy voice command" onClick={() => void copy()}><Copy size={15}/></button></div>
      {copyState && <p className="hud-helper" role="status">{copyState}</p>}
    </div>
  </div>
}

function LocalPlayer() {
  const objectUrl = useRef('')
  const [track, setTrack] = useState<{url: string; name: string} | null>(null)
  const [error, setError] = useState('')
  useEffect(() => () => { if (objectUrl.current) URL.revokeObjectURL(objectUrl.current) }, [])
  function select(file?: File) {
    if (!file) return
    if (objectUrl.current) URL.revokeObjectURL(objectUrl.current)
    objectUrl.current = URL.createObjectURL(file)
    setTrack({ url: objectUrl.current, name: file.name })
    setError('')
  }
  return <div className="local-player">
    <label>Play a local audio file<input type="file" accept="audio/*,.wav,.mp3,.m4a,.ogg,.flac" onChange={event => select(event.target.files?.[0])}/></label>
    {track && <><p>{track.name}</p><audio key={track.url} controls preload="metadata" src={track.url} aria-label="Local audio player" onError={() => setError('This audio file could not be played in the browser.')}/></>}
    {error && <p className="hud-helper" role="alert">{error}</p>}
  </div>
}

export function NativeModule({tab, disabled, run}: {tab: ModuleId; disabled: boolean; run: (command: string) => void}) {
  const [query, setQuery] = useState('')
  if (tab === 'vision') return <VoiceHandoff command="Describe my screen" detail="Native Groq Qwen 3.8 27B screen analysis runs here. Your voice confirmation is required before sending a screen image." />
  if (tab === 'desktop') return <>
    <p className="hud-helper">Windows app launches ask for your approval. System readings are available immediately.</p>
    <QuickCommands commands={['Open Calculator', 'Open Notepad', 'Open VS Code', 'Check system status', 'Show commands']} disabled={disabled} onRun={run}/>
    <VoiceHandoff command="Where is my mouse?" detail="For foreground keyboard and mouse actions, use the Windows voice console with desktop controls enabled."/>
  </>
  if (tab === 'files') return <>
    <QuickCommands commands={['Open Downloads', 'Open Documents']} disabled={disabled} onRun={run}/>
    <VoiceHandoff command="Create a folder named JARVIS Demo in Downloads" detail="Create files and folders through the Windows voice console. JARVIS asks before creating anything."/>
  </>
  if (tab === 'browser') return <>
    <p className="hud-helper">Open a supported site or send a search to your Windows browser after approval.</p>
    <QuickCommands commands={['Open Google', 'Open YouTube', 'Open GitHub']} disabled={disabled} onRun={run}/>
    <form className="module-search" onSubmit={event => { event.preventDefault(); if (query.trim()) run(`Search Google for ${query.trim()}`) }}>
      <input aria-label="Google search phrase" placeholder="Search Google…" maxLength={250} value={query} onChange={event => setQuery(event.target.value)} />
      <button type="submit" disabled={disabled || !query.trim()}>Search</button>
    </form>
    <VoiceHandoff command="Open new tab" detail="Foreground browser shortcuts run through the Windows voice console."/>
  </>
  if (tab === 'media') return <>
    <QuickCommands commands={['Open Spotify', 'Open YouTube']} disabled={disabled} onRun={run}/>
    <LocalPlayer />
    <VoiceHandoff command="Toggle playback" detail="Windows media keys and local media search run through the voice console."/>
  </>
  return null
}

export function Sidebar({tab, open}: {tab: ModuleId; open: (id: ModuleId) => void}) {
  return <nav className="hud-navigation" aria-label="Assistant modules">
    {modules.map(({id,label,icon: Icon}) => <button key={id} type="button" aria-current={tab === id ? 'page' : undefined} onClick={() => open(id)}>
      <Icon size={17}/><span>{label}</span>{tab === id && <ChevronRight className="nav-chevron" size={14}/>}</button>)}
  </nav>
}
