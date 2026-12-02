"""One bounded-lived JSON Lines subprocess per acquisition operation."""
from __future__ import annotations

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext, suppress

from beliefs.identity import v1
from science.refusal import Refusal, Refused

__all__ = ["worker_for"]


class _Worker:
    def __init__(self, process, pool, identity, limit):
        self.process, self.pool, self.identity, self.limit = process, pool, identity, limit

    def send(self, frame):
        self.process.stdin.write(v1.encode(frame) + b"\n")
        self.process.stdin.flush()

    def recv(self):
        line = self.process.stdout.readline(4 * 1024**2)
        if not line.endswith(b"\n"):
            raise ValueError("missing or oversized successor frame")
        frame = json.loads(line)
        if not isinstance(frame, dict):
            raise ValueError("expected an object from quarry")
        return frame

    def identity_check(self, frame, context):
        actual = frame.get("identity")
        if not isinstance(actual, str):
            raise ValueError("missing worker identity")
        if actual != self.identity:
            raise Refused(Refusal("traversal-drift", f"{context}: expected {self.identity}, observed {actual}"))

    def open(self, plan):
        self.send({"plan": plan})
        frame = self.recv()
        self.identity_check(frame, "plan seeds")
        if frame.keys() == {"identity", "drift"} and isinstance(frame["drift"], str):
            raise Refused(Refusal("traversal-drift", f"plan seeds: expected and observed {self.identity}; {frame['drift']}"))
        if frame.keys() != {"identity"}:
            raise ValueError("invalid plan acknowledgement")

    def _sync(self):
        self.send({"sync": True})
        frame = self.recv()
        self.identity_check(frame, "reconciliation")
        if frame.keys() != {"identity", "synced"} or frame["synced"] is not True:
            raise ValueError("invalid reconciliation acknowledgement")

    def sync(self):
        self.exchange(self._sync, timeout=30)

    def batch(self, items, total, known):
        self.send({"items": items})
        header = self.recv()
        self.identity_check(header, f"response {items[0]['seq']}")
        if type(header.get("count")) is not int or header["count"] != len(items):
            raise ValueError("invalid successor batch count")
        results = []
        for item in items:
            seq = item["seq"]
            prior, expanded, digest = known.get(seq, ([], False, None))
            total -= len(prior)
            children = []
            while True:
                row = self.recv()
                if type(row.get("seq")) is not int or row["seq"] != seq:
                    raise ValueError("invalid successor sequence")
                if row.keys() == {"seq", "done"} and row["done"] is True:
                    break
                if row.keys() == {"seq", "error"} and isinstance(row["error"], str):
                    raise Refused(Refusal("expansion-refused", f"response {seq}: {row['error']}",
                                          {"seq": seq, "cause": "provider", "detail": row["error"]}))
                if row.keys() != {"seq", "child"}:
                    raise ValueError("unexpected successor frame")
                total += 1
                if total <= self.limit:
                    children.append(row["child"])
            if total > self.limit:
                if expanded or children[:len(prior)] != prior:
                    raise Refused(Refusal("traversal-drift", f"response {seq} ({digest}): expected and observed "
                                          f"{self.identity}, children differ"))
                raise Refused(Refusal("expansion-refused", f"response {seq} proposes {total} requests, limit {self.limit}",
                                      {"seq": seq, "cause": "max_requests", "proposed": total, "limit": self.limit}))
            results.append(children)
        return results

    def expand(self, items, *, total=0, known=None):
        return self.exchange(self.batch, items, total, known or {}, timeout=120)

    def exchange(self, function, *args, timeout):
        try:
            return self.pool.submit(function, *args).result(timeout=timeout)
        except (OSError, ValueError, TimeoutError, KeyError) as exc:
            raise Refused(Refusal("checker-unavailable", f"Quarry successor protocol: {exc}")) from exc


@contextmanager
def _running(plan, limit):
    try:
        process = subprocess.Popen([os.environ.get("SCIENCE_QUARRY", "quarry"), "successors"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C.UTF-8"})
    except OSError as exc:
        raise Refused(Refusal("checker-unavailable", f"Cannot start Quarry: {exc}")) from exc
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            worker = _Worker(process, pool, plan["traversal_identity"], limit)
            worker.exchange(worker.open, plan, timeout=30)
            yield worker
            try:
                process.stdin.close()
                if process.wait(timeout=10) or process.stdout.read(1):
                    raise ValueError("quarry exited unsuccessfully or left an unexpected frame")
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                raise Refused(Refusal("checker-unavailable", str(exc))) from exc
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            # A timed-out exchange can still own the pipe. Child exit unblocks it.
            pool.shutdown(wait=True)
            with suppress(BrokenPipeError):
                process.stdin.close()
            process.stdout.close()


def worker_for(plan, limit):
    return _running(plan, limit) if "traversal" in plan else nullcontext(None)
