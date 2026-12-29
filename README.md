# File Whittle

Filter and split large CSV files on Linux and Windows, even on a computer with limited RAM.

**Who it helps**

Everyday users with a low-memory laptop, analysts and operations teams who need only part of a large file.

## Why it matters

Imagine you need one month of orders from a year of sales. Your spreadsheet freezes before you can filter the dates.

File Whittle reads one row at a time, so the whole file never has to fit in memory. Filter the date column for a month like `2026-03`, then save just the columns you need. It also supports TSV and gzip files.

## Quick start

Download the [Linux or Windows build](https://github.com/jpet121/File-Whittle/releases) for a 64-bit desktop. The Windows executable is unsigned.

1. Extract the entire archive. Keep the `_internal` folder beside the application.
2. Open **File Whittle** on Linux or **File Whittle.exe** on Windows.
3. Save the [sample CSV](examples/inventory.csv) using **Download raw file**. Open it in File Whittle and click **region** to omit it.
4. Set **Filter column** to **region** and enter `West` in **Contains**. Leave **Rows per file** blank.
5. Choose **Save in**, then **Check & export**. Review the counts and confirm. Keep the original unchanged.

**Expected result**

Open `part-00001.csv` in the new `File Whittle-…` folder. You should see only the item and quantity columns, with Oak (4) and Maple (7).

## Run from a folder with an AI assistant

Open the extracted source folder in a coding assistant that can run local commands. Try this prompt.

> Read docs/ASSISTANT.md in this folder. Run the sample export with Python. Verify the two output rows and show me where you saved the file. Use only the sample data.

The [assistant guide](docs/ASSISTANT.md) also explains how to launch the desktop app. A chat-only model cannot access a local folder by its path alone.

## Run from source

Use Python 3.12 or later with Tk. Open a terminal in the source folder.

| System | Command |
| --- | --- |
| Linux | `python3 -B file_whittle.py` |
| Windows | `python -B file_whittle.py` |

For a check without a desktop, run `python3 -I -B tests/audit_test.py` on Linux or `python -I -B tests/audit_test.py` on Windows. Expect 26 passing checks.

## Limits

Use UTF-8 files with headers. Filters are case-sensitive. Keep 64 MiB free beyond the output and filesystem overhead. Import untrusted fields as text to avoid spreadsheet formulas.

## Help

See the [quickstart](docs/Quickstart.txt) for file limits, rejected rows and recovery. See [testing and builds](docs/TESTING.md) for verification commands.
