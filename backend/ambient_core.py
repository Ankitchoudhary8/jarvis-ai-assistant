"""Local, consent-driven context and sensor process lifecycle."""

import json
import os
import re
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import psutil

from ambient_performance import MODES, ResourceManager
from ambient_diagnostics import ResourceAlerts, collect_diagnostics
from ambient_speech_policy import brief_system
from ambient_windows import DesktopContext, MicrophoneBusy, MicrophoneLease

BACKEND = Path(__file__).resolve().parent
RUNTIME = BACKEND.parent / '.runtime' / 'ambient'
WORKER = BACKEND / 'ambient_worker.py'
PYTHON = BACKEND / '.ambient-venv' / 'Scripts' / 'python.exe'


@dataclass(frozen=True)
class AmbientSettings:
    microphone: bool = False
    performance_mode: str = 'balanced'
    activity: bool = False
    continuous: bool = True
    interruptions: bool = False
    screen_vision: bool = False
    use_memory: bool = False
    suggestions: bool = False
    summary: bool = False
    resume_on_unlock: bool = True
    dnd: bool = False
    emergency: bool = False
    mode: str = 'normal'
    cooldown_minutes: int = 25
    quiet_start: int = 22
    quiet_end: int = 7


class AmbientEngine:
    def __init__(self, directory=RUNTIME, desktop=None, clock=time.monotonic, local_time=datetime.now,
                 lease_factory=MicrophoneLease):
        self.directory = Path(directory)
        self.desktop = desktop or DesktopContext()
        self.clock, self.local_time = clock, local_time
        self.lease_factory = lease_factory
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.settings = AmbientSettings()
        self.performance = ResourceManager(clock)
        self.owner = None
        self.pin = None
        self.passkey = None
        self.grant = None
        self.camera_enabled = self.preview_enabled = False
        self.posture_enabled = False
        self.browser = None
        self.children = {}
        self.worker_state = {'microphone': 'Off', 'camera': 'Off'}
        self.voice_active = False
        self.wake_pending = False
        self.shutting_down = False
        self.activation = 0
        self.diagnostics = None
        self.diagnostic_job = None
        self.last_diagnostic = float('-inf')
        self.ai_configured = False
        self.last_ai_response = float('-inf')
        self.resource_alerts = ResourceAlerts()
        self.retry = {}
        self.locked = True
        self.application = None
        self.away_since = None
        self.app_seconds = self.active_seconds = self.seated_seconds = 0.0
        self.idle = None
        self.battery = None
        self.dates = {}
        self.tasks_loaded = False
        self.suggestion = None
        self.last_suggestion = {}
        self.last_tick = self.clock()
        self.summary_day = self.local_time().date().isoformat()
        self.totals = {'computer_seconds': 0, 'seated_estimate_seconds': 0}
        self.last_save = self.last_tick - 30
        self.load()

    def load(self):
        try:
            data = json.loads((self.directory / 'settings.json').read_text(encoding='utf-8'))
            self.owner, self.pin, self.passkey = data.get('owner'), data.get('pin'), data.get('passkey')
            self.settings = AmbientSettings(**data.get('settings', {}))
            if self.settings.summary and data.get('day') == self.summary_day:
                self.totals.update(data.get('totals', {}))
        except (OSError, ValueError, TypeError, AttributeError):
            self.owner = self.pin = self.passkey = None
            self.settings = AmbientSettings()

    def save(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / 'settings.json'
        staged = path.with_suffix('.tmp')
        payload = {'settings': asdict(self.settings), 'owner': self.owner, 'pin': self.pin, 'passkey': self.passkey}
        if self.settings.summary:
            payload.update(day=self.summary_day, totals=self.totals)
        staged.write_text(json.dumps(payload), encoding='utf-8')
        staged.replace(path)

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.stop_event.clear()
            self.shutting_down = False
            self.thread = threading.Thread(target=self.loop, name='jarvis-ambient', daemon=True)
            self.thread.start()

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        with self.lock:
            self.cancel_sensors()
            if self.settings.summary:
                self.save()

    def loop(self):
        while not self.stop_event.is_set():
            try:
                self.tick()
            except (OSError, psutil.Error, ValueError):
                with self.lock:
                    self.locked = True
                    self.cancel_sensors()
            self.stop_event.wait(1)

    def verified(self, user_id=None, session=None):
        grant = self.grant
        return (grant is not None and self.clock() < grant['expires'] and not self.locked
                and (user_id is None or grant['user'] == user_id)
                and (session is None or grant['session'] == session))

    def authorize(self, user, bearer, method):
        with self.lock:
            if self.owner != user['id'] or not self.desktop.unlocked():
                return False
            self.locked = False
            if not self.grant or self.grant['session'] != user['session']:
                self.disable_camera()
            self.grant = {'user': user['id'], 'session': user['session'], 'token': bearer, 'method': method,
                          'name': user['display_name'], 'expires': self.clock() + 20 * 60}
            if self.settings.mode == 'normal' and not self.settings.emergency:
                self.offer('verified', 'Welcome back, ' + user['display_name'] + '.')
            return True

    def revoke(self, session):
        with self.lock:
            if self.grant and self.grant['session'] == session:
                self.grant = None
                self.disable_camera()
                self.configure_voice()
            if self.browser and self.browser['session'] == session:
                self.release_browser()

    def release_browser(self):
        if self.browser:
            self.browser['lease'].close()
            self.browser = None

    def browser_mic(self, session, key, op):
        with self.lock:
            if self.browser and self.clock() >= self.browser['expires']:
                self.release_browser()
            same = self.browser and self.browser['session'] == session and self.browser['key'] == key
            if op == 'release':
                if same:
                    self.release_browser()
                return True
            if not self.desktop.unlocked() or self.settings.emergency or self.settings.mode != 'normal':
                return False
            if same:
                self.browser['expires'] = self.clock() + 18
                return True
            if op != 'acquire' or self.browser or self.settings.microphone:
                return False
            try:
                lease = self.lease_factory()
            except MicrophoneBusy:
                return False
            self.browser = {'key': key, 'session': session, 'lease': lease, 'expires': self.clock() + 18}
            return True

    def cancel_sensors(self):
        self.leave_active()
        self.set_pause_signal(True)
        self.release_browser()
        for kind in ('camera', 'microphone'):
            self.stop_child(kind)
            self.worker_state[kind] = 'Paused'
        self.camera_enabled = self.preview_enabled = self.posture_enabled = False
        self.clear_context()

    def disable_camera(self):
        self.camera_enabled = self.preview_enabled = self.posture_enabled = False
        self.stop_child('camera')
        self.worker_state['camera'] = 'Off'

    def set_pause_signal(self, paused):
        signal = self.directory / 'microphone-paused'
        if paused:
            self.directory.mkdir(parents=True, exist_ok=True)
            if not signal.is_file():
                signal.touch()
        else:
            signal.unlink(missing_ok=True)

    def clear_context(self):
        self.application = self.idle = None
        self.away_since = None
        self.app_seconds = self.active_seconds = self.seated_seconds = 0.0
        self.suggestion = None
        for key in ('preview', 'presence', 'posture'):
            self.worker_state.pop(key, None)

    def stop_child(self, kind):
        child = self.children.pop(kind, None)
        if child:
            process, _ = child
            if process.poll() is None:
                try:
                    descendants = psutil.Process(process.pid).children(recursive=True)
                except psutil.Error:
                    descendants = []
                for descendant in reversed(descendants):
                    try:
                        descendant.kill()
                    except psutil.Error:
                        pass
                try:
                    process.kill()
                    process.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
        if kind == 'camera':
            for key in ('preview', 'presence', 'posture'):
                self.worker_state.pop(key, None)

    def read_worker(self, kind, process):
        try:
            for line in process.stdout:
                if len(line) > 160000:
                    continue
                try:
                    state = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if not isinstance(state, dict):
                    continue
                with self.lock:
                    child = self.children.get(kind)
                    if not child or child[0] is not process:
                        return
                    fields = {'microphone'} if kind == 'microphone' else {'camera', 'presence', 'posture', 'preview'}
                    self.worker_state.update({key: value for key, value in state.items() if key in fields and
                                              (value is None or isinstance(value, str))})
                    if kind == 'microphone':
                        self.voice_control(state.get('control'))
        finally:
            process.stdout.close()

    def worker(self, kind, policy):
        if policy is None:
            self.stop_child(kind)
            self.worker_state[kind] = 'Off'
            return
        child = self.children.get(kind)
        if child and child[0].poll() is None:
            if child[1] == policy:
                return
            if kind == 'microphone' and self.send_voice('configure', **policy):
                self.children[kind] = (child[0], policy)
                return
        if child:
            self.stop_child(kind)
        if not PYTHON.is_file():
            self.worker_state[kind] = 'Ambient Python environment unavailable'
            return
        if self.clock() < self.retry.get(kind, 0):
            return
        self.retry[kind] = self.clock() + 8
        env = {key: value for key, value in os.environ.items() if not re.search(
            r'(key|secret|password|token|database_url|credential)', key, re.I)}
        env['MPLCONFIGDIR'] = str(self.directory / 'matplotlib')
        try:
            process = subprocess.Popen(
                [str(PYTHON), '-B', str(WORKER), kind], cwd=BACKEND, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding='utf-8',
                # Only our optional camera worker gets lower scheduling priority.
                # Never elevate or throttle the microphone process.
                creationflags=(getattr(subprocess, 'CREATE_NO_WINDOW', 0) |
                               (getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0) if kind == 'camera' else 0)),
            )
            self.children[kind] = (process, policy)
            self.worker_state[kind] = 'Starting'
            process.stdin.write(json.dumps(policy) + '\n')
            process.stdin.flush()
            if kind == 'camera':
                process.stdin.close()
            elif self.voice_active:
                self.send_voice('resume')
            threading.Thread(target=self.read_worker, args=(kind, process), daemon=True).start()
        except (OSError, ValueError):
            self.stop_child(kind)
            self.worker_state[kind] = 'Could not start sensor'

    def send_voice(self, command, **fields):
        child = self.children.get('microphone')
        if not child or child[0].poll() is not None:
            return False
        try:
            stream = child[0].stdin
            stream.write(json.dumps({'command': command, **fields}) + '\n')
            stream.flush()
        except (OSError, ValueError):
            return False
        return True

    def configure_voice(self):
        child = self.children.get('microphone')
        if child:
            policy = {**child[1], 'token': self.grant['token'] if self.verified() else None}
            if policy != child[1] and self.send_voice('configure', **policy):
                self.children['microphone'] = (child[0], policy)

    def leave_active(self):
        if self.voice_active:
            self.activation += 1
        self.voice_active = self.wake_pending = False
        self.diagnostics = None

    def desktop_signal(self, name):
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / name).touch()

    def consume_signal(self, name):
        try:
            (self.directory / name).unlink()
            return True
        except FileNotFoundError:
            return False

    def request_shutdown(self):
        self.shutting_down = True
        self.grant = None
        self.cancel_sensors()
        self.desktop_signal('assistant-exit')

    def voice_control(self, control):
        if control == 'sleep':
            self.leave_active()
        elif control == 'shutdown':
            self.request_shutdown()
        elif control == 'wake' and not self.locked and self.settings.mode == 'normal' and not self.settings.emergency:
            self.voice_active = True
            self.activation += 1
            self.diagnostics = None
            self.start_diagnostics()
        elif self.voice_active and control in ('open_dashboard', 'hide_dashboard'):
            self.desktop_signal('dashboard-show' if control == 'open_dashboard' else 'dashboard-hide')

    def read_desktop_requests(self):
        exit_requested = self.consume_signal('desktop-exit')
        privacy = self.consume_signal('desktop-privacy')
        sleep = self.consume_signal('desktop-sleep')
        wake = self.consume_signal('desktop-wake')
        if exit_requested:
            self.request_shutdown()
        elif privacy:
            self.grant = None
            self.settings = AmbientSettings(**{**asdict(self.settings), 'mode': 'privacy'})
            self.save()
            self.cancel_sensors()
        elif sleep:
            self.leave_active()
            if not self.send_voice('sleep'):
                self.stop_child('microphone')
        elif wake and not self.locked and self.settings.mode == 'normal' and not self.settings.emergency:
            self.wake_pending = self.settings.microphone

    def request_voice(self, action, user):
        """Dashboard control uses the same supervisor as the spoken wake phrase."""
        with self.lock:
            if self.owner != user['id'] or self.shutting_down:
                return False
            if action == 'sleep':
                self.leave_active()
                if not self.send_voice('sleep'):
                    self.stop_child('microphone')
                return True
            if (action != 'wake' or not self.verified(user['id'], user['session'])
                    or not self.desktop.unlocked() or self.locked or self.browser
                    or not self.settings.microphone or self.settings.emergency
                    or self.settings.mode != 'normal'):
                return False
            if not self.voice_active:
                self.wake_pending = True
            return True

    def voice_state(self):
        """Distinguish permission, requested mode, and actual worker liveness."""
        if self.shutting_down or self.locked or self.settings.emergency or self.settings.mode != 'normal':
            return 'paused'
        if self.browser:
            return 'browser'
        if not self.settings.microphone:
            return 'off'
        if not self.running:
            return 'unavailable'
        child = self.children.get('microphone')
        if not child or child[0].poll() is not None:
            return 'recovering'
        status = self.worker_state['microphone'].casefold()
        if any(word in status for word in ('unavailable', 'could not', 'another jarvis')):
            return 'recovering'
        if self.wake_pending or any(word in status for word in ('starting', 'preparing', 'switching', 'collecting')):
            return 'starting'
        if status == 'speaking':
            return 'speaking'
        if 'processing' in status:
            return 'thinking'
        if self.voice_active:
            return 'listening' if status == 'active · listening' else 'starting'
        return 'waiting' if status.startswith('listening') else 'starting'

    def record_ai_response(self):
        with self.lock:
            self.last_ai_response = self.clock()

    def start_diagnostics(self):
        if self.diagnostic_job and self.diagnostic_job.is_alive():
            return
        self.last_diagnostic = self.clock()
        activation = self.activation
        status = {
            'backend': 'Local backend running',
            'ai_engine': ('Responded recently' if self.clock() - self.last_ai_response < 600 else
                          'Configured; availability unconfirmed' if self.ai_configured else 'Not configured'),
            'microphone': self.worker_state['microphone'],
            'webcam': self.worker_state['camera'],
            'background': 'Ambient service running' if self.running else 'Ambient service status unavailable',
        }
        announce = self.diagnostics is None
        self.diagnostic_job = threading.Thread(target=self.run_diagnostics, args=(activation, status, announce),
                                               name='jarvis-diagnostics', daemon=True)
        self.diagnostic_job.start()

    def run_diagnostics(self, activation, status, announce):
        readings = collect_diagnostics(status)
        with self.lock:
            if activation != self.activation or not self.voice_active or self.locked or self.shutting_down:
                return
            self.diagnostics = readings
            if announce:
                self.send_voice('say', message=brief_system(readings))
            elif not self.quiet():
                alert = self.resource_alerts.observe(readings)
                if alert:
                    self.send_voice('say', message=alert)

    def patch(self, values, user):
        with self.lock:
            stop_only = values == {'emergency': True} or values in ({'mode': 'privacy'}, {'mode': 'guest'})
            if not stop_only and not self.verified(user['id'], user['session']):
                return False
            if 'performance_mode' in values and values['performance_mode'] not in MODES:
                return False
            stored = {key: value for key, value in values.items() if key in asdict(self.settings)}
            if stored:
                self.settings = AmbientSettings(**{**asdict(self.settings), **stored})
                if stored.get('summary') is False:
                    self.totals = {'computer_seconds': 0, 'seated_estimate_seconds': 0}
                self.save()
            if 'camera' in values:
                self.camera_enabled = values['camera']
            if 'posture' in values:
                self.posture_enabled = values['posture']
            if 'preview' in values:
                self.preview_enabled = values['preview']
            if not self.camera_enabled:
                self.disable_camera()
            if not self.preview_enabled:
                self.worker_state.pop('preview', None)
            if stored.get('microphone') is False:
                self.leave_active()
                self.stop_child('microphone')
                self.worker_state['microphone'] = 'Off'
            if stored.get('activity') is False:
                self.application = self.idle = None
                self.app_seconds = self.active_seconds = 0
            if self.settings.mode != 'normal' or self.settings.emergency:
                self.cancel_sensors()
                self.camera_enabled = self.preview_enabled = False
                if stop_only:
                    self.grant = None
            self.retry.clear()
            return True

    def quiet(self):
        hour = self.local_time().hour
        start, end = self.settings.quiet_start, self.settings.quiet_end
        return self.settings.dnd or (start <= hour < end if start <= end else hour >= start or hour < end)

    def offer(self, kind, message):
        if self.quiet():
            return
        now = self.clock()
        cooldown = self.settings.cooldown_minutes * 60
        if now - self.last_suggestion.get(kind, -cooldown) < cooldown:
            return
        if self.suggestion and now - self.suggestion['time'] < min(60, cooldown):
            return
        self.suggestion = {'kind': kind, 'message': message, 'time': now}
        self.last_suggestion[kind] = now

    def observe(self, elapsed, enabled):
        current, idle = self.desktop.sample(enabled)
        if current != self.application:
            self.app_seconds = 0
        self.application, self.idle = current, idle
        if current and idle is not None and idle < 120:
            self.app_seconds += elapsed
            self.active_seconds += elapsed
            if self.settings.summary:
                self.totals['computer_seconds'] += elapsed
        else:
            self.active_seconds = 0
        if self.worker_state.get('posture') == 'Likely seated':
            self.seated_seconds += elapsed
            if self.settings.summary:
                self.totals['seated_estimate_seconds'] += elapsed
        else:
            self.seated_seconds = 0
        presence = self.worker_state.get('presence')
        away = (idle is not None and idle >= 90) or presence == 'No person detected'
        if away and self.away_since is None:
            self.away_since = self.clock()
        elif not away and self.away_since is not None:
            if self.verified() and self.clock() - self.away_since >= 8 and (idle is not None or presence == 'Person detected'):
                self.offer('return', 'Welcome back, ' + self.grant['name'] + '.')
            self.away_since = None
        if not self.settings.suggestions:
            return
        if idle is not None and idle >= 180:
            self.offer('inactivity', 'Extended inactivity detected. Resume with a short stretch.')
        elif self.seated_seconds >= 45 * 60:
            self.offer('movement', 'The camera estimates a long seated period. Consider standing or taking a short walk.')
        elif self.active_seconds >= 60 * 60:
            self.offer('hydration', 'You have been active for an hour. Consider taking a water and movement break.')
        elif self.active_seconds >= 20 * 60:
            self.offer('eye_rest', 'Consider looking away from your screen briefly.')
        elif self.verified() and self.due_count() > 0:
            self.offer('reminders', 'A reminder is due. Open Reminders when you are ready.')
        elif current and 25 <= self.app_seconds < 30 and current.lower() in {'code.exe', 'devenv.exe'}:
            self.offer('application', 'Working in a code editor. Open Mission Center if you want to plan the next step.')
        elif current and 25 <= self.app_seconds < 30 and current.lower() in {'chrome.exe', 'msedge.exe', 'firefox.exe'}:
            self.offer('application', 'Working in a browser. Browser Intelligence can launch an approved search.')

    def tick(self):
        with self.lock:
            if self.shutting_down:
                return
            emergency = self.directory / 'stop-requested'
            if emergency.is_file():
                self.settings = AmbientSettings(**{**asdict(self.settings), 'emergency': True})
                self.grant = None
                self.camera_enabled = self.preview_enabled = False
                self.cancel_sensors()
                self.save()
                emergency.unlink(missing_ok=True)
            now = self.clock()
            performance = self.performance.update(self.settings.performance_mode)
            elapsed = min(2, max(0, now - self.last_tick))
            self.last_tick = now
            unlocked = self.desktop.unlocked()
            previously_locked = self.locked
            self.locked = not unlocked
            self.read_desktop_requests()
            if self.shutting_down:
                return
            if not unlocked:
                self.grant = None
                self.cancel_sensors()
                return
            if previously_locked and not self.settings.resume_on_unlock:
                # The first start and every subsequent unlock require an explicit resume.
                self.settings = AmbientSettings(**{**asdict(self.settings), 'emergency': True})
            if self.settings.emergency or self.settings.mode != 'normal':
                self.cancel_sensors()
                return
            self.set_pause_signal(False)
            if self.browser and now >= self.browser['expires']:
                self.release_browser()
            if self.grant and not self.verified():
                self.grant = None
                self.disable_camera()
                self.clear_context()
            verified = self.verified()
            if not self.browser and self.settings.microphone:
                self.worker('microphone', {'token': self.grant['token'] if verified else None,
                                          **{key: getattr(self.settings, key) for key in
                                             ('continuous', 'interruptions', 'screen_vision', 'use_memory')}})
                if self.wake_pending and self.send_voice('wake'):
                    self.wake_pending = False
            elif not self.browser:
                self.worker('microphone', None)
            self.worker('camera', {'preview': self.preview_enabled, 'posture': self.posture_enabled}
                        if verified and self.camera_enabled else None)
            self.observe(elapsed, verified and self.settings.activity)
            if self.idle is not None and self.idle > 300:
                self.grant = None
                self.disable_camera()
                self.clear_context()
                self.configure_voice()
            if self.voice_active and (self.diagnostics is None or self.clock() - self.last_diagnostic >= performance.diagnostic_seconds):
                self.start_diagnostics()
            day = self.local_time().date().isoformat()
            if day != self.summary_day:
                self.summary_day = day
                self.totals = {'computer_seconds': 0, 'seated_estimate_seconds': 0}
            if now - self.last_save >= 30:
                self.last_save = now
                try:
                    battery = psutil.sensors_battery()
                except (OSError, psutil.Error):
                    battery = None
                self.battery = {'percent': battery.percent, 'plugged': battery.power_plugged} if battery else None
                if self.settings.summary:
                    self.save()

    def sync_tasks(self, user_id, tasks):
        if self.owner != user_id:
            return
        with self.lock:
            self.dates = {row['id']: row['due_at'] for row in tasks if row.get('due_at') and not row['completed']}
            self.tasks_loaded = True

    def task_changed(self, user_id, task_id, task=None):
        if self.owner != user_id:
            return
        with self.lock:
            if task and task.get('due_at') and not task['completed']:
                self.dates[task_id] = task['due_at']
            else:
                self.dates.pop(task_id, None)

    def due_count(self):
        now = datetime.now(timezone.utc)
        due = 0
        for date in self.dates.values():
            try:
                due += datetime.fromisoformat(date.replace('Z', '+00:00')) <= now
            except (ValueError, TypeError):
                continue
        return due

    def snapshot(self, user_id, session):
        with self.lock:
            owner = self.owner == user_id
            verified = self.verified(user_id, session)
            active = verified and self.settings.mode == 'normal' and not self.settings.emergency
            result = {
                'running': self.running, 'locked': self.locked,
                'voice_phase': 'active' if self.voice_active else 'standby',
                'voice_state': self.voice_state(),
                'performance': self.performance.snapshot() if owner else None,
                'enrolled': owner, 'claimed': self.owner is not None, 'verified': verified,
                'method': self.grant['method'] if verified else None,
                'pin_enrolled': owner and self.pin is not None, 'hello_enrolled': owner and self.passkey is not None,
                'quiet': self.quiet(), 'settings': asdict(self.settings),
                'camera_enabled': owner and self.camera_enabled, 'preview_enabled': active and self.preview_enabled,
                'posture_enabled': owner and self.posture_enabled,
                'microphone': 'Browser owns microphone' if self.browser else self.worker_state['microphone'],
                'camera': self.worker_state['camera'],
                'presence': self.worker_state.get('presence') if active else None,
                'posture': self.worker_state.get('posture') if active else None,
                'preview': self.worker_state.get('preview') if active and self.preview_enabled else None,
                'application': self.application if active else None,
                'application_seconds': int(self.app_seconds) if active and self.application else None,
                'computer_seconds': int(self.active_seconds) if active and self.idle is not None else None,
                'idle_seconds': int(self.idle) if active and self.idle is not None else None,
                'seated_seconds': int(self.seated_seconds) if active and self.worker_state.get('posture') == 'Likely seated' else None,
                'battery': self.battery if active else None,
                'due_reminders': self.due_count() if active and self.tasks_loaded else None,
                'suggestion': self.suggestion['message'] if active and self.suggestion and not self.quiet() else None,
                'summary': {key: int(value) for key, value in self.totals.items()} if active and self.settings.summary else None,
            }
            return result
