"""Read-only identity audit; does not change legacy cache signatures."""
import hashlib
import json
from pathlib import Path, PurePosixPath

import numpy as np

FILES = ('grid.json', 'terrain.npz', 'osm-grid.npz', 'elevation-features.npz', 'model-map.npz', 'features.geojson', 'dem-audit.json')


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')


def source_identity(app_root, recorded):
    """Verify recorded raw hashes against local source, then normalize CRLF."""
    result = {}
    for name, expected in recorded.items():
        key = name.replace('\\', '/')
        p = PurePosixPath(key)
        if p.is_absolute() or '..' in p.parts or ':' in key or key in result:
            raise ValueError(f'Invalid source path: {name}')
        raw = (Path(app_root) / key).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f'Source hash mismatch: {name}')
        result[key] = hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()
    if not result:
        raise ValueError('Empty source inventory')
    return result


def map_identity(folder, app_root):
    """Verify raw artifacts and source links before deriving content identity."""
    folder = Path(folder)
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    files = manifest['files']
    if set(files) != set(FILES):
        raise ValueError('Unexpected map file inventory')
    for name in FILES:
        if digest(folder / name) != files[name]:
            raise ValueError(f'Map file hash mismatch: {name}')
    signature = dict(manifest['signature'])
    signature['code'] = source_identity(app_root, signature['code'])
    content = {}
    for name in FILES:
        if not name.endswith('.npz'):
            content[name] = files[name]
            continue
        arrays = {}
        with np.load(folder / name, allow_pickle=False) as data:
            for key in sorted(data.files):
                a = data[key]
                if key == 'metadata' and name != 'terrain.npz':
                    if a.shape != () or a.dtype.kind != 'U':
                        raise ValueError('Invalid metadata array')
                    meta = json.loads(a.item())
                    meta.pop('created_at', None)
                    if name == 'model-map.npz':
                        links = {'terrain': 'terrain.npz', 'osm_grid': 'osm-grid.npz', 'elevation_features': 'elevation-features.npz'}
                        if set(meta['sources']) != set(links):
                            raise ValueError('Invalid model source inventory')
                        for label, target in links.items():
                            link = meta['sources'][label]
                            if link['filename'] != target or link['sha256'] != files[target]:
                                raise ValueError(f'Model source mismatch: {label}')
                            link['sha256'] = content[target]
                    arrays[key] = {'metadata': meta}
                else:
                    arrays[key] = {'dtype': a.dtype.str, 'shape': list(a.shape), 'sha256': hashlib.sha256(a.tobytes(order='C')).hexdigest()}
        content[name] = hashlib.sha256(canonical(arrays)).hexdigest()
    return {'signature': signature, 'content': content, 'identity': hashlib.sha256(canonical({'signature': signature, 'content': content})).hexdigest()}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--left', type=Path, required=True)
    parser.add_argument('--right', type=Path, required=True)
    parser.add_argument('--left-app', type=Path, required=True)
    parser.add_argument('--right-app', type=Path, required=True)
    args = parser.parse_args()
    a = map_identity(args.left, args.left_app)
    b = map_identity(args.right, args.right_app)
    print('Left identity:', a['identity'])
    print('Right identity:', b['identity'])
    for key in ('signature', 'content'):
        for name in sorted(set(a[key]) | set(b[key])):
            if a[key].get(name) != b[key].get(name):
                print(f'DIFF | {key}.{name}')
    if a != b:
        raise SystemExit('MAP CONTENT DIFFERENCE')
    print('MAP CONTENT IDENTITY PASS')


if __name__ == '__main__':
    main()
