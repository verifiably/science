"""A discovered request survives recovery and retains its evidence parent."""
import hashlib
import json

import pytest

from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.journal import Journal
from science.acquisition.retrieve import verified_members
from science.acquisition.traversal import Reconciliation
from science.refusal import Refused

SEED = {"url": "https://example.org/list", "member": "listing"}
CHILD = {"url": "https://example.org/data", "member": "data"}
IDENTITY = "sha256:" + "a" * 64
PLAN = dict(title="fixture", locator="instrument:test", seeds=[SEED], resource="fixture", parameters={},
            native="q", traversal="fixture-v1", traversal_identity=IDENTITY)


class Worker:
    def __init__(self, children):
        self.children = children

    def expand(self, items, *, total, known):
        for item in items:
            yield self.children if item["seq"] == 1 else []


def fetched(work, bounds=AcquisitionBounds()):
    j = Journal.create(work, json.dumps(PLAN).encode(), bounds, protected=())
    raw = b"listing"
    digest = hashlib.sha256(raw).hexdigest()
    (j.path / "objects" / digest).write_bytes(raw)
    j.append("attempt-open", seq=1, started_at="start")
    j.append("attempt-close", seq=1, completed_at="end", outcome="fetched", digest="sha256:" + digest, size=len(raw))
    return j


@pytest.mark.parametrize("cut", [0, 1, 2, 3])
def test_reconcile_crash_prefix(certified_work, cut):
    j = fetched(certified_work)
    if cut:
        j.append("planned", seq=2, parent=1, **CHILD)
    second = dict(CHILD, member="data2")
    if cut >= 2:
        j.append("planned", seq=3, parent=1, **second)
    if cut == 3:
        j.append("expanded", seq=1)
    j = Journal.open(certified_work, j.path.name)
    recovery = Reconciliation(j, Worker([CHILD, second]))
    recovery.commit(recovery.replay(verified_members(j)))
    assert j.requests[0].expanded and len(j.requests) == 3 and j.requests[1].parent == 1
    j.append("partial")
    j.append("abandoned", seq=2)
    j.append("abandoned", seq=3)
    log = j.acquisition_log()
    assert log.lines[1].parent == 1 and IDENTITY in log.header.fetched_by


def test_refuse_bad_batch_without_appending(certified_work):
    j = fetched(certified_work)
    path = j.path / "journal.v1"
    before = path.read_bytes()
    with pytest.raises(Refused):
        Reconciliation(j, Worker([CHILD, CHILD])).replay(verified_members(j))
    assert path.read_bytes() == before


def test_detect_changed_child_after_expansion(certified_work):
    j = fetched(certified_work)
    j.append("planned", seq=2, parent=1, **CHILD)
    j.append("expanded", seq=1)
    with pytest.raises(Refused, match="drift"):
        Reconciliation(j, Worker([dict(CHILD, member="other")])).replay(verified_members(j))


def _fake_worker(tmp_path, monkeypatch, behavior="normal"):
    import sys
    path = tmp_path / "checker"
    starts = tmp_path / "starts"
    script = f"""#!{sys.executable}
import json
import sys
from pathlib import Path
with Path({str(starts)!r}).open('a') as log:
    log.write('open\\n')
plan = json.loads(sys.stdin.readline())['plan']
identity = plan['traversal_identity']
def send(row):
    print(json.dumps(row), flush=True)
send(dict(identity=identity if {behavior!r} != 'drift' else 'changed'))
for line in sys.stdin:
    frame = json.loads(line)
    if frame == {{"sync": True}}:
        if {behavior!r} == "bad-sync":
            sys.exit(7)
        send(dict(identity=identity, synced=True))
        continue
    items = frame['items']
    assert 0 < len(items) <= 128
    with Path({str(starts)!r}).open('a') as log:
        log.write(str(len(items)) + '\\n')
    send(dict(identity=identity, count=len(items)))
    for item in items:
        seq = item['seq']
        if {behavior!r} == 'truncated':
            sys.exit(0)
        if {behavior!r} == 'wrong-seq':
            seq += 1
        if item['request']['member'] == 'listing':
            body = Path(item['path']).read_bytes()
            if body == b'HTML':
                send(dict(seq=seq, error='invalid provider JSON'))
                continue
            for _ in range(4 if body == b'many' or {behavior!r} == 'extra-child' else 1):
                send(dict(seq=seq, child={CHILD!r}))
        send(dict(seq=seq, done=True))
if {behavior!r} == "bad-exit":
    sys.exit(3)
if {behavior!r} == "trailing":
    send(dict(extra=True))
"""
    path.write_text(script)
    path.chmod(0o700)
    monkeypatch.setenv("SCIENCE_QUARRY", str(path))
    return starts


@pytest.mark.parametrize("mode", ["truncated", "wrong-seq", "drift", "bad-sync"])
def test_worker_failure_before_mutation(certified_work, tmp_path, monkeypatch, mode):
    from science.acquisition.retrieve import retrieve_set
    j = fetched(certified_work)
    _fake_worker(tmp_path, monkeypatch, mode)
    before = (j.path / "journal.v1").read_bytes()
    with pytest.raises(Refused, match="traversal-drift" if mode == "drift" else "checker-unavailable"):
        retrieve_set(j)
    assert before == (j.path / "journal.v1").read_bytes()


@pytest.mark.parametrize("fault", ["max_requests", "provider"])
def test_status_and_replacement_after_refusal(certified_work, tmp_path, monkeypatch, fault):
    from test_retrieve import Clock, run
    from science.acquisition.operator import _status
    from science.acquisition.seal import seal_set
    from types import SimpleNamespace
    bounds = AcquisitionBounds(max_requests=1 if fault == "max_requests" else 2)
    j = Journal.create(certified_work, json.dumps(PLAN).encode(), bounds, protected=())
    _fake_worker(tmp_path, monkeypatch)
    body = b"HTML" if fault == "provider" else b"listing"
    with pytest.raises(Refused, match="expansion-refused"):
        run(j, [(200, body, {})], Clock())
    retained = (j.path / "journal.v1").read_bytes()
    ctx = SimpleNamespace(config=SimpleNamespace(acquisition_roots=lambda: (certified_work, ())))
    for partial in (True, False):
        with pytest.raises(Refused, match="expansion-refused"):
            seal_set(ctx, None, j.path.name, partial)
    result = _status(certified_work, j.path.name)["expansion"]
    assert (result["state"], result["cause"], result["member"], result["identity"]) == (
        "expansion-refused", fault, "listing", IDENTITY)
    new = Journal.create(certified_work, json.dumps(PLAN).encode(), AcquisitionBounds(max_requests=2), protected=())
    run(new, [(200, b"listing", {}), (200, b"data", {})], Clock())
    assert [r.state for r in new.requests] == ["fetched", "fetched"]
    assert retained == (j.path / "journal.v1").read_bytes()
    assert verified_members(j)["listing"].read_bytes() == body


def test_replay_worker_count_at_sun_scale(tmp_path, monkeypatch):
    from science.acquisition.request import RequestState
    from science.acquisition.plan import parse_plan
    from science.acquisition.check import _check_graph
    from science.acquisition.retrieve import retrieve_set
    from science.acquisition import seal
    from types import SimpleNamespace
    from contextlib import nullcontext
    from beliefs.tree import object_path
    count = 12000
    raw = dict(PLAN, seeds=[{"url": f"https://example.org/{i}", "member": f"data/{i}"} for i in range(count)])
    plan = parse_plan(json.dumps(raw).encode(), max_requests=count)
    j = Journal(tmp_path / ("1" * 32), plan, AcquisitionBounds(max_requests=count))
    content = b"x"
    digest = "sha256:" + hashlib.sha256(content).hexdigest()
    for name in ["scratch", "objects"]:
        (j.path / name).mkdir(parents=True)
    (j.path / "active").write_bytes(b"")  # every set holds its marker; retrieval takes it for the run
    (j.path / "objects" / digest[7:]).write_bytes(content)
    from beliefs.holdings.acquisition_log import Attempt
    attempt = Attempt("start", "end", "fetched", 200, (), None)
    j.requests = [RequestState(seed, state="fetched", attempts=(attempt,), size=1, digest=digest, expanded=True)
                  for seed in plan.seeds]
    starts = _fake_worker(tmp_path, monkeypatch)
    retrieve_set(j)
    def check_count():
        records = starts.read_text().splitlines()
        assert records.count("open") == 1
        assert sum(int(n) for n in records[1:]) == count
        assert len(records[1:]) == (count + 127) // 128
        starts.unlink()
    check_count()
    monkeypatch.setattr(seal.Journal, "open", lambda *a, **kw: j)
    monkeypatch.setattr(seal, "set_directory", lambda *_: j.path)
    monkeypatch.setattr(seal, "locked_directory", lambda *_: nullcontext())
    monkeypatch.setattr(seal, "accept", lambda *a, **kw: ())
    cfg = SimpleNamespace(acquisition_roots=lambda: (tmp_path, ()))
    seal.seal_set(SimpleNamespace(config=cfg), None, j.path.name, False)
    check_count()
    obj = tmp_path / object_path(digest)
    obj.parent.mkdir(parents=True)
    obj.write_bytes(content)
    assert _check_graph(j.acquisition_log(), tmp_path) == "held-responses"
    check_count()


def test_limit_reports_complete_proposed_count(certified_work, tmp_path, monkeypatch):
    from test_retrieve import Clock, run
    from science.acquisition.operator import _status
    j = Journal.create(certified_work, json.dumps(PLAN).encode(), AcquisitionBounds(max_requests=2), protected=())
    _fake_worker(tmp_path, monkeypatch)
    with pytest.raises(Refused, match="expansion-refused"):
        run(j, [(200, b"many", {})], Clock())
    info = _status(certified_work, j.path.name)["expansion"]
    assert (info["limit"], info["proposed"], info["seq"]) == (2, 5, 1)


@pytest.mark.parametrize("parents", [1, 129])
def test_invalid_last_child_keeps_every_batch_uncommitted(certified_work, parents):
    plan = dict(PLAN, seeds=[dict(SEED, member=f"listing-{n}") for n in range(parents)])
    j = Journal.create(certified_work, json.dumps(plan).encode(), AcquisitionBounds(), protected=())
    members = {}
    for seq, row in enumerate(j.requests, 1):
        j.append("attempt-open", seq=seq, started_at="start")
        j.append("attempt-close", seq=seq, completed_at="end", outcome="fetched", digest=IDENTITY, size=1)
        members[row.seed.name] = certified_work / "unused"
    class LastBad:
        def expand(self, items, **kwargs):
            return [[dict(CHILD, member="child-" + str(r["seq"]))] +
                    ([dict(CHILD, expected=None)] if r["seq"] == parents else []) for r in items]
    before = (j.path / "journal.v1").read_bytes()
    with pytest.raises(Refused, match="expansion-refused"):
        Reconciliation(j, LastBad()).replay(members)
    assert (j.path / "journal.v1").read_bytes() == before


def test_completed_parent_drift_precedes_request_limit(certified_work, tmp_path, monkeypatch):
    from science.acquisition.retrieve import retrieve_set
    j = fetched(certified_work, AcquisitionBounds(max_requests=2))
    j.append("planned", seq=2, parent=1, **CHILD)
    j.append("expanded", seq=1)
    _fake_worker(tmp_path, monkeypatch, "extra-child")
    with pytest.raises(Refused, match="traversal-drift"):
        retrieve_set(j)


@pytest.mark.parametrize("behavior", ["bad-exit", "trailing"])
def test_seal_refuses_invalid_worker_close_without_repair(certified_work, tmp_path, monkeypatch, behavior):
    from types import SimpleNamespace
    from science.acquisition.seal import seal_set
    j = fetched(certified_work)
    _fake_worker(tmp_path, monkeypatch, behavior)
    ctx = SimpleNamespace(config=SimpleNamespace(acquisition_roots=lambda: (certified_work, ())))
    before = (j.path / "journal.v1").read_bytes()
    with pytest.raises(Refused, match="checker-unavailable"):
        seal_set(ctx, None, j.path.name, True)
    assert (j.path / "journal.v1").read_bytes() == before


def test_concurrent_traversal_logs_and_checks_like_one_at_a_time(certified_work, tmp_path, monkeypatch):
    import random
    import shutil
    import time
    from contextlib import nullcontext
    from pathlib import Path
    from beliefs.tree import object_path
    from science.acquisition import check, retrieve
    from test_retrieve import Server, ThreadClock

    class Tree:
        """Each response body is the JSON list of its children."""
        def expand(self, items, *, total=0, known=None):
            return [json.loads(Path(item["path"]).read_bytes()) for item in items]

        def sync(self):
            pass

    for module in (retrieve, check):
        monkeypatch.setattr(module, "worker_for", lambda plan, limit: nullcontext(Tree()))
    widths = [2, 130, 3, 1]  # the second page alone overflows one 128-response expansion batch
    bodies = {}
    for page, width in enumerate(widths):
        children = [f"d{page}-{k}" for k in range(width)] + ([f"p{page + 1}"] if page + 1 < len(widths) else [])
        bodies[f"/p{page}"] = json.dumps([{"url": f"https://x.org/{c}", "member": c} for c in children]).encode()
        bodies.update({f"/{c}": b"[]" for c in children if c.startswith("d")})
    raw = json.dumps(dict(PLAN, seeds=[{"url": "https://x.org/p0", "member": "p0"}])).encode()
    jitter = random.Random(7)

    def fetch(max_in_flight, hold=lambda path: None):
        j = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0, max_in_flight=max_in_flight),
                           protected=())
        Server(ThreadClock(), {path: [(200, body, {})] for path, body in bodies.items()}, hold).serve(j)
        return j

    alone = fetch(1)
    j = fetch(8, lambda path: time.sleep(jitter.random() / 1000))
    assert len(j.requests) == len(bodies) and all(r.state == "fetched" and r.expanded for r in j.requests)
    assert j.acquisition_log().lines == alone.acquisition_log().lines
    root = tmp_path / "store"
    for line in j.acquisition_log().lines:
        target = root / object_path(line.digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(j.path / "objects" / line.digest.split(":")[1], target)
    from science.acquisition.check import _check_graph
    assert _check_graph(j.acquisition_log(), root) == "held-responses"
