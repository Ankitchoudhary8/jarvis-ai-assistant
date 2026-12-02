"""Explicit local command allowlist. No shell or model-driven execution."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
import ctypes
import os
import re
import shutil
import subprocess
import webbrowser

import psutil


@dataclass(frozen=True)
class Command:
    kind: str
    target: str
    label: str
    confirm: bool = True


APPS = {'notepad': 'Notepad', 'calculator': 'Calculator', 'calc': 'Calculator',
        'vs code': 'VS Code', 'visual studio code': 'VS Code', 'vscode': 'VS Code',
        'chrome': 'Chrome', 'google chrome': 'Chrome', 'spotify': 'Spotify'}
SITES = {'google': 'https://www.google.com/', 'youtube': 'https://www.youtube.com/',
         'github': 'https://github.com/', 'gmail': 'https://mail.google.com/',
         'chatgpt': 'https://chatgpt.com/'}
FOLDERS = {'downloads': 'Downloads', 'documents': 'Documents', 'desktop': 'Desktop', 'home': ''}


def parse(message: str):
    text = re.sub(r'^\s*(?:hey\s+)?jarvis[\s,:]+', '', message, flags=re.I).strip()
    text = re.sub(r'^please\s+', '', text, flags=re.I).strip()
    text = re.sub(r'[.!?]+$', '', text).strip()
    low = ' '.join(text.lower().split())
    if low in {'help commands', 'show commands', 'list commands', 'computer commands'}:
        return Command('read', 'help', 'List commands', False)
    reads = {
        'check my ram usage':'ram', 'check ram usage':'ram', 'ram usage':'ram', 'check memory usage':'ram',
        'check my cpu usage':'cpu', 'check cpu usage':'cpu', 'cpu usage':'cpu',
        'check my battery':'battery', 'check battery':'battery', 'battery status':'battery',
        'check disk usage':'disk', 'check my disk usage':'disk', 'disk usage':'disk',
        'system status':'system', 'check system status':'system', 'check my system status':'system',
        'what time is it':'time', 'current time':'time', 'tell me the time':'time',
        'what is the time':'time', 'what is the date':'date', 'current date':'date', "what's the date":'date',
    }
    if low in reads: return Command('read', reads[low], low, False)
    vols = {'increase my system volume':'up', 'increase system volume':'up', 'increase volume':'up', 'volume up':'up',
            'decrease my system volume':'down', 'decrease system volume':'down', 'decrease volume':'down', 'volume down':'down',
            'toggle mute':'mute', 'toggle volume mute':'mute'}
    if low in vols: return Command('volume', vols[low], 'Toggle system mute' if vols[low]=='mute' else f'System volume {vols[low]}')
    if low in {'mute volume','mute system volume','unmute volume','unmute system volume'}:
        return Command('read','mute_help','Explain mute toggle',False)
    match = re.fullmatch(r'(?:search (?:google|youtube) for)\s+(.+)', text, re.I)
    if match:
        q = match.group(1).strip()
        if len(q)>250: return Command('read','search_length','Search limit',False)
        engine = 'youtube' if low.startswith('search youtube') else 'google'
        return Command('search_'+engine,q,f'Search {engine.title()} for: {q}')
    match = re.fullmatch(r'(?:open|launch|start)\s+(.+)', low)
    if match:
        target = re.sub(r'^my\s+', '', match.group(1))
        target = re.sub(r'\s+(?:app|application|website|folder)$', '', target)
        if target in APPS: return Command('app', APPS[target], 'Open '+APPS[target])
        if target in SITES: return Command('site', target, 'Open '+target.title())
        if target in FOLDERS: return Command('folder', target, 'Open '+target.title()+' folder')
        return Command('read','unsupported','Unsupported command',False)
    return None


def read_status(target: str):
    if target == 'help': return ('Available commands: open Notepad, Calculator, VS Code, Chrome, Spotify, Google, YouTube, GitHub, Gmail, ChatGPT, Downloads, Documents, Desktop or Home folder; search Google or YouTube for a phrase; check CPU usage, RAM usage, battery, disk usage or system status; current time, current date, volume up, volume down, toggle mute. Actions require confirmation.')
    if target == 'unsupported': return 'That application, folder or website is not on my approved list. Say “show commands” for supported actions.'
    if target == 'search_length': return 'Please keep your search under 250 characters.'
    if target == 'mute_help': return 'Use “toggle mute” to switch the current mute state. I cannot determine the current mute state in this version.'
    if target == 'time': return datetime.now().astimezone().strftime('The local time is %I:%M:%S %p (%Z), sir.')
    if target == 'date': return datetime.now().astimezone().strftime('Today is %A, %d %B %Y, sir.')
    if target == 'cpu': return f'CPU usage: {psutil.cpu_percent(interval=0.3):.1f}%.'
    if target == 'ram':
        m = psutil.virtual_memory(); return f'RAM usage: {m.percent:.1f}% ({m.used/1024**3:.1f} of {m.total/1024**3:.1f} GiB).'
    if target == 'disk':
        d = psutil.disk_usage(Path.home().anchor); return f'Home drive usage: {d.percent:.1f}% ({d.free/1024**3:.1f} GiB free).'
    if target == 'battery':
        b = psutil.sensors_battery(); return 'No battery information is available.' if b is None else f'Battery: {b.percent:.0f}%, '+('plugged in.' if b.power_plugged else 'on battery power.')
    if target == 'system': return '\n'.join(read_status(t) for t in ('cpu','ram','disk','battery'))
    raise ValueError('Unsupported status.')


def _app_path(name):
    win = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    local = Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'AppData'/'Local')))
    pf = Path(os.environ.get('ProgramFiles', r'C:\Program Files'))
    pf86 = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'))
    paths = {'Notepad':[win/'System32'/'notepad.exe'], 'Calculator':[win/'System32'/'calc.exe'],
             'VS Code':[local/'Programs'/'Microsoft VS Code'/'Code.exe',pf/'Microsoft VS Code'/'Code.exe',pf86/'Microsoft VS Code'/'Code.exe'],
             'Chrome':[pf/'Google'/'Chrome'/'Application'/'chrome.exe',pf86/'Google'/'Chrome'/'Application'/'chrome.exe',local/'Google'/'Chrome'/'Application'/'chrome.exe']}
    return next((p for p in paths.get(name, []) if p.is_file()), None)


def execute(command: Command):
    if command.kind == 'read': return read_status(command.target)
    if os.name != 'nt': raise RuntimeError('Computer actions are only available on Windows.')
    kind, target = command.kind, command.target
    if kind == 'app' and target in APPS.values():
        if target == 'Spotify': os.startfile('spotify:')
        else:
            path = _app_path(target)
            if path is None: raise RuntimeError(f'{target} was not found in its standard installation folders.')
            subprocess.Popen([str(path)], shell=False, cwd=str(path.parent))
        return f'Launch requested for {target}, sir.'
    if kind == 'folder' and target in FOLDERS:
        folder = Path.home() / FOLDERS[target]
        if not folder.is_dir(): raise RuntimeError('The folder was not found at its standard location.')
        os.startfile(str(folder)); return f'Open requested for {target.title()} folder, sir.'
    if kind == 'site' and target in SITES: url = SITES[target]
    elif kind in ('search_google','search_youtube'):
        if not 1 <= len(target) <= 250: raise ValueError('Invalid search length.')
        url = ('https://www.google.com/search?' + urlencode({'q':target}) if kind=='search_google' else 'https://www.youtube.com/results?' + urlencode({'search_query':target}))
    elif kind == 'volume' and target in ('up','down','mute'):
        vk = {'up':0xAF,'down':0xAE,'mute':0xAD}[target]
        for _ in range(1 if target=='mute' else 2):
            ctypes.windll.user32.keybd_event(vk,0,0,0)
            ctypes.windll.user32.keybd_event(vk,0,2,0)
        return 'Mute toggle requested.' if target=='mute' else f'Volume {target} requested, sir.'
    else: raise ValueError('Unsupported action.')
    if not webbrowser.open(url, new=2): raise RuntimeError('Windows did not report a successful browser launch.')
    return 'Browser launch requested, sir.'
