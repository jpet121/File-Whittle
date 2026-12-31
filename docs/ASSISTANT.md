# Run File Whittle with a local AI assistant

Use a coding assistant that can open a local folder and run commands on your machine. A chat-only model cannot start desktop programs.
File Whittle needs no AI service or API key. Review your assistant's data settings before granting access to private files.

## Prepare the folder

Packaged builds already contain the engine. For source builds, install Python 3.12 or later, x64 Rust and a native linker.
Run `sh scripts/build-native.sh` on Linux or `scripts\build-native.cmd` on Windows from the extracted source folder.
Keep the resulting library beside `rust_rows.py`. Both the sample export and the source app require it.

## Open the desktop app

1. Extract the project or a packaged build. Give the assistant access to that folder.
2. Paste the following request.

> Open this File Whittle folder. Read the README or Quickstart.txt. Launch File Whittle on this computer. Keep the supporting files together. Do not open my data, install software or change any files. Tell me if you lack desktop access.

In the extracted Linux build, start `./File\ Whittle`. On Windows, start `& '.\File Whittle.exe'` in PowerShell.
In the source folder, run `python3 -B file_whittle.py` on Linux or `python -B file_whittle.py` on Windows.
Source launch requires Python with Tk and a graphical desktop. Approve only commands you trust.

Look for a window titled **File Whittle**. Choose the input and destination yourself.
If the assistant runs in a remote environment, the window may not appear on your computer.

## Try a local export without a window

Open the prepared source folder. The example uses Python and the compiled engine.
It works without Tk. The packaged app alone does not include this example.

> Read docs/ASSISTANT.md in this folder. Run the sample export below with Python. Use only examples/inventory.csv. Report the output path and check both rows. Do not upload any files.

Run this Python snippet from the repository root. It checks the expected result before writing.

```python
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import csv
import engine

stop = Event()
source = engine.preview(Path("examples/inventory.csv"), stop)
assert source.header == ["item", "region", "quantity"]
job = SimpleNamespace(source=source, dest=Path.cwd(), columns=(0, 2),
                      field=1, term="West", limit=100)
estimate = engine.scan(job, stop, [0])
assert estimate[:5] == (3, 2, 0, 1, 1)
folder = engine.export(job, estimate, stop, [0])
part = folder / "part-00001.csv"
with part.open(encoding="utf-8", newline="") as stream:
    assert list(csv.reader(stream)) == [
        ["item", "quantity"], ["Oak", "4"], ["Maple", "7"]
    ]
print(part)
```

For your own file, use the desktop controls or ask the assistant to adapt the example.
Specify the input, destination, columns, filter and rows per file. Review the estimate before approving export.
Do not change the source during either scan. Keep at least 64 MiB free beyond output and filesystem overhead.
Import untrusted spreadsheet fields as text to avoid running formulas.
