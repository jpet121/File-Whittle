from pathlib import Path
import gzip,signal,resource,threading,tempfile,hashlib
from types import SimpleNamespace
import engine as e
resource.setrlimit(resource.RLIMIT_AS,(96<<20,96<<20))
with tempfile.TemporaryDirectory(dir='.') as t:
    d=Path(t).resolve()
    stop=threading.Event()
    p=d/'oversized.csv.gz'
    with gzip.open(p,'wb') as f:
        f.write(b'h\n"')
        for _ in range(64):f.write(b'Z'*1048576)
        f.write(b'"\n')
    try:e.preview(p,stop)
    except ValueError as exc:print('PASS oversized gzip',p.stat().st_size,exc)
    else:raise AssertionError
    p=d/'roll.csv'
    p.write_bytes(b'h\n'+b'0123456789\n'*150000)
    source=hashlib.sha256(p.read_bytes()).hexdigest()
    j=SimpleNamespace(source=e.preview(p,stop),columns=(0,),term='',limit=1000000,dest=d)
    a=e.scan(j,stop,[0])
    old=resource.getrlimit(resource.RLIMIT_FSIZE)
    signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE,(400000,old[1]))
    try:e.export(j,a,stop,[0])
    except OSError as exc:
        assert exc.errno==27
        print('PASS real OS file-size failure',exc)
    else:raise AssertionError
    finally:resource.setrlimit(resource.RLIMIT_FSIZE,old)
    assert not list(d.glob('File Whittle*'))
    out=e.export(j,a,stop,[0])
    assert (out/'part-00001.csv').read_bytes()==b'h\r\n'+b'0123456789\r\n'*150000
    assert source==hashlib.sha256(p.read_bytes()).hexdigest()
    print('PASS cleanup, input digest and retry')
