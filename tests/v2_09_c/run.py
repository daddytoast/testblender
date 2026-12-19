"""One sequential, bounded C1-L1 run. Execute with python3 -B from the project root."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import sys
import tempfile
import time
import traceback

from .cases import ORDER, run_case, run_fix

FIXES = ("F01", "F02")
ALL = ORDER + FIXES

OUT = Path("/home/dev/nakladka-catalogs/implementation_v2_09_c1_fix")
CONFIG = dict(seconds=120, bytes=2**30, q=2, epsilon=.02, mm=1e-8, rotation=1e-10)
SOURCES = sorted(p for prefix in ("scripts", "tests")
                 for p in Path(prefix, "v2_09_c").glob("*.py"))


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False).encode() + b"\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint():
    inputs = Path(__file__).with_name("cases.py")
    sources = SOURCES + sorted(Path("scripts/v2_09_b").glob("*.py"))
    return dict(code=sha(encode({str(p): sha(p.read_bytes()) for p in sources})),
                inputs=sha(inputs.read_bytes()), settings=sha(encode(CONFIG)),
                python=sha(sys.version.encode()))


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def usable(path, name, stamp):
    try:
        record = json.loads(path.read_bytes())
        case = record["case"]
        if (sha(encode(case)) == record["sha256"] and case["id"] == name
                and case["fingerprint"] == stamp and case["status"] == "PASS"
                and case["checks"] and all(c["passed"] is True for c in case["checks"])):
            return record
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def collect(root, stamp):
    return {name: record for name in ALL
            if (record := usable(root/(name+".json"), name, stamp))}


def status(root, stamp):
    try:
        report = json.loads((root/"results.json").read_bytes())
    except (OSError, ValueError):
        return "incomplete: missing or unreadable results.json"
    if not isinstance(report, dict) or report.get("state") != "complete":
        return "incomplete: state"
    records = collect(root, stamp)
    if len(records) != len(ALL):
        return "incomplete: invalid " + ", ".join(k for k in ALL if k not in records)
    try:
        if (not isinstance(report["new"], list) or not isinstance(report["reused"], list)
                or report["python"] != sys.version or report["config"] != CONFIG
                or report["motion"] != "unknown" or report["realStatus"] != "unknown"
                or sorted(report["new"] + report["reused"]) != sorted(ALL)):
            return "incomplete: metadata"
        for section, names in (("cases", ORDER), ("fixes", FIXES)):
            if encode(report[section]) != encode({k: records[k] for k in names}):
                return "incomplete: inconsistent " + section
    except (KeyError, TypeError, ValueError):
        return "incomplete: invalid summary"
    return "complete"


def assemble(root, stamp, reused, new, complete=False, elapsed=0):
    records = collect(root, stamp)
    result = dict(state="incomplete", python=sys.version, config=CONFIG,
                  reused=reused, new=new, cases={}, fixes={}, motion="unknown", realStatus="unknown")
    for k in reused + new:
        record = records.get(k)
        if record is None:
            record = json.loads((root/(k+".json")).read_bytes())
        result["cases" if k in ORDER else "fixes"][k] = record
    if complete and len(records) == len(ALL) and sorted(reused+new) == sorted(ALL):
        result["state"] = "complete"
    result.update(seconds=elapsed, peak_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    save(root/"results.json", result)
    return result


def test_recovery(root, stamp):
    """F03: only copies of small records. No geometry or nested runner."""
    checks = []

    def expect(title, expected, actual):
        checks.append(dict(check=title, expected=expected, actual=actual, passed=expected == actual))
        if expected != actual:
            raise AssertionError((title, expected, actual))

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for k in ALL:
            shutil.copyfile(root/(k+".json"), folder/(k+".json"))
        path = folder/"results.json"
        expect("missing", "incomplete: missing or unreadable results.json", status(folder, stamp))
        path.write_bytes(b"{")
        expect("truncated", "incomplete: missing or unreadable results.json", status(folder, stamp))
        report = assemble(folder, stamp, list(ALL), [])
        expect("interrupted", "incomplete: state", status(folder, stamp))
        save(path, dict(report, state="complete", cases={}))
        expect("empty", "incomplete: inconsistent cases", status(folder, stamp))
        report["cases"]["T04"]["case"]["status"] = "FAIL"
        save(path, dict(report, state="complete"))
        expect("mismatch", "incomplete: inconsistent cases", status(folder, stamp))
        recovered = assemble(folder, stamp, list(collect(folder, stamp)), [], complete=True)
        expect("recovered", "complete", status(folder, stamp))
        expect("new", [], recovered["new"])
        expect("reused", list(ALL), recovered["reused"])
        (folder/"T05.json").write_bytes(b"{}")
        expect("invalid record", "incomplete: invalid T05", status(folder, stamp))
        intact = collect(folder, stamp)
        expect("only scheduled", ["T05"], [k for k in ALL if k not in intact])
    save(root/"F03.json", dict(id="F03", status="PASS", fingerprint=stamp, checks=checks))


def execute(mode):
    if mode == "start":
        OUT.mkdir()
        (OUT/"run.lock").touch(exist_ok=False)
    if mode == "status" and not (OUT/"run.lock").is_file():
        print("incomplete: no run")
        return
    with (OUT/"run.lock").open("r") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if mode == "status":
                print("running")
                return
            raise SystemExit("already running")
        stamp = fingerprint()

        def path(name):
            return OUT/(name+".json")

        if mode == "status":
            print(status(OUT, stamp))
            return
        signal.alarm(CONFIG["seconds"])
        resource.setrlimit(resource.RLIMIT_AS, (CONFIG["bytes"], CONFIG["bytes"]))
        start = time.monotonic()
        cached = collect(OUT, stamp) if mode == "resume" else {}
        reused, new = [], []
        with (OUT/"progress.log").open("a", buffering=1) as log:
            print(mode, stamp["code"], file=log)
            for name in ORDER[:3] if mode == "start" else ALL:
                record = cached.get(name)
                if record:
                    reused.append(name)
                    print(name, "reuse PASS", file=log)
                else:
                    checks = []
                    case = dict(id=name, fingerprint=stamp, checks=checks, status="FAIL",
                                motion="unknown", realStatus="unknown")
                    try:
                        (run_case if name in ORDER else run_fix)(name, checks)
                        if checks and all(c["passed"] for c in checks):
                            case["status"] = "PASS"
                    except Exception:
                        case["error"] = traceback.format_exc()
                    record = dict(case=case, sha256=sha(encode(case)))
                    save(path(name), record)
                    new.append(name)
                    print(name, case["status"], file=log)
            if fingerprint() != stamp:
                raise SystemExit("changed inputs")
            failures = [k for k in new if not usable(path(k), k, stamp)]
            if mode == "resume" and not failures and (new or not path("F03").exists()):
                test_recovery(OUT, stamp)
                print("F03 PASS (temporary records)", file=log)
            result = assemble(OUT, stamp, reused, new, mode == "resume", time.monotonic()-start)
            print(result["state"], "reused", len(reused), "new", len(new), file=log)
            print(result["state"], "failed", failures)
            if failures:
                raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("start", "status", "resume"))
    execute(parser.parse_args().mode)
