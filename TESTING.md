# Verify File Whittle

Extract the source into a disposable folder. Open a terminal there.
Use Python 3.12 on Debian or 3.14 on Windows, with Tk and a desktop session.
Run each command separately. Keep assertions enabled. All data is synthetic.

## Regression tests

    python -B -m unittest -v test_regressions
    python -B edges.py

These checks cover file damage, verification, record limits, Unicode signatures and cancellation.
The second script checks late Cancel and Close, column counts and split settings.

## Stress and export checks

    python -B stress.py
    python -B reviewer.py .
    python -B more.py .
    python -B compare.py .

The stress test creates 10,000 files and kills its own paused child to simulate a crash.
Keep the final dots. The comparison writes JSON in the test folder.

## Large files

Start with more than 8 GiB free. This test creates a 2 GiB input and verifies eight outputs.
It limits address space on Linux only.

    python -B large.py

## Linux

    python -B limits.py
    python -B linux_check.py

The first command sets process-local limits. Run it separately.
Run python -B share_check.py only with the required 1 TB volume mounted at /mnt/shared.

Build with PyInstaller 6.22.3, then copy Quickstart.txt into the built folder.

    python -m PyInstaller --onedir --name "File Whittle" file_whittle.py

## Windows x64

    python -B windows_limits.py
    build.cmd
    env\Scripts\python.exe -B windows_check.py

The first command limits a private job to 96 MiB and locks a temporary output range.
The build creates a local virtual environment and downloads PyInstaller 6.22.3.
Leave the ZIP beside the source. The final command extracts it and checks window responsiveness.
The executable is unsigned.

## Repo Auditor

Choose audit_test.py for the offline Linux runner. It runs 26 engine checks in a temporary directory.
To repeat them directly, run python -I -B audit_test.py with Python 3.12 or later.
