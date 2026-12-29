import csv
import gzip
import hashlib
import shutil
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from engine import export, preview, scan, records


def integration(root):
    stop = threading.Event()
    path = root / "inventory.tsv.gz"
    text = 'id\tname\tgroup\r\n1\t"oak\nwood"\tA\r\n2\tmaple\tB\r\nbroken\r\n3\tpine\tA\r\n'
    path.write_bytes(gzip.compress(text.encode()))
    original = hashlib.sha256(path.read_bytes()).digest()
    source = preview(path, stop)
    assert source.sample[0][1] == "oak\nwood"
    job = SimpleNamespace(source=source, dest=root, columns=(1,), limit=1, term="A", field=2)
    estimate = scan(job, stop, [0])
    assert estimate[:5] == (4, 2, 1, 1, 2)
    result = export(job, estimate, stop, [0])
    parts = sorted(result.glob("*.tsv"))
    assert len(parts) == 2
    for part, value in zip(parts, ["oak\nwood", "pine"]):
        with part.open(newline="") as data:
            assert list(csv.reader(data, delimiter="\t")) == [["name"], [value]]
    assert (result / "rejected.txt").read_text().endswith("4\t3\t1\n")
    assert sum(f.stat().st_size for f in result.iterdir()) == estimate[5]
    with patch("engine.shutil.disk_usage", return_value=SimpleNamespace(free=1)):
        try:
            export(job, estimate, stop, [0])
        except OSError:
            pass
        else:
            raise AssertionError("Low space accepted")
    stop.set()
    try:
        export(job, estimate, stop, [0])
    except InterruptedError:
        pass
    else:
        raise AssertionError("Cancellation ignored")
    assert hashlib.sha256(path.read_bytes()).digest() == original
    assert set(root.iterdir()) == {result, path}


if __name__ == "__main__":
    drive = Path("/mnt/shared")
    if not drive.is_mount() or not 990e9 < shutil.disk_usage(drive).total < 1010e9:
        raise RuntimeError("Mount the 1 TB share first.")
    with tempfile.TemporaryDirectory(dir=drive, prefix="filewhittle-test-") as temp:
        folder = Path(temp)
        integration(folder)
        plain = folder / "plain.csv"
        plain.write_bytes(b"id,name\n1,oak\n")
        source = preview(plain, threading.Event())
        assert list(records(source, threading.Event())) == [["id", "name"], ["1", "oak"]]
        bad = folder / "bad.csv.gz"
        bad.write_bytes(gzip.compress(b"id,name\n1,oak\n")[:-6])
        try:
            preview(bad, threading.Event())
        except EOFError:
            pass
        else:
            raise AssertionError("Truncated gzip accepted")
    assert not folder.exists()
    print("PASS workflow, totals, bytes, preservation, low space, cancellation, gzip error, cleanup")
