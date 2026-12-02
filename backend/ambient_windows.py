"""Windows session and microphone coordination. No window titles or key events."""

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path


MICROPHONE_SLOT = 'Local\\JARVIS.Microphone'
PAUSE_SIGNAL = Path(__file__).resolve().parents[1] / '.runtime' / 'ambient' / 'microphone-paused'


class MicrophoneBusy(Exception):
    pass


class MicrophoneLease:
    def __init__(self):
        if PAUSE_SIGNAL.is_file():
            raise MicrophoneBusy('JARVIS monitoring is paused.')
        if sys.platform != 'win32':
            raise MicrophoneBusy('Windows microphone coordination is unavailable.')
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.CreateMutexW(None, False, MICROPHONE_SLOT)
        if not handle:
            raise MicrophoneBusy('Could not reserve the microphone.')
        if ctypes.get_last_error() == 183:
            kernel.CloseHandle(handle)
            raise MicrophoneBusy('Another JARVIS listener owns the microphone.')
        self.kernel, self.handle = kernel, handle

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class DesktopContext:
    """Sample only the last-input timestamp and foreground executable basename."""

    def __init__(self):
        import psutil
        from jarvis_voice_client_v10_1_files import active_desktop

        self.psutil, self.unlocked = psutil, active_desktop
        if sys.platform != 'win32':
            return
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.kernel = ctypes.WinDLL('kernel32')
        self.kernel.GetTickCount.restype = wintypes.DWORD

    def sample(self, enabled):
        if not enabled or not self.unlocked():
            return None, None

        class LastInput(ctypes.Structure):
            _fields_ = [('size', wintypes.UINT), ('tick', wintypes.DWORD)]

        data = LastInput(ctypes.sizeof(LastInput), 0)
        idle = ((self.kernel.GetTickCount() - data.tick) & 0xffffffff) / 1000 if self.user.GetLastInputInfo(ctypes.byref(data)) else None
        pid = wintypes.DWORD()
        window = self.user.GetForegroundWindow()
        if window:
            self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        try:
            return self.psutil.Process(pid.value).name() if pid.value else None, idle
        except self.psutil.Error:
            return None, idle

