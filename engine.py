"""Stream input records and batch serialized output for both passes."""
import csv
import gzip
import shutil
import tempfile
from contextlib import closing
from hashlib import sha256
from io import StringIO
from itertools import islice
from operator import itemgetter
from pathlib import Path
from types import SimpleNamespace

RESERVE = 64 * 1024 * 1024
MAX_RECORD = 1048576
# Bound raw input even when quotes expand every character on disk.
MAX_WIRE = 2 * MAX_RECORD + 2 * 4097 + 2
csv.field_size_limit(MAX_WIRE)


def checkpoint(stop, directory=None, budget=0):
    if stop.is_set():
        raise InterruptedError("Cancelled. No files published.")
    if directory and shutil.disk_usage(directory).free < RESERVE + budget:
        raise OSError("Select a drive with enough space to leave 64 MiB free.")


def records(source, stop):
    opener = gzip.open if source.path.name.lower().endswith(".gz") else open
    delimiter = source.sep
    with opener(source.path, "rt", encoding="utf-8-sig", newline="") as stream:
        read = stream.readline
        cancelled = stop.is_set

        def physical_lines():
            nonlocal room, separators, terminated
            while True:
                if cancelled():
                    checkpoint(stop)
                text = read(room + 1)
                if not text:
                    return
                terminated = text.endswith(("\r", "\n"))
                room -= len(text)
                separators += text.count(delimiter)
                if room < 0 or separators > 4096:
                    raise ValueError("Record exceeds 1,048,576 characters or 4,096 separators.")
                yield text

        parser = csv.reader(physical_lines(), delimiter=delimiter, strict=True)
        while True:
            room, separators, terminated = MAX_WIRE, 0, False
            record = next(parser, None)
            if record is None:
                break
            if MAX_WIRE - room > MAX_RECORD and _length(record) + terminated > MAX_RECORD:
                raise ValueError("Record exceeds 1,048,576 characters.")
            yield record


def _length(row):
    """Decoded fields plus delimiters. A final line ending counts once."""
    return sum(map(len, row)) + max(0, len(row) - 1)


def _preview_row(row, width):
    if len(row) != width:
        return ["⚠ Wrong column count"]
    return [field[:100] for field in row]


def preview(path, stop):
    if not path.is_file():
        raise ValueError("Choose a regular file.")
    tab = path.name.lower().removesuffix(".gz").endswith(".tsv")
    src = SimpleNamespace(path=path, sep="\t" if tab else ",", stamp=path.stat())
    with closing(records(src, stop)) as stream:
        src.header = next(stream, [])
        if not 1 <= len(src.header) <= 512:
            raise ValueError("Choose a file with 1 to 512 header fields.")
        src.labels = [f"{i + 1}  {field[:64]}" for i, field in enumerate(src.header)]
        src.sample = [_preview_row(row, len(src.header)) for row in islice(stream, 20)]
    return src


class Batch:
    """Flush before switching files to keep digest order identical in both passes."""

    def __init__(self, folder, stop, sep):
        self.folder, self.stop = folder, stop
        self.size = 0
        self.digest = sha256()
        self.buffer = StringIO(newline="")
        self.writer = csv.writer(self.buffer, delimiter=sep)
        self.sep = sep
        self.expected = {}
        self.part = self.rejects = None
        self.number = 0
        self.next_check = 0

    def emit(self, row):
        written = self.writer.writerow(row)
        self._preserve_eof(row, written)

    def _preserve_eof(self, row, written):
        # A full-sized, unterminated input record can only be the final row.
        if written > MAX_RECORD + 1 and _length(row) == MAX_RECORD:
            self.buffer.seek(self.buffer.tell() - 2)
            self.buffer.truncate()

    def _open(self, name):
        path = self.folder / name
        self.expected[path] = [0, sha256()]
        return path.open("xb")

    def flush(self, rejected=False):
        payload = self.buffer.getvalue().encode()
        if payload:
            self.digest.update(payload)
            self.size += len(payload)
            if self.folder:
                if self.size >= self.next_check:
                    checkpoint(self.stop, self.folder, len(payload))
                    self.next_check = self.size + 262144
                target = self.rejects if rejected else self.part
                if target.write(payload) != len(payload):
                    raise OSError("Incomplete output write.")
                entry = self.expected[Path(target.name)]
                entry[0] += len(payload)
                entry[1].update(payload)
            self.buffer.seek(0)
            self.buffer.truncate()

    def start(self, header, extension):
        self.flush()
        if self.number >= 10000:
            raise ValueError("Increase Rows per file to stay within 10,000 parts.")
        self.number += 1
        if self.folder:
            if self.part:
                self.part.close()
            self.part = self._open(f"part-{self.number:05}.{extension}")
        if header[0].startswith("\ufeff"):
            # A literal leading U+FEFF must follow an opening quote, not start the file.
            writer = csv.writer(self.buffer, delimiter=self.sep, quoting=csv.QUOTE_ALL)
            self._preserve_eof(header, writer.writerow(header))
        else:
            self.emit(header)

    def reject(self, first, number, expected, actual):
        self.flush()
        if first:
            if self.folder:
                self.rejects = self._open("rejected.txt")
            self.emit(("Record", "Expected fields", "Found fields"))
        self.emit((number, expected, actual))
        self.flush(rejected=True)

    def close(self):
        try:
            if self.part:
                self.part.close()
        finally:
            if self.rejects:
                self.rejects.close()


def _snapshot(folder):
    snapshot = {}
    for path in folder.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected entry in the export folder.")
        snapshot[path] = signature(path.stat())
    return snapshot


def _verify(batch):
    initial = _snapshot(batch.folder)
    if initial.keys() != batch.expected.keys():
        raise ValueError("Export files are missing or unexpected.")
    for path, (size, expected) in batch.expected.items():
        checkpoint(batch.stop)
        if path.stat().st_size != size:
            raise ValueError(f"File size changed: {path.name}")
        actual = sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                checkpoint(batch.stop)
                actual.update(chunk)
        if actual.digest() != expected.digest():
            raise ValueError(f"File contents changed: {path.name}")
    if _snapshot(batch.folder) != initial:
        raise ValueError("Export changed during verification.")


def signature(s):
    return s.st_dev, s.st_ino, s.st_mtime_ns, s.st_ctime_ns, s.st_size


def _projection(job):
    columns = tuple(job.columns)
    if not columns or job.limit <= 0:
        raise ValueError("Select columns and enter a positive split limit.")
    if len(columns) == 1:
        return lambda row: (row[columns[0]],)
    if columns == tuple(range(len(job.source.header))):
        return lambda row: row
    return itemgetter(*columns)


def _write_rows(rows, job, batch, project, header, progress):
    width = len(job.source.header)
    ext = "csv" if job.source.sep == "," else "tsv"
    total = kept = rejected = skipped = 0
    batch.start(header, ext)
    write, position = batch.emit, batch.buffer.tell
    split_at = job.limit
    for total, row in enumerate(rows, 1):
        progress[0] = total
        if len(row) != width:
            batch.reject(rejected == 0, total + 1, width, len(row))
            rejected += 1
            continue
        if job.term and job.term not in row[job.field]:
            skipped += 1
            continue
        if kept == split_at:
            batch.start(header, ext)
            split_at += job.limit
        write(project(row))
        kept += 1
        if position() >= 262144:
            batch.flush()
    batch.flush()
    return total, kept, rejected, skipped


def scan(job, stop, progress, folder=None):
    src = job.source
    project = _projection(job)
    header = project(src.header)
    with closing(records(src, stop)) as rows, closing(Batch(folder, stop, src.sep)) as batch:
        if next(rows, None) != src.header:
            raise ValueError("Header changed. Reopen the input.")
        total, kept, rejected, skipped = _write_rows(rows, job, batch, project, header, progress)
    if folder is not None:
        _verify(batch)
    if signature(src.stamp) != signature(src.path.stat()) or kept + rejected + skipped != total:
        raise ValueError("Input changed. Reopen the file.")
    return total, kept, rejected, skipped, batch.number, batch.size, batch.digest.hexdigest()


def export(job, estimate, stop, progress):
    checkpoint(stop, job.dest, estimate[5] + 4096 * (estimate[4] + 2))
    prefix = "File Whittle-incomplete-"
    stage = Path(tempfile.mkdtemp(prefix=prefix, dir=job.dest))
    output = stage.with_name("File Whittle-" + stage.name.removeprefix(prefix))
    try:
        if scan(job, stop, progress, stage) != estimate:
            raise ValueError("Results changed. Check the input and retry.")
        checkpoint(stop, stage)
        if output.exists() or output.is_symlink():
            raise FileExistsError("Destination already exists. Try again.")
        return stage.rename(output)
    except BaseException:
        shutil.rmtree(stage)
        raise
