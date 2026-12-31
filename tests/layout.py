"""Measure layout at simulated Tk scales. Requires a mapped desktop."""
import file_whittle as ui

for percent in (100, 125, 150, 200):
    root = ui.tk.Tk()
    root.tk.call('tk', 'scaling', percent * 96 / 7200)
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
        ui.font.nametofont(name).configure(size=10)
    app = ui.Window(root)
    try:
        root.geometry('%dx%d' % root.minsize())
        root.update()
        print(percent, root.winfo_geometry(), 'mapped', root.winfo_ismapped(), flush=True)
        assert root.winfo_ismapped()
        for widget in (app.cols, app.field, app.term, app.limit, app.table,
                       app.header_view, app.go, app.cancel, app.opener):
            assert widget.winfo_ismapped(), widget
            assert widget.winfo_width() > 30 and widget.winfo_height() > 10, widget
            if widget not in (app.cols, app.table):
                assert widget.winfo_height() >= widget.winfo_reqheight(), widget
        assert app.opener.tk_focusNext() == app.cols
    finally:
        app.close()
