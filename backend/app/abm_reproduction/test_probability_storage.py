"""Synthetic regression tests for versioned probability storage."""
import copy
import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.map_module.grid_spec import GridSpec
from . import probability_storage as storage
from .probability_map import ProbabilityMap
from .time_policy import TimePolicy, PAPER_CELL_SIZE_M, PAPER_STEPS_PER_HOUR
from .test_simulation_runner import make_terrain


def make_map(hours=(0., 1., 3.), agents=4, grid=None, ipp=(1, 1)):
    if grid is None:
        grid = GridSpec(grid_id='storage-test', crs='EPSG:32611',
                        origin_x=500000., origin_y=4200000.,
                        cell_size_m=10., rows=3, columns=4)
    policy = TimePolicy(cell_size_m=grid.cell_size_m,
                        steps_per_hour=PAPER_STEPS_PER_HOUR * (PAPER_CELL_SIZE_M / grid.cell_size_m))
    steps = tuple(policy.steps_for_hours(h) for h in hours)
    counts = np.zeros((len(hours), *grid.shape), dtype=np.int64)
    for i, step in enumerate(steps):
        if step == 0:
            counts[i, ipp[1], ipp[0]] = agents
        else:
            counts[i, ipp[1], ipp[0]] = agents - 1
            counts[i, -1, -1] += 1
    return ProbabilityMap(grid_spec=grid, ipp=ipp, requested_hours=hours,
                          target_steps=steps, elapsed_seconds=tuple(policy.elapsed_seconds(s) for s in steps),
                          num_agents=agents, counts=counts, probabilities=counts.astype(np.float64)/agents)


def options():
    return dict(case_id='SYNTHETIC', run_id='test-run', model_version='abm-2022-v1',
                master_seed=42, pmf=dict(zip(('RW','RT','DT','SP','VE','BT'),(.055,.377,.559,.003,.006,0.))),
                source_commit='a'*40, source_files=[dict(path='data/test.json',sha256='b'*64,hash_mode='raw_bytes')])


class Fixture(unittest.TestCase):
    def setUp(self):
        self.base = make_map()
        self.opts = options()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'map.npz'

    def prepare(self, base=None, **kw):
        return storage.prepare_sparse_probability_map(self.base if base is None else base, **(self.opts | kw))

    def save(self, base=None, **kw):
        return storage.save_probability_map(self.path, self.base if base is None else base, **(self.opts | kw))


class TestProbabilityMapValidation(Fixture):
    def test_valid(self):
        storage.validate_probability_map(self.base)

    def test_invalid_scalars(self):
        for kw, error in [(dict(num_agents=0),ValueError),(dict(num_agents=True),TypeError),
                          (dict(num_agents=2**63),ValueError),(dict(ipp=(-1,1)),ValueError),
                          (dict(ipp=(1.,1)),TypeError),(dict(grid_spec=None),TypeError)]:
            with self.subTest(kw=kw), self.assertRaises(error):
                storage.validate_probability_map(replace(self.base, **kw))

    def test_invalid_arrays(self):
        for kw, error in [(dict(counts=self.base.counts.astype(float)),TypeError),
                          (dict(probabilities=self.base.probabilities.astype(np.float32)),TypeError),
                          (dict(counts=self.base.counts[:1]),ValueError),
                          (dict(probabilities=self.base.probabilities.tolist()),TypeError)]:
            with self.subTest(kw=kw.keys()), self.assertRaises(error):
                storage.validate_probability_map(replace(self.base, **kw))

    def test_bad_counts(self):
        for value in (-1,0,5):
            a=self.base.counts.copy(); a[0,1,1]=value
            with self.subTest(value=value), self.assertRaises(ValueError):
                storage.validate_probability_map(replace(self.base,counts=a))

    def test_bad_probabilities(self):
        for value in (np.nan,np.inf,-.1,1.1,.5):
            a=self.base.probabilities.copy(); a[0,1,1]=value
            with self.subTest(value=value), self.assertRaises(ValueError):
                storage.validate_probability_map(replace(self.base,probabilities=a))

    def test_bad_times(self):
        for kw in (dict(requested_hours=()),dict(requested_hours=(0.,0.,3.)),
                   dict(requested_hours=(0.,np.nan,3.)),dict(target_steps=(0,567,1700)),
                   dict(elapsed_seconds=(0.,3600.,10800.))):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                storage.validate_probability_map(replace(self.base,**kw))

    def test_overflow_sum(self):
        a=np.zeros_like(self.base.counts); a[:,1,1]=2**63-1; a[:,0,0]=2**63-1; a[:,0,1]=1
        with self.assertRaises(ValueError):
            storage.validate_probability_map(replace(self.base,num_agents=2**63-1,counts=a))


class TestSparseEncoding(Fixture):
    def test_rectangular_indices(self):
        offsets,indices,counts=storage.encode_sparse_counts(self.base)
        np.testing.assert_array_equal(offsets,[0,1,3,5])
        np.testing.assert_array_equal(indices,[5,5,11,5,11])
        np.testing.assert_array_equal(counts,[4,3,1,3,1])
        for a in (offsets,indices,counts): self.assertFalse(a.flags.writeable)

    def test_single_agent_frame(self):
        s=self.prepare(make_map(hours=(0.,),agents=1))
        self.assertEqual((s.num_frames,s.num_entries),(1,1))
        np.testing.assert_array_equal(s.counts,[1])

    def test_same_step_valid(self):
        s=self.prepare(make_map(hours=(0.,.0001,1.,1.0001)))
        np.testing.assert_array_equal(s.target_steps,[0,0,566,566])

    def test_same_step_inconsistent_rejected_before_write(self):
        b=make_map(hours=(0.,1.,1.0001)); a=b.counts.copy(); a[2]=0; a[2,0,0]=4
        b=replace(b,counts=a,probabilities=a.astype(float)/4)
        with self.assertRaises(ValueError): self.save(b)
        self.assertFalse(self.path.exists())


class TestProbabilityMetadata(Fixture):
    def test_metadata_roundtrip(self):
        s=self.prepare(); self.assertEqual(storage.validate_probability_metadata(s.metadata),self.base.grid_spec)

    def test_invalid_options(self):
        for kw,error in [(dict(case_id=''),ValueError),(dict(run_id=''),ValueError),
                         (dict(model_version=1),TypeError),(dict(master_seed=-1),ValueError),
                         (dict(master_seed=True),TypeError),(dict(master_seed=2**64),ValueError),
                         (dict(source_commit='x'*40),ValueError),(dict(source_files=[]),ValueError),
                         (dict(pmf={'RW':1.}),ValueError)]:
            with self.subTest(kw=kw), self.assertRaises(error): self.prepare(**kw)

    def test_paths(self):
        for path in ('/tmp/a','C:/a','a\\b','../a','a//b','a/./b','a/../b'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.prepare(source_files=[self.opts['source_files'][0]|dict(path=path)])

    def test_source_fields(self):
        e=self.opts['source_files'][0]
        for sources in ([e,e],[e|dict(sha256='x'*64)],[e|dict(hash_mode='unknown')]):
            with self.subTest(sources=sources), self.assertRaises(ValueError): self.prepare(source_files=sources)

    def test_metadata_detached_from_options(self):
        s=self.prepare(); before=copy.deepcopy(s.metadata)
        self.opts['source_files'][0]['path']='other.json'; self.opts['pmf']['RW']=1
        self.assertEqual(s.metadata,before)


class TestSparseProbabilityValidation(Fixture):
    def test_invalid_arrays(self):
        s=self.prepare()
        for name,values in [('frame_offsets',[1,1,3,5]),('frame_offsets',[0,0,3,5]),
                            ('frame_offsets',[0,1,3,4]),('cell_indices',[5,5,5,5,11]),
                            ('cell_indices',[5,11,5,5,11]),('cell_indices',[5,5,12,5,11]),
                            ('counts',[4,0,1,3,1]),('counts',[4,2,1,3,1]),('counts',[4,5,1,3,1])]:
            with self.subTest(name=name,values=values), self.assertRaises(ValueError):
                storage.validate_sparse_probability_map(replace(s,**{name:np.array(values,dtype=np.int64)}))

    def test_invalid_metadata_relationship(self):
        s=self.prepare()
        for kw in (dict(ipp=(0,0)),dict(num_agents=5)):
            with self.subTest(kw=kw), self.assertRaises(ValueError): storage.validate_sparse_probability_map(replace(s,**kw))


class TestProbabilityStorage(Fixture):
    def test_roundtrip(self):
        s=self.save(); r=storage.load_probability_map(self.path,expected_grid=self.base.grid_spec)
        self.assertEqual(s.metadata,r.metadata)
        for name in ('frame_offsets','cell_indices','counts','requested_hours','target_steps','elapsed_seconds'):
            np.testing.assert_array_equal(getattr(s,name),getattr(r,name)); self.assertFalse(getattr(r,name).flags.writeable)
        for i in range(r.num_frames):
            np.testing.assert_array_equal(storage.get_count_frame(r,i),self.base.counts[i])
            np.testing.assert_array_equal(storage.get_probability_frame(r,i),self.base.probabilities[i])

    def test_missing_and_wrong_grid(self):
        with self.assertRaises(FileNotFoundError): storage.load_probability_map(self.path)
        self.save()
        wrong=replace(self.base.grid_spec,grid_id='other')
        with self.assertRaises(ValueError): storage.load_probability_map(self.path,expected_grid=wrong)


class TestCorruptedStorage(Fixture):
    def setUp(self):
        super().setUp(); self.save()
        with np.load(self.path,allow_pickle=False) as data: self.payload={k:data[k] for k in data.files}

    def reject(self,payload,error=ValueError):
        p=self.root/'bad.npz'; np.savez_compressed(p,**payload)
        with self.assertRaises(error): storage.load_probability_map(p)

    def test_keys(self):
        self.reject({k:v for k,v in self.payload.items() if k!='counts'})
        self.reject(self.payload|dict(extra=np.array(1)))

    def test_array_dtype_shape(self):
        self.reject(self.payload|dict(counts=self.payload['counts'].astype(float)),TypeError)
        self.reject(self.payload|dict(cell_indices=self.payload['cell_indices'][None,:]))

    def test_json(self):
        for value in ('{bad','{"x":1,"x":2}','{"x":NaN}','{"x":Infinity}'):
            with self.subTest(value=value): self.reject(self.payload|dict(metadata=np.asarray(value)))

    def test_metadata_fields(self):
        m=json.loads(self.payload['metadata'].item())
        for kw in (dict(schema_version=99),dict(storage_format='dense'),dict(probability_kind='cumulative'),
                   dict(cell_index_order='column-major'),dict(num_agents=0),dict(ipp=dict(x=4,y=1)),
                   dict(time_policy=m['time_policy']|dict(seconds_per_step=1.))):
            with self.subTest(kw=kw): self.reject(self.payload|dict(metadata=np.asarray(json.dumps(m|kw))))

    def test_metadata_array(self):
        self.reject(self.payload|dict(metadata=np.array(['{}'])))
        self.reject(self.payload|dict(metadata=np.asarray(b'{}')))

    def test_invalid_file(self):
        p=self.root/'broken.npz'; p.write_bytes(b'not npz')
        with self.assertRaises((ValueError,OSError)): storage.load_probability_map(p)


class TestFrameQueries(Fixture):
    def test_queries(self):
        s=self.prepare()
        for i,h in enumerate(self.base.requested_hours):
            self.assertEqual(storage.find_frame_index(s,h),i)
            f=storage.get_sparse_frame(s,i)
            self.assertEqual(f.target_step,self.base.target_steps[i]); self.assertEqual(f.elapsed_seconds,self.base.elapsed_seconds[i])
            np.testing.assert_array_equal(f.cell_indices,np.flatnonzero(self.base.counts[i]))
            np.testing.assert_array_equal(f.probabilities,f.counts/self.base.num_agents)
            self.assertAlmostEqual(f.probabilities.sum(),1.)

    def test_invalid_queries(self):
        s=self.prepare()
        for fn in (storage.get_sparse_frame,storage.get_count_frame,storage.get_probability_frame):
            for value,error in ((-1,ValueError),(3,ValueError),(True,TypeError),(1.,TypeError)):
                with self.subTest(fn=fn.__name__,value=value), self.assertRaises(error): fn(s,value)
        for value,error in ((2.,ValueError),(-1.,ValueError),(np.nan,ValueError),(np.inf,ValueError),(True,TypeError),('1',TypeError)):
            with self.subTest(value=value), self.assertRaises(error): storage.find_frame_index(s,value)


class TestSourceIntegrity(Fixture):
    def test_hash_modes_and_missing(self):
        raw=b'a\r\nb\r\n'; (self.root/'raw.py').write_bytes(raw); (self.root/'lf.py').write_bytes(raw)
        sha=lambda b:hashlib.sha256(b).hexdigest()
        entries=[dict(path='raw.py',sha256=sha(raw),hash_mode='raw_bytes'),
                 dict(path='lf.py',sha256=sha(b'a\nb\n'),hash_mode='lf_normalized'),
                 dict(path='missing.py',sha256='0'*64,hash_mode='raw_bytes')]
        before=copy.deepcopy(entries)
        self.assertEqual([r['status'] for r in storage.verify_source_files(entries,project_root=self.root)],['match','match','missing'])
        (self.root/'raw.py').write_bytes(b'changed')
        self.assertEqual(storage.verify_source_files(entries,project_root=self.root)[0]['status'],'mismatch')
        self.assertEqual(entries,before)

    def test_traversal(self):
        with self.assertRaises(ValueError): storage.verify_source_files([dict(path='../outside',sha256='0'*64,hash_mode='raw_bytes')],project_root=self.root)

    def test_symlink_escape(self):
        outside=self.root/'outside'; outside.write_bytes(b'x'); inner=self.root/'inner'; inner.mkdir()
        try: (inner/'link').symlink_to(outside)
        except OSError as exc: self.skipTest(f'Symlink unavailable: {exc}')
        with self.assertRaises(ValueError): storage.verify_source_files([dict(path='link',sha256='0'*64,hash_mode='raw_bytes')],project_root=inner)


class TestTerrainValidation(Fixture):
    def test_valid_terrain(self):
        t=make_terrain(); b=make_map(grid=t.grid_spec,ipp=(50,50)); storage.validate_probability_terrain(self.prepare(b),t)

    def test_wrong_terrain(self):
        with self.assertRaises(ValueError): storage.validate_probability_terrain(self.prepare(),make_terrain())
        with self.assertRaises(TypeError): storage.validate_probability_terrain(self.prepare(),None)

    def test_invalid_ipp(self):
        t=make_terrain()
        for ipp in ((0,0),(60,20)):
            with self.subTest(ipp=ipp), self.assertRaises(ValueError): storage.validate_probability_terrain(self.prepare(make_map(grid=t.grid_spec,ipp=ipp)),t)

    def test_invalid_occupied_cell(self):
        t=make_terrain(); b=make_map(grid=t.grid_spec,ipp=(50,50))
        for x,y in ((0,0),(60,20)):
            a=b.counts.copy(); a[1]=0; a[1,y,x]=4
            with self.subTest(x=x,y=y), self.assertRaises(ValueError): storage.validate_probability_terrain(self.prepare(replace(b,counts=a,probabilities=a.astype(float)/4)),t)


class TestStorageSafety(Fixture):
    def test_no_overwrite(self):
        self.save(); before=self.path.read_bytes()
        with self.assertRaises(FileExistsError): self.save()
        self.assertEqual(self.path.read_bytes(),before)

    def test_write_failure_cleanup(self):
        with patch.object(np,'savez_compressed',side_effect=OSError('forced write failure')):
            with self.assertRaises(OSError): self.save()
        self.assertEqual(list(self.root.iterdir()),[])

    def test_publish_failure_cleanup(self):
        with patch('os.link',side_effect=OSError('forced publication failure')):
            with self.assertRaises(OSError): self.save()
        self.assertEqual(list(self.root.iterdir()),[])

    def test_invalid_extension(self):
        with self.assertRaises(ValueError): storage.save_probability_map(self.root/'bad.json',self.base,**self.opts)
        self.assertEqual(list(self.root.iterdir()),[])


class TestInputImmutability(Fixture):
    def test_arrays_and_file_unchanged(self):
        before=self.base.counts.copy(); probs=self.base.probabilities.copy(); flags=(self.base.counts.flags.writeable,self.base.probabilities.flags.writeable)
        self.save(); raw=self.path.read_bytes(); s=storage.load_probability_map(self.path)
        f=storage.get_sparse_frame(s,1)
        for a in (f.cell_indices,f.counts,f.probabilities,storage.get_count_frame(s,1),storage.get_probability_frame(s,1)):
            self.assertFalse(a.flags.writeable)
        self.assertFalse(np.shares_memory(f.counts,s.counts)); self.assertFalse(np.shares_memory(f.cell_indices,s.cell_indices))
        np.testing.assert_array_equal(self.base.counts,before); np.testing.assert_array_equal(self.base.probabilities,probs)
        self.assertEqual(flags,(self.base.counts.flags.writeable,self.base.probabilities.flags.writeable)); self.assertEqual(self.path.read_bytes(),raw)



class TestAdditionalIntegrity(Fixture):
    def test_zero_step_dense_wrong_cell(self):
        a = self.base.counts.copy()
        a[0] = 0
        a[0, 0, 0] = 4
        with self.assertRaisesRegex(ValueError, 'Zero-step'):
            self.save(replace(self.base, counts=a, probabilities=a.astype(float)/4))
        self.assertFalse(self.path.exists())

    def test_metadata_structure(self):
        m = self.prepare().metadata
        for value, error in [(None, TypeError), ({k:v for k,v in m.items() if k != 'run_id'}, ValueError),
                             (m | {'grid': None}, TypeError), (m | {'ipp': []}, TypeError),
                             (m | {'ipp': {'x':1}}, ValueError), (m | {'time_policy': None}, TypeError),
                             (m | {'time_policy': {}}, ValueError),
                             (m | {'time_policy': m['time_policy'] | {'policy_id':'other'}}, ValueError),
                             (m | {'grid': m['grid'] | {'cell_count':999}}, ValueError)]:
            with self.subTest(value=value), self.assertRaises(error):
                storage.validate_probability_metadata(value)

    def test_sparse_structure(self):
        s = self.prepare()
        for kw, error in [(dict(counts=s.counts.tolist()), TypeError),
                          (dict(grid_spec=replace(s.grid_spec, grid_id='other')), ValueError),
                          (dict(frame_offsets=s.frame_offsets[:-1]), ValueError),
                          (dict(counts=s.counts[:-1]), ValueError),
                          (dict(frame_offsets=np.array([0,-1,3,5],dtype=np.int64)), ValueError),
                          (dict(cell_indices=np.array([0,5,11,5,11],dtype=np.int64)), ValueError)]:
            with self.subTest(kw=kw), self.assertRaises(error):
                storage.validate_sparse_probability_map(replace(s, **kw))
        with self.assertRaises(TypeError):
            storage.validate_sparse_probability_map(None)

    def test_load_wrong_extension(self):
        with self.assertRaisesRegex(ValueError, 'Input path'):
            storage.load_probability_map(self.root/'bad.json')

    def test_truncated_zip(self):
        self.save()
        self.path.write_bytes(self.path.read_bytes()[:40])
        with self.assertRaisesRegex(ValueError, 'Corrupted probability storage'):
            storage.load_probability_map(self.path)

    def test_load_closes_file_on_success_and_constructor_failure(self):
        from zipfile import BadZipFile

        self.save()
        original_load = np.load
        opened = []

        def observe(source, *args, **kwargs):
            opened.append(source)
            self.assertFalse(source.closed)
            return original_load(source, *args, **kwargs)

        with patch.object(storage.np, 'load', side_effect=observe):
            storage.load_probability_map(self.path)
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].closed)

        def fail(source, *args, **kwargs):
            opened.append(source)
            self.assertFalse(source.closed)
            raise BadZipFile('synthetic constructor failure')

        with patch.object(storage.np, 'load', side_effect=fail):
            with self.assertRaisesRegex(ValueError, 'Corrupted probability storage'):
                storage.load_probability_map(self.path)
        self.assertEqual(len(opened), 2)
        self.assertTrue(opened[1].closed)

    def test_source_root_not_directory(self):
        p = self.root/'file'
        p.write_bytes(b'x')
        with self.assertRaises(NotADirectoryError):
            storage.verify_source_files(self.opts['source_files'], project_root=p)

    def test_sparse_frame_entry_count(self):
        s = self.prepare()
        for i, expected in enumerate((1,2,2)):
            self.assertEqual(storage.get_sparse_frame(s,i).num_entries, expected)


if __name__ == '__main__':
    unittest.main()
