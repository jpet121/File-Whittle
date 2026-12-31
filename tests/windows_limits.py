"""Windows resource tests. Run in a dedicated test process only."""
import ctypes as c
import gzip
import hashlib
import msvcrt
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import engine as e

def limit_process():
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION on Windows x64.
    class Limits(c.Structure):
        _fields_ = [('times',c.c_longlong*2), ('flags',c.c_uint32),
                    ('min',c.c_size_t), ('max',c.c_size_t), ('active',c.c_uint32),
                    ('affinity',c.c_size_t), ('priority',c.c_uint32), ('scheduling',c.c_uint32),
                    ('io',c.c_uint64*6), ('process_limit',c.c_size_t),
                    ('job_limit',c.c_size_t), ('peak_process',c.c_size_t), ('peak_job',c.c_size_t)]
    assert c.sizeof(Limits)==144
    k=c.WinDLL('kernel32',use_last_error=True)
    k.CreateJobObjectW.restype=c.c_void_p
    handle=c.c_void_p(k.CreateJobObjectW(None,None))
    limits=Limits()
    limits.flags=0x100
    limits.process_limit=96<<20
    if not k.SetInformationJobObject(handle,9,c.byref(limits),c.sizeof(limits)):
        raise c.WinError(c.get_last_error())
    if not k.AssignProcessToJobObject(handle,c.c_void_p(-1)):
        raise c.WinError(c.get_last_error())
    return handle

job_handle=limit_process()
print('Private process commit limit 96 MiB')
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
    # The header can remain in Python's buffer after Batch.flush. Hold the
    # lock across the native payload and the actual write to the OS.
    actual = e.Batch.write
    attempts = []
    def locked(batch, payload, rejected=False):
        if not batch.part or rejected or len(payload) < 1024:
            return actual(batch, payload, rejected)
        with open(batch.part.name, 'r+b') as other:
            msvcrt.locking(other.fileno(), msvcrt.LK_NBLCK, 1024)
            attempts.append(len(payload))
            print('Locked first 1024 bytes during payload of', len(payload), 'bytes')
            try:
                actual(batch, payload, rejected)
                batch.part.flush()
            finally:
                msvcrt.locking(other.fileno(), msvcrt.LK_UNLCK, 1024)
    with patch.object(e.Batch, 'write', locked):
        try:e.export(j,a,stop,[0])
        except OSError as exc:print('PASS Windows write refused',exc)
        else:raise AssertionError
    assert attempts
    assert not list(d.glob('File Whittle*'))
    out=e.export(j,a,stop,[0])
    assert (out/'part-00001.csv').read_bytes()==b'h\r\n'+b'0123456789\r\n'*150000
    assert source==hashlib.sha256(p.read_bytes()).hexdigest()
    print('PASS cleanup, input digest and retry')
