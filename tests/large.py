import argparse
from pathlib import Path
import os, tempfile, hashlib, shutil, time, threading
from types import SimpleNamespace as NS
import engine as e
from tests.mem import peak
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
parser=argparse.ArgumentParser()
parser.add_argument('--gib',type=int,choices=(1,2,10,50,100),default=2)
gib=parser.parse_args().gib
if os.name!='nt':
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(192<<20,192<<20))
with tempfile.TemporaryDirectory(dir='.') as t:
    root=Path(t).resolve()
    assert shutil.disk_usage(root).free> (2*gib+4)<<30
    p=root/'big.csv'
    chunk=b''.join(str(i).zfill(6).encode()+b','+bytes([65+i%26])*4088+b'\n' for i in range(256))
    assert len(chunk)==1<<20
    outchunk=chunk.replace(b'\n',b'\r\n')
    want=hashlib.sha256(b'id,text\r\n')
    with p.open('wb') as f:
        f.write(b'id,text\n')
        for i in range(1024*gib):
            f.write(chunk)
            if i<128*gib:want.update(outchunk)
    orig=digest(p)
    start=time.perf_counter()
    stop=threading.Event()
    j=NS(source=e.preview(p,stop),dest=root,columns=(0,1),limit=32768*gib,term='',field=0)
    est=e.scan(j,stop,[0])
    assert est[:5]==(262144*gib,262144*gib,0,0,8)
    result=e.export(j,est,stop,[0])
    elapsed=time.perf_counter()-start
    print('bytes',p.stat().st_size,'estimate',est,'seconds',elapsed,'peak process bytes',peak(),flush=True)
    assert len(list(result.iterdir()))==8
    for i in range(1,9):
        assert digest(result/f'part-{i:05d}.csv')==want.hexdigest()
    assert digest(p)==orig
    print('PASS source and all eight SHA256',orig,want.hexdigest())
