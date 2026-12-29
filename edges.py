"""Exercise the completed-worker / pending-Tk-callback interval deterministically."""
from pathlib import Path
import tempfile,time
from unittest.mock import patch
import file_whittle as ui

def wait(w):
    end=time.monotonic()+10
    while w.pending:
        assert time.monotonic()<end
        w.root.update()
        time.sleep(.01)

def load(w,p,data):
    p.write_bytes(data)
    with patch.object(ui.filedialog,'askopenfilename',return_value=str(p)):
        w.open()
        wait(w)

def main():
    with tempfile.TemporaryDirectory(dir='.') as tmp,patch.object(ui.messagebox,'showerror') as errors,patch.object(ui.messagebox,'askokcancel',return_value=False) as confirm:
        p=Path(tmp).resolve()/'input.csv'
        for action in ('cancel','close'):
            r=ui.tk.Tk()
            w=ui.Window(r)
            r.update()
            load(w,p,b'a,b\n1,2\n')
            confirm.reset_mock()
            w.go.invoke()
            w.pending.result(timeout=5)
            assert w.cancel.instate(['!disabled'])
            if action=='cancel':w.cancel.invoke()
            else:w.close()
            wait(w)
            assert not confirm.called and w.stop.is_set()
            if action=='close':
                try:alive=r.winfo_exists()
                except ui.tk.TclError:alive=False
                assert not alive
            else:
                assert w.go.instate(['!disabled'])
                w.close()
            print('PASS late',action,'without confirmation')
        r=ui.tk.Tk()
        w=ui.Window(r)
        try:
            for size in [1,512,513,2]:
                load(w,p,((','.join(['same']*size)+'\n')*2).encode())
                assert bool(w.source)==(size<=512)
                if w.source:assert len(w.cols.curselection())==size
                print('PASS columns',size)
            for limit in ['-1','0','1.0','1'*19,'1','9'*18,'１２','']:
                w.limit.delete(0,'end')
                w.limit.insert(0,limit)
                confirm.reset_mock()
                w.go.invoke()
                wait(w)
                assert confirm.called==(limit in ['1','9'*18,'１２',''])
            print('PASS limit validation')
        finally:w.close()

if __name__=='__main__':main()
