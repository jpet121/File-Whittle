"""Stream input records and batch serialized output for both passes."""
import csv
from threading import Thread
from queue import Queue
from rust_rows import transform
import errno
import gzip
import os
import sys
import shutil
import tempfile
from contextlib import closing
from hashlib import sha256
from io import StringIO
from itertools import islice
from operator import itemgetter
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

RESERVE = 64 * 1024 * 1024
MAX_RECORD = 1048576
# Bound raw input even when quotes expand every character on disk.
MAX_WIRE = 2 * MAX_RECORD + 2 * 4097 + 2
csv.field_size_limit(MAX_WIRE)


class Cancelled(InterruptedError):
    """The user stopped a job before publication."""


class Estimate(NamedTuple):
    rows: int
    kept: int
    rejected: int
    filtered: int
    parts: int
    size: int
    digest: str

    @property
    def required_bytes(self):
        return self.size + RESERVE + 4096 * (self.parts + 2)


def checkpoint(stop, directory=None, budget=0):
    if stop.is_set():
        raise Cancelled("Cancelled. No files published.")
    if directory and shutil.disk_usage(directory).free < RESERVE + budget:
        raise OSError("Select a drive with enough space to leave 64 MiB free.")


def _open_input(source):
    opener = gzip.open if source.path.name.lower().endswith(".gz") else open
    return opener(source.path, "rt", encoding="utf-8-sig", newline="")


def records(source, stop):
    with _open_input(source) as stream:
        yield from _records(stream, source.sep, stop)


def _records(stream, delimiter, stop):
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


class OrderedDigest:
    """Overlap SHA-256 with parsing. Never retain a borrowed native buffer."""
    def __init__(self):
        self.hash = sha256()
        self.thread = None
        self.error = None
        self.bytes = 0

    def update(self, payload):
        self.bytes += len(payload)
        if self.thread is None:
            if self.bytes < 8 << 20:
                self.hash.update(payload)
                return
            self.queue = Queue(maxsize=2)
            worker = Thread(target=self._run)
            worker.start()
            self.thread = worker
        # Even a single maximum-length Unicode field cannot grow the queue.
        if len(payload) > 131072:
            view = memoryview(payload)
            for offset in range(0, len(view), 131072):
                self.queue.put(bytes(view[offset:offset + 131072]))
        else:
            self.queue.put(bytes(payload))
        if self.error:
            raise self.error

    def _run(self):
        while True:
            data = self.queue.get()
            if data is None:
                return
            if not self.error:
                try:
                    self.hash.update(data)
                except BaseException as exc:
                    self.error = exc

    def close(self):
        if self.thread:
            self.queue.put(None)
            self.thread.join()
            if self.error:
                raise self.error

    def hexdigest(self):
        return self.hash.hexdigest()


class Batch:
    """Flush before switching files to keep digest order identical in both passes."""

    def __init__(self, folder, stop, sep):
        self.folder, self.stop = folder, stop
        self.size = 0
        self.digest = OrderedDigest()
        self.buffer = StringIO(newline="")
        self.writer = csv.writer(self.buffer, delimiter=sep)
        self.sep = sep
        self.expected = {}
        self.active = {}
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
        self.active[name == "rejected.txt"] = self.expected[path] = [0, sha256()]
        return path.open("xb")

    def flush(self, rejected=False):
        payload = self.buffer.getvalue().encode()
        if payload:
            self.write(payload, rejected)
            self.buffer.seek(0)
            self.buffer.truncate()

    def write(self, payload, rejected=False):
        self.digest.update(payload)
        self.store(payload, rejected)

    def store(self, payload, rejected):
        self.size += len(payload)
        if self.folder:
            if self.size >= self.next_check:
                checkpoint(self.stop, self.folder, len(payload))
                self.next_check = self.size + 262144
            target = self.rejects if rejected else self.part
            if target.write(payload) != len(payload):
                raise OSError("Incomplete output write.")
            entry = self.active[rejected]
            entry[0] += len(payload)
            entry[1].update(payload)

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

    def close(self):
        try:
            if self.part:
                self.part.close()
        finally:
            try:
                if self.rejects:
                    self.rejects.close()
            finally:
                self.digest.close()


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
    if len(initial) > 1 and batch.size >= 32 << 20:
        # Each reader owns a separate file and a 64 KiB buffer. Join before
        # the final snapshot or any cleanup, including on error or cancellation.
        entries = list(batch.expected.items())
        errors = []

        def worker():
            try:
                _verify_files(batch, entries[1::2])
            except BaseException as exc:
                errors.append(exc)

        reader = Thread(target=worker)
        reader.start()
        try:
            _verify_files(batch, entries[::2])
        finally:
            reader.join()
        if errors:
            raise errors[0]
    else:
        _verify_files(batch, batch.expected.items())
    if _snapshot(batch.folder) != initial:
        raise ValueError("Export changed during verification.")


def _verify_files(batch, entries):
    buffer = memoryview(bytearray(65536))
    for path, (size, expected) in entries:
        checkpoint(batch.stop)
        if path.stat().st_size != size:
            raise ValueError(f"File size changed: {path.name}")
        actual = sha256()
        with path.open("rb") as stream:
            while count := stream.readinto(buffer):
                checkpoint(batch.stop)
                actual.update(buffer[:count])
        if actual.digest() != expected.digest():
            raise ValueError(f"File contents changed: {path.name}")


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


def scan(job, stop, progress, folder=None):
    src = job.source
    if signature(src.stamp) != signature(src.path.stat()):
        raise ValueError("Input changed. Reopen the file.")
    project = _projection(job)
    header = project(src.header)
    with _open_input(src) as stream, closing(Batch(folder, stop, src.sep)) as batch:
        rows = _records(stream, src.sep, stop)
        if next(rows, None) != src.header:
            raise ValueError("Header changed. Reopen the input.")
        total, kept, rejected, skipped = transform(stream, job, batch, header, progress, checkpoint)
    if folder is not None:
        _verify(batch)
    if signature(src.stamp) != signature(src.path.stat()) or kept + rejected + skipped != total:
        raise ValueError("Input changed. Reopen the file.")
    return Estimate(total, kept, rejected, skipped, batch.number, batch.size, batch.digest.hexdigest())


class _PublishedWithStaging(NamedTuple):
    output: Path
    stage: Path


def _link_parts(stage, output):
    """For drives without RENAME_NOREPLACE, claim the name exclusively."""
    output.mkdir(mode=0o700)
    marker = output / "INCOMPLETE"
    linked = []
    try:
        marker.touch(exist_ok=False)
    except BaseException:
        if not any(output.iterdir()):
            output.rmdir()
        raise
    try:
        for part in stage.iterdir():
            target = output / part.name
            target.hardlink_to(part)
            linked.append(target)
        marker.unlink()
    except BaseException:
        for target in linked:
            target.unlink()
        marker.unlink(missing_ok=True)
        output.rmdir()
        raise
    # The output is complete. A cleanup error must not undo publication.
    try:
        shutil.rmtree(stage)
    except OSError:
        return _PublishedWithStaging(output, stage)
    return output


def _publish(stage, output):
    if os.name == "nt":
        return stage.rename(output)  # Windows already refuses existing destinations.
    if sys.platform != "linux":
        raise OSError("Safe publication requires Linux or Windows.")
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "renameat2"):
        raise OSError("This system lacks safe no-replace rename support.")
    rename = libc.renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    at_fdcwd, rename_noreplace = -100, 1
    if rename(at_fdcwd, os.fsencode(stage), at_fdcwd, os.fsencode(output), rename_noreplace):
        code = ctypes.get_errno()
        if code in (errno.EINVAL, errno.EOPNOTSUPP, errno.ENOSYS):
            return _link_parts(stage, output)
        raise OSError(code, os.strerror(code), str(output))
    return output


def export(job, estimate, stop, progress):
    checkpoint(stop, job.dest, Estimate(*estimate).required_bytes - RESERVE)
    prefix = "File Whittle-incomplete-"
    stage = Path(tempfile.mkdtemp(prefix=prefix, dir=job.dest))
    output = stage.with_name("File Whittle-" + stage.name.removeprefix(prefix))
    try:
        if scan(job, stop, progress, stage) != estimate:
            raise ValueError("Results changed. Check the input and retry.")
        checkpoint(stop, stage)
        if output.exists() or output.is_symlink():
            raise FileExistsError("Destination already exists. Try again.")
        checkpoint(stop)
        result = _publish(stage, output)
    except BaseException:
        shutil.rmtree(stage)
        raise

    # Publication is committed. Never handle a warning as an export failure.
    if isinstance(result, _PublishedWithStaging):
        warning = (f"Could not remove the temporary folder:\n{result.stage}\n"
                   "Do not edit files there. They may be linked to your saved files.")
        notices = getattr(job, "cleanup_warnings", None)
        if notices is not None:
            notices.append(warning)
        else:
            import logging
            logging.getLogger(__name__).warning("%s", warning)
        return result.output
    return result
