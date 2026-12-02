import { useEffect, useRef } from 'react'
import { mountReactor } from './reactor-scene'
import './Reactor3D.css'

export function Reactor3D() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (!ref.current) return
    return mountReactor(ref.current) ?? undefined
  }, [])
  return <div className="wireframe-reactor" aria-hidden="true">
    <div className="wireframe-glow" />
    <svg className="wireframe-fallback" viewBox="0 0 400 300" fill="none">
      {[100,110,122,133].map(r=><circle key={r} cx="200" cy="145" r={r} stroke="currentColor" strokeOpacity=".38" strokeDasharray={r===133?'2 6':undefined}/>)}
      <path d="M123 102H277L200 235Z M138 111H262L200 218Z M163 127H237L200 191Z" stroke="currentColor" strokeWidth="2"/>
      <path d="M123 102L138 111M277 102L262 111M200 235L200 218" stroke="currentColor"/>
    </svg>
    <canvas ref={ref} className="wireframe-canvas" />
    <span className="wireframe-id">ARC / 01 <i /> HOLOGRAPHIC CORE</span>
    <span className="wireframe-axis">X · Y · Z</span>
  </div>
}
