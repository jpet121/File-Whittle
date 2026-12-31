"""Run with python -B -m tests.test_rc_cleanup."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import unittest
import sys
import tempfile
import threading
import engine
import file_whittle

class ReleaseChecks(unittest.TestCase):
    def test_source_instructions(self):
        guide = Path('docs/ASSISTANT.md').read_text(encoding='utf-8')
        setup = guide.split('> Open this File Whittle folder')[0]
        for token in ('Rust', 'linker', 'sh scripts/build-native.sh', r'scripts\build-native.cmd'):
            self.assertIn(token, setup)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux hard-link fallback')
    def test_leftover_warning(self):
        stop = threading.Event()
        with tempfile.TemporaryDirectory(dir='.') as temp:
            root = Path(temp).resolve()
            p = root/'sample.csv'
            p.write_bytes(b'id\n1\n2\n')
            job = SimpleNamespace(source=engine.preview(p,stop), dest=root, columns=(0,),
                                  field=0, term='', limit=1, cleanup_warnings=[])
            estimate = engine.scan(job,stop,[0])
            denied = []
            def deny(folder, ignore_errors=False, **kwargs):
                denied.append(folder)
                if not ignore_errors:
                    raise PermissionError('simulated cleanup failure')
            with patch.object(engine, '_publish', engine._link_parts), patch.object(engine.shutil, 'rmtree', deny):
                out = engine.export(job,estimate,stop,[0])
            self.assertEqual(len(denied),1)
            stage, = denied
            self.assertFalse((out/'INCOMPLETE').exists())
            self.assertTrue((out/'part-00001.csv').samefile(stage/'part-00001.csv'))
            self.assertEqual((out/'part-00002.csv').read_bytes(), b'id\r\n2\r\n')
            print('Published with alias, warnings',job.cleanup_warnings,flush=True)
            self.assertEqual(len(job.cleanup_warnings),1)
            self.assertIn(str(stage),job.cleanup_warnings[0])
            self.assertIn('do not edit',job.cleanup_warnings[0].lower())
            window = SimpleNamespace(summary='2 rows', status=SimpleNamespace(set=lambda s: None),job=job)
            with patch.object(file_whittle.messagebox,'showwarning') as warn:
                file_whittle.Window._saved(window,out)
                warn.assert_called_once()
                self.assertIn(str(stage),warn.call_args.args[1])
                self.assertIn(str(out),warn.call_args.args[1])

    @unittest.skipUnless(sys.platform == 'linux', 'Linux hard-link fallback')
    def test_normal_cleanup(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            root = Path(tmp)
            for i in range(2):
                stage = root/'stage'
                stage.mkdir()
                (stage/'part.csv').write_bytes(b'h\r\n')
                result = engine._link_parts(stage, root/str(i))
                self.assertFalse(stage.exists())
                self.assertEqual((result/'part.csv').read_bytes(), b'h\r\n')
                self.assertFalse((result/'INCOMPLETE').exists())

if __name__ == '__main__':
    unittest.main(verbosity=2)
