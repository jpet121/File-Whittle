import os,sys,ctypes as C,subprocess,time,hashlib,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import file_whittle as ui
from ctypes import wintypes as W
print("Non-interactive Windows test",sys.version,flush=True)
for name in ("engine.py","file_whittle.py","scripts/build.cmd","docs/Quickstart.txt","File Whittle-Windows-x64.zip"):
    f=Path(name)
    print(hashlib.sha256(f.read_bytes()).hexdigest(),name,f.stat().st_size,flush=True)
root=ui.tk.Tk()
app=ui.Window(root)
root.update()
assert any(w.cget("text")=="File Whittle" for box in root.winfo_children() for w in box.winfo_children() if isinstance(w,ui.tk.Label))
print("PASS File Whittle heading")
assert root.title()=="File Whittle" and app.go.instate(["disabled"])
assert root.tk.call("tk","windowingsystem")=="win32"
print("PASS Tk win32 startup and disabled export",root.winfo_geometry(),flush=True)
folder=Path("Test folder \u03a9").absolute()
folder.mkdir(exist_ok=True)
source=SimpleNamespace(path=folder/"Demo.tsv.gz",stamp=SimpleNamespace(st_size=500),header=["Item","Area"],labels=["1 Item","2 Area"],sample=[["sample","West"]])
def wait_for_idle():
    until=time.monotonic()+10
    while app.cancel.instate(["!disabled"]):
        assert time.monotonic()<until
        root.update()
        time.sleep(.02)
errors=[]
with patch.object(ui.messagebox,"showerror",side_effect=lambda *args:errors.append(args)),patch.object(ui.filedialog,"askopenfilename",return_value=str(source.path)),patch.object(ui,"preview",return_value=source):
    app.open()
    wait_for_idle()
    assert not errors and app.go.instate(["!disabled"])
    assert app.cols.curselection()==(0,1) and len(app.table.get_children())==1
    app.toggle()
    app.go.invoke()
    assert errors.pop()[0]=="No columns"
    app.cols.selection_set(0)
    app.limit.insert(0,"0")
    app.go.invoke()
    assert errors.pop()[0]=="Rows per file"
    app.limit.delete(0,"end")
    app.limit.insert(0,"50")
    app.term.insert(0,"West")
    app.field.current(1)
    with patch.object(ui.filedialog,"askdirectory",return_value=str(folder)):
        app.destination()
    with patch.object(ui,"scan",return_value=(1,1,0,0,1,30,"mock")),patch.object(ui.messagebox,"askokcancel",return_value=True) as ask,patch.object(ui,"export",return_value=folder) as export,patch.object(ui.messagebox,"showinfo") as info:
        app.go.invoke()
        wait_for_idle()
        assert not errors and app.job.columns==(0,) and app.job.term=="West"
        assert (app.job.limit,app.job.field,app.job.dest)==(50,1,folder)
        assert ask.called and export.called and info.called
    print("PASS mocked preview, column controls, invalid options, filter, split, Unicode destination, confirmation and completion",flush=True)
    def cancel_scan(job,stop,progress):
        assert stop.wait(3)
        raise InterruptedError("Cancelled")
    with patch.object(ui,"scan",side_effect=cancel_scan):
        app.go.invoke()
        app.cancel.invoke()
        wait_for_idle()
        assert errors.pop()[1]=="Cancelled" and app.go.instate(["!disabled"])
    print("PASS background Cancel and recovery",flush=True)
app.close()
with zipfile.ZipFile("File Whittle-Windows-x64.zip") as archive:
    assert archive.testzip() is None
    archive.extractall(folder)
exe=folder/"File Whittle"/"File Whittle.exe"
env=os.environ.copy()
env["PATH"]=r"C:\Windows\System32;C:\Windows"
for key in ("PYTHONHOME","PYTHONPATH","TCL_LIBRARY","TK_LIBRARY","VIRTUAL_ENV"):
    env.pop(key,None)
u=C.windll.user32
callback=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
windows={}
@callback
def inspect_window(hwnd,_):
    pid=W.DWORD()
    u.GetWindowThreadProcessId(hwnd,C.byref(pid))
    if pid.value==proc.pid:
        title=C.create_unicode_buffer(512)
        u.GetWindowTextW(hwnd,title,512)
        windows[title.value]=hwnd
    return True
startup=subprocess.STARTUPINFO()
startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
startup.wShowWindow=1
with subprocess.Popen([str(exe)],cwd=folder,env=env,startupinfo=startup) as proc:
    try:
        for _ in range(300):
            u.EnumWindows(inspect_window,0)
            if "File Whittle" in windows or proc.poll() is not None:
                break
            time.sleep(.1)
        print("Native windows",windows,"exit",proc.poll(),flush=True)
        hwnd=windows["File Whittle"]
        time.sleep(2)
        assert u.IsWindow(hwnd)
        windows.clear()
        u.EnumWindows(inspect_window,0)
        hwnd=windows["File Whittle"]
        print("Window visible before explicit show",u.IsWindowVisible(hwnd))
        if not u.IsWindowVisible(hwnd):
            u.ShowWindowAsync(hwnd,5)
            time.sleep(1)
        bounds=W.RECT()
        assert u.GetClientRect(hwnd,C.byref(bounds))
        print("Visible after show",u.IsWindowVisible(hwnd),"client",bounds.right,bounds.bottom)
        assert u.IsWindowVisible(hwnd) and bounds.right>=760 and bounds.bottom>=570
        assert not u.IsHungAppWindow(hwnd)
        assert u.PostMessageW(hwnd,0x10,0,0)
        assert proc.wait(timeout=10)==0
        print("PASS extracted EXE startup from Unicode folder, responsive window and WM_CLOSE, no Python on PATH")
    finally:
        if proc.poll() is None:
            proc.kill()
