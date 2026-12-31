import gc
"""Release regression tests. Requires Tk and a display."""
import csv
import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import engine as e
import file_whittle as ui
from tests.edges import load, wait


class Regression(unittest.TestCase):
    def test_cancel_after_destination_check(self):
        job = self.job(b'a\n1\n')
        estimate = e.scan(job, self.stop, [0])
        original = Path.is_symlink

        def cancel(path):
            if path.parent == self.root and path.name.startswith('File Whittle-'):
                self.stop.set()
            return original(path)

        with patch.object(Path, 'is_symlink', cancel), self.assertRaises(e.Cancelled):
            e.export(job, estimate, self.stop, [0])
        self.assertEqual(list(self.root.iterdir()), [self.p])

    def test_stale_preview_before_read(self):
        job = self.job(b'a\n1\n')
        self.p.write_bytes(b'a\n100\n')
        with patch.object(e, 'records') as reader, self.assertRaisesRegex(ValueError, 'Input changed'):
            e.scan(job, self.stop, [0])
        reader.assert_not_called()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.p = self.root / 'records.csv'
        self.stop = threading.Event()

    def job(self, content, columns=(0,)):
        self.p.write_bytes(content)
        return SimpleNamespace(source=e.preview(self.p,self.stop), columns=columns,
                               dest=self.root, field=0, term='', limit=1)

    def export(self, job, progress=None):
        estimate = e.scan(job,self.stop,[0])
        return e.export(job,estimate,self.stop,progress if progress is not None else [0])

    def test_changed_staging(self):
        for mode in ('truncate','replace','delete','extra','reject'):
            with self.subTest(mode=mode):
                original=b'a,b\n1,x\n2,y\nwrong\n3,z\n4,t\n'
                job=self.job(original)
                class Interfere(list):
                    def __setitem__(inner,key,value):
                        if value!=5:return
                        folder,=self.root.glob('File Whittle-incomplete-*')
                        part=folder/'part-00001.csv'
                        if mode=='delete':part.unlink()
                        elif mode=='extra':(folder/'extra').touch()
                        elif mode=='reject':
                            # Rejects are still buffered, so append beyond their expected end.
                            with (folder/'rejected.txt').open('ab') as f:f.write(b'x'*1024)
                        elif mode=='replace':part.write_bytes(part.read_bytes().replace(b'1',b'9'))
                        else:part.write_bytes(b'')
                with self.assertRaises(ValueError):self.export(job,Interfere([0]))
                self.assertEqual(list(self.root.iterdir()),[self.p])
                self.assertEqual(self.p.read_bytes(),original)

    def test_cancel_verification(self):
        job=self.job(b'a\n1\n')
        real=Path.open
        def opening(path,*args,**kwargs):
            if path.name=='part-00001.csv' and args==('rb',):self.stop.set()
            return real(path,*args,**kwargs)
        with patch.object(Path,'open',opening),self.assertRaises(InterruptedError):
            self.export(job)
        self.assertEqual(list(self.root.iterdir()),[self.p])

    def test_record_roundtrip(self):
        for ending in ('\n','\r','\r\n',''):
            for quote in (False,True):
                with self.subTest(ending=ending,quote=quote):
                    field=('"' if quote else 'x')*(1048576-bool(ending))
                    stream=io.StringIO(newline='')
                    csv.writer(stream,lineterminator=ending).writerow([field])
                    folder=self.export(self.job(('h\n'+stream.getvalue()).encode()))
                    src=e.preview(folder/'part-00001.csv',self.stop)
                    self.assertTrue(list(e.records(src,self.stop))==[['h'],[field]])
        for ending in (b'\n',b'\r\n',b'\r'):
            with self.assertRaises(ValueError):self.job(b'h\n'+b'x'*1048576+ending)

    def test_literal_bom_and_real_signature(self):
        for ext,sep in [('csv',','),('tsv','\t')]:
            self.p=self.root/('test.'+ext)
            data=('a'+sep+'\ufeffname\n1'+sep+'2\n3'+sep+'4\n').encode('utf-8-sig')
            job=self.job(data,(1,))
            self.assertEqual(job.source.header,['a','\ufeffname'])
            parts=sorted(self.export(job).iterdir())
            self.assertEqual(len(parts),2)
            for part in parts:
                self.assertEqual(e.preview(part,self.stop).header,['\ufeffname'])

    def test_cancel_and_close(self):
        for late in (False, True):
            for close in (False, True):
                with self.subTest(late=late,close=close),patch.object(ui.messagebox,'showerror'),patch.object(ui.messagebox,'askokcancel',return_value=False) as confirm:
                    root=ui.tk.Tk()
                    app=ui.Window(root)
                    load(app,self.p,b'a\n1\n')
                    def blocked(job,stop,progress):
                        if late:return e.scan(job,stop,progress)
                        assert stop.wait(5)
                        raise InterruptedError('Cancelled')
                    with patch.object(ui,'scan',blocked):
                        app.go.invoke()
                        if late:app.pending.result(timeout=5)
                        if close:app.close()
                        else:app.cancel.invoke()
                        wait(app)
                    if not close:app.close()
                    confirm.assert_not_called()
                    try:alive=root.winfo_exists()
                    except ui.tk.TclError:alive=False
                    self.assertFalse(alive)
                    del app, root
                    gc.collect()  # Release Tk references on the test GUI thread.

    def test_already_published(self):
        root=ui.tk.Tk()
        app=ui.Window(root)
        load(app,self.p,b'a\n1\n')
        app.summary='1 row'
        job=self.job(b'a\n1\n')
        with patch.object(ui.messagebox,'showinfo') as info:
            app._submit('Exporting',app._saved,e.export,job,e.scan(job,self.stop,[0]))
            dest=app.pending.result(timeout=5)
            app.close()
            wait(app)
            info.assert_called_once()
            self.assertIn(str(dest),info.call_args.args[1])
            self.assertEqual((dest/'part-00001.csv').read_bytes(),b'a\r\n1\r\n')

if __name__=='__main__':unittest.main(verbosity=2)
