"""Small Linux runner for sequential checks declared by Python callers."""

import fcntl
import hashlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Step:
    name: str
    command: tuple[str, ...]
    sources: tuple[Path, ...]
    inputs: tuple[Path, ...]
    outputs: tuple[str, ...]
    timeout_seconds: float
    config: dict = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)


class RunnerError(RuntimeError):
    pass


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write(path, value):
    data = _encode({"data": value, "sha256": _digest(_encode(value))}) + b"\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read(path):
    try:
        record = json.loads(path.read_bytes())
        value = record["data"]
        if isinstance(value, dict) and record["sha256"] == _digest(_encode(value)):
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {}


def _lock(stream, mode):
    try:
        fcntl.flock(stream, mode | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise RunnerError("run directory is locked") from exc


def _environment(step):
    return {"PATH": os.defpath, "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", **step.env}


def _files(paths):
    return {str(path.resolve()): _sha(path) for path in paths}


def _outputs(folder, names):
    paths = [folder / name for name in names]
    if any(path.is_symlink() or not path.is_file() for path in paths):
        raise RunnerError("missing or non-regular expected output")
    return {path.name: _sha(path) for path in paths}


def _run_process(step, folder, previous, lock_fd):
    environment = _environment(step)
    environment["OPT01_PREVIOUS"] = str(previous) if previous else ""
    started = time.monotonic()
    with (folder / "step.log").open("wb") as log:
        process = subprocess.Popen(
            step.command, cwd=folder, env=environment, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True, pass_fds=(lock_fd,),
        )
        reason = ""
        try:
            while True:
                if time.monotonic() - started >= step.timeout_seconds:
                    reason = "step timed out"
                    break
                pid, wait_status, usage = os.wait4(process.pid, os.WNOHANG)
                if pid:
                    break
                time.sleep(0.01)
        except KeyboardInterrupt:
            reason = "step interrupted"
        finally:
            if reason:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, wait_status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(wait_status)
    metrics = {
        "elapsed_seconds": round(time.monotonic() - started, 6),
        "peak_rss_kib": usage.ru_maxrss,
        "rss_scope": "Linux wait4 child accounting, not total process group RSS",
    }
    if reason:
        return "interrupted", reason, metrics
    if process.returncode:
        return "error", f"exit code {process.returncode}", metrics
    return "executed", "", metrics


class Runner:
    """Own one result directory. Invocation accepts only a Python declaration."""

    def __init__(self, root, steps, *, blender=None):
        self.root = Path(root).resolve()
        self.steps = tuple(steps)
        self.names = [step.name for step in self.steps]
        self.summary = self.root / "summary.json"
        if not self.steps or len(set(self.names)) != len(self.names):
            raise ValueError("expected at least one step with a unique name")
        for step in self.steps:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", step.name):
                raise ValueError("invalid step name")
            if not step.outputs or len(set(step.outputs)) != len(step.outputs) or any(
                not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name) or name == "step.log"
                for name in step.outputs
            ):
                raise ValueError("expected distinct output basenames other than step.log")
            if not step.command or not Path(step.command[0]).is_absolute():
                raise ValueError("expected an absolute executable path")
            if not math.isfinite(step.timeout_seconds) or step.timeout_seconds <= 0:
                raise ValueError("expected a positive, finite timeout")
        if blender is not None and (len(blender) != 2 or not all(blender)):
            raise ValueError("expected Blender version and build identifier")
        system = os.uname()
        self.runtime = {
            "python": sys.version,
            "python_executable": sys.executable,
            "system": [system.sysname, system.release, system.machine],
            "blender": dict(zip(("version", "build"), blender)) if blender else None,
            "runner_sha256": _sha(Path(__file__)),
        }

    def _fingerprint(self, step, previous):
        return _digest(_encode({
            "name": step.name, "command": step.command, "sources": _files(step.sources),
            "inputs": _files(step.inputs), "outputs": step.outputs,
            "timeout_seconds": step.timeout_seconds, "config": step.config,
            "environment": _environment(step), "runtime": self.runtime,
            "previous": {key: previous[key] for key in ("fingerprint", "outputs")} if previous else None,
        }))

    def _pointer(self, step):
        return self.root / "steps" / f"{step.name}.json"

    def _journal(self, event_id):
        return self.root / "journal" / f"{event_id}.json"

    def _folder(self, event_id):
        return self.root / "attempts" / event_id

    def _valid(self, step, fingerprint):
        event_id = _read(self._pointer(step)).get("attempt")
        if not isinstance(event_id, str) or not re.fullmatch(r"[0-9a-f]{32}", event_id):
            return {}
        record = _read(self._journal(event_id))
        if (record.get("state"), record.get("attempt"), record.get("step"), record.get("fingerprint")) != (
            "executed", event_id, step.name, fingerprint
        ):
            return {}
        try:
            if record.get("outputs") == _outputs(self._folder(event_id), step.outputs):
                return record
        except (OSError, RunnerError):
            pass
        return {}

    def _view(self, state, reason, new=(), reused=()):
        return {
            "state": state, "reason": reason, "new": len(new), "reused": len(reused),
            "results": str(self.summary),
        }

    def _verified_prefix(self, expected):
        valid = {}
        previous = {}
        for step in self.steps[:len(expected)]:
            try:
                record = self._valid(step, self._fingerprint(step, previous))
            except OSError as exc:
                return valid, f"step {step.name}: {exc}"
            if not record or record["attempt"] != expected.get(step.name):
                return valid, f"step {step.name} is stale or damaged"
            previous = record
            valid[step.name] = record["attempt"]
        return valid, ""

    def _status(self):
        summary = _read(self.summary)
        if not summary:
            return self._view("incomplete", "missing or damaged summary")
        recorded = summary.get("records")
        if not isinstance(recorded, dict):
            return self._view("incomplete", "invalid summary records")
        valid, reason = self._verified_prefix(recorded)
        if summary.get("runtime") != self.runtime or recorded != valid:
            return self._view("incomplete", reason or "summary or step records are stale or damaged")
        new, reused = summary.get("new"), summary.get("reused")
        if (not isinstance(new, list) or not isinstance(reused, list)
                or len(new + reused) != len(valid) or any(name not in new + reused for name in valid)):
            return self._view("incomplete", "invalid summary counts")
        if summary.get("state") == "complete" and summary.get("reason") == "" and list(valid) == self.names:
            return self._view("complete", "", new, reused)
        return self._view("incomplete", summary.get("reason") or "steps are missing", new, reused)

    def status(self):
        try:
            with (self.root / ".lock").open("rb") as lock:
                _lock(lock, fcntl.LOCK_SH)
                return self._status()
        except (FileNotFoundError, RunnerError) as exc:
            reason = str(exc) if isinstance(exc, RunnerError) else "run directory has no records"
            return self._view("incomplete", reason)

    def _execute(self, step, fingerprint, previous, records, lock_fd):
        attempt = uuid.uuid4().hex
        folder = self._folder(attempt)
        folder.mkdir()
        record = {
            "step": step.name, "attempt": attempt, "fingerprint": fingerprint,
            "state": "running", "runtime": self.runtime,
        }
        journal = self._journal(attempt)
        _write(journal, record)
        _write(self._pointer(step), {"attempt": attempt})
        started = time.monotonic()
        try:
            state, reason, metrics = _run_process(
                step, folder, self._folder(previous["attempt"]) if previous else None, lock_fd,
            )
            record.update(metrics)
            if state == "executed":
                outputs = _outputs(folder, step.outputs)
                _, dependency_error = self._verified_prefix(records)
                if dependency_error:
                    raise RunnerError(f"dependency changed during the step: {dependency_error}")
                if self._fingerprint(step, previous) != fingerprint:
                    raise RunnerError("inputs changed during the step")
                record["outputs"] = outputs
        except KeyboardInterrupt:
            state, reason = "interrupted", "step interrupted"
        except (OSError, RunnerError) as exc:
            state, reason = "error", str(exc)
        record.setdefault("elapsed_seconds", round(time.monotonic() - started, 6))
        record.setdefault("peak_rss_kib", None)
        record.setdefault("rss_scope", "Linux wait4 child accounting, not total process group RSS")
        record.update(state=state, reason=reason)
        _write(journal, record)
        return record

    def run(self, mode, *, pause_after=None):
        if mode not in ("start", "resume") or pause_after not in (None, *self.names):
            raise ValueError("invalid mode or pause step")
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".lock").open("ab") as lock:
            _lock(lock, fcntl.LOCK_EX)
            initialized = (self.root / "steps").exists() or self.summary.exists()
            if mode == "start" and initialized:
                raise RunnerError("results already exist, use resume")
            for name in ("steps", "attempts", "journal"):
                (self.root / name).mkdir(exist_ok=True)
            for path in (self.root / "journal").glob("*.json"):
                event = _read(path)
                if event.get("state") == "running":
                    _write(path, dict(event, state="interrupted", reason="previous runner stopped"))
            return self._run_steps(pause_after, lock.fileno())

    def _run_steps(self, pause_after, lock_fd):
        previous = {}
        records = {}
        new, reused = [], []
        reason = ""
        for step in self.steps:
            _, reason = self._verified_prefix(records)
            if reason:
                break
            try:
                fingerprint = self._fingerprint(step, previous)
            except OSError as exc:
                reason = f"{step.name}: {exc}"
                break
            record = self._valid(step, fingerprint)
            if record:
                reused.append(step.name)
                _write(self._journal(uuid.uuid4().hex), {
                    "step": step.name, "state": "reused", "attempt": record["attempt"],
                })
            else:
                record = self._execute(step, fingerprint, previous, records, lock_fd)
                if record["state"] != "executed":
                    reason = f"{step.name}: {record['reason']}"
                    break
                new.append(step.name)
            previous = record
            records[step.name] = previous["attempt"]
            if step.name == pause_after and step.name != self.names[-1]:
                reason = f"paused after {step.name}"
                break
        valid, chain_error = self._verified_prefix(records)
        if chain_error:
            # Attempts after a broken dependency may have consumed stale data.
            for attempt in list(records.values())[len(valid) + 1:]:
                journal = self._journal(attempt)
                record = _read(journal)
                if record:
                    _write(journal, dict(record, state="error", reason=chain_error))
            new = [name for name in new if name in valid]
            reused = [name for name in reused if name in valid]
        reason = reason or chain_error
        state = "complete" if not reason and len(valid) == len(self.steps) else "incomplete"
        _write(self.summary, {
            "state": state, "reason": reason, "records": valid,
            "new": new, "reused": reused, "runtime": self.runtime,
        })
        return self._view(state, reason, new, reused)
