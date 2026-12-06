"""Empirical endpoint probability mass on the original ABM grid."""
from dataclasses import dataclass
import numpy as np
from .ensemble_runner import EnsembleResult
from .terrain_loader import ABMTerrain


@dataclass(frozen=True)
class ProbabilityMap:
    grid_spec: object
    ipp: tuple[int, int]
    requested_hours: tuple[float, ...]
    target_steps: tuple[int, ...]
    elapsed_seconds: tuple[float, ...]
    num_agents: int
    counts: np.ndarray  # [time, row, column]
    probabilities: np.ndarray


def build_probability_map(terrain: ABMTerrain, ensemble: EnsembleResult) -> ProbabilityMap:
    """Count each agent once per snapshot; no smoothing or visit counts.

    Caller must supply the same terrain used to generate the ensemble.
    EnsembleResult currently carries no terrain identity for verification.
    """
    if not isinstance(terrain, ABMTerrain) or not isinstance(ensemble, EnsembleResult):
        raise TypeError('Expected ABMTerrain and EnsembleResult')
    p = ensemble.positions
    n = len(ensemble.agent_seeds)
    k = len(ensemble.requested_hours)
    if not isinstance(p, np.ndarray) or p.dtype.kind not in 'iu':
        raise TypeError('positions must be an integer ndarray')
    if not n or not k or p.shape != (k, n, 2):
        raise ValueError('Invalid snapshot dimensions')
    if len(ensemble.target_steps) != k or len(ensemble.elapsed_seconds) != k:
        raise ValueError('Inconsistent snapshot metadata')
    rows, cols = terrain.config.grid_shape
    x, y = p[..., 0], p[..., 1]
    if np.any(x < 0) or np.any(x >= cols) or np.any(y < 0) or np.any(y >= rows):
        raise ValueError('Snapshot outside grid')
    x, y = x.astype(np.intp), y.astype(np.intp)
    if not np.all(terrain.terrain_grid.valid_mask[y, x]) or np.any(terrain.terrain_grid.inaccessible_mask[y, x]):
        raise ValueError('Snapshot on inaccessible cell')
    for j, step in enumerate(ensemble.target_steps):
        if step == 0 and not np.all(p[j] == ensemble.ipp):
            raise ValueError('Zero-step snapshots must equal IPP')
    counts = np.zeros((k, rows, cols), dtype=np.int64)
    for j in range(k):
        np.add.at(counts[j], (y[j], x[j]), 1)
    probabilities = counts.astype(np.float64) / n
    counts.setflags(write=False)
    probabilities.setflags(write=False)
    return ProbabilityMap(terrain.grid_spec, ensemble.ipp, ensemble.requested_hours,
                          ensemble.target_steps, ensemble.elapsed_seconds, n, counts, probabilities)
