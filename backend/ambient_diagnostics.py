"""Local readings and rate-limited resource alerts for the voice assistant."""

import ctypes
import ipaddress
import math
import re
import os
import socket
import sys
import time
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import psutil


INDIA = timezone(timedelta(hours=5, minutes=30), 'IST')
GIB = 1024 ** 3
SERVICE_NAMES = ('backend', 'ai_engine', 'microphone', 'webcam', 'background')


def _read(probe, *args):
    try:
        return probe(*args)
    except (OSError, psutil.Error, NotImplementedError):
        return None


def _network_status(flags):
    # INetworkListManager classifies Windows connectivity independently of JARVIS.
    if flags == 0:
        return 'disconnected'
    if flags & (0x40 | 0x400):
        return 'internet'
    if flags & (0x10 | 0x20 | 0x100 | 0x200):
        return 'local'
    if flags & (0x1 | 0x2):
        return 'network_no_traffic'
    return 'unknown'


def _windows_network_flags():
    """Read INetworkListManager::GetConnectivity without running a network probe."""
    if sys.platform != 'win32':
        return None
    from ctypes import wintypes

    clsid = ctypes.c_uint32 * 4
    manager_id = clsid.from_buffer_copy(UUID('dcb00c01-570f-4a9b-8d69-199fdba5723b').bytes_le)
    interface_id = clsid.from_buffer_copy(UUID('dcb00000-570f-4a9b-8d69-199fdba5723b').bytes_le)
    ole = ctypes.WinDLL('ole32')
    ole.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    ole.CoInitializeEx.restype = wintypes.LONG
    ole.CoUninitialize.argtypes = ()
    ole.CoUninitialize.restype = None
    ole.CoCreateInstance.argtypes = (ctypes.POINTER(clsid), ctypes.c_void_p, wintypes.DWORD,
                                     ctypes.POINTER(clsid), ctypes.POINTER(ctypes.c_void_p))
    ole.CoCreateInstance.restype = wintypes.LONG
    hr = ole.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    if hr < 0 and hr & 0xffffffff != 0x80010106:  # Existing apartment is also usable.
        return None
    try:
        interface = ctypes.c_void_p()
        if ole.CoCreateInstance(ctypes.byref(manager_id), None, 0x17,
                                ctypes.byref(interface_id), ctypes.byref(interface)) < 0:
            return None
        slots = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(slots[2])
        try:
            get_connectivity = ctypes.WINFUNCTYPE(wintypes.LONG, ctypes.c_void_p,
                                                 ctypes.POINTER(ctypes.c_int))(slots[13])
            flags = ctypes.c_int()
            return flags.value if get_connectivity(interface, ctypes.byref(flags)) >= 0 else None
        finally:
            release(interface)
    finally:
        if hr >= 0:
            ole.CoUninitialize()


def _network():
    flags = _read(_windows_network_flags)
    if flags is not None:
        return _network_status(flags)
    interfaces = _read(psutil.net_if_stats)
    addresses = _read(psutil.net_if_addrs)
    if interfaces is None or addresses is None:
        return 'unknown'
    for name, interface in interfaces.items():
        if not interface.isup:
            continue
        for address in addresses.get(name, ()):
            if address.family not in (socket.AF_INET, socket.AF_INET6):
                continue
            try:
                ip = ipaddress.ip_address(address.address.split('%', maxsplit=1)[0])
            except ValueError:
                continue
            if not ip.is_loopback and not ip.is_unspecified:
                return 'local_interface'
    return 'no_local_address'


def _windows_power():
    if sys.platform != 'win32':
        return None
    from ctypes import wintypes

    class PowerStatus(ctypes.Structure):
        _fields_ = [('ac', wintypes.BYTE), ('battery_flags', wintypes.BYTE), ('percent', wintypes.BYTE),
                    ('saver', wintypes.BYTE), ('life_seconds', wintypes.DWORD),
                    ('full_life_seconds', wintypes.DWORD)]

    get_power = ctypes.WinDLL('kernel32').GetSystemPowerStatus
    get_power.argtypes = (ctypes.POINTER(PowerStatus),)
    get_power.restype = wintypes.BOOL
    status = PowerStatus()
    if not get_power(ctypes.byref(status)):
        return None
    plugged = {0: False, 1: True}.get(status.ac)
    if status.battery_flags == 128:
        return {'present': False, 'percent': None, 'plugged': plugged, 'charging': None}
    charging = None if status.battery_flags == 255 else bool(status.battery_flags & 8)
    percent = status.percent if 0 <= status.percent <= 100 else None
    present = True if charging is not None or percent is not None else None
    return {'present': present, 'percent': percent, 'plugged': plugged, 'charging': charging}


def _battery():
    windows_value = _read(_windows_power)
    if windows_value is not None:
        return windows_value
    battery = _read(psutil.sensors_battery)
    if battery is None:
        return {'present': None, 'percent': None, 'plugged': None, 'charging': None}
    return {'present': True, 'percent': battery.percent, 'plugged': battery.power_plugged,
            'charging': None}


def _temperature():
    probe = getattr(psutil, 'sensors_temperatures', None)
    groups = _read(probe) if probe is not None else None
    hottest = None
    above_limit = False
    for sensors in (groups or {}).values():
        for sensor in sensors:
            current = sensor.current
            if current is None or not math.isfinite(current):
                continue
            hottest = current if hottest is None else max(hottest, current)
            warning = sensor.high if sensor.high is not None else sensor.critical
            if warning is not None and math.isfinite(warning) and current >= warning:
                above_limit = True
    return {'celsius': hottest, 'above_limit': above_limit} if hottest is not None else None


def collect_diagnostics(services: Mapping[str, object] | None = None, *, sample_seconds: float = .2) -> dict:
    """Get an independent snapshot. No sensor activation or cloud request is made."""
    cpu = _read(psutil.cpu_percent, max(.1, sample_seconds))
    ram = _read(psutil.virtual_memory)
    system_drive = os.environ.get('SystemDrive')
    disk = _read(psutil.disk_usage, system_drive + os.sep if system_drive else Path.home().anchor)
    boot = _read(psutil.boot_time)
    supplied = services or {}
    return {
        'cpu_percent': cpu,
        'memory': {'percent': ram.percent, 'available_bytes': ram.available, 'total_bytes': ram.total} if ram else None,
        'battery': _battery(),
        'disk': {'percent': disk.percent, 'free_bytes': disk.free} if disk else None,
        'network': _network(),
        'uptime_seconds': max(0, int(time.time() - boot)) if boot is not None else None,
        'temperature': _temperature(),
        'services': {name: supplied.get(name) for name in SERVICE_NAMES},
        'sampled_at': datetime.now(timezone.utc).isoformat(),
    }


def _duration(seconds):
    minutes = seconds // 60
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f'{days} days, {hours} hours'
    if hours:
        return f'{hours} hours, {minutes} minutes'
    return f'{minutes} minutes' if minutes else 'under a minute'


def _service_description(value):
    if value is True:
        return 'running'
    if value is False:
        return 'unavailable'
    if isinstance(value, str) and value:
        return value[:120]
    return 'status unknown'


def spoken_summary(readings: dict, *, now: datetime | None = None) -> str:
    hour = (now or datetime.now(INDIA)).astimezone(INDIA).hour
    greeting = 'Good morning' if hour < 12 else 'Good afternoon' if hour < 17 else 'Good evening'
    cpu = readings.get('cpu_percent')
    memory = readings.get('memory')
    battery = readings.get('battery') or {}
    disk = readings.get('disk')
    uptime = readings.get('uptime_seconds')
    temperature = readings.get('temperature')
    services = readings.get('services') or {}
    network = {
        'internet': 'Windows reports internet access',
        'local': 'Windows reports local network access only',
        'network_no_traffic': 'Windows reports a network with no observed traffic',
        'disconnected': 'Windows reports no network connection',
        'local_interface': 'A local network interface is up. Internet status is unknown',
        'no_local_address': 'No active interface with a local address was detected',
    }.get(readings.get('network'), 'Network status is unknown')
    if battery.get('present') is False:
        power = 'No system battery detected'
    elif battery.get('percent') is None:
        power = 'Battery reading unavailable'
    else:
        states = ('charging' if battery.get('charging') is True else
                  'on battery power' if battery.get('plugged') is False else
                  'plugged in and not charging' if battery.get('charging') is False and battery.get('plugged') is True else
                  'plugged in, charging state unknown' if battery.get('plugged') is True else 'charging state unknown')
        power = f"Battery {battery['percent']:.0f} percent, {states}"
    names = ('Backend', 'AI engine', 'Microphone', 'Webcam', 'Background services')
    status = '. '.join(f'{label}, {_service_description(services.get(key))}'
                       for key, label in zip(SERVICE_NAMES, names))
    sentences = [
        greeting,
        f'CPU {cpu:.0f} percent' if cpu is not None else 'CPU reading unavailable',
        (f"RAM {memory['percent']:.0f} percent. {memory['available_bytes'] / GIB:.1f} of "
         f"{memory['total_bytes'] / GIB:.1f} gigabytes available") if memory else 'RAM reading unavailable',
        power,
        (f"System drive {disk['percent']:.0f} percent used, {disk['free_bytes'] / GIB:.1f} gigabytes free")
        if disk else 'System drive reading unavailable',
        network,
        f'Uptime {_duration(uptime)}' if uptime is not None else 'Uptime unavailable',
        f"Highest exposed temperature {temperature['celsius']:.0f} degrees Celsius"
        if temperature else 'Temperature unavailable',
        status,
    ]
    return '. '.join(sentences) + '.'


class ResourceAlerts:
    """Announce sustained issues once, with headroom required before rearming."""

    def __init__(self, min_spacing=300.0):
        self.min_spacing = min_spacing
        self.last_spoken = float('-inf')
        self.samples = {}
        self.announced = set()

    def observe(self, readings: dict, *, now: float | None = None) -> str | None:
        when = time.monotonic() if now is None else now
        battery = readings.get('battery') or {}
        charge = battery.get('percent')
        unplugged = battery.get('plugged') is False
        plugged = battery.get('plugged') is True
        disk = readings.get('disk')
        memory = readings.get('memory')
        cpu = readings.get('cpu_percent')
        temperature = readings.get('temperature')
        rules = (
            ('battery', unplugged and charge is not None and charge <= 15,
             plugged or (charge is not None and charge >= 20), 1,
             f'Battery is low at {charge:.0f} percent. Connect the charger.' if charge is not None else ''),
            ('temperature', temperature and temperature['above_limit'],
             temperature and not temperature['above_limit'], 2,
             'A reported hardware temperature is above its warning threshold.'),
            ('storage', disk and disk['percent'] >= 95 and disk['free_bytes'] < 5 * GIB,
             disk and (disk['percent'] <= 90 or disk['free_bytes'] >= 7 * GIB), 2,
             'The system drive is running low on free storage.'),
            ('memory', memory and memory['percent'] >= 95, memory and memory['percent'] <= 88, 3,
             'Memory usage has stayed above 95 percent.'),
            ('cpu', cpu is not None and cpu >= 95, cpu is not None and cpu <= 80, 3,
             'CPU usage has stayed above 95 percent.'),
            ('network', readings.get('network') == 'disconnected',
             readings.get('network') in ('internet', 'local'), 3,
             'Windows reports that the network is disconnected.'),
        )
        message = None
        for key, alarm, recovered, samples, text in rules:
            if recovered:
                self.announced.discard(key)
            self.samples[key] = min(samples, self.samples.get(key, 0) + 1) if alarm else 0
            if (self.samples[key] >= samples and key not in self.announced and message is None
                    and when - self.last_spoken >= self.min_spacing):
                self.announced.add(key)
                self.last_spoken = when
                message = text
        return message


def local_status_reply(command):
    """Recognize a small, read-only diagnostics grammar without account or network access."""
    words = ' '.join(re.findall(r'[a-z0-9]+', command.casefold()))
    words = words.removeprefix('jarvis ')
    mapping = {
        'system diagnostics': 'all', 'run system diagnostics': 'all', 'system status': 'all',
        'check my system': 'all', 'check system status': 'all',
        'battery status': 'battery', 'check battery': 'battery', 'check my battery': 'battery',
        'what s my battery percentage': 'battery', 'what is my battery percentage': 'battery',
        'ram usage': 'memory', 'check ram': 'memory', 'check my ram': 'memory',
        'how much ram is available': 'memory', 'cpu usage': 'cpu', 'check cpu': 'cpu',
        'storage status': 'disk', 'check storage': 'disk', 'disk space': 'disk',
    }
    kind = mapping.get(words)
    if not kind:
        return None
    data = collect_diagnostics()
    if kind == 'all':
        return spoken_summary(data)
    if kind == 'battery':
        battery = data.get('battery') or {}
        pct = battery.get('percent')
        if pct is None:
            return 'Battery reading unavailable.'
        power = 'charging' if battery.get('charging') is True else 'plugged in' if battery.get('plugged') is True else 'on battery power' if battery.get('plugged') is False else 'power state unknown'
        return f'Battery is at {pct:.0f} percent, {power}.'
    if kind == 'memory':
        memory = data.get('memory')
        return (f"RAM usage is {memory['percent']:.0f} percent, {memory['available_bytes']/GIB:.1f} gigabytes available." if memory else 'RAM reading unavailable.')
    if kind == 'cpu':
        cpu = data.get('cpu_percent')
        return f'CPU usage is {cpu:.0f} percent.' if cpu is not None else 'CPU reading unavailable.'
    disk = data.get('disk')
    return f"The system drive has {disk['free_bytes']/GIB:.1f} gigabytes free." if disk else 'Storage reading unavailable.'
