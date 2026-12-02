"""JARVIS Phase 2A: read-only local resource baseline and bounded 3D optimization.
Run from the existing project root. No process termination, credential reads or network calls.
"""
import argparse
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
import os
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit, unquote

OLD = "// Original procedural 3D geometry. No remote assets, sensors or network requests.\ntype Point = [number, number, number]\ntype Part = { data: Float32Array; speed: number; kind: number }\nconst tau = Math.PI * 2\nexport function makeGeometry(): Part[] {\n  const parts: Part[] = []\n  let lines: number[] = []\n  const line = (a: Point, b: Point, intensity = 1) => lines.push(...a, intensity, ...b, intensity)\n  const finish = (speed: number, kind = 0) => { parts.push({data: new Float32Array(lines), speed, kind}); lines = [] }\n  const p = (r: number, a: number, z: number): Point => [Math.cos(a)*r, Math.sin(a)*r, z]\n  const ring = (r: number, z: number, start = 0, span = tau, steps = 96, strength = .5) => {\n    for(let i=0;i<steps;i++) line(p(r,start+span*i/steps,z),p(r,start+span*(i+1)/steps,z),strength)\n  }\n  const triangle = (r: number, z: number, strength = 1) => {\n    for(let i=0;i<3;i++) line(p(r,-Math.PI/2+i*tau/3,z),p(r,-Math.PI/2+(i+1)*tau/3,z),strength)\n  }\n  // Layered triangular reactor: front and back planes, bevels and internal ribs.\n  for (const z of [-.30,-.15,0,.18,.34]) {\n    triangle(1.12,z,.9); triangle(.92,z,.5); triangle(.43,z,.95)\n  }\n  for(let i=0;i<3;i++) {\n    const a=-Math.PI/2+i*tau/3, b=a+tau/3\n    for (const r of [1.12,.92,.43]) line(p(r,a,-.3),p(r,a,.34),.8)\n    const A=p(1.12,a,.34), B=p(1.12,b,.34), C=p(.92,a,.18), D=p(.92,b,.18)\n    for(let j=0;j<=16;j++) { const t=j/16; const mix=(u:Point,v:Point):Point=>[u[0]+(v[0]-u[0])*t,u[1]+(v[1]-u[1])*t,u[2]+(v[2]-u[2])*t]; line(mix(A,B),mix(C,D),.65) }\n    line(p(.43,a,.34),p(1.12,a,.34),.55)\n  }\n  finish(0)\n  // Mechanical cage and segmented gimbals.\n  for (const z of [-.43,.42]) { ring(1.44,z,0,tau,100,.55); ring(1.53,z,0,tau,100,.3) }\n  for(let i=0;i<48;i++) {const a=i*tau/48;line(p(1.44,a,-.43),p(1.44,a,.42),i%4===0?.48:.16)}\n  finish(0)\n  for(let i=0;i<12;i++) {\n    const a=i*tau/12; ring(1.69,.1,a,.34,12,.85); ring(1.79,.1,a,.34,12,.55)\n    line(p(1.69,a,.1),p(1.79,a,.1),.85);line(p(1.69,a+.34,.1),p(1.79,a+.34,.1),.85)\n  }\n  for(let i=0;i<120;i++){const a=i*tau/120;line(p(1.89,a,.02),p(i%5===0?2.05:1.95,a,.02),i%5===0?.8:.28)}\n  finish(.12)\n  for(let i=0;i<8;i++){const a=i*tau/8;ring(2.14,-.22,a,.52,18,.32);ring(2.25,-.22,a,.52,18,.2)}\n  finish(-.065)\n  // Floor grid in genuine 3D space (not a flat background image).\n  for(let i=-9;i<=9;i++) line([i*.65,-1.95,-5.5],[i*.65,-1.95,4],.16)\n  for(let i=-8;i<=6;i++) line([-5.85,-1.95,i*.65],[5.85,-1.95,i*.65],.16)\n  finish(0,1)\n  return parts\n}\n\nexport function mountReactor(canvas: HTMLCanvasElement): (()=>void) | null {\n  const gl=canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false,powerPreference:'low-power'})\n  if(!gl) return null\n  const shaders: WebGLShader[]=[]\n  const buffers: WebGLBuffer[]=[]\n  let program: WebGLProgram | null = null\n  let raf=0, dead=false, visible=true, last=0, phase=0, px=0,py=0, tx=0,ty=0\n  const mq=window.matchMedia('(prefers-reduced-motion: reduce)')\n  const shell=canvas.closest('.hud-app')\n  const vertex=`attribute vec4 a; uniform vec2 tilt; uniform float spin,aspect,kind; varying float power; vec3 rx(vec3 p,float t){return vec3(p.x,p.y*cos(t)-p.z*sin(t),p.y*sin(t)+p.z*cos(t));} vec3 ry(vec3 p,float t){return vec3(p.x*cos(t)+p.z*sin(t),p.y,-p.x*sin(t)+p.z*cos(t));} void main(){vec3 p=a.xyz; if(kind<0.5){p.xy=mat2(cos(spin),sin(spin),-sin(spin),cos(spin))*p.xy; p=ry(rx(p,tilt.y),tilt.x);}else{p=rx(p,-0.10);} float z=7.6-p.z; float f=2.7; gl_Position=vec4(p.x*f/max(aspect,1.0),p.y*f*min(aspect,1.0),z*0.8,z); power=a.w*(0.72+0.28*clamp((p.z+1.0)/2.0,0.0,1.0));}`\n  const fragment=`precision mediump float; uniform vec3 tint; uniform float glow; varying float power; void main(){gl_FragColor=vec4(tint,clamp(power*glow,0.0,1.0));}`\n  function shader(type:number,source:string){const s=gl!.createShader(type);if(!s)throw Error('shader');shaders.push(s);gl!.shaderSource(s,source);gl!.compileShader(s);if(!gl!.getShaderParameter(s,gl!.COMPILE_STATUS))throw Error('compile');return s}\n  function release(){if(dead)return;dead=true;cancelAnimationFrame(raf);observer?.disconnect();visibility?.disconnect();watch?.disconnect();window.removeEventListener('pointermove',pointer);document.removeEventListener('visibilitychange',schedule);mq.removeEventListener('change',schedule);canvas.removeEventListener('webglcontextlost',lost);buffers.forEach(b=>gl!.deleteBuffer(b));shaders.forEach(s=>gl!.deleteShader(s));if(program)gl!.deleteProgram(program);delete canvas.dataset.ready}\n  let observer:ResizeObserver|undefined,visibility:IntersectionObserver|undefined,watch:MutationObserver|undefined\n  const pointer=(e:PointerEvent)=>{if(mq.matches||shell?.getAttribute('data-reduced')==='true')return;const r=canvas.getBoundingClientRect();tx=Math.max(-1,Math.min(1,(e.clientX-r.left-r.width/2)/Math.max(r.width/2,1)));ty=Math.max(-1,Math.min(1,(e.clientY-r.top-r.height/2)/Math.max(r.height/2,1)))}\n  const lost=(e:Event)=>{e.preventDefault();release()}\n  let draw:(now:number)=>void=()=>{}\n  function schedule(){cancelAnimationFrame(raf);if(!dead&&!document.hidden&&visible)raf=requestAnimationFrame(draw)}\n  try {\n    program=gl.createProgram();if(!program)throw Error('program');gl.attachShader(program,shader(gl.VERTEX_SHADER,vertex));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error('link');gl.useProgram(program)\n    const a=gl.getAttribLocation(program,'a');gl.enableVertexAttribArray(a)\n    const uniform=(n:string)=>gl.getUniformLocation(program!,n)\n    const tilt=uniform('tilt'),spin=uniform('spin'),aspect=uniform('aspect'),kind=uniform('kind'),tint=uniform('tint'),glow=uniform('glow')\n    const batches=makeGeometry().map(part=>{const b=gl.createBuffer();if(!b)throw Error('buffer');buffers.push(b);gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,part.data,gl.STATIC_DRAW);return {...part,buffer:b}})\n    gl.clearColor(0,0,0,0);gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA)\n    draw=(now:number)=>{\n      if(dead||document.hidden||!visible)return\n      const reduced=mq.matches||shell?.getAttribute('data-reduced')==='true'\n      if(!reduced&&last&&now-last<33){raf=requestAnimationFrame(draw);return}\n      const dt=last?Math.min(.1,(now-last)/1000):0;last=now\n      if(!reduced){phase+=dt;px+=(tx-px)*.06;py+=(ty-py)*.06}\n      const ratio=Math.min(window.devicePixelRatio||1,1.5),w=Math.max(1,Math.round(canvas.clientWidth*ratio)),h=Math.max(1,Math.round(canvas.clientHeight*ratio))\n      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}\n      gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT);gl.uniform1f(aspect,w/h)\n      const state=shell?.getAttribute('data-status'),accent=shell?.getAttribute('data-accent')\n      const colors: [number,number,number]=accent==='amber'?[1,.78,.43]:accent==='violet'?[.76,.62,1]:[.32,.89,1]\n      const energy=state==='thinking'||state==='speaking'||state==='listening'?1.22:state==='active'?1.05:.85\n      gl.uniform3fv(tint,colors);gl.uniform1f(glow,energy*(reduced?1:.96+.04*Math.sin(phase*2)))\n      for(const batch of batches){gl.bindBuffer(gl.ARRAY_BUFFER,batch.buffer);gl.vertexAttribPointer(a,4,gl.FLOAT,false,0,0);gl.uniform1f(kind,batch.kind);gl.uniform2f(tilt,.35+(reduced?0:px*.23+Math.sin(phase*.35)*.10),-.13+(reduced?0:py*.16));gl.uniform1f(spin,reduced?0:phase*batch.speed*energy);gl.drawArrays(gl.LINES,0,batch.data.length/4)}\n      canvas.dataset.ready='true'\n      if(!reduced)raf=requestAnimationFrame(draw)\n    }\n    observer=new ResizeObserver(schedule);observer.observe(canvas)\n    if('IntersectionObserver' in window){visibility=new IntersectionObserver(entries=>{visible=entries[0]?.isIntersecting??true;schedule()});visibility.observe(canvas)}\n    if(shell){watch=new MutationObserver(schedule);watch.observe(shell,{attributes:true,attributeFilter:['data-status','data-accent','data-reduced']})}\n    window.addEventListener('pointermove',pointer,{passive:true});document.addEventListener('visibilitychange',schedule);mq.addEventListener('change',schedule);canvas.addEventListener('webglcontextlost',lost);schedule();return release\n  } catch {release();return null}\n}\n"
NEW = "// Original procedural 3D geometry. No remote assets, sensors or network requests.\ntype Point = [number, number, number]\ntype Part = { data: Float32Array; speed: number; kind: number }\nconst tau = Math.PI * 2\nexport function makeGeometry(): Part[] {\n  const parts: Part[] = []\n  let lines: number[] = []\n  const line = (a: Point, b: Point, intensity = 1) => lines.push(...a, intensity, ...b, intensity)\n  const finish = (speed: number, kind = 0) => { parts.push({data: new Float32Array(lines), speed, kind}); lines = [] }\n  const p = (r: number, a: number, z: number): Point => [Math.cos(a)*r, Math.sin(a)*r, z]\n  const ring = (r: number, z: number, start = 0, span = tau, steps = 96, strength = .5) => {\n    for(let i=0;i<steps;i++) line(p(r,start+span*i/steps,z),p(r,start+span*(i+1)/steps,z),strength)\n  }\n  const triangle = (r: number, z: number, strength = 1) => {\n    for(let i=0;i<3;i++) line(p(r,-Math.PI/2+i*tau/3,z),p(r,-Math.PI/2+(i+1)*tau/3,z),strength)\n  }\n  // Layered triangular reactor: front and back planes, bevels and internal ribs.\n  for (const z of [-.30,-.15,0,.18,.34]) {\n    triangle(1.12,z,.9); triangle(.92,z,.5); triangle(.43,z,.95)\n  }\n  for(let i=0;i<3;i++) {\n    const a=-Math.PI/2+i*tau/3, b=a+tau/3\n    for (const r of [1.12,.92,.43]) line(p(r,a,-.3),p(r,a,.34),.8)\n    const A=p(1.12,a,.34), B=p(1.12,b,.34), C=p(.92,a,.18), D=p(.92,b,.18)\n    for(let j=0;j<=16;j++) { const t=j/16; const mix=(u:Point,v:Point):Point=>[u[0]+(v[0]-u[0])*t,u[1]+(v[1]-u[1])*t,u[2]+(v[2]-u[2])*t]; line(mix(A,B),mix(C,D),.65) }\n    line(p(.43,a,.34),p(1.12,a,.34),.55)\n  }\n  finish(0)\n  // Mechanical cage and segmented gimbals.\n  for (const z of [-.43,.42]) { ring(1.44,z,0,tau,100,.55); ring(1.53,z,0,tau,100,.3) }\n  for(let i=0;i<48;i++) {const a=i*tau/48;line(p(1.44,a,-.43),p(1.44,a,.42),i%4===0?.48:.16)}\n  finish(0)\n  for(let i=0;i<12;i++) {\n    const a=i*tau/12; ring(1.69,.1,a,.34,12,.85); ring(1.79,.1,a,.34,12,.55)\n    line(p(1.69,a,.1),p(1.79,a,.1),.85);line(p(1.69,a+.34,.1),p(1.79,a+.34,.1),.85)\n  }\n  for(let i=0;i<120;i++){const a=i*tau/120;line(p(1.89,a,.02),p(i%5===0?2.05:1.95,a,.02),i%5===0?.8:.28)}\n  finish(.12)\n  for(let i=0;i<8;i++){const a=i*tau/8;ring(2.14,-.22,a,.52,18,.32);ring(2.25,-.22,a,.52,18,.2)}\n  finish(-.065)\n  // Floor grid in genuine 3D space (not a flat background image).\n  for(let i=-9;i<=9;i++) line([i*.65,-1.95,-5.5],[i*.65,-1.95,4],.16)\n  for(let i=-8;i<=6;i++) line([-5.85,-1.95,i*.65],[5.85,-1.95,i*.65],.16)\n  finish(0,1)\n  return parts\n}\n\nexport function mountReactor(canvas: HTMLCanvasElement): (()=>void) | null {\n  const gl=canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false,powerPreference:'low-power'})\n  if(!gl) return null\n  const shaders: WebGLShader[]=[]\n  const buffers: WebGLBuffer[]=[]\n  let program: WebGLProgram | null = null\n  let raf=0, timer=0, dead=false, visible=true, last=0, phase=0, px=0,py=0, tx=0,ty=0\n  const mq=window.matchMedia('(prefers-reduced-motion: reduce)')\n  const shell=canvas.closest('.hud-app')\n  const vertex=`attribute vec4 a; uniform vec2 tilt; uniform float spin,aspect,kind; varying float power; vec3 rx(vec3 p,float t){return vec3(p.x,p.y*cos(t)-p.z*sin(t),p.y*sin(t)+p.z*cos(t));} vec3 ry(vec3 p,float t){return vec3(p.x*cos(t)+p.z*sin(t),p.y,-p.x*sin(t)+p.z*cos(t));} void main(){vec3 p=a.xyz; if(kind<0.5){p.xy=mat2(cos(spin),sin(spin),-sin(spin),cos(spin))*p.xy; p=ry(rx(p,tilt.y),tilt.x);}else{p=rx(p,-0.10);} float z=7.6-p.z; float f=2.7; gl_Position=vec4(p.x*f/max(aspect,1.0),p.y*f*min(aspect,1.0),z*0.8,z); power=a.w*(0.72+0.28*clamp((p.z+1.0)/2.0,0.0,1.0));}`\n  const fragment=`precision mediump float; uniform vec3 tint; uniform float glow; varying float power; void main(){gl_FragColor=vec4(tint,clamp(power*glow,0.0,1.0));}`\n  function shader(type:number,source:string){const s=gl!.createShader(type);if(!s)throw Error('shader');shaders.push(s);gl!.shaderSource(s,source);gl!.compileShader(s);if(!gl!.getShaderParameter(s,gl!.COMPILE_STATUS))throw Error('compile');return s}\n  function release(){if(dead)return;dead=true;cancelAnimationFrame(raf);window.clearTimeout(timer);observer?.disconnect();visibility?.disconnect();watch?.disconnect();window.removeEventListener('pointermove',pointer);document.removeEventListener('visibilitychange',schedule);mq.removeEventListener('change',schedule);canvas.removeEventListener('webglcontextlost',lost);buffers.forEach(b=>gl!.deleteBuffer(b));shaders.forEach(s=>gl!.deleteShader(s));if(program)gl!.deleteProgram(program);delete canvas.dataset.ready}\n  let observer:ResizeObserver|undefined,visibility:IntersectionObserver|undefined,watch:MutationObserver|undefined\n  const pointer=(e:PointerEvent)=>{if(mq.matches||shell?.getAttribute('data-reduced')==='true')return;const r=canvas.getBoundingClientRect();tx=Math.max(-1,Math.min(1,(e.clientX-r.left-r.width/2)/Math.max(r.width/2,1)));ty=Math.max(-1,Math.min(1,(e.clientY-r.top-r.height/2)/Math.max(r.height/2,1)))}\n  const lost=(e:Event)=>{e.preventDefault();release()}\n  let draw:(now:number)=>void=()=>{}\n  // Lower background drawing cost; microphone and other services are unaffected.\n  function schedule(){cancelAnimationFrame(raf);window.clearTimeout(timer);if(!dead&&!document.hidden&&visible)raf=requestAnimationFrame(draw)}\n  function nextFrame(delay:number){\n    if(dead||document.hidden||!visible)return\n    timer=window.setTimeout(()=>{if(!dead&&!document.hidden&&visible)raf=requestAnimationFrame(draw)},Math.max(0,delay))\n  }\n  try {\n    program=gl.createProgram();if(!program)throw Error('program');gl.attachShader(program,shader(gl.VERTEX_SHADER,vertex));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error('link');gl.useProgram(program)\n    const a=gl.getAttribLocation(program,'a');gl.enableVertexAttribArray(a)\n    const uniform=(n:string)=>gl.getUniformLocation(program!,n)\n    const tilt=uniform('tilt'),spin=uniform('spin'),aspect=uniform('aspect'),kind=uniform('kind'),tint=uniform('tint'),glow=uniform('glow')\n    const batches=makeGeometry().map(part=>{const b=gl.createBuffer();if(!b)throw Error('buffer');buffers.push(b);gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,part.data,gl.STATIC_DRAW);return {...part,buffer:b}})\n    gl.clearColor(0,0,0,0);gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA)\n    draw=(now:number)=>{\n      if(dead||document.hidden||!visible)return\n      const reduced=mq.matches||shell?.getAttribute('data-reduced')==='true'\n      const state=shell?.getAttribute('data-status'),accent=shell?.getAttribute('data-accent')\n      const busy=state==='thinking'||state==='speaking'\n      const interval=busy?1000/24:1000/15\n      if(!reduced&&last&&now-last<interval-1){nextFrame(interval-(now-last));return}\n      const dt=last?Math.min(.1,(now-last)/1000):0;last=now\n      if(!reduced){phase+=dt;px+=(tx-px)*.06;py+=(ty-py)*.06}\n      const ratio=Math.min(window.devicePixelRatio||1,busy?1.25:1),w=Math.max(1,Math.round(canvas.clientWidth*ratio)),h=Math.max(1,Math.round(canvas.clientHeight*ratio))\n      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}\n      gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT);gl.uniform1f(aspect,w/h)\n      const colors: [number,number,number]=accent==='amber'?[1,.78,.43]:accent==='violet'?[.76,.62,1]:[.32,.89,1]\n      const energy=state==='thinking'||state==='speaking'||state==='listening'?1.22:state==='active'?1.05:.85\n      gl.uniform3fv(tint,colors);gl.uniform1f(glow,energy*(reduced?1:.96+.04*Math.sin(phase*2)))\n      for(const batch of batches){gl.bindBuffer(gl.ARRAY_BUFFER,batch.buffer);gl.vertexAttribPointer(a,4,gl.FLOAT,false,0,0);gl.uniform1f(kind,batch.kind);gl.uniform2f(tilt,.35+(reduced?0:px*.23+Math.sin(phase*.35)*.10),-.13+(reduced?0:py*.16));gl.uniform1f(spin,reduced?0:phase*batch.speed*energy);gl.drawArrays(gl.LINES,0,batch.data.length/4)}\n      canvas.dataset.ready='true'\n      if(!reduced)nextFrame(Math.max(0,interval-(performance.now()-now)-8))\n    }\n    observer=new ResizeObserver(schedule);observer.observe(canvas)\n    if('IntersectionObserver' in window){visibility=new IntersectionObserver(entries=>{visible=entries[0]?.isIntersecting??true;schedule()});visibility.observe(canvas)}\n    if(shell){watch=new MutationObserver(schedule);watch.observe(shell,{attributes:true,attributeFilter:['data-status','data-accent','data-reduced']})}\n    window.addEventListener('pointermove',pointer,{passive:true});document.addEventListener('visibilitychange',schedule);mq.addEventListener('change',schedule);canvas.addEventListener('webglcontextlost',lost);schedule();return release\n  } catch {release();return null}\n}\n"


def classify(name, cmd, exe, root):
    # Use paths in memory solely to attribute this workspace; never print them.
    norm = lambda s: str(s).replace('\\', '/').casefold()
    prefix = norm(root).rstrip('/') + '/'
    values = [norm(exe or ''), *(norm(c) for c in cmd or [])]
    scoped = any(v.startswith(prefix) or prefix in v for v in values)
    if not scoped:
        return None
    text = ' '.join(values)
    if 'ambient_worker.py' in text:
        return 'camera worker' if any(v == 'camera' for v in values) else 'voice worker' if any(v == 'microphone' for v in values) else 'ambient worker'
    if 'uvicorn' in text or 'run_desktop.py' in text:
        return 'backend / supervisor'
    if 'jarvis.exe' in text or 'desktophost' in text:
        return 'desktop host'
    if 'vite' in text or 'node_modules' in text:
        return 'frontend development'
    if 'jarvis' in text and name.casefold() in {'python.exe','pythonw.exe','powershell.exe','pwsh.exe','cmd.exe'}:
        return 'other workspace process'
    return None


def profile(root, seconds):
    import psutil
    own = psutil.Process(os.getpid())
    procs = {}
    for proc in psutil.process_iter(['name','cmdline','exe','ppid']):
        try:
            if proc.pid == own.pid:
                continue
            info = proc.info
            label = classify(info['name'] or '',info['cmdline'],info['exe'],root)
            procs[proc.pid] = (proc, info['name'] or 'unknown', info['ppid'], label)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    # Attribute children of known project processes without reading or exposing command lines.
    for _ in range(len(procs)):
        changed = False
        for pid,(proc,name,ppid,label) in list(procs.items()):
            parent = procs.get(ppid)
            if label is None and parent and parent[3]:
                procs[pid] = (proc,name,ppid,'workspace child'); changed = True
        if not changed: break
    psutil.cpu_percent(None)
    for proc,*_ in procs.values():
        try: proc.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied): pass
    print(f'Sampling CPU over {seconds} seconds; use the normal JARVIS workload during the sample.', flush=True)
    time.sleep(seconds)
    cpu = psutil.cpu_percent(None)
    mem = psutil.virtual_memory()
    count = psutil.cpu_count() or 1
    rows = []
    for pid,(proc,name,ppid,label) in procs.items():
        try:
            rows.append((proc.memory_info().rss / 1048576, proc.cpu_percent(None)/count, name, pid, label))
        except (psutil.NoSuchProcess, psutil.AccessDenied): pass
    print(f'SYSTEM CPU {cpu:.1f}% | RAM {mem.percent:.1f}% | available {mem.available/1073741824:.2f} GiB / total {mem.total/1073741824:.2f} GiB')
    print('WORKSPACE PROCESSES (best effort; RSS may count shared memory more than once)')
    for rss,pcpu,name,pid,label in sorted((r for r in rows if r[4]),reverse=True):
        print(f'{label:26} PID {pid:6} RSS {rss:8.1f} MiB | CPU {pcpu:5.1f}%')
    if not any(r[4] for r in rows): print('No workspace processes attributed. Start JARVIS for a useful baseline.')
    print('TOP SYSTEM PROCESSES BY RSS (process names only; no paths or command lines)')
    for rss,pcpu,name,pid,label in sorted(rows,reverse=True)[:12]:
        print(f'{name:26} PID {pid:6} RSS {rss:8.1f} MiB | CPU {pcpu:5.1f}%')
    print('PROFILE COMPLETE — no settings or processes changed.')


class Assets(HTMLParser):
    def __init__(self):
        super().__init__(); self.items=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='script' and a.get('type')=='module' and a.get('src'): self.items.append(('script',a['src']))
        if tag=='link' and a.get('rel') in ('stylesheet','modulepreload') and a.get('href'): self.items.append((a['rel'],a['href']))


def verify(dist):
    a=Assets(); a.feed((dist/'index.html').read_text(encoding='utf-8'))
    if not {'script','stylesheet'} <= {kind for kind,_ in a.items}: raise RuntimeError('Missing script or CSS entry.')
    for _,url in a.items:
        u=urlsplit(url)
        if u.scheme or u.netloc or not u.path.startswith('/dashboard/assets/'): raise RuntimeError('Wrong dashboard asset base.')
        p=(dist/unquote(u.path[len('/dashboard/'):])).resolve()
        if not p.is_relative_to(dist.resolve()) or not p.is_file(): raise RuntimeError('Missing production asset.')
    print('Production assets verified:',len(a.items))


def planned(text):
    if text == NEW: return False
    if text != OLD: raise RuntimeError('Reactor source differs from the known 3D update. No changes made.')
    return True


def apply(root):
    if os.name!='nt': raise RuntimeError('Apply this update on Windows.')
    target=root/'frontend/src/reactor-scene.ts'
    if not planned(target.read_text(encoding='utf-8')):
        print('Phase 2A renderer already installed.'); return
    with socket.socket() as s:
        s.settimeout(.4)
        if s.connect_ex(('127.0.0.1',8000))==0: raise RuntimeError('Exit JARVIS from the system tray before applying. No changes made.')
    if not shutil.which('npm.cmd') or not (root/'frontend/node_modules').is_dir(): raise RuntimeError('Existing npm dependencies required. No changes made.')
    backup=root/'.backups'/('phase2a-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True)
    shutil.copy2(target,backup/'reactor-scene.ts')
    dist=root/'frontend/dist'; had_dist=dist.is_dir()
    if had_dist: shutil.copytree(dist,backup/'dist')
    try:
        target.write_text(NEW,encoding='utf-8')
        for args in (['run','lint'],['run','build','--','--base=/dashboard/']):
            subprocess.run(['cmd.exe','/d','/c','npm.cmd',*args],cwd=root/'frontend',check=True)
        verify(dist)
    except BaseException:
        shutil.copy2(backup/'reactor-scene.ts',target)
        if dist.exists(): shutil.rmtree(dist)
        if had_dist: shutil.copytree(backup/'dist',dist)
        print('Build failed; source and previous dashboard restored. Backup:',backup)
        raise
    print('PHASE 2A RENDERER INSTALLED — lint, build and asset checks passed.')
    print('Backup:',backup)
    print('Restart using the normal JARVIS shortcut. Voice engine unchanged.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true',help='Apply visual optimization with backup and rollback')
    parser.add_argument('--seconds',type=int,choices=range(5,61),default=10,metavar='5-60')
    args=parser.parse_args(); root=Path.cwd().resolve()
    if not (root/'backend/ambient_worker.py').is_file() or not (root/'frontend/package.json').is_file(): raise RuntimeError('Run from the JARVIS project root.')
    if args.apply: apply(root)
    else: profile(root,args.seconds)

if __name__=='__main__':
    try: main()
    except (RuntimeError,OSError,ImportError,subprocess.CalledProcessError) as exc:
        print('PHASE 2A STOPPED:',exc,file=sys.stderr); sys.exit(1)
