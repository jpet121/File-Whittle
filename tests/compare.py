from pathlib import Path
from types import SimpleNamespace as NS
from threading import Event
import os,sys,subprocess,tempfile,shutil,gzip,csv,time,json
from unittest.mock import patch
if __package__:
    from . import verify
else:
    import verify

cases=['empty','quotes','utf8','gzip','width','limit','separators','changed','abort','space','no-match','multiline','parts','exact','512','preview','mismatch']
tasks=['plain','compressed','split','rejects']
counts=[99,100,101,102,201]
def contract(n):
    return dict(tests={k:'pass' for k in cases+tasks+list(map(str,counts))},
                records=dict(read=n,refused={'57':'missing price'},written=n-1),
                output=[[i,i*10] for i in range(1,n+1) if i!=57])

def controls():
    import copy
    x=contract(102)
    verify.verify(x,x)
    for what in ['cut','duplicate','skip','missing']:
        y=copy.deepcopy(x)
        if what=='cut': y['output'].pop()
        if what=='duplicate': y['output'][-1]=y['output'][-2]
        if what=='skip': y['tests']['empty']='skip'
        if what=='missing': del y['tests']['empty']
        try: verify.verify(x,y)
        except ValueError as e: print('Rejected',what,e)
        else: raise AssertionError(what)

def fails(kind,fn,*args):
    try: fn(*args)
    except kind: return
    raise AssertionError('Expected '+str(kind))

def exercise(root):
    stop=Event()
    p=root/'Ω.csv'
    def job(data):
        p.write_bytes(data)
        src=e.preview(p,stop)
        return NS(source=src,columns=tuple(range(len(src.header))),field=0,term='',limit=100,dest=root)
    def run(j):
        a=e.scan(j,stop,[0])
        d=e.export(j,a,stop,[0])
        assert sum(f.stat().st_size for f in d.iterdir())==a[5]
        return a,d
    passed={}
    for key in cases:
        if key in ('empty','quotes','utf8','width','limit','separators'):
            data={'empty':b'','quotes':b'h\n"x','utf8':b'h\n\xff','width':b','*512,
                  'limit':b'h\n'+b'x'*1048576+b'\n','separators':b'h\n"'+b','*4097+b'"'}[key]
            fails(csv.Error if key=='quotes' else ValueError,job,data)
        elif key=='gzip':
            f=root/'bad.csv.gz'
            f.write_bytes(gzip.compress(b'a\nb\n')[:-6])
            fails(EOFError,e.preview,f,stop)
        elif key=='parts':
            j=job(b'h\n'+b'x\n'*10001)
            j.limit=1
            fails(ValueError,e.scan,j,stop,[0])
        elif key=='exact': assert run(job(b'h\n'+b'x'*1048575+b'\n'))[0][1]==1
        elif key=='512': assert len(job(b','*511+b'\n').columns)==512
        elif key=='preview':
            sample=job(b'h\n'+(b'a'*101+b'\n')*21).source.sample
            assert sample==[['a'*100]]*20
        elif key=='no-match':
            j=job(b'h\nx\n')
            j.term='X'
            a,d=run(j)
            assert a[:5]==(1,0,0,1,1) and (d/'part-00001.csv').read_bytes()==b'h\r\n'
        elif key=='multiline':
            data='h\r\n"Ω\\a,\nnext"\r\n'.encode()
            assert (run(job(b'\xef\xbb\xbf'+data))[1]/'part-00001.csv').read_bytes()==data
        else:
            j=job(b'h\nx\n')
            est=e.scan(j,stop,[0])
            before=set(root.iterdir())
            if key=='changed':
                p.write_bytes(b'h\nyy\n')
                fails(ValueError,e.export,j,est,stop,[0])
            if key=='abort':
                with patch.object(e,'scan',side_effect=InterruptedError):
                    fails(InterruptedError,e.export,j,est,stop,[0])
            if key=='space':
                with patch('shutil.disk_usage',return_value=NS(free=100)):
                    fails(OSError,e.export,j,est,stop,[0])
            if key=='mismatch': fails(ValueError,e.export,j,est[:-1]+('wrong',),stop,[0])
            assert before==set(root.iterdir())
        passed[key]='pass'
    for name in tasks:
        timed(root,name,True)
        passed[name]='pass'
    for n in counts:
        j=job(('id,price\n'+''.join('57\n' if i==57 else f'{i},{i*10}\n' for i in range(1,n+1))).encode())
        a,d=run(j)
        assert (d/'rejected.txt').read_bytes()==b'Record,Expected fields,Found fields\r\n58,2,1\r\n'
        assert a[:5]==(n,n-1,1,0,(n+98)//100)
        rows=[]
        for f in sorted(d.glob('*.csv')):
            lines=f.read_text().splitlines()
            assert lines[0]=='id,price' and len(lines)<=101
            rows.extend([int(v) for v in line.split(',')] for line in lines[1:])
        assert rows==contract(n)['output']
        passed[str(n)]='pass'
        if n==101: observed=dict(records=dict(read=a[0],written=a[1],refused={'57':'missing price'}),output=rows)
    observed['tests']=passed
    Path(sys.argv[1]+'.json').write_text(json.dumps(observed))
    print(sys.argv[1],verify.verify(contract(101),observed),list(passed))

def timed(root,name,check=False):
    compressed=name=='compressed'
    split=name=='split'
    sep='\t' if compressed else ','
    ext='tsv' if compressed else 'csv'
    p=root/('items.'+ext+('.gz' if compressed else ''))
    size=100000
    body=('id,name,tag\n'+''.join(f'{i},oakΩ{i},{"A" if i%3 else "B"}\n' for i in range(size))).replace(',',sep).encode()
    if name=='rejects':
        body=('id,name,tag\n'+''.join(f'{i}\n' if i%4==0 else f'{i},oak,A\n' for i in range(size))).encode()
    p.write_bytes(gzip.compress(body,compresslevel=1,mtime=0) if compressed else body)
    del body
    stop=Event()
    start=time.perf_counter()
    src=e.preview(p,stop)
    j=NS(source=src,dest=root,columns=(0,1) if compressed else (0,1,2),field=2,term='A' if compressed else '',limit=5000 if split else size)
    a=e.scan(j,stop,[0])
    out=e.export(j,a,stop,[0])
    elapsed=time.perf_counter()-start
    if check and name=='rejects':
        assert a[:5]==(100000,75000,25000,0,1)
        assert len(list(out.iterdir()))==2
        assert (out/'rejected.txt').read_bytes()==('Record,Expected fields,Found fields\r\n'+''.join(f'{i+2},3,1\r\n' for i in range(0,size,4))).encode()
        assert (out/'part-00001.csv').read_bytes()==('id,name,tag\r\n'+''.join(f'{i},oak,A\r\n' for i in range(size) if i%4)).encode()
    elif check:
        assert a[:5]==(size,66666 if compressed else size,0,33334 if compressed else 0,20 if split else 1)
        assert len(list(out.iterdir()))==a[4]
        for k in range(a[4]):
            expected=('id,name' if compressed else 'id,name,tag')+'\r\n'
            expected+=''.join(f'{i},oakΩ{i}'+('' if compressed else ',A' if i%3 else ',B')+'\r\n' for i in range(k*j.limit,(k+1)*j.limit) if not compressed or i%3)
            assert (out/f'part-{k+1:05}.{ext}').read_bytes()==expected.replace(',',sep).encode()
    shutil.rmtree(out)
    return elapsed

def peak():
    if os.name!='nt':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    import ctypes as c
    mem=(c.c_size_t*9)()
    assert c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(mem),c.sizeof(mem))
    return mem[1]

if len(sys.argv)>1:
    sys.path.insert(0,sys.argv[1])
    import engine as e
    with tempfile.TemporaryDirectory(dir='.') as t:
        if len(sys.argv)==2: exercise(Path(t))
        else:
            sec=timed(Path(t),sys.argv[2])
            print(json.dumps([sec,peak()]))
else:
    controls()
    builds=['candidate','original']
    Path('contract.json').write_text(json.dumps(contract(101)))
    for build in builds:
        subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('compare.py')),build],check=True)
        subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('verify.py')),'contract.json',build+'.json'],check=True)
    for name in tasks:
        for i in range(6):
            for build in builds[::1 if i%2==0 else -1]:
                sample=json.loads(subprocess.check_output([sys.executable,'-B',str(Path(__file__).with_name('compare.py')),build,name]))
                print('trial',name,build,*sample,flush=True)
