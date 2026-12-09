"""Additional fixed-time metrics; native probabilities remain unchanged."""
import math
import numpy as np
from app.evaluation.evaluate_experiment import AREAS, centers

RADII = (50, 100, 200, 250, 300, 500, 1000)
BIN_SIZES = (100, 250)


def additional_metrics(ix, counts, n, grid, found, found_in_grid):
    xy = centers(grid, ix)
    dist = np.linalg.norm(xy-found, axis=1)
    result = {f'mass_within_{r}m': float(counts[dist <= r].sum()/n) for r in RADII}
    for size in BIN_SIZES:
        # Global projected bins, same origin as the parameter study.
        keys, inverse = np.unique(np.floor(xy/size).astype(np.int64), axis=0, return_inverse=True)
        mass = np.zeros(len(keys), dtype=np.int64)
        np.add.at(mass, inverse, counts.astype(np.int64))
        if mass.sum() != n:
            raise ValueError('Aggregated mass mismatch')
        target = np.floor(found/size).astype(np.int64)
        matches = np.flatnonzero(np.all(keys == target, axis=1))
        c = int(mass[matches[0]]) if len(matches) and found_in_grid else 0
        higher, tied = int((mass > c).sum()), int((mass == c).sum())
        prefix = f'bin_{size}m_'
        area = size**2/1e6
        result.update({prefix+'occupied_bins':len(keys), prefix+'mass':float(mass.sum()/n),
                       prefix+'found_probability':c/n if found_in_grid else None,
                       prefix+'required_area_km2':(higher+tied)*area if c else None})
        for budget in AREAS:
            k = math.floor(budget/area+1e-9)
            result[prefix+f'recall_at_{budget:g}km2'] = (float(np.clip((k-higher)/tied,0,1)) if c else 0.0) if found_in_grid else None
    return result
