"""Compare complete estimates, every output byte, and late parse failures."""
import csv
import gzip
import io
import random
import shutil
import tempfile
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import engine
from tests import reference_engine

rng = random.Random(4287)
stop = Event()


def process(module, job):
    try:
        stats = module.scan(job, stop, [0])
    except (csv.Error, ValueError) as exc:
        return type(exc)
    folder = module.export(job, stats, stop, [0])
    files = {p.name: p.read_bytes() for p in folder.iterdir()}
    shutil.rmtree(folder)
    return stats, files


def compare(p, data, cols, field, term, limit):
    p.write_bytes(gzip.compress(data) if p.suffix == '.gz' else data)
    before = p.read_bytes()
    job = SimpleNamespace(source=engine.preview(p, stop), dest=p.parent, columns=cols,
                          field=field, term=term, limit=limit)
    expected = process(reference_engine, job)
    actual = process(engine, job)
    assert actual == expected, (p, cols, field, term, limit, data[-80:])
    assert before == p.read_bytes()


with tempfile.TemporaryDirectory(dir='.') as tmp:
    root = Path(tmp)
    for i in range(120):
        sep = ',\t'[i % 2]
        name = ('a.csv' if sep == ',' else 'a.tsv') + ('.gz' if i % 4 >= 2 else '')
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, delimiter=sep)
        writer.writerow(['a', 'a', '\ufeffid'])
        for j in range(42):
            writer.writerow(rng.choices(['', 'x', '"', '€🌻', '\0', 'x"y', 'a\r\nb',
                                         'a,b', 'a\tb', 'a\rb', '\n'], k=rng.choice([1,3,3,3,4])))
        compare(root/name, stream.getvalue().encode(), rng.sample(range(3), rng.randint(1,3)),
                rng.randrange(3), rng.choice(['', 'x', '🌻', '\0']), rng.choice([1,3,15,100]))
    for n in range(65530, 65539):
        for tail in [b'\r\nx,y', b'""z",y\n', b'"q",y\n', b'\nxy",y\r']:
            data = b'a,b\n' + b'x,y\n'*21 + b'"' + b'w'*(n-85) + tail
            compare(root/'edge.csv', data, [1,0], 0, '', 7)
    print('PASS 120 mixed exports and 36 chunk boundary cases')
