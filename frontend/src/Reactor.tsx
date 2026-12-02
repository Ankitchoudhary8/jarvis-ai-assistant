import { useEffect, useRef, useState } from 'react'
import { Reactor3D } from './Reactor3D'

const bars = Array.from({ length: 43 }, (_, index) => index)

export function Reactor() { return <Reactor3D /> }export function MicrophoneWaveform({active, reducedMotion}: {active: boolean; reducedMotion: boolean}) {
  const waveform = useRef<HTMLDivElement>(null)
  const [available, setAvailable] = useState<'idle' | 'live' | 'unavailable'>('idle')
  useEffect(() => {
    if (!active) return
    let disposed = false
    let stream: MediaStream | undefined
    let context: AudioContext | undefined
    let frame = 0
    const elements = Array.from(waveform.current?.children || []) as HTMLElement[]
    const sampleInterval = reducedMotion || window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 125 : 42

    async function attach() {
      try {
        if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) throw new Error('Unavailable')
        const mic = await navigator.mediaDevices.getUserMedia({ audio: true })
        if (disposed) { mic.getTracks().forEach(track => track.stop()); return }
        stream = mic
        context = new AudioContext()
        const analyser = context.createAnalyser()
        analyser.fftSize = 512
        context.createMediaStreamSource(mic).connect(analyser)
        await context.resume()
        if (disposed) return
        setAvailable('live')
        const samples = new Float32Array(analyser.fftSize)
        let last = 0
        function draw(now: number) {
          if (now - last >= sampleInterval) {
            last = now
            analyser.getFloatTimeDomainData(samples)
            elements.forEach((element, index) => {
              const from = Math.floor(index / elements.length * samples.length)
              const to = Math.floor((index + 1) / elements.length * samples.length)
              let energy = 0
              for (let i = from; i < to; i++) energy += samples[i] * samples[i]
              const volume = Math.sqrt(energy / (to - from))
              const scale = Math.min(1, Math.max(.07, volume * 5))
              element.style.transform = `scaleY(${scale})`
            })
          }
          frame = requestAnimationFrame(draw)
        }
        frame = requestAnimationFrame(draw)
      } catch {
        stream?.getTracks().forEach(track => track.stop())
        if (context && context.state !== 'closed') void context.close().catch(() => {})
        if (!disposed) setAvailable('unavailable')
      }
    }
    void attach()
    return () => {
      disposed = true
      cancelAnimationFrame(frame)
      stream?.getTracks().forEach(track => track.stop())
      if (context && context.state !== 'closed') void context.close().catch(() => {})
      elements.forEach(element => { element.style.transform = '' })
    }
  }, [active, reducedMotion])
  const label = !active ? 'Microphone idle' : available === 'live' ? 'Microphone signal' : available === 'unavailable' ? 'Microphone level unavailable' : 'Connecting to microphone'
  return <div className="signal-block">
    <div className="signal-wave" ref={waveform} data-live={active && available === 'live'} aria-hidden="true">
      {bars.map(index => <i key={index} />)}
    </div>
    <span className="signal-label">{label}</span>
  </div>
}
