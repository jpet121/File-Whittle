"""File Whittle desktop application."""
import shutil
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from tkinter import ttk, filedialog, messagebox
from types import SimpleNamespace

from engine import preview, scan, export, RESERVE


def _valid_limit(text):
    return not text or (len(text) <= 18 and text.isdecimal() and int(text) > 0)


class Window:
    def __init__(self, root):
        self.root = root
        root.title("File Whittle")
        root.geometry("980x680")
        root.minsize(760, 570)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.stop = Event()
        self.pending = None
        self.closing = False
        self.source = None
        self.destination_text = tk.StringVar()
        self.status = tk.StringVar(value="Open a UTF-8 CSV or TSV with headers. Gzip is supported.")
        top = tk.Frame(root, bg="#132f3f", padx=18, pady=12)
        top.pack(fill="x")
        tk.Label(top, text="File Whittle", bg=top["bg"], fg="white",
                 font=("TkDefaultFont", 18, "bold")).pack(side="left")
        self.opener = ttk.Button(top, text="Open file…", command=self.open)
        self.opener.pack(side="right")
        self._footer()
        body = ttk.Frame(root, padding=14)
        body.pack(fill="both", expand=True)
        sidebar = ttk.Frame(body, width=245)
        sidebar.pack(side="left", fill="y", padx=(0, 16))
        self._sidebar(sidebar)
        self._grid(body)
        self.cancel.bind("<Tab>", lambda event: "break")
        self.cancel.bind("<ISO_Left_Tab>", lambda event: "break")

    def _footer(self):
        bar = ttk.Frame(self.root, padding=12)
        bar.pack(side="bottom", fill="x")
        self.go = ttk.Button(bar, text="Check & export…", state="disabled", command=self.prepare)
        self.go.pack(side="right")
        self.cancel = ttk.Button(bar, text="Cancel", command=self.stop.set, state="disabled")
        self.cancel.pack(side="right", padx=8)
        ttk.Label(bar, textvariable=self.status, wraplength=440).pack(side="left")
        self.meter = ttk.Progressbar(self.root, mode="indeterminate")
        self.meter.pack(side="bottom", fill="x")

    def _sidebar(self, frame):
        ttk.Label(frame, text="Keep highlighted columns").pack(anchor="w")
        controls = ttk.Frame(frame)
        controls.pack(fill="both", expand=True, pady=5)
        self.cols = tk.Listbox(controls, width=25, height=4, selectmode="multiple",
                               exportselection=False, selectbackground="#22655b")
        scroll = ttk.Scrollbar(controls, command=self.cols.yview)
        scroll.pack(side="right", fill="y")
        self.cols.configure(yscrollcommand=scroll.set)
        self.cols.pack(fill="both", expand=True)
        ttk.Button(frame, text="All / none", command=self.toggle).pack(fill="x")
        self.field = ttk.Combobox(frame, state="readonly", width=24)
        self.term = ttk.Entry(frame)
        self.limit = ttk.Entry(frame)
        for label, widget in (("Filter column", self.field), ("Contains (case-sensitive)", self.term),
                              ("Rows per file (blank for one)", self.limit)):
            ttk.Label(frame, text=label).pack(anchor="w", pady=(8, 2))
            widget.pack(fill="x")
        ttk.Button(frame, text="Save in…", command=self.destination).pack(fill="x", pady=7)
        ttk.Entry(frame, textvariable=self.destination_text, state="readonly").pack(fill="x")

    def _grid(self, frame):
        self.caption = ttk.Label(frame, text="Preview · First 20 rows, up to 100 characters per cell")
        self.caption.pack(anchor="w", pady=(0, 6))
        panel = ttk.Frame(frame)
        panel.pack(fill="both", expand=True)
        self.table = ttk.Treeview(panel, show="headings")
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.table.xview)
        vertical = ttk.Scrollbar(panel, command=self.table.yview)
        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")
        self.table.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.table.pack(fill="both", expand=True)

    def toggle(self):
        if not self.pending:
            change = self.cols.selection_clear if self.cols.curselection() else self.cols.selection_set
            change(0, tk.END)

    def destination(self):
        if not self.pending:
            path = filedialog.askdirectory(mustexist=True)
            if path:
                self.destination_text.set(path)

    def open(self):
        if self.pending:
            return
        name = filedialog.askopenfilename(title="Open CSV, TSV, CSV.gz or TSV.gz")
        if name:
            self.source = None
            self.caption.configure(text="No file loaded")
            self.table.delete(*self.table.get_children())
            self.table.configure(columns=())
            self.cols.delete(0, tk.END)
            self.field.set("")
            self.field.configure(values=())
            self._submit("Reading preview", self._show, preview, Path(name))

    def _show(self, src):
        self.caption.configure(text=f"{src.path.name[:36]} · {src.stamp.st_size:,} bytes · First 20 rows")
        self.table.configure(columns=list(range(len(src.labels))))
        for n, title in enumerate(src.labels):
            self.table.column(n, width=155, stretch=False)
            self.table.heading(n, text=title)
            self.cols.insert(tk.END, title)
        for values in src.sample:
            self.table.insert("", tk.END, values=values)
        self.cols.selection_set(0, tk.END)
        self.field.configure(values=src.labels)
        self.field.current(0)
        self.limit.delete(0, tk.END)
        self.term.delete(0, tk.END)
        self.destination_text.set(str(src.path.parent))
        self.source = src
        self.status.set("Leave Contains blank for all valid rows. Keep the input unchanged.")

    def prepare(self):
        if self.pending or not self.source:
            return
        selected = self.cols.curselection()
        if not selected:
            return messagebox.showerror("No columns", "Highlight the columns to keep.")
        limit = self.limit.get().strip()
        if not _valid_limit(limit):
            return messagebox.showerror("Rows per file", "Enter a positive whole number with up to 18 digits.")
        self.job = SimpleNamespace(source=self.source, columns=selected, field=self.field.current(),
                                   term=self.term.get(), limit=int(limit or 10**19),
                                   dest=Path(self.destination_text.get()))
        self._submit("Checking", self._confirm, scan, self.job)

    def _confirm(self, estimate):
        rows, kept, bad, skipped, parts, size, _ = estimate
        needed = size + RESERVE + 4096 * (parts + 2)
        free = shutil.disk_usage(self.job.dest).free
        self.summary = (f"{rows:,} read · {kept:,} kept · {bad:,} rejected · {skipped:,} filtered out"
                        f"\n{parts:,} parts · {size:,} bytes")
        text = (f"{self.summary}\n\n{needed:,} bytes including reserve\n"
                f"{free:,} bytes free in {self.job.dest}\n\nKeep the source unchanged.")
        if needed > free:
            messagebox.showerror("Choose a larger drive", text)
        elif messagebox.askokcancel("Export to a new folder?", text):
            self._submit("Exporting", self._saved, export, self.job, estimate)

    def _saved(self, dest):
        self.status.set(f"Saved in {dest}")
        messagebox.showinfo("Export complete", f"{self.summary}\n\n{dest}")

    def _submit(self, label, callback, function, *args):
        self.stop.clear()
        for box in (self.cols, self.field, self.term, self.limit):
            box.configure(state="disabled")
        self.progress = [0]
        self.go.configure(state="disabled")
        self.opener.configure(state="disabled")
        self.cancel.configure(state="normal")
        self.cancel.focus_set()
        self.cancel.grab_set()
        self.meter.start()
        tail = (self.stop,) if function is preview else (self.stop, self.progress)
        self.pending = self.executor.submit(function, *args, *tail)
        self.root.after(45, self._poll, label, callback)

    def _poll(self, label, callback):
        if not self.pending.done():
            self.status.set(f"{label}… {self.progress[0]:,} rows")
            self.root.after(90, self._poll, label, callback)
            return
        result, self.pending = self.pending, None
        self.cancel.grab_release()
        for box in (self.cols, self.term, self.limit):
            box.configure(state="normal")
        self.field.configure(state="readonly")
        self.cancel.configure(state="disabled")
        self.opener.configure(state="normal")
        self.meter.stop()
        self.status.set("Ready")
        self._deliver(result, callback)
        if self.closing:
            self.close()
            return
        if self.source and not self.pending:
            self.go.configure(state="normal")

    def _deliver(self, result, callback):
        """A late cancellation must not hide an already published export."""
        try:
            value = result.result()
            if callback == self._saved or not self.stop.is_set():
                callback(value)
            else:
                self.status.set("Cancelled. No files published.")
        except Exception as exc:
            self.status.set("Stopped. Check the input and try again.")
            if not (self.closing and isinstance(exc, InterruptedError)):
                messagebox.showerror("Could not finish", str(exc))

    def close(self):
        self.closing = True
        if self.pending:
            self.stop.set()
        else:
            self.executor.shutdown()
            self.root.destroy()


if __name__ == "__main__":
    window = Window(tk.Tk())
    window.root.mainloop()
