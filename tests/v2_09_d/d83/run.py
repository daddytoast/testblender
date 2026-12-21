"""Build the portable ZIP and run two isolated Blender integration steps."""
import argparse
import io
import json
import os
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.opt01_runner import Runner, Step

OUT = Path("/home/dev/nakladka-catalogs/d8_3")
INSTALL = OUT / "nakladka_d83.zip"
BLENDER = Path("/home/dev/apps/blender-5.1.2-linux-x64/blender")
PACKAGE = ROOT / "addons/v2_09_d/nakladka_d83"
FILES = {f"nakladka_d83/{name}.py": PACKAGE / f"{name}.py" for name in ("__init__", "geometry", "library", "pilot", "assemblies", "bands", "projection", "selection")}
FILES["nakladka_d83/catalog.json"] = PACKAGE / "catalog.json"
PROFILE = """
from pathlib import Path
import os, sys
for key in ('HOME','TMPDIR','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME',
            'XDG_STATE_HOME','XDG_RUNTIME_DIR','BLENDER_USER_RESOURCES'):
    path = Path.cwd()/key
    path.mkdir(mode=0o700)
    os.environ[key] = str(path)
os.execv(sys.argv[1], sys.argv[1:])
"""


def package(mode):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, path in FILES.items():
            archive.writestr(zipfile.ZipInfo(name), path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    data = buffer.getvalue()
    if mode == "start":
        OUT.mkdir(exist_ok=True)
        with INSTALL.open("xb") as target:
            target.write(data)
    elif INSTALL.read_bytes() != data:
        if mode != "resume":
            raise ValueError("ZIP differs from sources")
        import hashlib
        previous = OUT / ("previous-" + hashlib.sha256(INSTALL.read_bytes()).hexdigest() + ".zip")
        if not previous.exists():
            os.link(INSTALL, previous)
        pending = OUT / "pending.zip"
        with pending.open("xb") as target:
            target.write(data)
        pending.replace(INSTALL)
    with zipfile.ZipFile(INSTALL) as archive:
        assert archive.testzip() is None and set(archive.namelist()) == set(FILES)
        for name, path in FILES.items():
            assert archive.read(name) == path.read_bytes()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("start", "status", "resume"))
    mode = parser.parse_args().mode
    package(mode)
    steps = []
    for name in ("A", "B"):
        script = HERE / f"stage_{name.lower()}.py"
        common = HERE / "check.py"
        command = (sys.executable, "-B", "-c", PROFILE, str(BLENDER), "--background",
                   "--factory-startup", "--disable-autoexec", "--offline-mode",
                   "--python-exit-code", "1", "-P", str(common), "--", str(script), str(INSTALL))
        inputs = (BLENDER, INSTALL)
        outputs = ("a.json", "assembly.blend")
        if name == "A":
            inputs += (Path("/home/dev/nakladka-catalogs/d7_3/assembly_example.json"),)
            command += (str(inputs[-1]),)
        if name == "B":
            outputs = ("b.json",)
        sources = (Path(__file__).resolve(), common, script, *FILES.values())
        steps.append(Step(name, command, sources, inputs, outputs, 180, env={"OPENBLAS_NUM_THREADS": "1"}))
    runner = Runner(OUT / "checks", steps, blender=("5.1.2", "ec6e62d40fa9"))
    result = runner.status() if mode == "status" else runner.run(mode)
    print(json.dumps(result))
    return int(result["state"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
