"""Independent source checks. Run with python -B reviewer.py SOURCE."""
import csv
import gzip
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(sys.argv.pop(1)).resolve()))
import engine as e
import file_whittle as ui


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="review-")
        self.root = Path(temp.name).absolute()
        self.addCleanup(lambda: self.assertFalse(self.root.exists()))
        self.addCleanup(temp.cleanup)
        self.stop = threading.Event()

    def job(self, data, name="test.csv", limit=100, term=""):
        p = self.root / name
        p.write_bytes(data)
        return SimpleNamespace(source=e.preview(p, self.stop), dest=self.root,
                               limit=limit, columns=(0,), field=0, term=term)

    def scan(self, job):
        return e.scan(job, self.stop, [0])

    def test_pages(self):
        for count in (99, 100, 101):
            with self.subTest(count=count):
                rows = [str(i) for i in range(1, count+1)]
                data = ("id\n"+"\n".join(rows)+"\n").encode()
                job = self.job(data)
                est = self.scan(job)
                n = 1 if count <= 100 else 2
                self.assertEqual(est[:5], (count, count, 0, 0, n))
                out = e.export(job, est, self.stop, [0])
                self.assertEqual(len(list(out.iterdir())), n)
                for i, part in enumerate(sorted(out.iterdir())):
                    expected = ["id"] + rows[i*100:i*100+100]
                    self.assertEqual(part.read_bytes(), ("\r\n".join(expected)+"\r\n").encode())
                self.assertEqual(job.source.path.read_bytes(), data)

    def test_no_matches(self):
        job = self.job(b"ID\nabc\n", term="ABC")
        est = self.scan(job)
        self.assertEqual(est[:5], (1, 0, 0, 1, 1))
        out = e.export(job, est, self.stop, [0])
        self.assertEqual((out/"part-00001.csv").read_bytes(), b"ID\r\n")

    def test_bounds(self):
        for n in (0, 1):
            for key, data in [
                ("width", b"h,"*(511+n)+b"h\n"),
                ("length", b"h\n"+b"x"*(1048575+n)+b"\n"),
                ("quoted", b'h\n"'+b','*(4096+n)+b'"\n')
            ]:
                with self.subTest(key=key, excess=n):
                    if n:
                        with self.assertRaises(ValueError):
                            self.scan(self.job(data))
                    else:
                        self.assertEqual(self.scan(self.job(data))[0], int(key!="width"))

    def test_late_errors(self):
        base = b"id\n"+b"ok\n"*15000
        for name, data, errors in [
            ("bad.csv.gz", gzip.compress(base)[:-5], (EOFError, OSError, ValueError)),
            ("bad.csv", base+b'"broken', (ValueError, csv.Error)),
            ("encoding.csv", base+b"\xff", (ValueError,))
        ]:
            with self.subTest(name=name):
                job = self.job(data, name)
                with self.assertRaises(errors):
                    self.scan(job)
                self.assertEqual(job.source.path.read_bytes(), data)

    def test_cancel_after_work(self):
        job = self.job(b"id\n"+b"42\n"*1000)
        est = self.scan(job)
        progress = [0]
        stop = threading.Event()
        original = stop.is_set
        def cancelled():
            if progress[0] >= 12:
                stop.set()
            return original()
        with patch.object(stop, "is_set", side_effect=cancelled):
            with self.assertRaises(InterruptedError):
                e.export(job, est, stop, progress)
        self.assertTrue(stop.is_set())
        self.assertEqual(list(self.root.iterdir()), [job.source.path])

    def test_reserve(self):
        job = self.job(b"id\n1\n")
        est = self.scan(job)
        free = 64*1024**2 + est[5] - 1
        with patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=free)):
            with self.assertRaises(OSError):
                e.export(job, est, self.stop, [0])
        self.assertEqual(list(self.root.iterdir()), [job.source.path])

    def test_space_lost(self):
        job = self.job(b"id\n1\n2\n", limit=1)
        est = self.scan(job)
        def disk(path):
            return SimpleNamespace(free=0 if any(p.is_dir() for p in self.root.iterdir()) else 10**10)
        with patch.object(shutil, "disk_usage", side_effect=disk):
            with self.assertRaises(OSError):
                e.export(job, est, self.stop, [0])
        self.assertEqual(list(self.root.iterdir()), [job.source.path])

    def test_mutation(self):
        job = self.job(b"id\n1\n")
        est = self.scan(job)
        job.source.path.write_bytes(b"id\n22\n")
        with self.assertRaises(ValueError):
            e.export(job, est, self.stop, [0])
        self.assertEqual(list(self.root.iterdir()), [job.source.path])
        self.assertEqual(job.source.path.read_bytes(), b"id\n22\n")

    def test_part_cap(self):
        data = b"id\n"+b"1\n"*10000
        self.assertEqual(self.scan(self.job(data, limit=1))[:5], (10000,10000,0,0,10000))
        with self.assertRaises(ValueError):
            self.scan(self.job(data+b"2\n", limit=1))

    def test_gui(self):
        p = self.root / "sample-\u03a9.tsv.gz"
        data = gzip.compress(('\ufeffname\tarea\n"oak\r\nwood"\tWest\nwrong\n'
                              'abc\twest\n\\pine\tNorthWest\n').encode())
        p.write_bytes(data)
        root = ui.tk.Tk()
        app = ui.Window(root)
        self.addCleanup(app.close)
        root.update()
        def wait():
            until = time.monotonic()+30
            while app.cancel.instate(["!disabled"]):
                self.assertLess(time.monotonic(), until)
                root.update()
                time.sleep(.01)
            self.assertFalse(error.called, error.call_args)
        with patch.object(ui.filedialog, "askopenfilename", return_value=str(p)), \
             patch.object(ui.messagebox, "showerror") as error, \
             patch.object(ui.messagebox, "askokcancel", return_value=True) as ask, \
             patch.object(ui.messagebox, "showinfo") as info:
            app.open()
            wait()
            app.cols.selection_clear(1, "end")
            app.field.current(1)
            app.term.insert(0,"West")
            app.limit.insert(0,"1")
            app.go.invoke()
            wait()
            ask.assert_called_once()
            info.assert_called_once()
        out, = (q for q in self.root.iterdir() if q.is_dir())
        self.assertTrue(out.name.startswith("File Whittle-") and "incomplete" not in out.name)
        self.assertEqual({q.name:q.read_bytes() for q in out.iterdir()}, {
            "part-00001.tsv": b'name\r\n"oak\r\nwood"\r\n',
            "part-00002.tsv": b'name\r\n\\pine\r\n',
            "rejected.txt": b"Record\tExpected fields\tFound fields\r\n3\t2\t1\r\n"})
        self.assertEqual(p.read_bytes(), data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
