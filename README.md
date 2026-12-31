# File Whittle

Filter and split large CSV files on Linux and Windows with a low-memory desktop app. Supports TSV and gzip.

## What it does

Filter the date column for `2026-03`, keep the columns you need and split the results into smaller files. File Whittle processes records in bounded chunks with a Rust engine and verifies the output before publishing it.

Use File Whittle when you need a few columns or rows from a file too large for your spreadsheet. A year of orders can overwhelm a spreadsheet before you can select a single month.

## Large CSV benchmarks

Both machines split a **100 GiB CSV** into eight files and verified the output while using **under 27 MiB of peak process memory**. All rows were preserved, and every output file matched its expected SHA-256 checksum.

| Machine | CSV size | Processing time | Peak process memory |
|---|---:|---:|---:|
| Dell Precision 7560 · Linux | 50 GiB | 1m 59s | 19.47 MiB |
| Dell Precision 7560 · Linux | 100 GiB | 4m 32s | 19.40 MiB |
| Beelink · Windows 11 | 50 GiB | 8m 09s | 25.95 MiB |
| Beelink · Windows 11 | 100 GiB | 25m 42s | 26.29 MiB |

Processing time includes preview, preflight, export and built-in verification. It excludes generating the input and independently checking the hashes. Memory excludes the desktop interface and the operating system’s file cache.

We ran each [benchmark](tests/large.py) once on File Whittle 1.0 RC1 using local storage and repeating 4 KiB rows. Other tests overlapped some runs. The machines used different hardware, so these timings cannot isolate the effect of the operating system.

## Quick start

[Download File Whittle 1.0 for Linux or Windows x64](https://github.com/jpet121/File-Whittle/releases/latest). Extract the whole archive and keep `_internal` beside the app. The Windows executable is unsigned.

1. Open **File Whittle** on Linux or **File Whittle.exe** on Windows.
2. Download [inventory.csv](https://github.com/jpet121/File-Whittle/releases/download/v1.0.0/inventory.csv) and open it in File Whittle. Click **region** to omit that column from the output.
3. Set **Filter column** to **region** and enter `West` in **Contains**. Leave **Rows per file** blank.
4. Choose **Save in**, then **Check & export**. Confirm that two of three rows will be kept and approve the export.

## Check the result

Open `part-00001.csv` in the new folder. The item and quantity columns should contain Oak (4) and Maple (7).

## Limitations

Use UTF-8 files with headers. Filters are case-sensitive. Keep 64 MiB free beyond the output and filesystem overhead. Import untrusted fields as text to avoid spreadsheet formulas.

## Next steps

See the [quickstart](docs/Quickstart.txt) for file limits, rejected rows and recovery. See [testing and builds](docs/TESTING.md) for verification commands.

<a id="run-from-source"></a>
<details>
<summary>Run from source</summary>

Use Python 3.12 or later with Tk and a Rust toolchain. From the extracted source folder, first run `sh scripts/build-native.sh` on Linux or `scripts\build-native.cmd` on Windows. The packaged app already includes the native engine.

| System | Command |
| --- | --- |
| Linux | `python3 -B file_whittle.py` |
| Windows | `python -B file_whittle.py` |

Test the compiled engine without a desktop. On Linux, run `python3 -I -B tests/audit_test.py`. On Windows, run `python -I -B tests/audit_test.py`. Expect 26 passing checks.

</details>

<a id="run-from-a-folder-with-an-ai-assistant"></a>
<details>
<summary>Run from a folder with an AI assistant</summary>

Build the native engine as described below. Open the source folder in a local coding assistant. Try this prompt.

> Read docs/ASSISTANT.md in this folder. Run the sample export with Python. Verify the two output rows and show me where you saved the file. Use only the sample data.

The [assistant guide](docs/ASSISTANT.md) also explains how to launch the desktop app. A chat-only model cannot access a local folder by its path alone.

</details>
