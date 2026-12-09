import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from .paths import ExperimentPaths, atomic_json, sha256
from .portable_merge import portable_merge, code_inventory, run_id
from .status import REQUIRED, discover, read
from . import test_identity


class PortableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cid = 'YOSAR-2000-1'
        self.a = self.fixture('a', False)
        self.b = self.fixture('b', True)
        self.source = self.b.run('source')
        self.cfg = read(self.source/'config.json')
        self.sig = dict(settings=self.cfg['settings'],code=self.cfg['code'],numpy=self.cfg['numpy'],map=self.cfg['maps'][self.cid],input={'case_id':self.cid},truth={'case_id':self.cid})
        self.folder = self.source/'cases'/self.cid/run_id(self.sig)

    def fixture(self, name, crlf):
        p = ExperimentPaths(self.root/name)
        app = p.root/'backend/app'; (app/'abm_reproduction').mkdir(parents=True); (app/'evaluation').mkdir()
        for f in ('abm_reproduction/x.py','evaluation/run_experiment.py','evaluation/build_experiment_maps.py'):
            (app/f).write_bytes(b'x=1\r\n' if crlf else b'x=1\n')
        md = p.case_map('eval-10m',self.cid); md.parent.mkdir(parents=True)
        folder, fixture_app = test_identity.IdentityTests.fixture(self,self.root/(name+'-fixture'),crlf=crlf,stamp=name)
        folder.rename(md)
        m=read(md/'manifest.json'); m['signature']['code']={'abm_reproduction/x.py':sha256(app/'abm_reproduction/x.py')}; atomic_json(md/'manifest.json',m)
        p.cohort.mkdir(parents=True)
        for f in ('cases_input.csv','cases_ground_truth.csv'):
            (p.cohort/f).write_text('case_id\n'+self.cid+'\n')
        settings={'resolution':'eval-10m','seed':42}
        row={'case_id':self.cid}; code=code_inventory(app); mh=sha256(md/'manifest.json')
        cfg=dict(settings=settings,code=code,numpy=np.__version__,case_ids=[self.cid],inputs={self.cid:row},truth={self.cid:row},maps={self.cid:mh})
        out=p.run('source'); atomic_json(out/'config.json',cfg)
        sig=dict(settings=settings,code=code,numpy=np.__version__,map=mh,input=row,truth=row); rid=run_id(sig)
        dest=out/'cases'/self.cid/rid; dest.mkdir(parents=True)
        for f in REQUIRED: (dest/f).write_bytes((md/'grid.json').read_bytes() if f=='grid.json' else b'fixture')
        atomic_json(dest/'timeline.json',dict(case_id=self.cid,run_id=rid))
        atomic_json(dest/'manifest.json',dict(signature=sig,files={f:sha256(dest/f) for f in REQUIRED}))
        return p

    def merge(self):
        # Synthetic grid is not a real GridSpec; real-grid validation is exercised locally.
        with patch('app.experiments.portable_merge.GridSpec.load'), patch('app.experiments.portable_merge.describe_grid',return_value={'grid_id':'fixture'}):
            portable_merge(self.a,[self.cid],[self.source],[self.b.root],'merged')

    def test_rebind(self):
        old=sha256(self.folder/'manifest.json'); self.merge()
        rows=discover(self.a,'merged'); self.assertEqual(rows[0]['status'],'reused'); self.assertNotEqual(rows[0]['run_id'],run_id(self.sig))
        self.assertEqual(old,sha256(self.folder/'manifest.json'))
        target=self.a.run('merged')/'cases'/self.cid/rows[0]['run_id']
        self.assertEqual(sha256(target/'nearest.npz'),sha256(self.folder/'nearest.npz'))
        self.assertEqual(read(target/'timeline.json')['run_id'],rows[0]['run_id'])

    def test_corruption(self):
        (self.folder/'nearest.npz').write_bytes(b'bad')
        with self.assertRaises(ValueError): self.merge()
        self.assertFalse(self.a.run('merged').exists())

    def test_code_change(self):
        (self.b.root/'backend/app/abm_reproduction/x.py').write_bytes(b'x=2\n')
        with self.assertRaises(ValueError): self.merge()

    def test_map_change(self):
        md=self.b.case_map('eval-10m',self.cid); (md/'terrain.npz').write_bytes(b'bad')
        with self.assertRaises(ValueError): self.merge()

    def test_duplicate(self):
        with self.assertRaises(ValueError): portable_merge(self.a,[self.cid],[self.source,self.source],[self.b.root,self.b.root],'merged')
