import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import file_whittle as ui
root=ui.tk.Tk()
app=ui.Window(root)
root.update()
assert any(w.cget("text")=="File Whittle" for box in root.winfo_children() for w in box.winfo_children() if isinstance(w,ui.tk.Label))
print("PASS File Whittle heading")
assert root.title()=="File Whittle" and app.go.instate(["disabled"])
assert root.tk.call("tk","windowingsystem")=="x11"
print("PASS Tk x11 startup and disabled export",root.winfo_geometry(),flush=True)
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
import engine, threading
estimate=(0,0,0,0,1,0,"mock")
def simulated(job,stop,progress,stage):
    assert stage.name.startswith("File Whittle-incomplete-")
    return estimate
with patch.object(engine,'scan',side_effect=simulated):
    result=engine.export(app.job,estimate,threading.Event(),[0])
    assert result.name.startswith("File Whittle-") and result.is_dir()
    result.rmdir()
print("PASS staged and published folder names with simulated scan")
