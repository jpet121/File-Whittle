"""File Whittle desktop application."""
import shutil
import tkinter as tk
from tkinter import font
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from tkinter import ttk, filedialog, messagebox
from types import SimpleNamespace

from engine import preview, scan, export, Estimate, Cancelled


def _valid_limit(text):
    return not text or (len(text) <= 18 and text.isdecimal() and int(text) > 0)


class Window:
    def __init__(self, root):
        self.root = root
        root.title("File Whittle")
        base = font.nametofont("TkDefaultFont")
        self.title_font = base.copy()
        self.title_font.configure(size=16, weight="bold")
        ttk.Style(root).configure("Treeview", rowheight=base.metrics("linespace") + 9)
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
                 font=self.title_font).pack(side="left")
        self.opener = ttk.Button(top, text="Open file…", command=self.open)
        self.opener.pack(side="right")

        body = ttk.Frame(root, padding=14)

        sidebar = ttk.Frame(body, width=245)
        sidebar.pack(side="left", fill="y", padx=(0, 16))
        self._sidebar(sidebar)
        self._grid(body)
        self._footer()
        # Reserve footer space first, keeping keyboard traversal in workflow order.
        body.pack(fill="both", expand=True)
        root.update_idletasks()
        width = max(760, sidebar.winfo_reqwidth() + 420, self.bar.winfo_reqwidth())
        height = max(570, sidebar.winfo_reqheight() + top.winfo_reqheight()
                     + self.bar.winfo_reqheight() + self.meter.winfo_reqheight() + 32)
        root.minsize(width, height)
        root.geometry(f"{max(width, 980)}x{max(height, 680)}")
        self.opener.focus_set()
        self.cancel.bind("<Tab>", lambda event: "break")
        self.cancel.bind("<ISO_Left_Tab>", lambda event: "break")

    def _footer(self):
        self.bar = bar = ttk.Frame(self.root, padding=12)
        bar.pack(side="bottom", fill="x")
        self.go = ttk.Button(bar, text="Check & export…", state="disabled", command=self.prepare)
        self.go.pack(side="right")
        self.cancel = ttk.Button(bar, text="Cancel", command=self.stop.set, state="disabled")
        self.cancel.pack(side="right", padx=8)
        ttk.Label(bar, textvariable=self.status, wraplength=400).pack(side="left")
        self.meter = ttk.Progressbar(self.root, mode="indeterminate")
        self.meter.pack(side="bottom", fill="x")

    def _sidebar(self, frame):
        ttk.Label(frame, text="Columns to keep").pack(anchor="w")
        controls = ttk.Frame(frame)
        controls.pack(fill="both", expand=True, pady=5)
        self.cols = tk.Listbox(controls, width=25, height=4, selectmode="multiple",
                               exportselection=False, selectbackground="#22655b")
        scroll = ttk.Scrollbar(controls, command=self.cols.yview)
        scroll.pack(side="right", fill="y")
        self.cols.configure(yscrollcommand=scroll.set)
        self.cols.pack(fill="both", expand=True)
        self.selection = ttk.Button(frame, text="Select all / clear selection", command=self.toggle)
        self.selection.pack(fill="x")
        self.field = ttk.Combobox(frame, state="readonly", width=24)
        self.term = ttk.Entry(frame)
        self.limit = ttk.Entry(frame)
        for label, widget in (("Filter column", self.field), ("Contains (case-sensitive)", self.term),
                              ("Rows per file (optional)", self.limit)):
            ttk.Label(frame, text=label).pack(anchor="w", pady=(8, 2))
            widget.pack(fill="x")
        self.choose = ttk.Button(frame, text="Save in…", command=self.destination)
        self.choose.pack(fill="x", pady=7)
        ttk.Entry(frame, textvariable=self.destination_text, state="readonly").pack(fill="x")

    def _grid(self, frame):
        self.caption = ttk.Label(frame, text="Open a file to preview the first 20 rows")
        self.caption.pack(fill="x", pady=(0, 6))
        details = ttk.LabelFrame(frame, text="Full column name")
        details.pack(fill="x", pady=(0, 6))
        self.header_text = tk.StringVar()
        self.header_view = ttk.Entry(details, textvariable=self.header_text, state="readonly")
        self.header_view.pack(fill="x")
        scroll = ttk.Scrollbar(details, orient="horizontal", command=self.header_view.xview)
        scroll.pack(fill="x")
        self.header_view.configure(xscrollcommand=scroll.set)
        for event in ("<FocusIn>", "<ButtonRelease-1>", "<KeyRelease>", "<<ListboxSelect>>"):
            self.cols.bind(event, self._inspect_column)
        for event in ("<FocusIn>", "<<ComboboxSelected>>"):
            self.field.bind(event, self._inspect_column)
        panel = ttk.Frame(frame)
        panel.pack(fill="both", expand=True)
        self.table = ttk.Treeview(panel, show="headings")
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.table.xview)
        vertical = ttk.Scrollbar(panel, command=self.table.yview)
        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")
        self.table.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.table.pack(fill="both", expand=True)

    def _inspect_column(self, event):
        # Let Tk finish updating the active index before reading it.
        self.root.after_idle(self._display_header, event.widget)

    def _display_header(self, widget):
        if self.source is None:
            return
        index = self.field.current() if widget is self.field else self.cols.index(tk.ACTIVE)
        if 0 <= index < len(self.source.header):
            self.header_text.set(f"{index + 1}  {self.source.header[index]}")
            self.header_view.xview_moveto(1.0)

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
            self.destination_text.set("")
            self.term.delete(0, tk.END)
            self.limit.delete(0, tk.END)
            self.header_text.set("")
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
            self.table.column(n, width=max(155, self.cols.winfo_reqwidth() * 3 // 4), stretch=False)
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
        self._display_header(self.field)
        self.status.set("Leave Contains blank to keep all valid rows.")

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
                                   dest=Path(self.destination_text.get()), cleanup_warnings=[])
        self._submit("Checking", self._confirm, scan, self.job)

    def _confirm(self, estimate):
        rows, kept, bad, skipped, parts, size, _ = estimate
        needed = Estimate(*estimate).required_bytes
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
        message = f"{self.summary}\n\n{dest}"
        notices = getattr(getattr(self, "job", None), "cleanup_warnings", ())
        if notices:
            messagebox.showwarning("Export complete", "\n\n".join([message, *notices]))
        else:
            messagebox.showinfo("Export complete", message)

    def _submit(self, label, callback, function, *args):
        self.stop.clear()
        for box in (self.cols, self.field, self.term, self.limit, self.selection, self.choose):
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
        for box in (self.cols, self.term, self.limit, self.selection, self.choose):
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
            (self.cols if callback == self._show else self.go).focus_set()
        elif not self.pending:
            self.opener.focus_set()

    def _deliver(self, result, callback):
        """A late cancellation must not hide an already published export."""
        try:
            value = result.result()
            if callback == self._saved or not self.stop.is_set():
                callback(value)
            else:
                self.status.set("Cancelled. No files published.")
        except Cancelled as exc:
            self.status.set(str(exc))
        except InterruptedError as exc:
            if not self.closing:
                messagebox.showerror("Could not finish", str(exc))
        except Exception as exc:
            self.status.set("Stopped. Check the input and try again.")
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
