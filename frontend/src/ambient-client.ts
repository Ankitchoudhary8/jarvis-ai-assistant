import { useEffect, useState } from 'react'

export type AmbientSettings = {
  microphone: boolean
  performance_mode?: 'balanced' | 'gaming' | 'performance'
  activity: boolean
  continuous: boolean
  interruptions: boolean
  screen_vision: boolean
  use_memory: boolean
  suggestions: boolean
  summary: boolean
  resume_on_unlock: boolean
  dnd: boolean
  emergency: boolean
  mode: 'normal' | 'privacy' | 'guest'
  cooldown_minutes: number
  quiet_start: number
  quiet_end: number
}

export type AmbientSnapshot = {
  voice_phase: 'active' | 'standby'
  performance?: { mode: 'balanced' | 'gaming' | 'performance'; pressure: string; cpu: number | null; ram: number | null; available_gib: number | null; on_battery: boolean | null; graphics: 'low' | 'balanced' | 'high'; diagnostic_seconds: number } | null
  voice_state?: 'paused' | 'browser' | 'off' | 'unavailable' | 'recovering' | 'starting' | 'speaking' | 'thinking' | 'listening' | 'waiting'
  running: boolean
  locked: boolean
  enrolled: boolean
  claimed: boolean
  verified: boolean
  method: string | null
  pin_enrolled: boolean
  hello_enrolled: boolean
  quiet: boolean
  settings: AmbientSettings
  camera_enabled: boolean
  preview_enabled: boolean
  posture_enabled: boolean
  microphone: string
  camera: string
  presence: string | null
  posture: string | null
  preview: string | null
  application: string | null
  application_seconds: number | null
  computer_seconds: number | null
  idle_seconds: number | null
  seated_seconds: number | null
  battery: { percent: number; plugged: boolean | null } | null
  due_reminders: number | null
  suggestion: string | null
  summary: { computer_seconds: number; seated_estimate_seconds: number } | null
}

export type AmbientChange = Partial<AmbientSettings & {camera: boolean; preview: boolean; posture: boolean}>

export function useAmbient(token: string) {
  const [snapshot, setSnapshot] = useState<AmbientSnapshot | null>(null)
  const [connection, setConnection] = useState<'connecting' | 'connected' | 'disconnected'>('connecting')
  useEffect(() => {
    let disposed = false
    let timer: number
    let socket: WebSocket
    function connect() {
      if (disposed) return
      socket = new WebSocket((window.location.port === '8000' ? window.location.origin.replace(/^http/, 'ws') : 'ws://127.0.0.1:8000') + '/ambient/ws')
      socket.onopen = () => { if (!disposed) socket.send(token) }
      socket.onmessage = event => {
        if (disposed || typeof event.data !== 'string') return
        try {
          const data = JSON.parse(event.data)
          if (typeof data?.running !== 'boolean' || !data.settings) return
          setSnapshot(data)
          setConnection('connected')
        } catch { /* Ignore invalid transport events. */ }
      }
      socket.onclose = () => {
        if (disposed) return
        setSnapshot(null)
        setConnection('disconnected')
        timer = window.setTimeout(connect, 3500)
      }
    }
    connect()
    return () => {
      disposed = true
      window.clearTimeout(timer)
      socket?.close()
    }
  }, [token])
  return {snapshot, connection}
}
