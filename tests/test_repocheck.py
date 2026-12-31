import csv
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import engine
import file_whittle as ui


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'input.csv'
        self.headers = ['x' * 64 + suffix for suffix in ('Oak', 'Maple')]
        self.path.write_text(','.join(self.headers) + '\n' + 'same,same\n' * 20 +
                             'keep,West\nWest,East\n', encoding='utf8')
        self.stop = Event()
        self.src = engine.preview(self.path, self.stop)
        self.job = SimpleNamespace(source=self.src, columns=(0,), field=1,
                                   term='West', limit=1, dest=self.root)

    def publish(self):
        estimate = engine.scan(self.job, self.stop, [0])
        return engine.export(self.job, estimate, self.stop, [0])

    def test_control(self):
        for _ in range(2):
            with (self.publish() / 'part-00001.csv').open(newline='') as stream:
                self.assertEqual(list(csv.reader(stream)), [[self.headers[0]], ['keep']])

    def test_collision(self):
        owner, name = (engine, '_publish') if hasattr(engine, '_publish') else (Path, 'rename')
        original = getattr(owner, name)
        def collide(stage, output):
            output.mkdir(mode=0o750)
            self.destination = output
            self.before = output.stat()
            return original(stage, output)
        with patch.object(owner, name, collide), self.assertRaises(FileExistsError):
            self.publish()
        after = self.destination.stat()
        self.assertEqual((after.st_ino, after.st_mode), (self.before.st_ino, self.before.st_mode))
        self.assertFalse(list(self.destination.iterdir()))
        self.assertFalse(list(self.root.glob('File Whittle-incomplete-*')))
        self.test_control()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux filesystem fallback')
    def test_link_fallback(self):
        with patch.object(engine, '_publish', engine._link_parts):
            self.test_collision()
            original = Path.hardlink_to
            def fail_second(target, part):
                if len(list(target.parent.glob('part-*'))):
                    raise OSError('simulated failure')
                original(target, part)
            self.job.term = ''
            existing = set(self.root.iterdir())
            with patch.object(Path, 'hardlink_to', fail_second), self.assertRaises(OSError):
                self.publish()
            self.assertEqual(set(self.root.iterdir()), existing)

    def test_headers(self):
        root = ui.tk.Tk()
        app = ui.Window(root)
        self.addCleanup(app.close)
        app._show(self.src)
        root.update()
        self.assertEqual(self.src.sample, [['same', 'same']] * 20)
        for widget, event in [(app.cols, '<<ListboxSelect>>'), (app.field, '<<ComboboxSelected>>')]:
            for i in (1, 0, 1):
                if widget == app.cols:
                    widget.activate(i)
                else:
                    widget.current(i)
                widget.event_generate(event)
                root.update()
                expected = f'{i+1}  {self.headers[i]}'
                self.assertIn(expected, [app.cols.get(i), app.field.get(),
                              app.table.heading(i)['text'],
                              app.header_text.get() if hasattr(app, 'header_text') else ''])
        app.cols.selection_clear(1)
        app.term.insert(0, 'West')
        with patch.object(app, '_submit'):
            app.prepare()
        self.assertEqual((app.job.columns, app.job.field), ((0,), 1))
        self.job = app.job
        self.test_control()
