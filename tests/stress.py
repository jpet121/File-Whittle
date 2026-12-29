import csv,gzip,threading,tempfile,os,sys,subprocess,unittest,random,io,time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
if sys.argv[1:] == ["child"]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine as e

def make(p,limit=10000,cols=(0,)):
    return NS(source=e.preview(p,threading.Event()),dest=p.parent,columns=cols,term='',field=0,limit=limit)
def estimate(j):return e.scan(j,threading.Event(),[0])
def publish(j):return e.export(j,estimate(j),threading.Event(),[0])

if sys.argv[1:] == ['child']:
    job=make(Path('data.csv'),1)
    class Pause(list):
        def __setitem__(self,key,value):
            if value==4:
                Path('paused').touch()
                time.sleep(60)
    e.export(job,estimate(job),threading.Event(),Pause([0]))
    sys.exit(2)

class Stress(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir='.')
        self.root=Path(tmp.name).resolve()
        self.addCleanup(tmp.cleanup)
        self.p=self.root/'data.csv'
        self.p.write_bytes(b'a,b\n1,x\n2,y\n3,z\n4,t\n')
    def test_roundtrip_limit(self):
        self.p.write_bytes(b'h\n'+b'A'*1048575+b'\n')
        out=publish(make(self.p))/'part-00001.csv'
        print('boundary in/out',self.p.stat().st_size,out.stat().st_size)
        self.assertEqual(estimate(make(out))[1],1)
    def test_roundtrip_small(self):
        self.p.write_bytes(b'h\n'+b'A'*1048574+b'\n')
        self.assertEqual(estimate(make(publish(make(self.p))/'part-00001.csv'))[1],1)
    def test_bom_header(self):
        self.p.write_bytes('a,\ufeffcode\n1,2\n'.encode())
        j=make(self.p,cols=(1,))
        out=publish(j)/'part-00001.csv'
        self.assertEqual(make(out).source.header,[j.source.header[1]])
    def test_stage_damage(self):
        j=make(self.p,1)
        class Corrupt(list):
            def __setitem__(_,k,v):
                if v==3:
                    part,=self.root.glob('File Whittle-incomplete-*/part-00001.csv')
                    print('closed first part',part.read_bytes())
                    part.write_bytes(b'')
        try: out=e.export(j,estimate(j),threading.Event(),Corrupt([0]))
        except (ValueError,OSError): return
        self.assertEqual((out/'part-00001.csv').read_bytes(),b'a\r\n1\r\n','Published damaged output')
    def test_real_kill(self):
        original=self.p.read_bytes()
        proc=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'child'],cwd=self.root)
        try:
            deadline=time.monotonic()+10
            while not (self.root/'paused').exists():
                assert proc.poll() is None and time.monotonic()<deadline
                time.sleep(.02)
        finally:
            if proc.poll() is None:proc.kill()
            proc.wait(timeout=5)
        dirs=[f for f in self.root.iterdir() if f.is_dir()]
        assert len(dirs)==1 and dirs[0].name.startswith('File Whittle-incomplete-')
        print('kill residue',len(list(dirs[0].iterdir())),'files, incomplete folder only')
        assert (publish(make(self.p))/'part-00001.csv').read_bytes()==b'a\r\n1\r\n2\r\n3\r\n4\r\n'
        assert self.p.read_bytes()==original
    def test_wrong_format(self):
        self.p.write_bytes(b'PK\x03\x04\x00\x00\nhello\n')
        try: make(self.p)
        except (ValueError,csv.Error):return
        print('OBSERVATION UTF-8 binary-like header accepted')
    def test_10000_files(self):
        self.p.write_bytes(b'id\n'+b''.join(b'%d\n'%i for i in range(10000)))
        out=publish(make(self.p,1))
        assert len(list(out.iterdir()))==10000
        for i,f in enumerate(sorted(out.iterdir())):
            assert f.read_bytes()==b'id\r\n%d\r\n'%i
    def test_simultaneous(self):
        from concurrent.futures import ThreadPoolExecutor
        j=make(self.p,1)
        with ThreadPoolExecutor(4) as pool:
            outputs=list(pool.map(publish,[j]*12))
        assert len(set(outputs))==12
        for d in outputs:
            assert [f.read_bytes() for f in sorted(d.iterdir())]==[b'a\r\n%d\r\n'%i for i in range(1,5)]
    def test_enospc(self):
        j=make(self.p,1)
        a=estimate(j)
        fn=Path.open
        def fail(p,*args,**kw):
            if p.name=='part-00003.csv':raise OSError(28,'simulated volume full')
            return fn(p,*args,**kw)
        with patch.object(Path,'open',fail),self.assertRaises(OSError):
            e.export(j,a,threading.Event(),[0])
        assert list(self.root.iterdir())==[self.p]
    def test_rename_denied(self):
        j=make(self.p)
        with patch.object(Path,'rename',side_effect=PermissionError),self.assertRaises(PermissionError):
            publish(j)
        assert list(self.root.iterdir())==[self.p]
    def test_fuzz(self):
        rng=random.Random(7401)
        for i in range(64):
            sep='\t' if i%2 else ','
            p=self.root/('items'+('.tsv' if i%2 else '.csv')+('.gz' if i%4<2 else ''))
            buf=io.StringIO(newline='')
            w=csv.writer(buf,delimiter=sep)
            w.writerow(['A','B','A'])
            keep=[['A','A']]
            for k in range(200):
                row=[''.join(rng.choices('a,b\\Ω\t\r\n"= +漢🦉',k=rng.randrange(24))) for _ in range(3)]
                w.writerow(row)
                if 'a' in row[1]:keep.append([row[2],row[0]])
            data=buf.getvalue().encode('utf-8-sig')
            p.write_bytes(gzip.compress(data) if p.suffix=='.gz' else data)
            j=make(p,13,(2,0));j.term='a';j.field=1
            out=publish(j)
            actual=[keep[0]]
            for f in sorted(out.iterdir()):
                with f.open(encoding='utf8',newline='') as src:
                    rows=list(csv.reader(src,delimiter=sep))
                    assert rows[0]==keep[0] and len(rows)<=14
                    actual.extend(rows[1:])
            self.assertEqual(actual,keep)
    def test_changed_same_size(self):
        j=make(self.p)
        a=estimate(j)
        stamp=self.p.stat()
        self.p.write_bytes(self.p.read_bytes().replace(b'1,x',b'9,x'))
        os.utime(self.p,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        with self.assertRaises(ValueError):e.export(j,a,threading.Event(),[0])
    def test_late_cancellation(self):
        self.p.write_bytes(b'h\n'+b'Q'*400000+b'\nend\n')
        stop=threading.Event()
        j=make(self.p)
        class Cancel(list):
            def __setitem__(self,k,v):
                if v==2:stop.set()
        with self.assertRaises(InterruptedError):e.export(j,estimate(j),stop,Cancel([0]))
        assert list(self.root.iterdir())==[self.p]
if __name__=='__main__':unittest.main(verbosity=2)
