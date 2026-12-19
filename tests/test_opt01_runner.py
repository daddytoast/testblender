"""Synthetic OPT-01 acceptance and a two-step command-line demonstration."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve()
sys.path.insert(0, str(SOURCE.parents[1]))
from scripts.opt01_runner import Runner, RunnerError, Step


def initialize(root):
    root.mkdir(parents=True, exist_ok=True)
    for name in ("A", "B"):
        try:
            with (root / f"{name}.txt").open("x") as stream:
                stream.write(name.lower())
        except FileExistsError:
            pass


def demo(root):
    root = root.resolve()
    return Runner(root, [
        Step(
            name=name,
            command=(sys.executable, "-B", str(SOURCE), "worker", str(root), name),
            sources=(SOURCE,),
            inputs=(root / f"{name}.txt",),
            outputs=("result.txt",),
            timeout_seconds=6 if name == "A" else 0.5,
        )
        for name in ("A", "B")
    ])


def worker(root, name):
    with (root / "calls.log").open("a") as stream:
        print(name, file=stream)
    value = (root / f"{name}.txt").read_text()
    if value == "error":
        print("synthetic error")
        return 7
    if value == "timeout":
        print("synthetic timeout", flush=True)
        time.sleep(10)
    if value == "hold":
        while not (root / "release").exists():
            time.sleep(0.01)
    if name == "B":
        previous = Path(os.environ["OPT01_PREVIOUS"]) / "result.txt"
        if value == "copy_once_bad":
            marker = root / "changed_A"
            if not marker.exists():
                marker.touch()
                previous.write_text("bad")
            value = ""
        value = previous.read_text() + value
    Path("result.txt").write_text(value)
    return 0


def counts(root):
    path = root / "calls.log"
    calls = path.read_text().splitlines() if path.exists() else []
    return {name: calls.count(name) for name in ("A", "B")}


def events(root):
    return [json.loads(path.read_text())["data"] for path in (root / "journal").glob("*.json")]


def output(root, name):
    pointer = json.loads((root / "steps" / f"{name}.json").read_text())["data"]
    return root / "attempts" / pointer["attempt"] / "result.txt"


def recovery(root, check):
    initialize(root)
    runner = demo(root)
    check(root, "pause_after_A", runner.run("start", pause_after="A"), "incomplete", 1, 0, (1, 0))
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    check(root, "status_after_pause", runner.status(), "incomplete", 1, 0, (1, 0))
    assert before == {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    check(root, "resume_B", runner.run("resume"), "complete", 1, 1, (1, 1))
    assert output(root, "B").read_text() == "ab"
    check(root, "unchanged_resume", runner.run("resume"), "complete", 0, 2, (1, 1))

    runner.summary.unlink()
    check(root, "missing_summary_status", runner.status(), "incomplete", 0, 0, (1, 1))
    assert not runner.summary.exists()
    check(root, "rebuild_missing_summary", runner.run("resume"), "complete", 0, 2, (1, 1))
    runner.summary.write_text('{"state":"complete"}')
    check(root, "damaged_summary_status", runner.status(), "incomplete", 0, 0, (1, 1))
    check(root, "rebuild_damaged_summary", runner.run("resume"), "complete", 0, 2, (1, 1))

    (root / "B.txt").write_text("B2")
    check(root, "changed_B_input", runner.run("resume"), "complete", 1, 1, (1, 2))
    assert output(root, "B").read_text() == "aB2"
    output(root, "B").write_text("corrupt")
    check(root, "damaged_B_output_status", runner.status(), "incomplete", 0, 0, (1, 2))
    check(root, "rebuild_B_output", runner.run("resume"), "complete", 1, 1, (1, 3))
    assert output(root, "B").read_text() == "aB2"
    (root / "A.txt").write_text("A2")
    check(root, "changed_A_input", runner.run("resume"), "complete", 2, 0, (2, 4))
    assert output(root, "B").read_text() == "A2B2"


def lock_contention(root, check):
    initialize(root)
    (root / "A.txt").write_text("hold")
    first = subprocess.Popen(
        (sys.executable, "-B", str(SOURCE), "start", str(root)),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        deadline = time.monotonic() + 4
        while counts(root)["A"] == 0:
            assert first.poll() is None and time.monotonic() < deadline
            time.sleep(0.01)
        runner = demo(root)
        state = runner.status()
        assert state["reason"] == "run directory is locked", state
        check(root, "status_while_locked", state, "incomplete", 0, 0, (1, 0))
        second = subprocess.run(
            (sys.executable, "-B", str(SOURCE), "start", str(root)),
            capture_output=True, text=True, timeout=3,
        )
        rejected = json.loads(second.stdout)
        assert second.returncode == 1 and rejected["reason"] == "run directory is locked", second
        check(root, "second_start_rejected", rejected, "incomplete", 0, 0, (1, 0))
    finally:
        (root / "release").touch()
        stdout, stderr = first.communicate(timeout=10)
    assert first.returncode == 0, stderr
    check(root, "owner_completed", json.loads(stdout), "complete", 2, 0, (1, 1))


def failure(root, check, trigger, journal_state, reason):
    initialize(root)
    (root / "B.txt").write_text(trigger)
    runner = demo(root)
    result = runner.run("start")
    assert reason in result["reason"], result
    check(root, trigger + "_start", result, "incomplete", 1, 0, (1, 1))
    check(root, trigger + "_status", runner.status(), "incomplete", 1, 0, (1, 1))
    failed, = (event for event in events(root) if event["state"] == journal_state)
    assert failed["step"] == "B" and failed["peak_rss_kib"] > 0
    assert (root / "attempts" / failed["attempt"] / "step.log").read_text().startswith("synthetic")
    (root / "B.txt").write_text("fixed")
    check(root, trigger + "_resume", runner.run("resume"), "complete", 1, 1, (1, 2))
    assert output(root, "B").read_text() == "afixed"


def chain_recovery(root, check, *, restore=False, drift_at_publication=False):
    initialize(root)
    (root / "A.txt").write_text("good")
    (root / "B.txt").write_text("" if drift_at_publication else "copy_once_bad")
    runner = demo(root)

    def observe(label, result, state, new, reused, actual_calls, values):
        on_disk = json.loads(runner.summary.read_text())["data"]
        actual_values = {name: output(root, name).read_text() for name in ("A", "B")}
        assert actual_values == dict(zip(("A", "B"), values)), actual_values
        assert on_disk["state"] == state and on_disk["reason"] == result["reason"], on_disk
        check(root, f"{root.name}_{label}", result, state, new, reused, actual_calls,
              disk_state=on_disk["state"], values=actual_values)

    if drift_at_publication:
        execute = runner._execute

        def finish_then_drift(step, *args):
            record = execute(step, *args)
            if step.name == "B":
                assert record["state"] == "executed", record
                output(root, "A").write_text("bad")
            return record

        with patch.object(runner, "_execute", side_effect=finish_then_drift):
            result = runner.run("start")
    else:
        result = runner.run("start")

    initial_values = ("bad", "good" if drift_at_publication else "bad")
    observe("start", result, "incomplete", 0, 0, (1, 1), initial_values)
    observe("status", runner.status(), "incomplete", 0, 0, (1, 1), initial_values)
    failed, = (event for event in events(root) if event["step"] == "B")
    assert failed["state"] == "error" and "step A is stale or damaged" in failed["reason"], failed
    if not drift_at_publication:
        assert "dependency changed during the step" in failed["reason"], failed
    if restore:
        output(root, "A").write_bytes(b"good")
        observe("restored_status", runner.status(), "incomplete", 0, 0, (1, 1),
                ("good", initial_values[1]))
    observe("resume", runner.run("resume"), "complete", 1 if restore else 2, int(restore),
            (1 if restore else 2, 2), ("good", "good"))
    observe("unchanged_resume", runner.run("resume"), "complete", 0, 2,
            (1 if restore else 2, 2), ("good", "good"))


def acceptance():
    checks = []

    def check(root, label, result, state, new, reused, actual_calls, **observations):
        assert (result["state"], result["new"], result["reused"]) == (state, new, reused), result
        observed = counts(root)
        assert tuple(observed.values()) == actual_calls, (label, observed)
        checks.append({
            "case": label, "state": state, "reason": result["reason"],
            "new": new, "reused": reused, "calls": observed,
            **observations,
        })

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="opt01-test-") as directory:
        root = Path(directory)
        recovery(root / "recovery", check)
        lock_contention(root / "lock", check)
        failure(root / "error", check, "error", "error", "exit code 7")
        failure(root / "timeout", check, "timeout", "interrupted", "timed out")
        chain_recovery(root / "chain", check)
        chain_recovery(root / "chain_restored", check, restore=True)
        chain_recovery(root / "chain_publication", check, restore=True, drift_at_publication=True)
        journals = {path.name: events(path) for path in root.iterdir()}
        for history in journals.values():
            assert all(event.get("elapsed_seconds", 0) >= 0 for event in history)
            assert all(event.get("peak_rss_kib", 1) > 0 for event in history)
    print(json.dumps({
        "state": "PASS", "elapsed_seconds": round(time.monotonic() - started, 6),
        "checks": checks, "journal": journals,
    }, ensure_ascii=False, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("test")
    for mode in ("start", "status", "resume", "worker"):
        subparser = modes.add_parser(mode, help=argparse.SUPPRESS if mode == "worker" else None)
        subparser.add_argument("root", type=Path)
        if mode == "worker":
            subparser.add_argument("step", choices=("A", "B"))
        elif mode == "start":
            subparser.add_argument("--pause-after", choices=("A", "B"))
    args = parser.parse_args()
    if args.mode == "test":
        return acceptance()
    if args.mode == "worker":
        return worker(args.root, args.step)
    runner = demo(args.root)
    if args.mode == "start":
        initialize(args.root)
    pause = getattr(args, "pause_after", None)
    try:
        result = runner.status() if args.mode == "status" else runner.run(args.mode, pause_after=pause)
    except RunnerError as exc:
        result = {
            "state": "incomplete", "reason": str(exc), "new": 0, "reused": 0,
            "results": str(runner.summary),
        }
    print(json.dumps(result, ensure_ascii=False))
    acceptable = args.mode == "status" or result["state"] == "complete" or (
        pause is not None and result["reason"] == f"paused after {pause}"
    )
    return 0 if acceptable else 1


if __name__ == "__main__":
    raise SystemExit(main())
