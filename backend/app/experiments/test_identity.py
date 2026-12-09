import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from app.experiments.identity import FILES, digest, map_identity


class IdentityTests(unittest.TestCase):
    def fixture(self, root, crlf=False, stamp='a', value=1, policy=1):
        root.mkdir()
        app = root / 'app'; app.mkdir()
        source = app / 'x.py'; source.write_bytes(b'x=1\r\n' if crlf else b'x=1\n')
        folder = root / 'map'; folder.mkdir()
        for name in FILES:
            if not name.endswith('.npz'):
                (folder / name).write_text('{}')
        np.savez(folder / 'terrain.npz', values=np.array([1]))
        for name in ('osm-grid.npz', 'elevation-features.npz'):
            np.savez(folder / name, values=np.array([value]), metadata=np.array(json.dumps({'created_at': stamp, 'policy': policy})))
        links = {k: {'filename': v, 'sha256': digest(folder / v)} for k,v in {'terrain':'terrain.npz','osm_grid':'osm-grid.npz','elevation_features':'elevation-features.npz'}.items()}
        np.savez(folder / 'model-map.npz', values=np.array([1]), metadata=np.array(json.dumps({'created_at': stamp, 'sources': links})))
        (folder / 'manifest.json').write_text(json.dumps({'signature': {'code': {'x.py': digest(source)}, 'grid': {'rows': 1}}, 'files': {n:digest(folder/n) for n in FILES}}))
        return folder, app

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.a = self.fixture(self.root / 'a')

    def test_timestamp_and_line_endings(self):
        b = self.fixture(self.root / 'b', crlf=True, stamp='b')
        self.assertEqual(map_identity(*self.a), map_identity(*b))

    def test_array_change(self):
        b = self.fixture(self.root / 'b', value=2)
        self.assertNotEqual(map_identity(*self.a), map_identity(*b))

    def test_policy_change(self):
        b = self.fixture(self.root / 'b', policy=2)
        self.assertNotEqual(map_identity(*self.a), map_identity(*b))

    def test_corrupt_file(self):
        (self.a[0] / 'terrain.npz').write_bytes(b'bad')
        with self.assertRaises(ValueError): map_identity(*self.a)

    def test_changed_source(self):
        (self.a[1] / 'x.py').write_bytes(b'x=2\n')
        with self.assertRaises(ValueError): map_identity(*self.a)

    def test_grid_change(self):
        b = self.fixture(self.root / 'b')
        p = b[0] / 'manifest.json'; m = json.loads(p.read_text()); m['signature']['grid']['rows'] = 2; p.write_text(json.dumps(m))
        self.assertNotEqual(map_identity(*self.a), map_identity(*b))
