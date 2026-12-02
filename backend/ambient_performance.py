"""Bounded local performance policy. Never changes voice permissions or power plans."""
from dataclasses import asdict, dataclass
from typing import Optional
import psutil

MODES = ('balanced', 'gaming', 'performance')
GIB = 1024 ** 3

@dataclass(frozen=True)
class Profile:
    mode: str = 'balanced'
    pressure: str = 'unknown'
    cpu: Optional[float] = None
    ram: Optional[float] = None
    available_gib: Optional[float] = None
    on_battery: Optional[bool] = None
    graphics: str = 'low'
    diagnostic_seconds: int = 30

class ResourceManager:
    """Sample at most every five seconds; require three good samples to relax limits."""
    def __init__(self, clock, sample=None):
        self.clock = clock
        self.sample = sample or self.read
        self.last = float('-inf')
        self.measurement = None
        self.pressure = 'unknown'
        self.relax_count = 0
        self.profile = Profile()

    @staticmethod
    def read():
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory()
        try:
            battery = psutil.sensors_battery()
        except (OSError, psutil.Error, NotImplementedError):
            battery = None
        plugged = getattr(battery, 'power_plugged', None)
        return cpu, ram.percent, ram.available / GIB, None if plugged is None else not plugged

    def update(self, mode):
        if mode not in MODES:
            mode = 'balanced'
        now = self.clock()
        if now - self.last >= 5:
            self.last = now
            try:
                cpu, ram, available, on_battery = self.sample()
                self.measurement = (cpu, ram, available, on_battery)
                target = ('critical' if ram >= 90 or available < 1.5 or cpu >= 95 else
                          'elevated' if ram >= 82 or available < 2.5 or cpu >= 80 else 'normal')
                ranks = {'unknown': -1, 'normal': 0, 'elevated': 1, 'critical': 2}
                if ranks[target] >= ranks[self.pressure]:
                    self.pressure, self.relax_count = target, 0
                else:
                    self.relax_count += 1
                    if self.relax_count >= 3:
                        self.pressure, self.relax_count = target, 0
            except (OSError, psutil.Error, ValueError, TypeError, NotImplementedError):
                self.measurement, self.pressure, self.relax_count = None, 'unknown', 0
        cpu, ram, available, on_battery = self.measurement or (None, None, None, None)
        if self.pressure in ('critical', 'unknown') or mode == 'gaming':
            graphics, seconds = 'low', 60
        elif self.pressure == 'elevated' or on_battery is True:
            graphics, seconds = 'low', 45
        elif mode == 'performance':
            graphics, seconds = 'high', 30
        else:
            graphics, seconds = 'balanced', 30
        self.profile = Profile(mode, self.pressure, None if cpu is None else round(cpu, 1),
                               None if ram is None else round(ram, 1),
                               None if available is None else round(available, 2),
                               on_battery, graphics, seconds)
        return self.profile

    def snapshot(self):
        return asdict(self.profile)
