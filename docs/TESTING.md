# Verify File Whittle

Extract the source into a disposable folder. Open a terminal there.
Use Python 3.12 on Debian or 3.14 on Windows, with Tk and a desktop session.
Build the native engine first as described in README.md. Run each command separately. Keep assertions enabled. All data is synthetic.

## Regression tests

    python -B -m unittest -v tests.test_regressions
    python -B -m unittest -v tests.test_repocheck
    python -B -m tests.edges

These checks cover file damage, verification, record limits, Unicode signatures and cancellation.
The second command checks collisions and long headers. The third checks late cancellation, closing, column counts and split settings.

## Stress and export checks

    python -B -m tests.stress
    python -B -m tests.reviewer .
    python -B -m tests.more .
    python -B -m tests.compare .

The stress test creates 10,000 files and kills its own paused child to simulate a crash.
Keep the final dots. The comparison writes JSON in the test folder.

## Large files

Start with more than 8 GiB free. This test creates a 2 GiB input and verifies eight outputs.
It limits address space on Linux only.

    python -B -m tests.large

## Linux

    python -B -m tests.limits
    python -B -m tests.linux_check

The first command sets process-local limits. Run it separately.
Run python -B -m tests.share_check only with the required 1 TB volume mounted at /mnt/shared.

Install PyInstaller 6.22.3 in your build environment. The packaging script copies the quickstart into the archive.

    sh scripts/package.sh

## Windows x64

    python -B -m tests.windows_limits
    scripts\build.cmd
    env\Scripts\python.exe -B -m tests.windows_check

The first command limits a private job to 96 MiB and locks a temporary output range.
The build creates a local virtual environment and downloads PyInstaller 6.22.3.
Leave the ZIP beside the source. The final command extracts it and checks window responsiveness.
The executable is unsigned.

## Repo Auditor

Choose tests/audit_test.py for the offline Linux runner. It runs 26 engine checks in a temporary directory.
To repeat them directly, run python -I -B tests/audit_test.py with Python 3.12 or later.

## Additional checks

    python -B -m tests.layout
    python -B -m tests.large --gib 10

Layout requires a mapped desktop. Large tests accept 1, 2, 10, 50 or 100 GiB. Allow twice the input size plus 4 GiB free.

## Rust engine

The standard library cdylib needs no third-party crates. Use x64 Rust with the native linker. Each scan has a private parser. The Rust layer handles records, filtering, projection, serialization and split boundaries. Python manages the preview and header, decoding, files, progress, verification and publication. Keep the native library next to rust_rows.py. Run tests in fresh processes from the source folder after building.

    python -B -m tests.differential
    python -B -m tests.baseline --gib 1
    python -B -m tests.large --gib 1

The first test compares against the preserved Python implementation. The other commands use the same 4 KiB synthetic records and eight-file export. The reported timer covers preview, both passes and internal verification. Fixture generation and independent hash checks are outside that interval. Peak memory covers the process, including the fixture generator. Use a mapped desktop for the GUI tests.

## Bounded verification and rejection batches

Run python -B -m tests.optimized to check mixed rejection ordering and worker failures. Compile the library from the same source archive as rust_rows.py. The new fw_step_v2 report is incompatible with the previous library.

At 8 MiB, the SHA-256 worker starts receiving immutable blocks. The queue holds two blocks of up to 128 KiB each. Per-file hashes are maintained separately. After closing the files, verification uses two readers for multipart output totaling at least 32 MiB. Each reader has a 64 KiB buffer and computes independent hashes. Both readers must finish before the final directory snapshot and publication. Each block holds up to 1,024 rejections. The aggregate digest preserves their order relative to headers and valid records.
