import type { AmbientSnapshot } from './ambient-client'

type Connection = 'connecting' | 'connected' | 'disconnected'
export function backgroundVoiceView(snapshot: AmbientSnapshot | null, connection: Connection) {
  const base = {useBackground: true, reactor: 'STANDBY', label: 'Voice status unavailable', detail: 'Connecting to the background voice service. No live microphone status yet.', canWake: false, canSleep: false}
  if (!snapshot || connection !== 'connected') return base
  const state = snapshot.voice_state
  const canWake = snapshot.enrolled && snapshot.verified && snapshot.running && !snapshot.locked && snapshot.settings.microphone && snapshot.settings.mode === 'normal' && !snapshot.settings.emergency && !['browser','paused','unavailable'].includes(state ?? 'unavailable') && snapshot.voice_phase !== 'active'
  const canSleep = snapshot.enrolled && snapshot.voice_phase === 'active' && snapshot.running && !snapshot.locked && !snapshot.settings.emergency
  const result = {...base, canWake, canSleep}
  switch (state) {
    case 'off':
    case 'browser': return {...result, useBackground: false, label: 'Background microphone off', detail: 'Enable Ambient microphone for permanent listening.'}
    case 'paused': return {...result, label: 'Privacy / lock paused', detail: 'Monitoring is paused. Review Ambient permissions.'}
    case 'waiting': return {...result, label: 'Wake word ready', detail: 'Say “JARVIS, wake up” once.'}
    case 'starting': return {...result, reactor: 'THINKING', label: 'Starting voice service', detail: snapshot.microphone}
    case 'listening': return {...result, reactor: 'LISTENING', label: 'Continuous listening', detail: 'Ready for your next command. No wake word needed.'}
    case 'speaking': return {...result, reactor: 'SPEAKING', label: 'Speaking', detail: 'Background voice output is active.'}
    case 'thinking': return {...result, reactor: 'THINKING', label: 'Processing', detail: 'Working on your command.'}
    case 'recovering': return {...result, label: 'Listener recovering', detail: snapshot.microphone + ' · automatic retry enabled.'}
    case 'unavailable': return {...result, label: 'Voice service unavailable', detail: 'Ambient supervisor is not running.'}
    default: return {...result, detail: 'Voice status protocol mismatch. Restart the updated JARVIS application.'}
  }
}
