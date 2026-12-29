import sys,time,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import file_whittle as ui
r=ui.tk.Tk()
w=ui.Window(r)
r.update()
def wait():
    until=time.monotonic()+8
    while w.cancel.instate(['!disabled']):
        r.update()
        assert time.monotonic()<until
        time.sleep(.01)
try:
    with tempfile.TemporaryDirectory(dir='.') as td,patch.object(ui.messagebox,'showerror') as err:
        path=Path(td).resolve()/'bad.csv'
        path.write_bytes(b'a\n"bad')
        with patch.object(ui.filedialog,'askopenfilename',return_value=str(path)):
            w.open()
            wait()
            assert err.called and w.go.instate(['disabled'])
            print('Invalid preview:',w.caption.cget('text') if hasattr(w,'caption') else w.title.get())
            path.write_bytes(b'a\ngood\n')
            w.open()
            wait()
            assert w.go.instate(['!disabled'])
            print('PASS reopen')
        def blocked(job,stop,progress):
            stop.wait(3)
            raise InterruptedError()
        with patch.object(ui,'scan',side_effect=blocked):
            w.go.invoke()
            locked=w.go.instate(['disabled']) and w.term.instate(['disabled']) and str(w.cols['state'])=='disabled'
            print('Controls locked during scan:',locked)
            w.cancel.invoke()
            wait()
            assert w.go.instate(['!disabled'])
            print('PASS cancellation recovery')
finally:
    w.close()
