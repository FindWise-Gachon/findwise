"""Validated experiment settings. Final and radio runs default to 10 m."""
from dataclasses import dataclass, asdict
from fractions import Fraction
import math

PMF = (0.055, 0.377, 0.559, 0.003, 0.006, 0.0)
BEHAVIORS = ('RW', 'RT', 'DT', 'SP', 'VE', 'BT')
PRESETS = {'smoke': (10, 1, .5), 'pilot': (100, 6, .5),
           'final': (500, 24, 1), 'radio': (500, 24, .5),
           'paper-like': (500, 100, .5)}
RESOLUTIONS = ('eval-10m', 'paper-6.67m')

@dataclass(frozen=True)
class ExperimentConfig:
    preset: str
    resolution: str
    agents: int
    hours: float
    interval: float
    seed: int = 42
    workers: int = 1
    pmf: tuple = PMF

    def __post_init__(self):
        if self.preset not in PRESETS or self.resolution not in RESOLUTIONS:
            raise ValueError('Unknown preset or resolution')
        for name in ('agents', 'workers', 'seed'):
            value = getattr(self, name)
            if type(value) is not int or value < (0 if name == 'seed' else 1):
                raise ValueError(f'Invalid {name}')
        for value in (self.hours, self.interval):
            if not math.isfinite(value) or value <= 0:
                raise ValueError('Hours and interval must be finite and positive')
        if Fraction(str(self.hours)) // Fraction(str(self.interval)) > 100000:
            raise ValueError('Too many frames')
        if len(self.pmf) != 6 or any(not math.isfinite(x) or x < 0 for x in self.pmf) or not math.isclose(sum(self.pmf), 1, rel_tol=0, abs_tol=1e-9):
            raise ValueError('Invalid PMF')
        object.__setattr__(self, 'pmf', tuple(self.pmf))

    @classmethod
    def from_preset(cls, preset, resolution=None, **overrides):
        agents, hours, interval = PRESETS[preset]
        if resolution is None:
            resolution = 'paper-6.67m' if preset == 'paper-like' else 'eval-10m'
        values = dict(agents=agents, hours=hours, interval=interval)
        values.update(overrides)
        return cls(preset, resolution, **values)

    def settings(self):
        result = asdict(self)
        end, interval = Fraction(str(self.hours)), Fraction(str(self.interval))
        frames = [float(i*interval) for i in range(end//interval+1)]
        if end % interval:
            frames.append(float(end))
        result['snapshot_hours'] = frames
        result['pmf'] = dict(zip(BEHAVIORS, self.pmf))
        return result
