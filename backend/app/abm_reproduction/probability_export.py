"""Export validated endpoint occupancy maps without changing the source grid.

The UI's legacy ``lkp`` field carries the actual IPP, including PLS cases.
A reference timestamp is explicit; a demo clock is not an incident timestamp.
"""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
from numbers import Real
import os
from pathlib import Path
import re
import tempfile
from zipfile import BadZipFile

import numpy as np

from app.map_module.grid_spec import GridSpec
from .probability_storage import (
    validate_sparse_probability_map, validate_probability_terrain,
)

MAX_TIMELINE_BYTES = 32 * 1024 * 1024
MAX_SAFE_INTEGER = 2**53 - 1
MASK_KEYS = ('valid_mask', 'inaccessible_mask', 'linear_feature_mask')


def _json_bytes(document):
    return json.dumps(document, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(',', ':')).encode('utf-8')


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f'Invalid JSON constant: {value}')


def _publish(path, suffix, writer):
    """Publish a complete file without overwriting, using a same-directory link."""
    path = Path(path)
    if path.suffix != suffix:
        raise ValueError(f'Expected {suffix} output')
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='wb', dir=path.parent,
                                         prefix=f'.{path.stem}-', suffix='.tmp',
                                         delete=False) as stream:
            temporary = Path(stream.name)
            writer(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def _save_json(path, document, *, limit=None):
    payload = _json_bytes(document)
    if limit is not None and len(payload) > limit:
        raise ValueError('Timeline exceeds UI file size limit')
    return _publish(path, '.json', lambda stream: stream.write(payload))


def build_grid_document(sparse):
    validate_sparse_probability_map(sparse)
    return sparse.grid_spec.to_dict()


def save_grid_json(path, sparse):
    return _save_json(path, build_grid_document(sparse))


def _reference_time(value):
    if not isinstance(value, str) or not re.fullmatch(
        r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z', value
    ):
        raise ValueError('Expected canonical UTC timestamp with milliseconds')
    return datetime.fromisoformat(value[:-1] + '+00:00')


def _case_fields(sparse, ipp_lonlat, ipp_type, reference_utc, reference_kind):
    if ipp_type not in ('LKP', 'PLS'):
        raise ValueError('Expected LKP or PLS')
    if reference_kind not in ('incident', 'demo'):
        raise ValueError('Expected incident or demo reference kind')
    _reference_time(reference_utc)
    if not isinstance(ipp_lonlat, (tuple, list)) or len(ipp_lonlat) != 2:
        raise ValueError('Expected IPP longitude and latitude')
    if any(isinstance(v, (bool, np.bool_)) or not isinstance(v, Real)
           for v in ipp_lonlat):
        raise TypeError('IPP coordinates must be real numbers')
    lon, lat = map(float, ipp_lonlat)
    if not (math.isfinite(lon) and math.isfinite(lat) and
            -180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError('Invalid IPP coordinates')
    x, y = sparse.ipp
    if sparse.grid_spec.lonlat_to_cell(lon, lat) != (y, x):
        raise ValueError('IPP coordinate does not match stored IPP cell')
    return dict(case_id=sparse.metadata['case_id'], ipp_lonlat=[lon, lat],
                ipp_type=ipp_type, reference_utc=reference_utc,
                reference_kind=reference_kind)


def build_timeline_document(sparse, *, ipp_lonlat, ipp_type, reference_utc,
                            reference_kind):
    validate_sparse_probability_map(sparse)
    case = _case_fields(sparse, ipp_lonlat, ipp_type, reference_utc, reference_kind)
    if sparse.num_frames < 2:
        raise ValueError('Timeline requires at least two frames')
    version = sparse.metadata['model_version']
    if not version.strip() or len(version.encode('utf-16-le')) // 2 > 100:
        raise ValueError('Invalid UI model version length')
    if sparse.grid_spec.cell_count > MAX_SAFE_INTEGER:
        raise ValueError('Grid exceeds safe JavaScript integer range')
    reference = _reference_time(reference_utc)
    frames = []
    previous = -1
    for i, elapsed in enumerate(sparse.elapsed_seconds):
        # Nearest integer second, ties to even (Python round).
        seconds = round(float(elapsed))
        if seconds <= previous or seconds > MAX_SAFE_INTEGER:
            raise ValueError('Timeline seconds must be strictly increasing safe integers')
        try:
            reference + timedelta(seconds=seconds)
        except OverflowError as exc:
            raise ValueError('Timeline date outside supported range') from exc
        start, stop = map(int, sparse.frame_offsets[i:i+2])
        cells = [[int(index), int(count) / sparse.num_agents]
                 for index, count in zip(sparse.cell_indices[start:stop],
                                         sparse.counts[start:stop])]
        if not math.isclose(math.fsum(p for _, p in cells), 1., rel_tol=0., abs_tol=1e-12):
            raise ValueError('Timeline mass mismatch')
        frames.append(dict(elapsed_seconds=seconds, cells=cells))
        previous = seconds
    return dict(schema_version=1, grid_id=sparse.grid_spec.grid_id,
                model_version=version, lkp=case['ipp_lonlat'],
                last_seen_utc=reference_utc, result_kind='model', frames=frames,
                ipp_type=ipp_type, reference_kind=reference_kind,
                grid=sparse.grid_spec.to_dict(),
                abm_simulation=dict(schema_version=1, num_agents=sparse.num_agents,
                                    master_seed=sparse.metadata['master_seed'],
                                    run_id=sparse.metadata['run_id'],
                                    pmf=json.loads(_json_bytes(sparse.metadata['pmf']))))


def save_timeline_json(path, sparse, **case):
    return _save_json(path, build_timeline_document(sparse, **case),
                      limit=MAX_TIMELINE_BYTES)


def build_export_metadata(sparse, **case):
    timeline = build_timeline_document(sparse, **case)
    return dict(schema_version=1, case=_case_fields(sparse, **case),
                probability_metadata=json.loads(_json_bytes(sparse.metadata)),
                requested_hours=sparse.requested_hours.tolist(),
                target_steps=sparse.target_steps.tolist(),
                elapsed_seconds=sparse.elapsed_seconds.tolist(),
                ui_elapsed_seconds=[f['elapsed_seconds'] for f in timeline['frames']],
                ui_time_rounding='nearest integer second; ties to even')


def save_export_metadata(path, sparse, **case):
    return _save_json(path, build_export_metadata(sparse, **case))


def save_case_json(path, sparse, **case):
    validate_sparse_probability_map(sparse)
    return _save_json(path, _case_fields(sparse, **case))


def _validate_masks(grid, masks):
    for key in MASK_KEYS:
        a = masks[key]
        if not isinstance(a, np.ndarray) or a.dtype != np.bool_ or a.shape != grid.shape:
            raise ValueError(f'Invalid mask: {key}')
    valid, blocked, linear = (masks[k] for k in MASK_KEYS)
    if not valid.any() or np.any(~valid & ~blocked) or np.any(linear & ~valid):
        raise ValueError('Inconsistent terrain masks')


def _mask_digest(array):
    return hashlib.sha256(array.tobytes(order='C')).hexdigest()


def save_terrain_masks(path, sparse, terrain):
    validate_probability_terrain(sparse, terrain)
    masks = dict(valid_mask=terrain.terrain_grid.valid_mask,
                 inaccessible_mask=terrain.terrain_grid.inaccessible_mask,
                 linear_feature_mask=terrain.linear_feature_mask)
    _validate_masks(sparse.grid_spec, masks)
    metadata = dict(schema_version=1, grid=sparse.grid_spec.to_dict(),
                    terrain_metadata=terrain.metadata,
                    mask_sha256={k: _mask_digest(v) for k, v in masks.items()})
    encoded = _json_bytes(metadata).decode('utf-8')
    return _publish(path, '.npz', lambda stream: np.savez_compressed(
        stream, **masks, metadata=np.asarray(encoded)))


def load_terrain_masks(path, *, expected_grid):
    if not isinstance(expected_grid, GridSpec):
        raise TypeError('Expected GridSpec')
    path = Path(path)
    if path.suffix != '.npz':
        raise ValueError('Expected .npz input')
    try:
        with path.open('rb') as stream:
            archive = np.load(stream, allow_pickle=False)
            if not isinstance(archive, np.lib.npyio.NpzFile):
                raise ValueError('Expected NPZ archive')
            with archive:
                if len(archive.files) != 4 or set(archive.files) != {*MASK_KEYS, 'metadata'}:
                    raise ValueError('Invalid terrain archive keys')
                raw = archive['metadata']
                if raw.shape != () or raw.dtype.kind != 'U':
                    raise ValueError('Invalid terrain metadata array')
                metadata = json.loads(raw.item(), object_pairs_hook=_unique_pairs,
                                      parse_constant=_reject_constant)
                masks = {k: archive[k] for k in MASK_KEYS}
    except (BadZipFile, EOFError) as exc:
        raise ValueError('Corrupted terrain storage') from exc
    if (not isinstance(metadata, dict) or set(metadata) !=
            {'schema_version', 'grid', 'terrain_metadata', 'mask_sha256'} or
            type(metadata['schema_version']) is not int or metadata['schema_version'] != 1 or
            metadata['grid'] != expected_grid.to_dict() or
            not isinstance(metadata['terrain_metadata'], dict)):
        raise ValueError('Invalid terrain metadata or grid mismatch')
    _validate_masks(expected_grid, masks)
    if metadata['mask_sha256'] != {k: _mask_digest(v) for k, v in masks.items()}:
        raise ValueError('Terrain mask digest mismatch')
    for array in masks.values():
        array.setflags(write=False)
    return masks, metadata
