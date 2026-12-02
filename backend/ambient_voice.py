"""Wire commands and local Windows speech used by the persistent voice worker."""

import ctypes
from ctypes import wintypes
import json
import queue
import re
import subprocess
import threading
import time


WAKE_PHRASE = 'Jarvis wake up'
STOP_PHRASE = 'Jarvis stop speaking'
_SPOKEN_CONTROLS = {
    'jarvis wake up': 'wake',
    'jarvis go to sleep': 'sleep',
    'jarvis shut down': 'shutdown',
    'jarvis shutdown': 'shutdown',
    'jarvis open dashboard': 'open_dashboard',
    'open dashboard': 'open_dashboard',
    'open the dashboard': 'open_dashboard',
    'jarvis hide dashboard': 'hide_dashboard',
    'hide dashboard': 'hide_dashboard',
    'hide the dashboard': 'hide_dashboard',
    'jarvis stop speaking': 'stop',
}
_LEGACY_LIFECYCLE = {
    'exit jarvis', 'jarvis exit', 'quit jarvis', 'stop listening', 'go to sleep',
    'standby', 'jarvis stop listening',
}
WIRE_COMMANDS = frozenset({'wake', 'resume', 'sleep', 'shutdown', 'say', 'configure'})
URGENT = WIRE_COMMANDS - {'say'}


def recognized_control(text):
    words = ' '.join(re.findall('[a-z]+', text.casefold()))
    return _SPOKEN_CONTROLS.get(words) or ('ignore' if words in _LEGACY_LIFECYCLE else None)


def speaker_text(text):
    # The stop-only grammar is the sole microphone listener during speech.
    # Prevent a response quoting that trigger from meeting its grammar.
    return re.sub(r'\bjarvis[\W_]+stop[\W_]+speaking\b',
                  'the interruption phrase', text, flags=re.IGNORECASE)


class VoiceSession:
    """Standby and active have no wall-clock or silence-based transitions."""

    def __init__(self):
        self.phase = 'standby'

    def apply(self, command):
        if command in {'wake', 'resume'}:
            self.phase = 'active'
        elif command == 'sleep':
            self.phase = 'standby'
        elif command == 'shutdown':
            self.phase = 'stopped'
        return self.phase


class ControlPipe:
    """Receive bounded supervisor messages independently of audio I/O."""

    def __init__(self, source):
        self.commands = queue.SimpleQueue()
        self.closed = threading.Event()
        self.ready = threading.Event()
        self.urgent = threading.Event()
        self.lock = threading.Lock()
        threading.Thread(target=self.read, args=(source,), daemon=True).start()

    def read(self, source):
        try:
            while line := source.readline(8193):
                if len(line) > 8192:
                    while line and not line.endswith('\n'):
                        line = source.readline(8193)
                    continue
                try:
                    message = json.loads(line)
                except (ValueError, TypeError):
                    continue
                command = message.get('command') if isinstance(message, dict) else None
                if isinstance(command, str) and command in WIRE_COMMANDS:
                    with self.lock:
                        self.commands.put(message)
                        self.ready.set()
                        if command in URGENT:
                            self.urgent.set()
        finally:
            self.closed.set()
            self.ready.set()
            self.urgent.set()

    def drain(self):
        with self.lock:
            messages = []
            while not self.commands.empty():
                messages.append(self.commands.get_nowait())
            self.ready.clear()
            self.urgent.clear()
        return messages


class DesktopGuard:
    def __init__(self, unlocked):
        self.unlocked = unlocked
        self.last = -1
        self.allowed = False

    def __call__(self):
        now = time.monotonic()
        if now - self.last >= .20:
            self.allowed = self.unlocked()
            self.last = now
        return self.allowed


_RECOGNIZE_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$english = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
    Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } |
    Sort-Object { if ($_.Culture.Name -eq 'en-IN') { 0 } elseif ($_.Culture.Name -eq 'en-US') { 1 } else { 2 } } |
    Select-Object -First 1
if ($null -eq $english) { exit 4 }
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($english)
try {
    $grammar = [System.Speech.Recognition.GrammarBuilder]::new()
    $grammar.Culture = $english.Culture
    $grammar.Append('__PHRASE__')
    $engine.LoadGrammar([System.Speech.Recognition.Grammar]::new($grammar))
    __SET_INPUT__
    [Console]::WriteLine('READY')
    do {
        $result = $engine.Recognize([TimeSpan]::FromSeconds(5))
        if ($null -ne $result -and $result.Text -eq '__PHRASE__' -and $result.Confidence -ge __CONFIDENCE__) {
            exit 0
        }
    } while (__REPEAT__)
    exit 3
} finally { $engine.Dispose() }
'''


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ('per_process_time', ctypes.c_int64), ('per_job_time', ctypes.c_int64),
        ('flags', wintypes.DWORD), ('min_working_set', ctypes.c_size_t),
        ('max_working_set', ctypes.c_size_t), ('active_process_limit', wintypes.DWORD),
        ('affinity', ctypes.c_size_t), ('priority_class', wintypes.DWORD), ('scheduling_class', wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ('basic', _BasicLimits), ('counters', ctypes.c_uint64 * 6),
        ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
        ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t),
    ]


class SpeechJob:
    """The OS removes any speech children if this worker is terminated."""

    def __init__(self):
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel = kernel
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedLimits()
        limits.basic.flags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def spawn(self, args, **kwargs):
        process = subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW, **kwargs)
        handle = self.kernel.OpenProcess(0x0101, False, process.pid)  # SetQuota and Terminate
        try:
            if not handle or not self.kernel.AssignProcessToJobObject(self.handle, handle):
                if process.poll() is None:
                    error = ctypes.WinError(ctypes.get_last_error())
                    end_speech_process(process)
                    raise error
        finally:
            if handle:
                self.kernel.CloseHandle(handle)
        return process

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def end_speech_process(process):
    if process is not None:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=3)
        if process.stdin and not process.stdin.closed:
            process.stdin.close()


def recognition_args(phrase, ps_args, *, fixture=False):
    if phrase not in {WAKE_PHRASE, STOP_PHRASE}:
        raise ValueError('Unsupported grammar')
    confidence = '0.65' if phrase == WAKE_PHRASE else '0.78'
    source = ('$engine.SetInputToWaveFile($env:JARVIS_SYNTHETIC_WAKE_WAV)' if fixture
              else '$engine.SetInputToDefaultAudioDevice()')
    script = (_RECOGNIZE_SCRIPT.replace('__PHRASE__', phrase).replace('__CONFIDENCE__', confidence)
              .replace('__SET_INPUT__', source).replace('__REPEAT__', '$false' if fixture else '$true'))
    return ps_args(script)


class LocalStop:
    """PowerShell recognizer accepts only the spoken stop phrase during output."""

    def __init__(self, job, ps_args, urgent, allowed, enabled):
        self.urgent, self.allowed = urgent, allowed
        self.process = None
        if enabled:
            try:
                self.process = job.spawn(recognition_args(STOP_PHRASE, ps_args), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                pass

    def stopped(self):
        return not self.allowed() or self.urgent() or (self.process is not None and self.process.poll() == 0)

    def close(self):
        end_speech_process(self.process)
