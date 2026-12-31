"""Exercise block boundaries and error propagation in the parallel paths."""
from pathlib import Path
import hashlib
import tempfile
from threading import Event, current_thread, main_thread
from types import SimpleNamespace
from unittest.mock import patch

import engine
from tests import reference_engine


def outputs(module, job):
    estimate = module.scan(job, Event(), [0])
    folder = module.export(job, estimate, Event(), [0])
    return estimate, {p.name: p.read_bytes() for p in folder.iterdir()}


with tempfile.TemporaryDirectory(dir='.') as tmp:
    root = Path(tmp)
    p = root / 'data.tsv'
    for data in [b'bad\n'*3500, (b'a\tx\nbad\n'*32 + b'n\ty\n'*67 + b'bad\n'*1100)*4,
                 b'a\tx\n'*3 + b'bad\n'*1025 + b'a\tx\nbad\n', b'a\tx\nbad\n' * 33]:
        p.write_bytes(b'name\tgroup\r\n' + data)
        j = SimpleNamespace(source=engine.preview(p,Event()), columns=(0,), field=1,
                            term='x', limit=3, dest=root)
        assert outputs(engine,j) == outputs(reference_engine,j)
    print('PASS leading, trailing, interleaved and all rejected TSV rows across splits')
    p.write_bytes(b'id\n' + b'1234567890\n'*1000000)
    j = SimpleNamespace(source=engine.preview(p,Event()), columns=(0,), field=0,
                        term='', limit=1000000, dest=root)
    expected = engine.scan(j, Event(), [0])
    class Broken:
        def update(self, payload):
            if current_thread() != main_thread():
                raise OSError('digest fault')
    before = set(root.iterdir())
    original = engine.OrderedDigest.__init__
    def fault(self):
        original(self)
        self.hash = Broken()
    with patch.object(engine.OrderedDigest, '__init__', fault):
        try:
            engine.export(j, expected, Event(), [0])
        except OSError as exc:
            assert str(exc) == 'digest fault'
        else:
            raise AssertionError('digest failure ignored')
    assert set(root.iterdir()) == before
    print('PASS digest worker failure cleans staging')
    batch = engine.Batch(root, Event(), ',')
    batch.size = 32 << 20
    for f in root.iterdir():
        if f.is_file():
            batch.expected[f] = [f.stat().st_size, hashlib.sha256(f.read_bytes())]
    def fail(batch, entries):
        if current_thread() != main_thread():
            raise ValueError('verification fault')
    with patch.object(engine, '_snapshot', return_value=batch.expected), patch.object(engine, '_verify_files', fail):
        batch.expected[root/'second'] = (0,None)
        try:
            engine._verify(batch)
        except ValueError as exc:
            assert str(exc) == 'verification fault'
        else:
            raise AssertionError('verification failure ignored')
    print('PASS verification worker failure propagated')
