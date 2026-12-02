import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Activity, Camera, LockKeyhole, Radio, ShieldAlert, UserRoundCheck } from 'lucide-react'
import type { AmbientChange, AmbientSettings, AmbientSnapshot } from './ambient-client'
import './Ambient.css'

type Request = (path: string, body: unknown) => Promise<unknown>

function duration(seconds: number | null) {
  if (seconds === null) return '—'
  if (seconds < 60) return seconds + ' s'
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? minutes + ' min' : Math.floor(minutes / 60) + ' h ' + minutes % 60 + ' min'
}

function Toggle({label, enabled, disabled, update}: {
  label: string; enabled: boolean; disabled: boolean; update: (next: boolean) => void
}) {
  return <label className="ambient-toggle"><span>{label}</span><input type="checkbox" checked={enabled} disabled={disabled} onChange={event => update(event.target.checked)}/></label>
}

function AmbientSchedule({settings, disabled, update}: {settings: AmbientSettings; disabled: boolean; update: (values: AmbientChange) => void}) {
  const [start, setStart] = useState(settings.quiet_start)
  const [end, setEnd] = useState(settings.quiet_end)
  const [cooldown, setCooldown] = useState(settings.cooldown_minutes)
  return <form className="ambient-schedule" onSubmit={event => { event.preventDefault(); update({quiet_start:start, quiet_end:end, cooldown_minutes:cooldown}) }}>
    <label>Quiet from<input type="number" min={0} max={23} step={1} required value={start} onChange={event => setStart(event.target.valueAsNumber)}/></label>
    <label>Quiet until<input type="number" min={0} max={23} step={1} required value={end} onChange={event => setEnd(event.target.valueAsNumber)}/></label>
    <label>Cooldown (min)<input type="number" min={1} max={180} step={1} required value={cooldown} onChange={event => setCooldown(event.target.valueAsNumber)}/></label>
    <button type="submit" disabled={disabled}>Save schedule</button>
  </form>
}

export default function AmbientPanel({snapshot, connection, request}: {
  snapshot: AmbientSnapshot | null; connection: string; request: Request
}) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [password, setPassword] = useState('')
  const [pin, setPin] = useState('')
  const [hello, setHello] = useState<boolean | null>(null)
  const onLocalhost = window.location.hostname === 'localhost'
  useEffect(() => {
    let live = true
    if (onLocalhost && typeof PublicKeyCredential !== 'undefined') {
      void PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()
        .then(value => { if (live) setHello(value) })
        .catch(() => { if (live) setHello(false) })
    }
    return () => { live = false }
  }, [onLocalhost])

  const preview = snapshot?.preview_enabled === true
  useEffect(() => {
    if (!preview) return
    const hide = () => { if (document.hidden) void request('/ambient/settings', {preview: false}).catch(() => {}) }
    document.addEventListener('visibilitychange', hide)
    return () => {
      document.removeEventListener('visibilitychange', hide)
      void request('/ambient/settings', {preview: false}).catch(() => {})
    }
  }, [preview, request])

  async function run(action: () => Promise<void>) {
    if (busy) return
    setMessage('')
    setBusy(true)
    try { await action() }
    catch (error) { setMessage(error instanceof Error ? error.message : 'Ambient request failed.') }
    finally { setBusy(false) }
  }
  function update(values: AmbientChange) { void run(async () => { await request('/ambient/settings', values) }) }
  function pinAction(event: FormEvent) {
    event.preventDefault()
    const enroll = !snapshot?.pin_enrolled
    void run(async () => {
      try { await request('/ambient/pin/' + (enroll ? 'enroll' : 'verify'), {pin, ...(enroll ? {password} : {})}) }
      finally { setPin(''); setPassword('') }
    })
  }
  function helloAction() {
    const enroll = !snapshot?.hello_enrolled
    void run(async () => {
      try {
        const options = await request('/ambient/hello/options', {enroll, ...(enroll ? {password} : {})})
        const credential = enroll
          ? await navigator.credentials.create({publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options as PublicKeyCredentialCreationOptionsJSON)})
          : await navigator.credentials.get({publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options as PublicKeyCredentialRequestOptionsJSON)})
        if (!(credential instanceof PublicKeyCredential)) throw new Error('Windows Hello did not return a credential.')
        await request('/ambient/hello/verify', {enroll, credential: JSON.stringify(credential.toJSON())})
      } finally { setPassword('') }
    })
  }

  if (!snapshot) return <div className="ambient-panel"><p role="status">{connection === 'disconnected' ? 'Ambient service disconnected. Retrying the local WebSocket…' : 'Connecting to the local Ambient service…'}</p></div>

  const settings = snapshot.settings
  const blocked = !snapshot.verified || snapshot.locked || settings.mode !== 'normal' || settings.emergency
  const canVerify = (!snapshot.claimed || snapshot.enrolled) && !snapshot.locked
  const ownerState = snapshot.verified ? 'Verified · ' + snapshot.method : snapshot.enrolled ? 'Verification required' : snapshot.claimed ? 'Another account owns this device' : 'Owner enrollment required'
  return <div className="ambient-panel">
    <div className="ambient-heading"><span><Radio size={17}/> {snapshot.running ? 'Local service connected' : 'Local service unavailable'}</span>
      <button type="button" className="ambient-stop" disabled={busy} onClick={() => update({emergency:true})}><ShieldAlert size={16}/> Emergency stop</button></div>
    {message && <p className="hud-error" role="alert">{message}</p>}
    {snapshot.suggestion && <div className="ambient-suggestion" role="status"><Activity size={17}/>{snapshot.suggestion}</div>}
    <section className="ambient-section">
      <h2><Activity size={16}/> Live context</h2>
      <dl className="ambient-state">
        <div><dt>Windows desktop</dt><dd>{snapshot.locked ? 'Paused · secure or unavailable' : 'Unlocked desktop'}</dd></div>
        <div><dt>Owner</dt><dd>{ownerState}</dd></div>
        <div><dt>Voice mode</dt><dd>{snapshot.voice_state === 'waiting' ? 'Waiting · say JARVIS, wake up' : snapshot.voice_state === 'off' ? 'Off · enable background microphone' : snapshot.voice_state === 'paused' ? 'Paused by privacy or lock' : snapshot.voice_state === 'recovering' || snapshot.voice_state === 'unavailable' ? 'Listener unavailable / recovering' : snapshot.voice_phase === 'active' ? 'Active · no timeout' : 'Starting / standby'}</dd></div>
        <div><dt>Microphone</dt><dd>{snapshot.microphone}</dd></div>
        <div><dt>Webcam</dt><dd><Camera size={15}/>{snapshot.camera}</dd></div>
        <div><dt>Presence estimate</dt><dd>{snapshot.presence ?? '—'}</dd></div>
        <div><dt>Posture estimate</dt><dd>{snapshot.posture ?? '—'}</dd></div>
        <div><dt>Current app</dt><dd>{snapshot.application ?? '—'}</dd></div>
        <div><dt>Time in app</dt><dd>{duration(snapshot.application_seconds)}</dd></div>
        <div><dt>Continuous use</dt><dd>{duration(snapshot.computer_seconds)}</dd></div>
        <div><dt>Inactivity</dt><dd>{duration(snapshot.idle_seconds)}</dd></div>
        <div><dt>Estimated seated time</dt><dd>{duration(snapshot.seated_seconds)}</dd></div>
        <div><dt>Due reminders</dt><dd>{snapshot.due_reminders ?? '—'}</dd></div>
        <div><dt>Battery</dt><dd>{snapshot.battery ? Math.round(snapshot.battery.percent) + '%' : '—'}</dd></div>
      </dl>
      {snapshot.preview_enabled && <div className="ambient-preview">
        {snapshot.preview ? <img src={'data:image/jpeg;base64,' + snapshot.preview} alt="Live local webcam preview"/> : <p>Waiting for a webcam frame…</p>}
      </div>}
      <p className="hud-helper">Camera observations estimate presence and posture. Frames and landmarks are processed locally in memory.</p>
    </section>
    <section className="ambient-section">
      <h2><UserRoundCheck size={16}/> Owner verification</h2>
      {canVerify && <>
        <p className="hud-helper">{onLocalhost ? hello === null ? 'Checking platform authenticator availability…' : hello ? 'Platform authenticator available. Windows chooses the enrolled face or PIN method.' : 'A user-verifying platform authenticator was not reported by this browser.' : <>Windows Hello is available from the <a href={window.location.port === '8000' ? 'http://localhost:8000/dashboard/' : 'http://localhost:5173/'}>localhost dashboard</a> on supported Windows systems.</>}</p>
        {(!snapshot.pin_enrolled || (hello && !snapshot.hello_enrolled)) && <label className="voice-label">Current JARVIS password for enrollment<input type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} maxLength={128}/></label>}
        {onLocalhost && hello && <button type="button" disabled={busy || (!snapshot.hello_enrolled && !password)} onClick={helloAction}>{snapshot.hello_enrolled ? 'Verify with Windows Hello' : 'Enroll Windows Hello'}</button>}
        <form className="ambient-pin" onSubmit={pinAction}>
          <label className="voice-label">{snapshot.pin_enrolled ? 'Ambient PIN' : 'New Ambient PIN (6–12 digits)'}<input type="password" inputMode="numeric" autoComplete="off" pattern="[0-9]{6,12}" maxLength={12} required value={pin} onChange={event => setPin(event.target.value)}/></label>
          <button type="submit" disabled={busy || pin.length < 6 || (!snapshot.pin_enrolled && !password)}>{snapshot.pin_enrolled ? 'Verify PIN' : 'Enroll PIN'}</button>
        </form>
      </>}
    </section>
    <section className="ambient-section">
      <h2><Activity size={16}/> Adaptive performance</h2>
      <div className="ambient-modes">
        {(['balanced', 'gaming', 'performance'] as const).map(mode => <button key={mode} type="button" disabled={busy || blocked} aria-pressed={(settings.performance_mode ?? 'balanced') === mode} onClick={() => update({performance_mode:mode})}>{mode[0].toUpperCase() + mode.slice(1)}</button>)}
      </div>
      <dl className="ambient-state">
        <div><dt>Memory pressure</dt><dd>{snapshot.performance?.pressure ?? 'Unavailable'}</dd></div>
        <div><dt>Available RAM</dt><dd>{snapshot.performance?.available_gib == null ? '—' : snapshot.performance.available_gib + ' GiB'}</dd></div>
        <div><dt>System CPU</dt><dd>{snapshot.performance?.cpu == null ? '—' : snapshot.performance.cpu + '%'}</dd></div>
        <div><dt>Power</dt><dd>{snapshot.performance?.on_battery == null ? 'Unknown' : snapshot.performance.on_battery ? 'On battery' : 'Plugged in'}</dd></div>
        <div><dt>Graphics profile</dt><dd>{snapshot.performance?.graphics ?? 'Low (safe fallback)'}</dd></div>
        <div><dt>Periodic diagnostics</dt><dd>{snapshot.performance ? snapshot.performance.diagnostic_seconds + ' s' : '—'}</dd></div>
      </dl>
      <p className="hud-helper">Automatically reduces optional rendering and periodic diagnostic work under pressure. Voice recognition, wake-up diagnostics, privacy permissions and local commands are unchanged.</p>
    </section>
    <section className="ambient-section">
      <h2><LockKeyhole size={16}/> Privacy controls</h2>
      <div className="ambient-modes">
        <button type="button" disabled={busy || !snapshot.verified} aria-pressed={settings.mode === 'normal'} onClick={() => update({mode:'normal', emergency:false})}>Resume Ambient</button>
        <button type="button" disabled={busy} aria-pressed={settings.mode === 'privacy'} onClick={() => update({mode:'privacy'})}>Privacy mode</button>
        <button type="button" disabled={busy} aria-pressed={settings.mode === 'guest'} onClick={() => update({mode:'guest'})}>Guest mode</button>
      </div>
      {settings.emergency && <p className="hud-error" role="status">Emergency stop active. Verify the owner to resume.</p>}
      <Toggle label="Background wake-word microphone" enabled={settings.microphone} disabled={busy || blocked} update={microphone => update({microphone})}/>
      <p className="hud-helper">Say “JARVIS, wake up” once. Active listening continues until explicit sleep, shutdown, or privacy / Windows lock.</p>
      <Toggle label="Voice interruption (headphones recommended)" enabled={settings.interruptions} disabled={busy || blocked} update={interruptions => update({interruptions})}/>
      <Toggle label="Allow confirmed Groq screen analysis" enabled={settings.screen_vision} disabled={busy || blocked} update={screen_vision => update({screen_vision})}/>
      <Toggle label="Use saved facts in Ambient voice replies" enabled={settings.use_memory} disabled={busy || blocked} update={use_memory => update({use_memory})}/>
      <Toggle label="Track foreground application and inactivity" enabled={settings.activity} disabled={busy || blocked} update={activity => update({activity})}/>
      <Toggle label="Allow webcam presence detection this session" enabled={snapshot.camera_enabled} disabled={busy || blocked} update={camera => update({camera})}/>
      <Toggle label="Show live local camera preview" enabled={snapshot.preview_enabled} disabled={busy || blocked || !snapshot.camera_enabled} update={preview => update({preview})}/>
      <Toggle label="Estimate seated posture" enabled={snapshot.posture_enabled} disabled={busy || blocked || !snapshot.camera_enabled} update={posture => update({posture})}/>
      <Toggle label="Resume wake-word monitoring after Windows unlock" enabled={settings.resume_on_unlock} disabled={busy || blocked} update={resume_on_unlock => update({resume_on_unlock})}/>
    </section>
    <section className="ambient-section">
      <h2><Activity size={16}/> Proactive assistance and wellness</h2>
      <Toggle label="Context and wellness suggestions" enabled={settings.suggestions} disabled={busy || blocked} update={suggestions => update({suggestions})}/>
      <Toggle label="Do not disturb" enabled={settings.dnd} disabled={busy || blocked} update={dnd => update({dnd})}/>
      <Toggle label="Keep a local daily wellness summary" enabled={settings.summary} disabled={busy || blocked} update={summary => update({summary})}/>
      <p className="hud-helper">Use local time in 24-hour format. {snapshot.quiet ? 'Suggestions are quiet now.' : 'Suggestions follow the configured cooldown.'}</p>
      <AmbientSchedule key={[settings.quiet_start,settings.quiet_end,settings.cooldown_minutes].join('-')} settings={settings} disabled={busy || blocked} update={update}/>
      {snapshot.summary && <p className="hud-helper">Today: {duration(snapshot.summary.computer_seconds)} of computer use and {duration(snapshot.summary.seated_estimate_seconds)} of estimated seated time.</p>}
    </section>
  </div>
}
