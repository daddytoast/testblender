"""Two bounded headless stages. Use python3 -B from the project root."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import tempfile
import time

OUT = Path("/home/dev/nakladka-catalogs/implementation_v2_09_c1_l2")
ROOT = Path("/home/dev/testblender-v2")
SOURCES = sorted(p for prefix in ("scripts", "tests")
                 for p in Path(prefix, "v2_09_c/l2").glob("*.py"))
BLENDER = Path(shutil.which("blender")).resolve()
FLAGS = ["--background", "--factory-startup", "--disable-autoexec", "--offline-mode",
         "--python-exit-code", "1"]
TASK = OUT.parent/"task_c1_l2.md"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dependencies():
    paths = SOURCES + [TASK, BLENDER] + sorted(Path("scripts/v2_09_b").glob("*.py"))
    for line in TASK.read_text().split("```text\n")[1].split("```")[0].splitlines():
        p = Path(line[66:])
        assert sha(p) == line[:64], p
        paths.append(p)
    return dict(files={str(p):sha(p) for p in paths}, flags=FLAGS, version="5.1.2", timeout=180)


def atomic(name, value):
    with tempfile.NamedTemporaryFile(dir=OUT, mode="w", delete=False) as f:
        json.dump(value, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, OUT/name)


def read(path):
    return json.loads(path.read_bytes())


def passed(folder, stage):
    record = read(folder/(stage+".json"))
    assert record["blender"] == "5.1.2"
    checks = record["checks"]
    expected = range(1,5) if stage == "create" else range(5,7)
    assert set(checks) == {f"L2-{i:02}" for i in expected}
    assert all(rows and all(c["passed"] is True for c in rows) for rows in checks.values())
    return checks


def run(stage, lock, scene=None):
    folder = Path(tempfile.mkdtemp(prefix=stage+"-", dir=OUT))
    cmd = [str(BLENDER), *FLAGS]
    if scene:
        cmd.append(str(scene))
    cmd.extend(["-P", str(ROOT/"tests/v2_09_c/l2/scene.py"), "--", stage, str(folder)])
    with tempfile.TemporaryDirectory(dir=OUT) as profile, (folder/"blender.log").open("xb") as log:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1")
        for key in ("HOME","TMPDIR","XDG_CONFIG_HOME","XDG_CACHE_HOME","XDG_DATA_HOME",
                    "XDG_STATE_HOME","XDG_RUNTIME_DIR","BLENDER_USER_RESOURCES"):
            path = Path(profile)/key
            path.mkdir(mode=0o700)
            env[key] = str(path)
        start = time.monotonic()
        child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                 env=env, pass_fds=(lock.fileno(),))
        try:
            code = child.wait(timeout=180)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
        elapsed = time.monotonic()-start
    # ru_maxrss for RUSAGE_CHILDREN is the cumulative maximum across both stages.
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    info = dict(stage=stage, code=code, seconds=elapsed, max_child_KiB=peak, command=cmd)
    if code == 0:
        info["peak_KiB"] = read(folder/(stage+".json"))["peak_KiB"]
    atomic(folder.name+"/process.json", info)
    if code:
        raise RuntimeError(str(folder)+": "+(folder/"blender.log").read_text()[-1100:])
    passed(folder, stage)
    return folder


def hashes(folder):
    return {p.name:sha(p) for p in folder.iterdir() if p.is_file()}


def verified(stamp):
    marker = read(OUT/"checkpoint.json")
    first = OUT/marker["folder"]
    assert marker["dependencies"] == stamp and marker["outputs"] == hashes(first)
    assert (first/"base.blend").is_file() and read(first/"process.json")["code"] == 0
    passed(first, "create")
    return first


def finished(first):
    result = read(OUT/"results.json")
    second = OUT/result["second"]
    assert result["checkpoint"] == sha(OUT/"checkpoint.json")
    assert result["outputs"] == hashes(second) and result["state"] == "complete"
    assert result["checks"] == passed(first,"create") | passed(second,"reopen")
    return second


def main(mode):
    assert __debug__ and Path.cwd() == ROOT
    if mode == "start":
        OUT.mkdir()
        (OUT/"run.lock").touch(exist_ok=False)
    if not (OUT/"run.lock").exists():
        print("incomplete: missing run")
        return
    with (OUT/"run.lock").open() as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("running")
            return
        stamp = dependencies()
        if mode == "status":
            try:
                finished(verified(stamp))
            except (OSError, KeyError, TypeError, ValueError, AssertionError):
                print("incomplete")
            else:
                print("complete")
            return
        with (OUT/"progress.log").open("a", buffering=1) as log:
            try:
                if mode == "resume" and (OUT/"checkpoint.json").exists():
                    first = verified(stamp)
                    if (OUT/"results.json").exists():
                        finished(first)
                        print("already complete")
                        return
                    print("reuse", first.name, file=log)
                else:
                    first = run("create", lock)
                    assert stamp == dependencies()
                    atomic("checkpoint.json", dict(folder=first.name, dependencies=stamp, outputs=hashes(first)))
                    print("create PASS", first.name, file=log)
                second = run("reopen", lock, first/"base.blend")
                assert stamp == dependencies() and verified(stamp) == first
                checks = passed(first,"create") | passed(second,"reopen")
                atomic("results.json", dict(state="complete", checks=checks, motion="unknown",
                       realStatus="unknown", checkpoint=sha(OUT/"checkpoint.json"),
                       first=first.name, second=second.name, outputs=hashes(second),
                       resources=[read(p/"process.json") for p in (first,second)]))
                print("reopen PASS", second.name, file=log)
                print("complete", len(checks))
            except Exception as exc:
                print("incomplete", repr(exc), file=log)
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("start","resume","status"))
    main(parser.parse_args().mode)
