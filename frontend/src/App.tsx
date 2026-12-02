import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowRight, Camera, ChevronRight, Command, LockKeyhole, LogOut, MessageSquare, Mic, MicOff, Radio, RotateCcw, Send, Square, Volume2, VolumeX, Zap } from 'lucide-react'
import './Hud.css'
import AdvancedPanel, { Markdown } from './AdvancedPanel'
import MissionPanel from './MissionPanel'
import { readPreference, savePreference } from './preferences'
import { HudBrand, NativeModule, PresentationControl, QuickCommands, Sidebar, TaskHistory, Telemetry } from './Hud'
import { modules } from './hud-modules'
import type { ModuleId } from './hud-modules'
import { MicrophoneWaveform, Reactor } from './Reactor'
import { greetingFor, readChatStream, readSystemMetrics } from './hud-data'
import type { ActivityEntry, SystemMetrics, Task } from './hud-data'
import AmbientPanel from './AmbientPanel'
import { useAmbient } from './ambient-client'
import { backgroundVoiceView } from './voice-state'

const API = window.location.port === '8000' ? window.location.origin : 'http://127.0.0.1:8000'
type Status = 'STANDBY' | 'LISTENING' | 'THINKING' | 'SPEAKING'
type Mode = 'browser' | 'auto'
type Message = { role: 'JARVIS' | 'YOU'; text: string }
type SavedMemory = { id: number; fact: string; created_at: string }
const welcome: Message = { role: 'JARVIS', text: 'All systems initialized. How may I assist you, sir?' }
async function getMemories(signal: AbortSignal, token: string): Promise<SavedMemory[]> {
  const response = await authorizedFetch(token, `${API}/memory`, { signal })
  if (!response.ok) throw new Error(await apiError(response))
  const data = await response.json()
  if (!Array.isArray(data.memories)) throw new Error('Invalid memory response.')
  return data.memories.filter((row: SavedMemory) => Number.isInteger(row.id) && typeof row.fact === 'string')
}
async function getHistory(signal: AbortSignal, token: string): Promise<Message[]> {
  const response = await authorizedFetch(token, `${API}/history`, { signal })
  if (!response.ok) throw new Error(await apiError(response))
  const data = await response.json()
  if (!Array.isArray(data.messages)) throw new Error('Invalid history response.')
  return data.messages.filter((row: {role: string; content: string}) =>
    ['user','assistant'].includes(row.role) && typeof row.content === 'string'
  ).map((row: {role: string; content: string}): Message => ({role: row.role === 'user' ? 'YOU' : 'JARVIS', text: row.content}))
}
type Recognition = {
  lang: string; continuous: boolean; interimResults: boolean
  start(): void; abort(): void
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
}
type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition
  webkitSpeechRecognition?: new () => Recognition
}
const descriptions: Record<Status, string> = {
  STANDBY: 'Awaiting your instructions', LISTENING: 'Listening to your voice...',
  THINKING: 'Processing your request...', SPEAKING: 'Delivering your response...'
}
function cleanSpeech(text: string) {
  return text.split('**Retrieved sources —')[0].replace(/```[\s\S]*?```/g, 'Code example omitted.').replace(/[*#_`]/g, '').trim().slice(0, 1500)
}
async function apiError(response: Response) {
  const body = await response.json().catch(() => null)
  return typeof body?.detail === 'string' ? body.detail : `HTTP ${response.status}`
}

type Account = { id: string; email: string; display_name: string }
type Session = { user: Account; token: string }
type BrowserMicLease = {key: string; timer?: number; deadline?: number}

function authorizedFetch(token: string, url: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  return fetch(url, {...init, headers})
}

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [register, setRegister] = useState(false)
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const sessionToken = session?.token
  const expire = useCallback(() => {
    setSession(current => current?.token === sessionToken ? null : current)
    setError('Session expired. Please sign in again.')
  }, [sessionToken])
  async function signIn(e: FormEvent) {
    e.preventDefault(); if (busy) return
    setBusy(true); setError('')
    try {
      const response = await fetch(`${API}/auth/${register ? 'register' : 'login'}`, {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify(register ? {email, display_name:name, password} : {email,password}), signal:AbortSignal.timeout(90000)
      })
      if (!response.ok) throw new Error(await apiError(response))
      const data: Session = await response.json()
      if (!data.token || !data.user?.id) throw new Error('Invalid account response.')
      setPassword(''); setSession(data)
    } catch (e) { setError(e instanceof Error ? e.message : 'Unable to sign in.') }
    finally { setBusy(false) }
  }
  async function logout(active: Session) {
    setSession(current => current?.token === active.token ? null : current)
    setPassword('')
    try {
      const response = await authorizedFetch(active.token, `${API}/auth/logout`, {method:'POST',signal:AbortSignal.timeout(10000)})
      if (!response.ok && response.status !== 401) throw new Error('Logout request failed.')
    } catch { setError('Signed out locally; server session revocation could not be confirmed. It expires automatically.') }
  }
  if (session) return <Dashboard key={session.token} session={session} onLogout={() => void logout(session)} onExpired={expire}/>
  return <div className="hud-app access-shell" data-status="standby">
    <header className="hud-header"><HudBrand/><div className="header-tools"><span className="local-label"><LockKeyhole size={14}/> Local access</span><PresentationControl/></div></header>
    <main className="access-layout">
      <section className="access-card hud-panel" aria-labelledby="access-heading">
        <div className="access-lock"><LockKeyhole size={20}/></div>
        <h1 id="access-heading">{register ? 'Create account' : 'Sign in'}</h1>
        <p className="access-description">{register ? 'Create a profile for your personal assistant.' : 'Access your JARVIS command center.'}</p>
        <form onSubmit={signIn} aria-busy={busy}>
          {register && <label>Display name<input required maxLength={80} value={name} onChange={e=>setName(e.target.value)} autoComplete="name"/></label>}
          <label>Email<input type="email" required maxLength={254} value={email} onChange={e=>setEmail(e.target.value)} autoComplete="username"/></label>
          <label>Password<input type="password" required minLength={register?12:1} maxLength={128} value={password} onChange={e=>setPassword(e.target.value)} autoComplete={register?'new-password':'current-password'}/></label>
          <button className="hud-primary access-submit" disabled={busy} type="submit">{busy?'Working…':register?'Create account':'Sign in'} <ArrowRight size={17}/></button>
        </form>
        {error && <p role="alert" className="hud-error">{error}</p>}
        <p className="access-switch">{register ? 'Already have an account?' : 'New to JARVIS?'}{' '}<button type="button" disabled={busy} onClick={()=>{setRegister(!register);setError('');setPassword('')}}>{register ? 'Sign in' : 'Create account'}</button></p>
        <p className="access-privacy">Saved facts and chats use Neon. Your privacy preferences control the context sent to Groq.</p>
      </section>
      <div className="access-visual" aria-hidden="true"><div className="access-grid"/><Reactor/></div>
    </main>
    <footer className="access-footer"><span><Radio size={14}/> Windows workstation</span><span>JARVIS V12.3</span></footer>
  </div>
}

function Dashboard({session,onLogout,onExpired}: {session:Session;onLogout:()=>void;onExpired:()=>void}) {
  const token = session.token
  const ambient = useAmbient(token)
  const ambientPaused = Boolean(ambient.snapshot && (ambient.snapshot.locked || ambient.snapshot.settings.emergency || ambient.snapshot.settings.mode !== 'normal'))
  const ambientOwnsMic = ambient.snapshot?.settings.microphone === true
  const background = backgroundVoiceView(ambient.snapshot, ambient.connection)
  const [voiceControlBusy, setVoiceControlBusy] = useState(false)
  const preferenceKey = `jarvis:${session.user.id}`
  const [useFacts, setUseFacts] = useState(() => readPreference(`${preferenceKey}:facts`, true) === true)
  const [useHistory, setUseHistory] = useState(() => readPreference(`${preferenceKey}:history`, true) === true)
  const [restoreHistory] = useState(useHistory)
  const [proactive, setProactive] = useState(() => readPreference(`${preferenceKey}:proactive`, true) === true)
  const apiFetch = useCallback(async (url:string,init:RequestInit = {}) => {
    const response = await authorizedFetch(token,url,init)
    if (response.status === 401 && !init.signal?.aborted) onExpired()
    return response
  }, [token, onExpired])
  const ambientRequest = useCallback(async (path: string, body: unknown) => {
    const response = await apiFetch(API + path, {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body), signal: AbortSignal.timeout(20000)})
    if (!response.ok) throw new Error(await apiError(response))
    return response.json()
  }, [apiFetch])
  const [input, setInput] = useState('')
  const [tab,setTab] = useState<ModuleId>('systems')
  const [tasks,setTasks] = useState<Task[] | null>(null)
  const [activity,setActivity] = useState<ActivityEntry[]>([])
  const activityId = useRef(0)
  const [now,setNow] = useState(() => new Date())
  const [missionBusy,setMissionBusy] = useState(false)
  const [missionGoal,setMissionGoal] = useState({text:'',seq:0})
  const [taskRefresh,setTaskRefresh] = useState(0)
  const ownerVerified = ambient.snapshot?.verified === true
  useEffect(() => {
    if (!ownerVerified) return
    const timer = window.setTimeout(() => setTaskRefresh(current => current + 1), 0)
    return () => window.clearTimeout(timer)
  }, [ownerVerified])
  const missionStop = useRef<(()=>void)|null>(null)
  const [personality,setPersonality] = useState('classic')
  const [liveEnabled,setLiveEnabled] = useState(false)
  const [defaultCity,setDefaultCity] = useState('')
  const [liveStatus,setLiveStatus] = useState('Not checked')
  const [rate,setRate] = useState(0.95)
  const [pitch,setPitch] = useState(0.85)
  const [wake,setWake] = useState(false)
  const wakeRef = useRef(false)
  const wakeNext = useRef(false)
  const wakeUntil = useRef(0)
  const [reducedMotion,setReducedMotion] = useState(false)
  const [accent,setAccent] = useState('blue')
  const [memories, setMemories] = useState<SavedMemory[]>([])
  const [memoryReady, setMemoryReady] = useState(false)
  const [memoryBusy, setMemoryBusy] = useState(true)
  const [memoryNotice, setMemoryNotice] = useState('Loading saved data…')
  const [newFact, setNewFact] = useState('')
  const memoryBusyRef = useRef(true)
  const memoryRequest = useRef<AbortController | null>(null)
  const [status, setStatus] = useState<Status>('STANDBY')
  const [online, setOnline] = useState<boolean | null>(null)
  const [model, setModel] = useState('')
  const [modelConfigured, setModelConfigured] = useState<boolean | null>(null)
  const [systemMetrics, setSystemMetrics] = useState<SystemMetrics | null>(null)
  const [metricsError, setMetricsError] = useState('')
  const [systemBusy, setSystemBusy] = useState(false)
  const systemRequest = useRef<AbortController | null>(null)
  const [aiConnected, setAiConnected] = useState(false)
  const [mode, setMode] = useState<Mode>('browser')
  const [enabled, setEnabled] = useState(true)
  const [language, setLanguage] = useState('en-IN')
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([])
  const [voiceId, setVoiceId] = useState('')
  const [provider, setProvider] = useState('Not yet tested')
  const [notice, setNotice] = useState('')
  const [lastReply, setLastReply] = useState('')
  const [partialReply, setPartialReply] = useState('')
  const [pendingReply, setPendingReply] = useState(false)
  const [messages, setMessages] = useState<Message[]>([
    { role: 'JARVIS', text: 'All systems initialized. How may I assist you, sir?' }
  ])
  const state = useRef<Status>('STANDBY')
  const sequence = useRef(0)
  const request = useRef<AbortController | null>(null)
  const recognition = useRef<Recognition | null>(null)
  const ambientVoiceReserved = useRef(false)
  const browserMic = useRef<BrowserMicLease | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)
  const audioUrl = useRef<string | null>(null)
  const utterance = useRef<SpeechSynthesisUtterance | null>(null)
  const speechTimer = useRef<number | null>(null)
  const messagePanel = useRef<HTMLDivElement>(null)
  const conversationPanel = useRef<HTMLElement>(null)
  const enabledRef = useRef(true)
  const cloudBlocked = useRef(false)

  const changeStatus = useCallback((next: Status) => { state.current = next; setStatus(next) }, [])
  const releaseAudio = useCallback(() => {
    if (speechTimer.current !== null) { window.clearTimeout(speechTimer.current); speechTimer.current = null }
    const oldAudio = audio.current
    audio.current = null
    if (oldAudio) { oldAudio.onended = null; oldAudio.onerror = null; oldAudio.pause(); oldAudio.removeAttribute('src') }
    if (audioUrl.current) { URL.revokeObjectURL(audioUrl.current); audioUrl.current = null }
    if (utterance.current) { utterance.current.onend = null; utterance.current.onerror = null; utterance.current.onstart = null; utterance.current = null }
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  }, [])
  const releaseBrowserMic = useCallback((specificKey?: string) => {
    const active = browserMic.current
    if (!specificKey || active?.key === specificKey) {
      if (active?.timer !== undefined) window.clearInterval(active.timer)
      if (active?.deadline !== undefined) window.clearTimeout(active.deadline)
      browserMic.current = null
    }
    const key = specificKey ?? active?.key
    if (key) void authorizedFetch(token, API + '/ambient/browser-microphone', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, keepalive: true,
      body: JSON.stringify({op: 'release', key}), signal: AbortSignal.timeout(7500),
    }).catch(() => {})
  }, [token])
  const cancelWork = useCallback(() => {
    sequence.current += 1
    request.current?.abort(); request.current = null
    const mic = recognition.current; recognition.current = null; mic?.abort()
    releaseBrowserMic()
    releaseAudio()
  }, [releaseAudio, releaseBrowserMic])
  function stop() {
    if (missionBusy) missionStop.current?.()
    if (partialReply) setMessages(old => [...old, { role: 'JARVIS', text: `${partialReply}\n\n*Response stopped.*` }])
    setPartialReply('')
    setPendingReply(false)
    wakeRef.current = false; wakeNext.current = false; setWake(false)
    cancelWork(); changeStatus('STANDBY')
  }

  function recordActivity(title: string, detail: string, outcome: ActivityEntry['outcome'] = 'completed') {
    const entry = { id: ++activityId.current, title, detail, outcome, time: new Date() }
    setActivity(previous => [entry, ...previous].slice(0, 10))
  }

  function openModule(id: ModuleId) {
    setTab(id)
    if (id === 'conversation') {
      conversationPanel.current?.scrollIntoView({ behavior: 'instant', block: 'start' })
      conversationPanel.current?.focus({ preventScroll: true })
    }
  }

  useEffect(() => {
    if ('speechSynthesis' in window) {
      const load = () => setVoices(window.speechSynthesis.getVoices())
      load(); window.speechSynthesis.addEventListener('voiceschanged', load)
      return () => { window.speechSynthesis.removeEventListener('voiceschanged', load); cancelWork() }
    }
    return cancelWork
  }, [cancelWork])
  useEffect(() => {
    const update = () => setNow(new Date())
    const timer = window.setInterval(update, 15000)
    document.addEventListener('visibilitychange', update)
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', update) }
  }, [])
  useEffect(() => {
    const panel = messagePanel.current
    if (panel) panel.scrollTop = panel.scrollHeight
  }, [messages, partialReply, status])

  // Restore recent chat history without replaying audio.
  useEffect(() => {
    const controller = new AbortController()
    memoryRequest.current = controller
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(45000)])
    async function restore() {
      const [facts, history] = await Promise.allSettled([
        getMemories(signal, token), restoreHistory ? getHistory(signal, token) : Promise.resolve([]),
      ])
      if (controller.signal.aborted) return
      if (facts.status === 'fulfilled') { setMemories(facts.value); setMemoryReady(true) }
      if (history.status === 'fulfilled') {
        setMessages(history.value.length ? history.value : [welcome])
        setLastReply(history.value.filter(m => m.role === 'JARVIS').slice(-1)[0]?.text || '')
      }
      setMemoryNotice(facts.status === 'fulfilled' && history.status === 'fulfilled' ? '' : 'Some saved data could not load. Check the backend, then refresh this page.')
      memoryBusyRef.current = false; setMemoryBusy(false)
    }
    void restore()
    return () => { controller.abort(); memoryRequest.current?.abort() }
  }, [token, restoreHistory])

  async function manageMemory(action: 'refresh' | 'add' | 'delete' | 'clear' | 'history', memoryId?: number) {
    if (memoryBusyRef.current || state.current !== 'STANDBY') return
    const fact = newFact.trim()
    if (action === 'add' && !fact) return
    if (action === 'delete' && !window.confirm('Delete this saved fact? It may still appear in conversation history.')) return
    if (action === 'clear' && !window.confirm('Clear all saved facts? Conversation history is separate and may still contain these facts.')) return
    if (action === 'history' && !window.confirm('Clear all stored conversation history? Saved facts will remain.')) return
    memoryBusyRef.current = true; setMemoryBusy(true); setMemoryNotice('')
    const controller = new AbortController(); memoryRequest.current = controller
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(20000)])
    let changed = false
    try {
      if (action !== 'refresh') {
        const path = action === 'history' ? '/history' : action === 'delete' ? `/memory/${memoryId}` : '/memory'
        const response = await apiFetch(`${API}${path}`, action === 'add' ? {
          method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({fact}), signal
        } : {method:'DELETE', signal})
        if (!response.ok) throw new Error(await apiError(response))
        changed = true
        if (controller.signal.aborted) return
        if (action === 'add') setNewFact('')
        if (action === 'history') { setMessages([welcome]); setLastReply('') }
      }
      const facts = await getMemories(signal, token)
      if (controller.signal.aborted) return
      setMemories(facts); setMemoryReady(true); setOnline(true)
      setMemoryNotice(action === 'refresh' ? 'Memory refreshed.' : action === 'history' ? 'Conversation history cleared.' : action === 'add' ? 'Memory saved.' : 'Memory deleted. History may still contain this information.')
      if (action !== 'refresh') recordActivity(action === 'history' ? 'Conversation history' : 'Memory', action === 'add' ? 'Saved a fact' : 'Removed saved data')
    } catch (error) {
      if (!controller.signal.aborted) {
        setMemoryReady(false)
        setMemoryNotice((changed ? 'Change saved, but refresh failed. ' : 'Memory request failed. ') + (error instanceof Error ? error.message : 'Check the backend.'))
      }
    } finally {
      if (!controller.signal.aborted) { memoryBusyRef.current = false; setMemoryBusy(false) }
    }
  }

  function browserSpeak(text: string, id: number) {
    if (id !== sequence.current || !enabledRef.current || ambientVoiceReserved.current) return
    if (!('speechSynthesis' in window)) {
      setNotice('Browser speech is unavailable. Your text reply is still visible.'); changeStatus('STANDBY'); return
    }
    releaseAudio()
    const synthesis = window.speechSynthesis
    const available = synthesis.getVoices()
    const lang = /[\u0900-\u097F]/.test(text) ? 'hi-IN' : 'en-GB'
    const selected = available.find(v => v.voiceURI === voiceId)
    const voice = selected && selected.lang.toLowerCase().startsWith(lang.slice(0, 2)) ? selected :
      available.find(v => v.lang.toLowerCase() === lang.toLowerCase() && /male|david|george|ryan/i.test(v.name) && !/female/i.test(v.name)) ||
      available.find(v => v.lang.toLowerCase() === lang.toLowerCase()) ||
      available.find(v => v.lang.toLowerCase().startsWith(lang.slice(0, 2)))
    const u = new SpeechSynthesisUtterance(text)
    utterance.current = u
    u.lang = voice?.lang || lang
    if (voice) u.voice = voice
    u.rate = rate; u.pitch = pitch; u.volume = 1
    const finish = (message?: string) => {
      if (id !== sequence.current) return
      if (speechTimer.current !== null) { window.clearTimeout(speechTimer.current); speechTimer.current = null }
      utterance.current = null
      if (message) setNotice(message)
      changeStatus('STANDBY')
    }
    u.onstart = () => {
      if (id !== sequence.current) return
      if (speechTimer.current !== null) window.clearTimeout(speechTimer.current)
      speechTimer.current = null
      setProvider('Browser speech'); changeStatus('SPEAKING')
    }
    u.onend = () => finish()
    u.onerror = () => finish('Browser speech could not play. Click Replay or select a different voice.')
    speechTimer.current = window.setTimeout(() => {
      if (id !== sequence.current) return
      releaseAudio(); finish('Speech did not start. Click Replay to allow audio playback.')
    }, 12000)
    changeStatus('THINKING')
    try { synthesis.speak(u) } catch { finish('Browser speech could not start. Try Replay.') }
  }

  async function speak(text: string, id: number, signal: AbortSignal) {
    const cleaned = cleanSpeech(text)
    if (!cleaned || !enabledRef.current || ambientVoiceReserved.current || id !== sequence.current) { if (id === sequence.current) changeStatus('STANDBY'); return }
    if (mode === 'browser' || cloudBlocked.current) { browserSpeak(cleaned, id); return }
    try {
      const response = await apiFetch(`${API}/speak`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: cleaned }), signal: AbortSignal.any([signal, AbortSignal.timeout(30000)])
      })
      if (!response.ok) {
        const error = await apiError(response)
        if (response.status === 402 || /402|payment_required/i.test(error)) cloudBlocked.current = true
        throw new Error(error)
      }
      const blob = await response.blob()
      if (id !== sequence.current) return
      if (!enabledRef.current || ambientVoiceReserved.current) { changeStatus('STANDBY'); return }
      if (!blob.size) throw new Error('Empty audio')
      releaseAudio()
      audioUrl.current = URL.createObjectURL(blob)
      const player = new Audio(audioUrl.current)
      audio.current = player
      player.onended = () => { if (id === sequence.current) { releaseAudio(); changeStatus('STANDBY') } }
      player.onerror = () => { if (id === sequence.current) { setNotice('ElevenLabs playback failed; using browser voice.'); browserSpeak(cleaned, id) } }
      await player.play()
      if (id === sequence.current && audio.current === player) { setProvider('ElevenLabs'); changeStatus('SPEAKING') }
    } catch {
      if (id !== sequence.current || signal.aborted) return
      if (!enabledRef.current || ambientVoiceReserved.current) { changeStatus('STANDBY'); return }
      if (audio.current === null && state.current === 'SPEAKING' && utterance.current) return
      setNotice(cloudBlocked.current ? 'ElevenLabs payment restriction — using free browser voice for this session.' : 'ElevenLabs unavailable — using free browser voice.')
      browserSpeak(cleaned, id)
    }
  }

  async function submit(raw: string) {
    const command = raw.trim().slice(0, 4000)
    if (missionBusy) return
    const goalMatch = command.match(/^(?:(?:hey\s+)?jarvis[\s,:]+)?(?:mission\s*[:,-]\s*|start mission\s+)(.+)$/i)
    if (goalMatch) { wakeRef.current=false; wakeNext.current=false; setWake(false); cancelWork(); changeStatus('STANDBY'); setInput(''); setTab('mission'); setMissionGoal(old=>({text:goalMatch[1],seq:old.seq+1})); return }
    if (!command || memoryBusyRef.current || !['STANDBY', 'LISTENING'].includes(state.current)) return
    cancelWork()
    const id = sequence.current
    const controller = new AbortController(); request.current = controller
    setInput(''); setNotice(''); setPartialReply(''); setPendingReply(true); changeStatus('THINKING')
    setMessages(old => [...old, { role: 'YOU', text: command }])
    let streamText = ''
    let lastStreamUpdate = 0
    const remember = /^remember\b/i.test(command)
    try {
      const response = await apiFetch(`${API}${remember ? '/chat' : '/chat/stream'}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: command, personality, live_enabled: liveEnabled, city: defaultCity, use_saved_facts: useFacts, use_chat_history: useHistory }), signal: AbortSignal.any([controller.signal, AbortSignal.timeout(180000)])
      })
      if (id !== sequence.current) return
      setOnline(true)
      if (!response.ok) throw new Error(await apiError(response))
      let reply: string
      if (response.headers.get('content-type')?.includes('application/x-ndjson')) {
        reply = await readChatStream(response, text => {
          streamText = text
          const tick = performance.now()
          if (id === sequence.current && tick - lastStreamUpdate >= 65) {
            setPartialReply(text)
            lastStreamUpdate = tick
          }
        })
        if (id !== sequence.current) return
        if (!reply.trim()) throw new Error('The AI returned an empty reply.')
        setAiConnected(true)
        recordActivity('AI conversation', 'Groq reply completed')
      } else {
        const data = await response.json()
        if (id !== sequence.current) return
        if (typeof data.reply !== 'string' || !data.reply.trim()) throw new Error('Invalid AI response')
        reply = data.reply
        if (data.pending_action) {
          const pending = data.pending_action
          if (typeof pending.token !== 'string' || typeof pending.label !== 'string') throw new Error('Invalid approval request.')
          if (!window.confirm(`Approve this local Windows action?\n\n${pending.label}`)) {
            reply = 'Action cancelled, sir. Nothing was launched.'
            recordActivity('Windows action', pending.label, 'cancelled')
          } else {
            const approved = await apiFetch(`${API}/commands/execute`, {
              method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jarvis-Confirm': 'yes' },
              body: JSON.stringify({ token: pending.token }), signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
            })
            if (id !== sequence.current) return
            if (!approved.ok) throw new Error(await apiError(approved))
            const result = await approved.json()
            if (id !== sequence.current) return
            if (typeof result.reply !== 'string') throw new Error('Invalid command result.')
            reply = result.reply
            recordActivity('Windows action', pending.label)
          }
        } else {
          recordActivity(remember ? 'Memory' : data.route ? 'Live intelligence' : 'Command response', remember ? 'Memory command processed' : 'Reply received')
        }
        if (data.source === 'groq') setAiConnected(true)
        if (data.source === 'live') setLiveStatus('Live evidence retrieved')
        else if (data.route) setLiveStatus('No live evidence retrieved')
      }
      setPartialReply('')
      setPendingReply(false)
      setLastReply(reply)
      setMessages(old => [...old, { role: 'JARVIS', text: reply }])
      try {
        if (remember) {
          const facts = await getMemories(AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]), token)
          if (id === sequence.current) { setMemories(facts); setMemoryReady(true) }
        }
      } catch {
        if (id === sequence.current) { setMemoryReady(false); setMemoryNotice('Memory count could not refresh. Use Refresh memories.') }
      }
      if (id !== sequence.current) return
      if (enabledRef.current) await speak(reply, id, controller.signal)
      else changeStatus('STANDBY')
    } catch (error) {
      if (id !== sequence.current) return
      setAiConnected(false)
      if (error instanceof TypeError) setOnline(false)
      const detail = error instanceof Error ? error.message : 'Request failed.'
      setPartialReply('')
      setPendingReply(false)
      setMessages(old => [...old, { role: 'JARVIS', text: `${streamText ? `${streamText}\n\n` : ''}${detail}` }])
      recordActivity('Command response', 'Request did not complete', 'failed')
      changeStatus('STANDBY')
    }
  }
  function send(e: FormEvent) { e.preventDefault(); if (state.current === 'STANDBY') void submit(input) }
  async function listen(wakeOnly = false) {
    if (state.current === 'LISTENING') { stop(); return }
    if (state.current !== 'STANDBY' || memoryBusyRef.current || browserMic.current || ambientPaused || ambientOwnsMic) return
    const w = window as SpeechWindow
    const Constructor = w.SpeechRecognition || w.webkitSpeechRecognition
    if (!Constructor) {
      wakeRef.current = false; setWake(false)
      setNotice('Microphone recognition is unavailable. Try Chrome or Edge.')
      return
    }
    const lease: BrowserMicLease = {key: crypto.randomUUID()}
    browserMic.current = lease
    try {
      await ambientRequest('/ambient/browser-microphone', {op: 'acquire', key: lease.key})
    } catch (error) {
      if (browserMic.current === lease) {
        releaseBrowserMic()
        wakeRef.current = false; setWake(false)
        setNotice(error instanceof Error ? error.message : 'Microphone unavailable.')
      }
      return
    }
    if (browserMic.current !== lease || state.current !== 'STANDBY' || document.hidden) {
      releaseBrowserMic(lease.key)
      return
    }
    let mic: Recognition
    try { mic = new Constructor() }
    catch { releaseBrowserMic(lease.key); setNotice('Unable to start microphone.'); return }
    recognition.current = mic
    function renewDeadline() {
      window.clearTimeout(lease.deadline)
      lease.deadline = window.setTimeout(() => {
        if (browserMic.current === lease) { stop(); setNotice('Microphone reservation timed out.') }
      }, 12000)
    }
    renewDeadline()
    lease.timer = window.setInterval(() => {
      if (browserMic.current !== lease || document.hidden) { stop(); return }
      void ambientRequest('/ambient/browser-microphone', {op: 'renew', key: lease.key})
        .then(() => { if (browserMic.current === lease) renewDeadline() })
        .catch(() => {
          if (browserMic.current === lease) { stop(); setNotice('Microphone paused by Ambient controls.') }
        })
    }, 5000)
    const finishListening = () => {
      recognition.current = null
      mic.abort()
      releaseBrowserMic(lease.key)
      changeStatus('STANDBY')
    }
    mic.lang = language; mic.continuous = false; mic.interimResults = false
    mic.onresult = event => {
      if (recognition.current !== mic) return
      const text = event.results[0]?.[0]?.transcript || ''
      if (wakeOnly && (!wakeNext.current || Date.now() > wakeUntil.current)) {
        wakeNext.current = false
        const match = text.trim().match(/^hey[, ]+jarvis\b[,.!? :]*(.*)$/i)
        if (!match) { finishListening(); return }
        if (!match[1].trim()) {
          wakeNext.current = true; wakeUntil.current = Date.now() + 12000
          finishListening(); setNotice('Wake word detected. Say your command.')
          return
        }
        void submit(match[1])
        return
      }
      wakeNext.current = false
      if (text.trim()) void submit(text)
      else finishListening()
    }
    mic.onerror = event => {
      if (recognition.current !== mic) return
      if (event.error !== 'no-speech') { wakeRef.current = false; wakeNext.current = false; setWake(false) }
      setNotice('Microphone: ' + event.error)
      finishListening()
    }
    mic.onend = () => { if (recognition.current === mic) finishListening() }
    try { setNotice(''); changeStatus('LISTENING'); mic.start() }
    catch { wakeRef.current = false; setWake(false); finishListening(); setNotice('Unable to start microphone.') }
  }
  function toggleWake() {
    if (wakeRef.current) { stop(); return }
    if (state.current !== 'STANDBY' || memoryBusyRef.current || document.hidden || ambientPaused || ambientOwnsMic) return
    wakeRef.current = true; wakeNext.current = false; setWake(true); void listen(true)
  }
  const resumeWake = useEffectEvent(() => {
    if (wakeRef.current && !document.hidden && state.current === 'STANDBY') void listen(true)
  })
  useEffect(() => {
    if (!wake || status !== 'STANDBY' || memoryBusy) return
    const timer = window.setTimeout(() => resumeWake(), 900)
    return () => window.clearTimeout(timer)
  }, [wake, status, memoryBusy])
  useEffect(() => {
    const hide = () => {
      if (document.hidden && (wakeRef.current || browserMic.current)) {
        wakeRef.current = false; wakeNext.current = false; setWake(false)
        if (state.current === 'LISTENING' || browserMic.current) { cancelWork(); changeStatus('STANDBY') }
      }
    }
    document.addEventListener('visibilitychange', hide)
    return () => document.removeEventListener('visibilitychange', hide)
  }, [cancelWork, changeStatus])
  const pauseMicrophone = useEffectEvent(() => {
    if (browserMic.current || wakeRef.current || (ambientOwnsMic && (utterance.current || audio.current))) stop()
  })
  useEffect(() => {
    ambientVoiceReserved.current = ambientOwnsMic
    if (ambientPaused || ambientOwnsMic) pauseMicrophone()
  }, [ambientPaused, ambientOwnsMic])
  function toggleVoice() {
    const next = !enabledRef.current; enabledRef.current = next; setEnabled(next)
    if (!next && state.current === 'SPEAKING') stop()
  }
  function replay() {
    if (state.current !== 'STANDBY' || memoryBusyRef.current || !lastReply || !enabledRef.current) return
    cancelWork(); setNotice(''); browserSpeak(cleanSpeech(lastReply), sequence.current)
  }
  const refreshSystem = useCallback(async () => {
    if (systemRequest.current || document.hidden) return
    const controller = new AbortController()
    systemRequest.current = controller
    setSystemBusy(true)
    try {
      const response = await apiFetch(`${API}/system/status`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(18000)]) })
      if (!response.ok) throw new Error(await apiError(response))
      const data = await response.json()
      if (typeof data.report !== 'string') throw new Error('System report unavailable.')
      if (!controller.signal.aborted) {
        setSystemMetrics(readSystemMetrics(data.report))
        setMetricsError('')
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setSystemMetrics(null)
        setMetricsError(error instanceof Error ? error.message : 'System report unavailable.')
      }
    } finally {
      if (systemRequest.current === controller) {
        systemRequest.current = null
        if (!controller.signal.aborted) setSystemBusy(false)
      }
    }
  }, [apiFetch])

  useEffect(() => {
    let healthRequest: AbortController | null = null
    async function refreshHealth() {
      if (document.hidden || healthRequest) return
      const controller = new AbortController()
      healthRequest = controller
      try {
        const response = await fetch(`${API}/health`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]) })
        const data = response.ok ? await response.json() : null
        if (controller.signal.aborted) return
        setOnline(data?.status === 'operational')
        setModel(typeof data?.model === 'string' ? data.model : '')
        setModelConfigured(data?.api_key_configured === true)
      } catch { if (!controller.signal.aborted) setOnline(false) }
      finally { healthRequest = null }
    }
    function update() {
      if (document.hidden) return
      void refreshHealth()
      void refreshSystem()
    }
    const initial = window.setTimeout(update, 0)
    const timer = window.setInterval(update, 25000)
    document.addEventListener('visibilitychange', update)
    return () => {
      window.clearTimeout(initial); window.clearInterval(timer)
      document.removeEventListener('visibilitychange', update)
      healthRequest?.abort()
      systemRequest.current?.abort()
      systemRequest.current = null
    }
  }, [refreshSystem])

  const center = tab === 'systems' || tab === 'conversation'
  const commandDisabled = missionBusy || memoryBusy || status !== 'STANDBY'
  const module = modules.find(entry => entry.id === tab)!
  const clock = new Intl.DateTimeFormat(undefined, {hour: '2-digit', minute: '2-digit', hourCycle: 'h23'}).format(now)
  const date = new Intl.DateTimeFormat(undefined, {weekday: 'short', month: 'short', day: 'numeric'}).format(now)

  const displayStatus = background.useBackground ? background.reactor : status
  async function controlBackground(action: 'wake' | 'sleep') {
    if (voiceControlBusy) return
    setVoiceControlBusy(true)
    try {
      await ambientRequest('/ambient/voice-control', {action})
      setNotice(action === 'wake' ? 'Wake requested; awaiting the background listener.' : 'Sleep requested; awaiting the background listener.')
    } catch (error) { setNotice(error instanceof Error ? error.message : 'Voice control unavailable.') }
    finally { setVoiceControlBusy(false) }
  }
  return <div className="hud-app" data-status={missionBusy ? 'thinking' : displayStatus.toLowerCase()} data-accent={accent} data-reduced={reducedMotion} data-graphics={ambient.snapshot?.performance?.graphics ?? 'low'}>
    <a className="hud-skip" href="#dashboard-main">Skip navigation</a>
    <header className="hud-header">
      <HudBrand/>
      <div className="header-tools">
        {ambient.snapshot?.camera.startsWith('On') && <button type="button" className="hud-top-button" title="Ambient webcam is active" aria-label="Ambient webcam is active. Open Ambient Intelligence" onClick={() => openModule('ambient')}><Camera size={15}/><span>Webcam on</span></button>}
        <span className="header-connectivity" data-link={online === true}><i/>{online === null ? 'Connecting' : online ? 'Backend online' : 'Backend offline'}</span>
        <span className="hud-clock"><strong>{clock}</strong><span>{date}</span></span>
        <PresentationControl/>
      </div>
    </header>
    <div className="hud-frame">
      <aside className="hud-sidebar">
        <div className="nav-label">Workspace</div>
        <Sidebar tab={tab} open={openModule}/>
        <div className="hud-account">
          <span className="account-avatar" aria-hidden="true">{session.user.display_name.charAt(0).toUpperCase()}</span>
          <span className="account-name"><strong>{session.user.display_name}</strong><small>Signed in</small></span>
          <button type="button" className="hud-icon-button" title="Sign out" aria-label="Sign out" disabled={commandDisabled} onClick={onLogout}><LogOut size={17}/></button>
        </div>
      </aside>
      <main id="dashboard-main" className="hud-main">
        <div className="hud-intro">
          <div><div className="hud-breadcrumb"><Radio size={14}/> Workspace <ChevronRight size={13}/> {module.label}</div>
            <h1>{center ? <>{greetingFor(now)}, <span>{session.user.display_name}</span></> : module.label}</h1></div>
          <span className="release-chip">V12.3 · Phase 2F</span>
        </div>
        <div className="hud-columns">
          <section className="hud-panel core-panel" aria-label={center ? 'Arc reactor controls' : module.label}>
            {center && <>
              <div className="core-top"><span><Zap size={16}/> Arc reactor</span><span className="reactor-status" role="status"><i/>{missionBusy ? 'Mission active' : background.useBackground ? background.label : displayStatus}</span></div>
              <div className="reactor-stage"><Reactor/></div>
              <div className="core-controls">
                <p className="core-description">{missionBusy ? 'Planning or executing approved tools…' : background.useBackground ? background.detail : status === 'THINKING' && !pendingReply ? 'Preparing voice output…' : descriptions[status]}</p>
                {background.useBackground ? <div className="signal-block" role="status"><span className="signal-label">{background.label} · {ambient.snapshot?.voice_phase === 'active' ? 'No conversation timeout' : 'Background voice'}</span></div> : <MicrophoneWaveform key={status === 'LISTENING' ? 'microphone' : 'idle'} active={status === 'LISTENING'} reducedMotion={reducedMotion}/>}
                <div className="voice-toolbar">
                  <button type="button" className="hud-icon-button voice-aux" title={enabled ? 'Mute voice' : 'Enable voice'} aria-label={enabled ? 'Mute voice' : 'Enable voice'} onClick={toggleVoice}>{enabled ? <Volume2 size={18}/> : <VolumeX size={18}/>}</button>
                  <button type="button" className="hud-icon-button voice-aux" aria-label="Stop current activity" title="Stop" disabled={status === 'STANDBY' && !missionBusy} onClick={stop}><Square size={16}/></button>
                  <button type="button" className="voice-primary" aria-label={status === 'LISTENING' ? 'Stop listening' : 'Activate microphone'} title={status === 'LISTENING' ? 'Stop listening' : 'Activate microphone'} aria-pressed={status === 'LISTENING'} disabled={ambientPaused || ambientOwnsMic || missionBusy || memoryBusy || status === 'THINKING' || status === 'SPEAKING'} onClick={() => void listen()}>{status === 'LISTENING' ? <MicOff size={23}/> : <Mic size={23}/>}</button>
                  <button type="button" className="hud-icon-button voice-aux" aria-label="Replay last reply" title="Replay last reply" disabled={ambientOwnsMic || commandDisabled || !enabled || !lastReply} onClick={replay}><RotateCcw size={17}/></button>
                  <button type="button" className="wake-toggle" aria-pressed={wake} title={wake ? 'Disable Hey JARVIS' : 'Enable Hey JARVIS'} disabled={ambientPaused || ambientOwnsMic || missionBusy || (!wake && (status !== 'STANDBY' || memoryBusy))} onClick={toggleWake}><Radio size={16}/><span>Wake word</span></button>
                </div>
                {background.useBackground && <div className="voice-toolbar">
                  <button type="button" className="wake-toggle" disabled={voiceControlBusy || !background.canWake} onClick={() => void controlBackground('wake')}>Wake up</button>
                  <button type="button" className="wake-toggle" disabled={voiceControlBusy || !background.canSleep} onClick={() => void controlBackground('sleep')}>Go to sleep</button>
                  <button type="button" className="wake-toggle" onClick={() => openModule('ambient')}>Ambient settings</button>
                </div>}
                {!background.useBackground && <button type="button" className="wake-toggle" onClick={() => openModule('ambient')}>Set up permanent voice</button>}
                {wake && !background.useBackground && <p className="core-notice" role="status">Dashboard wake word enabled. For persistent listening, use Ambient.</p>}
                {notice && <p className="core-notice" role="status">{notice}</p>}
                {(ambientPaused || ambientOwnsMic) && <p className="core-notice">{ambientPaused ? 'Microphone paused by privacy or Windows lock.' : 'Ambient owns the microphone. Dashboard replies stay in text.'}</p>}
              </div>
            </>}
            {tab === 'ambient' && <AmbientPanel snapshot={ambient.snapshot} connection={ambient.connection} request={ambientRequest}/>}
            {!center && tab !== 'ambient' && <div className="module-content">
              <NativeModule tab={tab} disabled={commandDisabled} run={command => void submit(command)}/>
              <div className="module-settings" hidden={tab !== 'settings'}>
                <section><h2>Live intelligence</h2>
                  <label className="check-label"><input type="checkbox" checked={liveEnabled} disabled={missionBusy || status !== 'STANDBY'} onChange={e=>setLiveEnabled(e.target.checked)}/> Allow live lookups</label>
                  <p className="hud-helper">Live requests may send related text to Groq and Tavily, cities to Open-Meteo, and generalized medical topics to MedlinePlus. Live lookup replies are excluded from conversation history.</p>
                  <label className="voice-label">Default weather city<input className="voice-select" value={defaultCity} maxLength={100} placeholder="Jaipur, India" disabled={status!=='STANDBY'} onChange={e=>setDefaultCity(e.target.value)}/></label>
                  <button type="button" disabled={status!=='STANDBY'} onClick={async()=>{try{const r=await apiFetch(API+'/intelligence/status',{signal:AbortSignal.timeout(15000)});if(!r.ok)throw new Error();const d=await r.json();setLiveStatus(d.web_configured?'Web key configured · not yet tested':'Web key missing · weather and health available')}catch{setLiveStatus('Intelligence status unavailable')}}}>Check live providers</button>
                  <p className="hud-helper" role="status">{liveStatus}</p>
                </section>
                <section><h2>Voice</h2>
                  <p className="hud-helper" role="status">{enabled ? provider : 'Muted'}. Browser speech recognition may use an online service.</p>
                  <label className="voice-label">Voice engine<select className="voice-select" value={mode} disabled={status !== 'STANDBY'} onChange={e => { setMode(e.target.value as Mode); cloudBlocked.current = false; setNotice('') }}><option value="browser">Free browser voice</option><option value="auto">ElevenLabs + free fallback</option></select></label>
                  <label className="voice-label">Microphone language<select className="voice-select" value={language} disabled={status !== 'STANDBY'} onChange={e => setLanguage(e.target.value)}><option value="en-IN">English (India)</option><option value="en-GB">English (UK)</option><option value="hi-IN">Hindi</option></select></label>
                  <label className="voice-label">Browser voice<select className="voice-select" value={voiceId} disabled={status !== 'STANDBY'} onChange={e => setVoiceId(e.target.value)}><option value="">Automatic</option>{voices.map(v => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}</select></label>
                  <label className="voice-label">Browser speech speed · {rate.toFixed(2)}<input type="range" min="0.7" max="1.3" step="0.05" value={rate} onChange={e=>setRate(Number(e.target.value))}/></label>
                  <label className="voice-label">Browser speech pitch · {pitch.toFixed(2)}<input type="range" min="0.5" max="1.3" step="0.05" value={pitch} onChange={e=>setPitch(Number(e.target.value))}/></label>
                </section>
                <section><h2>Personalization</h2>
                  <label className="voice-label">Personality<select className="voice-select" value={personality} onChange={e=>setPersonality(e.target.value)} disabled={status!=='STANDBY'}><option value="classic">Classic JARVIS</option><option value="concise">Concise</option><option value="study">Study tutor</option></select></label>
                  <label className="voice-label">Accent<select className="voice-select" value={accent} onChange={e=>setAccent(e.target.value)}><option value="blue">Arc blue</option><option value="violet">Neural violet</option><option value="amber">Gold circuit</option></select></label>
                  <label className="check-label"><input type="checkbox" checked={proactive} onChange={e=>{setProactive(e.target.checked);savePreference(preferenceKey+':proactive',e.target.checked)}}/> Show proactive briefing and reminder alerts</label>
                  <label className="check-label"><input type="checkbox" checked={reducedMotion} onChange={e=>setReducedMotion(e.target.checked)}/> Reduce motion</label>
                </section>
              </div>
              <section hidden={tab !== 'memory'} className="memory-panel" aria-label="Memory management">
                <p className="hud-helper">Facts you add are stored in your Neon account. These controls apply to this browser.</p>
                <label className="check-label"><input type="checkbox" checked={useFacts} disabled={status!=='STANDBY'} onChange={e=>{setUseFacts(e.target.checked);savePreference(preferenceKey+':facts',e.target.checked)}}/> Include saved facts in Groq chat context</label>
                <label className="check-label"><input type="checkbox" checked={useHistory} disabled={status!=='STANDBY'} onChange={e=>{setUseHistory(e.target.checked);savePreference(preferenceKey+':history',e.target.checked)}}/> Save and use conversation history</label>
                <div className="memory-actions">
                  <button type="button" disabled={commandDisabled} onClick={() => void manageMemory('refresh')}>Refresh memories</button>
                  <button type="button" className="danger" disabled={commandDisabled || !memoryReady || !memories.length} onClick={() => void manageMemory('clear')}>Clear facts</button>
                </div>
                <div className="memory-list">
                  {memories.map(m => <div className="memory-entry" key={m.id}>{m.fact}<button type="button" className="danger" disabled={commandDisabled} onClick={() => void manageMemory('delete', m.id)}>Delete fact</button></div>)}
                  {!memories.length && <p className="hud-helper">{memoryReady ? 'No saved memories.' : 'Saved memories not loaded.'}</p>}
                </div>
                <label className="voice-label">New memory<textarea rows={3} maxLength={500} value={newFact} onChange={e => setNewFact(e.target.value)} placeholder="A preference or fact…" /></label>
                <div className="memory-actions"><button type="button" disabled={commandDisabled || !newFact.trim()} onClick={() => void manageMemory('add')}>Add memory</button></div>
                <p className="hud-helper" role="status">{memoryBusy ? 'Working…' : memoryNotice}</p>
              </section>
            </div>}
            <div className="module-content" hidden={tab!=='mission'}><MissionPanel token={token} liveEnabled={liveEnabled} city={defaultCity} prefill={missionGoal} onExpired={onExpired} onBusy={setMissionBusy} onTaskAdded={()=>setTaskRefresh(x=>x+1)} stopRef={missionStop} blocked={status!=='STANDBY'||memoryBusy||wake}/></div>
            <AdvancedPanel token={token} tab={tab} onExpired={onExpired} refreshKey={taskRefresh} userId={session.user.id} proactive={proactive} taskSnapshot={tasks} setTaskSnapshot={setTasks}/>
            <form className="hud-composer" onSubmit={send}>
              <span className="composer-icon"><Command size={19}/></span>
              <input value={input} onChange={e=>setInput(e.target.value)} maxLength={4000} placeholder="Ask JARVIS or enter a command…" aria-label="Command"/>
              <button className="hud-primary" type="submit" aria-label="Send command" disabled={commandDisabled || !input.trim()}><Send size={17}/></button>
            </form>
          </section>
          <Telemetry metrics={systemMetrics} metricsError={metricsError} refreshing={systemBusy} onRefresh={() => void refreshSystem()} online={online} model={model} configured={modelConfigured} aiConnected={aiConnected} tasks={tasks} entries={activity} now={now} proactive={proactive} openTasks={() => openModule('tasks')}/>
        </div>
        <div className="hud-lower">
          <section className="hud-panel conversation-panel" aria-labelledby="conversation-heading" tabIndex={-1} ref={conversationPanel}>
            <div className="panel-heading"><span className="panel-heading-icon"><MessageSquare size={17}/></span><h2 id="conversation-heading">Conversation</h2>
              <button type="button" className="history-clear" disabled={commandDisabled} onClick={() => void manageMemory('history')}>Clear history</button>
            </div>
            <div className="hud-messages" ref={messagePanel} role="log" aria-label="Conversation messages">
              {messages.map((m,i) => <article className="hud-message" data-user={m.role === 'YOU'} key={i}><strong>{m.role}</strong>{m.role==='JARVIS'?<Markdown text={m.text}/>:<p>{m.text}</p>}</article>)}
              {pendingReply && <article className="hud-message" aria-live="off"><strong>JARVIS</strong><p className="streaming-message">{partialReply || 'Processing your request…'}</p></article>}
            </div>
          </section>
          <div className="work-log">
            <section className="hud-panel quick-panel"><div className="panel-heading"><span className="panel-heading-icon"><Zap size={17}/></span><h2>Quick actions</h2></div>
              <QuickCommands commands={['Check system status', 'Open Calculator', 'Open Downloads', 'Open YouTube']} disabled={commandDisabled} onRun={command=>void submit(command)}/>
            </section>
            <TaskHistory tasks={tasks} entries={activity}/>
          </div>
        </div>
      </main>
    </div>
  </div>
}
