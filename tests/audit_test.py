"""Run the 26 engine checks without writing to the source tree."""
import json
import runpy
import sys
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main():
    if not __debug__:
        raise RuntimeError("Run without optimization so assertions are active.")
    project = Path(__file__).resolve().parent
    script = project / "compare.py"
    with TemporaryDirectory() as scratch, chdir(scratch):
        with patch.object(sys, "path", [str(project.parent), str(project), *sys.path]), \
             patch.object(sys, "argv", [str(script), "audit"]):
            runpy.run_path(str(script), run_name="__main__")
        outcome = json.loads(Path("audit.json").read_text())
        assert len(outcome["tests"]) == 26
        assert set(outcome["tests"].values()) == {"pass"}


if __name__ == "__main__":
    main()
