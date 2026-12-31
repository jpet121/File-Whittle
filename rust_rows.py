"""Per-scan Rust parser. The caller consumes each borrowed block synchronously."""
import ctypes as c
import csv
import os
from pathlib import Path

Size = c.c_size_t
Pointer = c.c_void_p
Suffix = 'whittle.dll' if os.name == 'nt' else 'libwhittle.so'
lib = c.CDLL(str(Path(__file__).resolve().with_name(Suffix)))
lib.fw_create.argtypes = []
lib.fw_create.restype = Pointer
lib.fw_destroy.argtypes = [Pointer]
lib.fw_destroy.restype = None
lib.fw_step_v2.argtypes = [Pointer, Pointer, Size, c.c_char_p, Size,
                        c.POINTER(Size), Size, c.POINTER(Size), c.POINTER(Size)]
lib.fw_step_v2.restype = Size
DONE, BLOCK, SPLIT, LIMIT, QUOTING = range(5)


def _check_status(code):
    if code == LIMIT:
        raise ValueError("Record exceeds 1,048,576 characters or 4,096 separators.")
    if code == QUOTING:
        raise csv.Error("Invalid quoting or unfinished quoted field.")
    if code not in (DONE, BLOCK, SPLIT):
        raise ValueError("Unable to process these columns.")


def _write_block(report, batch, header, extension, split, first_reject):
    """Consume the borrowed buffers before calling Rust again."""
    _, accepted, _, bad, address, length, rejects, reject_len, ordered, leading = report
    batch.flush()
    if bad:
        # Leading rejections precede the new header in the combined digest.
        sequence = memoryview((c.c_ubyte * (length + reject_len)).from_address(ordered))
        prefix = leading if split else 0
        if prefix:
            batch.digest.update(sequence[:prefix])
    if split:
        batch.start(header, extension)
        batch.flush()
    if not bad:
        batch.write((c.c_ubyte * length).from_address(address))
        return
    batch.digest.update(sequence[prefix:])
    if first_reject and batch.folder:
        batch.rejects = batch._open("rejected.txt")
    batch.store((c.c_ubyte * reject_len).from_address(rejects), True)
    if accepted:
        batch.store((c.c_ubyte * length).from_address(address), False)


def transform(stream, job, batch, header, progress, checkpoint):
    width = len(job.source.header)
    sep = job.source.sep
    extension = 'csv' if sep == ',' else 'tsv'
    if len(set(job.columns)) != len(job.columns):
        raise ValueError("Select each column only once.")
    columns = (Size * len(job.columns))(*job.columns)
    term = job.term.encode()
    config = (Size * 5)(ord(sep), width, job.field if term else 0, 0, 0)
    report = (Size * 10)()
    total = kept = rejected = skipped = 0
    batch.start(header, extension)
    remaining = job.limit
    parser = lib.fw_create()
    try:
        while True:
            checkpoint(batch.stop)
            data = stream.read(65536).encode()
            base = c.cast(c.c_char_p(data), Pointer).value
            offset = 0
            config[4] = not data
            while True:
                checkpoint(batch.stop)
                config[3] = min(remaining or job.limit, 2**63 - 1)
                code = lib.fw_step_v2(parser, base + offset, len(data) - offset, term,
                                   len(term), columns, len(columns), config, report)
                _check_status(code)
                used, accepted, omitted, bad = report[:4]
                offset += used
                kept += accepted
                skipped += omitted
                total += accepted + omitted + bad
                if accepted or omitted or bad:
                    progress[0] = total
                if accepted or bad:
                    split = accepted and not remaining
                    _write_block(report, batch, header, extension, split, not rejected)
                    remaining = (job.limit if split else remaining) - accepted
                    rejected += bad
                if code == DONE or offset == len(data):
                    break
            if not data:
                break
        batch.flush()
        return total, kept, rejected, skipped
    finally:
        lib.fw_destroy(parser)
