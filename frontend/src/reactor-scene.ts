// Original procedural 3D geometry. No remote assets, sensors or network requests.
type Point = [number, number, number]
type Part = { data: Float32Array; speed: number; kind: number }
const tau = Math.PI * 2
export function makeGeometry(): Part[] {
  const parts: Part[] = []
  let lines: number[] = []
  const line = (a: Point, b: Point, intensity = 1) => lines.push(...a, intensity, ...b, intensity)
  const finish = (speed: number, kind = 0) => { parts.push({data: new Float32Array(lines), speed, kind}); lines = [] }
  const p = (r: number, a: number, z: number): Point => [Math.cos(a)*r, Math.sin(a)*r, z]
  const ring = (r: number, z: number, start = 0, span = tau, steps = 96, strength = .5) => {
    for(let i=0;i<steps;i++) line(p(r,start+span*i/steps,z),p(r,start+span*(i+1)/steps,z),strength)
  }
  const triangle = (r: number, z: number, strength = 1) => {
    for(let i=0;i<3;i++) line(p(r,-Math.PI/2+i*tau/3,z),p(r,-Math.PI/2+(i+1)*tau/3,z),strength)
  }
  // Layered triangular reactor: front and back planes, bevels and internal ribs.
  for (const z of [-.30,-.15,0,.18,.34]) {
    triangle(1.12,z,.9); triangle(.92,z,.5); triangle(.43,z,.95)
  }
  for(let i=0;i<3;i++) {
    const a=-Math.PI/2+i*tau/3, b=a+tau/3
    for (const r of [1.12,.92,.43]) line(p(r,a,-.3),p(r,a,.34),.8)
    const A=p(1.12,a,.34), B=p(1.12,b,.34), C=p(.92,a,.18), D=p(.92,b,.18)
    for(let j=0;j<=16;j++) { const t=j/16; const mix=(u:Point,v:Point):Point=>[u[0]+(v[0]-u[0])*t,u[1]+(v[1]-u[1])*t,u[2]+(v[2]-u[2])*t]; line(mix(A,B),mix(C,D),.65) }
    line(p(.43,a,.34),p(1.12,a,.34),.55)
  }
  finish(0)
  // Mechanical cage and segmented gimbals.
  for (const z of [-.43,.42]) { ring(1.44,z,0,tau,100,.55); ring(1.53,z,0,tau,100,.3) }
  for(let i=0;i<48;i++) {const a=i*tau/48;line(p(1.44,a,-.43),p(1.44,a,.42),i%4===0?.48:.16)}
  finish(0)
  for(let i=0;i<12;i++) {
    const a=i*tau/12; ring(1.69,.1,a,.34,12,.85); ring(1.79,.1,a,.34,12,.55)
    line(p(1.69,a,.1),p(1.79,a,.1),.85);line(p(1.69,a+.34,.1),p(1.79,a+.34,.1),.85)
  }
  for(let i=0;i<120;i++){const a=i*tau/120;line(p(1.89,a,.02),p(i%5===0?2.05:1.95,a,.02),i%5===0?.8:.28)}
  finish(.12)
  for(let i=0;i<8;i++){const a=i*tau/8;ring(2.14,-.22,a,.52,18,.32);ring(2.25,-.22,a,.52,18,.2)}
  finish(-.065)
  // Floor grid in genuine 3D space (not a flat background image).
  for(let i=-9;i<=9;i++) line([i*.65,-1.95,-5.5],[i*.65,-1.95,4],.16)
  for(let i=-8;i<=6;i++) line([-5.85,-1.95,i*.65],[5.85,-1.95,i*.65],.16)
  finish(0,1)
  return parts
}

export function mountReactor(canvas: HTMLCanvasElement): (()=>void) | null {
  const gl=canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false,powerPreference:'low-power'})
  if(!gl) return null
  const shaders: WebGLShader[]=[]
  const buffers: WebGLBuffer[]=[]
  let program: WebGLProgram | null = null
  let raf=0, timer=0, dead=false, visible=true, last=0, phase=0, px=0,py=0, tx=0,ty=0
  const mq=window.matchMedia('(prefers-reduced-motion: reduce)')
  const shell=canvas.closest('.hud-app')
  const vertex=`attribute vec4 a; uniform vec2 tilt; uniform float spin,aspect,kind; varying float power; vec3 rx(vec3 p,float t){return vec3(p.x,p.y*cos(t)-p.z*sin(t),p.y*sin(t)+p.z*cos(t));} vec3 ry(vec3 p,float t){return vec3(p.x*cos(t)+p.z*sin(t),p.y,-p.x*sin(t)+p.z*cos(t));} void main(){vec3 p=a.xyz; if(kind<0.5){p.xy=mat2(cos(spin),sin(spin),-sin(spin),cos(spin))*p.xy; p=ry(rx(p,tilt.y),tilt.x);}else{p=rx(p,-0.10);} float z=7.6-p.z; float f=2.7; gl_Position=vec4(p.x*f/max(aspect,1.0),p.y*f*min(aspect,1.0),z*0.8,z); power=a.w*(0.72+0.28*clamp((p.z+1.0)/2.0,0.0,1.0));}`
  const fragment=`precision mediump float; uniform vec3 tint; uniform float glow; varying float power; void main(){gl_FragColor=vec4(tint,clamp(power*glow,0.0,1.0));}`
  function shader(type:number,source:string){const s=gl!.createShader(type);if(!s)throw Error('shader');shaders.push(s);gl!.shaderSource(s,source);gl!.compileShader(s);if(!gl!.getShaderParameter(s,gl!.COMPILE_STATUS))throw Error('compile');return s}
  function release(){if(dead)return;dead=true;cancelAnimationFrame(raf);window.clearTimeout(timer);observer?.disconnect();visibility?.disconnect();watch?.disconnect();window.removeEventListener('pointermove',pointer);document.removeEventListener('visibilitychange',schedule);mq.removeEventListener('change',schedule);canvas.removeEventListener('webglcontextlost',lost);buffers.forEach(b=>gl!.deleteBuffer(b));shaders.forEach(s=>gl!.deleteShader(s));if(program)gl!.deleteProgram(program);delete canvas.dataset.ready}
  let observer:ResizeObserver|undefined,visibility:IntersectionObserver|undefined,watch:MutationObserver|undefined
  const pointer=(e:PointerEvent)=>{if(mq.matches||shell?.getAttribute('data-reduced')==='true')return;const r=canvas.getBoundingClientRect();tx=Math.max(-1,Math.min(1,(e.clientX-r.left-r.width/2)/Math.max(r.width/2,1)));ty=Math.max(-1,Math.min(1,(e.clientY-r.top-r.height/2)/Math.max(r.height/2,1)))}
  const lost=(e:Event)=>{e.preventDefault();release()}
  let draw:(now:number)=>void=()=>{}
  // Lower background drawing cost; microphone and other services are unaffected.
  function schedule(){cancelAnimationFrame(raf);window.clearTimeout(timer);if(!dead&&!document.hidden&&visible)raf=requestAnimationFrame(draw)}
  function nextFrame(delay:number){
    if(dead||document.hidden||!visible)return
    timer=window.setTimeout(()=>{if(!dead&&!document.hidden&&visible)raf=requestAnimationFrame(draw)},Math.max(0,delay))
  }
  try {
    program=gl.createProgram();if(!program)throw Error('program');gl.attachShader(program,shader(gl.VERTEX_SHADER,vertex));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error('link');gl.useProgram(program)
    const a=gl.getAttribLocation(program,'a');gl.enableVertexAttribArray(a)
    const uniform=(n:string)=>gl.getUniformLocation(program!,n)
    const tilt=uniform('tilt'),spin=uniform('spin'),aspect=uniform('aspect'),kind=uniform('kind'),tint=uniform('tint'),glow=uniform('glow')
    const batches=makeGeometry().map(part=>{const b=gl.createBuffer();if(!b)throw Error('buffer');buffers.push(b);gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,part.data,gl.STATIC_DRAW);return {...part,buffer:b}})
    gl.clearColor(0,0,0,0);gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA)
    draw=(now:number)=>{
      if(dead||document.hidden||!visible)return
      const reduced=mq.matches||shell?.getAttribute('data-reduced')==='true'
      const state=shell?.getAttribute('data-status'),accent=shell?.getAttribute('data-accent')
      const busy=state==='thinking'||state==='speaking'
      const quality=shell?.getAttribute('data-graphics') ?? 'low'
      const interval=quality==='high'?(busy?1000/30:1000/24):quality==='balanced'?(busy?1000/24:1000/15):(busy?1000/15:1000/8)
      if(!reduced&&last&&now-last<interval-1){nextFrame(interval-(now-last));return}
      const dt=last?Math.min(.1,(now-last)/1000):0;last=now
      if(!reduced){phase+=dt;px+=(tx-px)*.06;py+=(ty-py)*.06}
      const ratio=Math.min(window.devicePixelRatio||1,quality==='high'?1.5:quality==='balanced'?(busy?1.25:1):.75),w=Math.max(1,Math.round(canvas.clientWidth*ratio)),h=Math.max(1,Math.round(canvas.clientHeight*ratio))
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
      gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT);gl.uniform1f(aspect,w/h)
      const colors: [number,number,number]=accent==='amber'?[1,.78,.43]:accent==='violet'?[.76,.62,1]:[.32,.89,1]
      const energy=state==='thinking'||state==='speaking'||state==='listening'?1.22:state==='active'?1.05:.85
      gl.uniform3fv(tint,colors);gl.uniform1f(glow,energy*(reduced?1:.96+.04*Math.sin(phase*2)))
      for(const batch of batches){gl.bindBuffer(gl.ARRAY_BUFFER,batch.buffer);gl.vertexAttribPointer(a,4,gl.FLOAT,false,0,0);gl.uniform1f(kind,batch.kind);gl.uniform2f(tilt,.35+(reduced?0:px*.23+Math.sin(phase*.35)*.10),-.13+(reduced?0:py*.16));gl.uniform1f(spin,reduced?0:phase*batch.speed*energy);gl.drawArrays(gl.LINES,0,batch.data.length/4)}
      canvas.dataset.ready='true'
      if(!reduced)nextFrame(Math.max(0,interval-(performance.now()-now)-8))
    }
    observer=new ResizeObserver(schedule);observer.observe(canvas)
    if('IntersectionObserver' in window){visibility=new IntersectionObserver(entries=>{visible=entries[0]?.isIntersecting??true;schedule()});visibility.observe(canvas)}
    if(shell){watch=new MutationObserver(schedule);watch.observe(shell,{attributes:true,attributeFilter:['data-status','data-accent','data-reduced','data-graphics']})}
    window.addEventListener('pointermove',pointer,{passive:true});document.addEventListener('visibilitychange',schedule);mq.addEventListener('change',schedule);canvas.addEventListener('webglcontextlost',lost);schedule();return release
  } catch {release();return null}
}
