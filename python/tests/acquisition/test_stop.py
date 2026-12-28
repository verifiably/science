"""A stopped run ends each transfer at its next read, keeps its bytes and blames no server."""
import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from beliefs.holdings.transport import UrlSeam
from helpers.framed_http import Connection, FramedResponse, Origin
from science.acquisition import journal as journal_module
from science.acquisition import operator
from science.acquisition import retrieve as module
from science.acquisition.journal import Journal
from science.cli import main
from science.refusal import Refusal, Refused
from science.stop import interrupts_held, stop_signals_exit
from test_config import write_config
from test_partials import BODY, READ, closes, dropped, reopened, scratch, scripted_run, serve, stored
from test_retry_deadline import create, moved, refusing, told
from test_retrieve import until
from test_traversal import fetched

STOPS = {signal.SIGINT: KeyboardInterrupt, signal.SIGTERM: SystemExit, signal.SIGHUP: SystemExit}


@pytest.fixture(autouse=True)
def usual_handlers():
    """The suite may run where these are ignored: a shell's background job, or under nohup."""
    usual = {signal.SIGINT: signal.default_int_handler, signal.SIGTERM: signal.SIG_DFL, signal.SIGHUP: signal.SIG_DFL}
    before = {number: signal.signal(number, handler) for number, handler in usual.items()}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.fixture
def runs(monkeypatch):
    """Every run started, so a scripted server can see that its run is stopping."""
    started = []
    retrieve = module._Run.retrieve
    monkeypatch.setattr(module._Run, "retrieve", lambda self: (started.append(self), retrieve(self))[1])
    return started


def signalled(runs, signum=signal.SIGINT):
    """Signal this process and return once its run is stopping."""
    os.kill(os.getpid(), signum)
    until(runs[-1].stop.is_set)


def during_read(number, answer, action):
    """`answer`, whose read `number` runs `action` after its bytes arrived."""
    def reply(headers):
        response = answer(headers)
        read, count = response.read, iter(range(1, 10**6))

        def paused(amount):
            chunk = read(amount)
            if next(count) == number:
                action()
            return chunk

        response.read = paused
        return response
    return reply


@pytest.mark.parametrize("signum", STOPS, ids=lambda signum: signum.name)
def test_a_stop_in_the_middle_of_a_body_keeps_its_bytes(certified_work, runs, signum):
    journal = create(certified_work, {"a": "https://x.org/a"}, backoff_ms=0)
    origin = Origin(BODY)
    unwell = FramedResponse(503)
    with pytest.raises(STOPS[signum]) as caught, stop_signals_exit():
        serve(journal, {"x": [unwell, unwell, during_read(2, origin, lambda: signalled(runs, signum))]})
    if signum != signal.SIGINT:
        assert caught.value.code == 128 + signum
    journal = reopened(journal)
    assert told(journal)["a"] == ("pending", None, ["failed", "failed", "interrupted"])
    assert (journal.requests[0].failures, journal.requests[0].partial.size) == (2, 2 * READ)
    assert closes(journal)[-1].keys() == {"event", "seq", "outcome", "partial"}
    serve(journal, {"x": origin})
    assert origin.asked == [0, 2 * READ] and stored(journal) == BODY and scratch(journal) == []


def test_a_stop_that_does_not_wake_the_main_thread_still_ends_the_run(certified_work, runs):
    """A signal taken by another thread is only flagged; the main thread acts on it when it next runs."""
    journal = create(certified_work, {"a": "https://x.org/a"})

    def unwoken():
        signal.pthread_kill(threading.get_ident(), signal.SIGINT)
        until(runs[-1].stop.is_set)

    with pytest.raises(KeyboardInterrupt):
        serve(journal, {"x": during_read(1, Origin(BODY), unwoken)})
    assert reopened(journal).requests[0].partial.size == READ


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_a_stop_during_a_journal_write_keeps_every_partial(certified_work, runs, monkeypatch, signum):
    journal = create(certified_work, {"ok": "https://y.org/ok", "a": "https://x.org/a"}, max_in_flight=2)
    reading, fsync, stopped = threading.Event(), os.fsync, []

    def fsync_then_stop(descriptor):
        if (threading.current_thread() is threading.main_thread() and not stopped
                and os.readlink(f"/proc/self/fd/{descriptor}").endswith("journal.v1")):
            stopped.append(1)
            os.kill(os.getpid(), signum)
        fsync(descriptor)

    monkeypatch.setattr(journal_module.os, "fsync", fsync_then_stop)
    middle = during_read(1, Origin(BODY), lambda: (reading.set(), until(runs[-1].stop.is_set)))
    with pytest.raises(STOPS[signum]), stop_signals_exit():
        serve(journal, {"y": lambda headers: (until(reading.is_set), Origin(b"ok")(headers))[1], "x": middle})
    assert stopped
    journal = reopened(journal)
    assert journal.requests[0].expanded and told(journal)["a"] == ("pending", None, ["interrupted"])
    assert journal.requests[1].partial.size == READ


@pytest.mark.parametrize("size, chunked", [(1000, False), (READ + 7, False), (2 * READ, False), (1000, True)])
def test_a_body_that_has_fully_arrived_is_kept(certified_work, runs, size, chunked):
    journal = create(certified_work, {"a": "https://x.org/a"})
    body = BODY[:size]
    answer = (lambda headers: FramedResponse(data=body, chunked=True)) if chunked else Origin(body)
    with pytest.raises(KeyboardInterrupt):
        serve(journal, {"x": during_read(-(-size // READ), answer, lambda: signalled(runs))})
    assert told(reopened(journal))["a"] == ("fetched", None, ["fetched"]) and stored(journal) == body


def test_a_response_that_cannot_be_resumed_loses_its_bytes(certified_work, runs):
    journal = create(certified_work, {"a": "https://x.org/a"})
    with pytest.raises(KeyboardInterrupt):
        serve(journal, {"x": during_read(1, Origin(BODY, tag=None), lambda: signalled(runs))})
    assert told(journal)["a"] == ("pending", None, ["interrupted"])
    assert journal.requests[0].partial is None and scratch(journal) == []


@pytest.mark.parametrize("asleep, outcomes", [("pacing", ["failed", "interrupted"]), ("backoff", ["failed"])])
def test_a_stop_during_a_wait_keeps_the_partial(certified_work, asleep, outcomes):
    """/a drops, then waits on the production clock: for its backoff, or for the host its retry is sent to."""
    journal = create(certified_work, {"first": "https://b.org/first", "a": "https://a.org/a"},
                     politeness={"b.org": 60 if asleep == "pacing" else 0}, backoff_ms=1 if asleep == "pacing" else 60_000)
    origin = Origin(BODY, [READ])

    def connect(hop, timeout):
        if hop.host == "b.org":
            return Connection(FramedResponse(data=b"ok"))
        return Connection(moved("https://b.org/a") if origin.asked else origin)

    def stop():
        until(lambda: journal.requests[1].failures == 1 and bool(journal.requests[1].opened) == (asleep == "pacing"))
        time.sleep(0.05)  # let the worker reach its wait
        os.kill(os.getpid(), signal.SIGINT)

    stopper = threading.Thread(target=stop)
    stopper.start()
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        module.retrieve_set(journal, seam=UrlSeam(lambda host, port: ["1.1.1.1"], connect))
    stopper.join()
    assert time.monotonic() - started < 10
    journal = reopened(journal)
    assert told(journal)["a"] == ("pending", None, outcomes)
    assert journal.requests[1].partial.size == READ and scratch(journal) == [journal.requests[1].partial.name]


def test_an_interrupt_while_a_worker_starts_still_waits_for_it(certified_work, runs, monkeypatch):
    """The pool registers a worker only once its thread has started."""
    start = threading.Thread.start

    def start_then_interrupt(thread):
        start(thread)
        if thread.name.startswith("ThreadPoolExecutor"):
            os.kill(os.getpid(), signal.SIGINT)

    monkeypatch.setattr(threading.Thread, "start", start_then_interrupt)
    journal = create(certified_work, {"a": "https://x.org/a"})
    with pytest.raises(KeyboardInterrupt):  # the pause gives a run that does not wait time to end first
        serve(journal, {"x": during_read(1, Origin(BODY), lambda: (until(runs[-1].stop.is_set), time.sleep(0.2)))})
    assert told(journal)["a"] == ("pending", None, ["interrupted"])


def test_a_failure_that_arrives_with_the_stop_is_still_that_failure(certified_work, runs):
    journal = create(certified_work, {"a": "https://x.org/a"})

    def unwell(headers):
        signalled(runs)
        return FramedResponse(503)

    with pytest.raises(KeyboardInterrupt):
        serve(journal, {"x": unwell})
    assert told(journal)["a"] == ("pending", None, ["failed"]) and journal.requests[0].attempts[0].status == 503


@pytest.mark.parametrize("arrives", ["in part", "whole"])
def test_a_second_interrupt_writes_no_row_and_keeps_the_journalled_partial(certified_work, runs, monkeypatch, arrives):
    from concurrent.futures import ThreadPoolExecutor

    class Impatient(ThreadPoolExecutor):
        def shutdown(self, wait=True, **options):
            super().shutdown(wait=False, **options)
            raise KeyboardInterrupt  # a second interrupt cuts the drain short

    journal = dropped(certified_work)
    held, rows = journal.requests[0].partial, len(closes(journal))
    released = threading.Event()
    origin = Origin(BODY)
    last = 1 if arrives == "in part" else -(-(len(BODY) - held.size) // READ)
    monkeypatch.setattr(module, "ThreadPoolExecutor", Impatient)
    with pytest.raises(KeyboardInterrupt):
        serve(journal, {"a": during_read(last, origin, lambda: (signalled(runs), released.wait(10)))})
    assert len(scratch(journal)) == 2
    released.set()
    until(lambda: not any(thread.name.startswith("ThreadPoolExecutor") for thread in threading.enumerate()))
    assert len(closes(journal)) == rows and scratch(journal) == [held.name]
    assert reopened(journal).requests[0].partial == held


def command(work, verb, *arguments):
    return ["acquire", verb, "--config", str(work / "science.toml"), *arguments]


@pytest.fixture
def offline(certified_work, monkeypatch):
    """`acquire start` and `resume` through the command, against scripted answers per host."""
    write_config(certified_work)
    answers = {}
    monkeypatch.setattr(operator, "retrieve_set", lambda journal: scripted_run(journal, answers))
    return answers


def planned(work, **urls):
    plan = work / "plan.json"
    plan.write_text(json.dumps({"title": "t", "locator": "accession:x",
                                "resources": [{"name": name, "url": url} for name, url in urls.items()]}))
    return str(plan)


def test_the_closing_line_says_what_is_left(certified_work, offline, capsys):
    plan = planned(certified_work, a="https://a.org/a", b="https://b.org/b", c="https://b.org/c", d="https://d.org/d")
    offline.update(a=Origin(b"ok"), b=refusing(7200), d=lambda headers: FramedResponse(404))
    assert main(command(certified_work, "start", "--plan", plan)) == 0
    out, err = capsys.readouterr()
    token = out.strip()
    assert out == token + "\n" and len(token) == 32 and err.count("\n") == 1
    assert "1 fetched, 2 failed, 1 pending" in err
    assert f"science acquire resume --config {certified_work / 'science.toml'} --set {token}" in err
    until_time = Journal.open(certified_work / "ops", token).waits["b.org"]
    assert "b.org" in err and until_time.isoformat(timespec="seconds") in err


def test_the_closing_line_is_absent_when_everything_is_fetched(certified_work, offline, capsys):
    plan = planned(certified_work, a="https://a.org/a", b="https://b.org/b")
    offline.update(a=Origin(b"ok"), b=lambda headers: FramedResponse(404))
    assert main(command(certified_work, "start", "--plan", plan)) == 0
    out, err = capsys.readouterr()
    assert "1 failed" in err and "until" not in err
    offline["b"] = Origin(b"ok")
    assert main(command(certified_work, "resume", "--set", out.strip())) == 0
    assert capsys.readouterr() == ("", "")


def test_the_closing_line_counts_responses_still_to_expand(certified_work, capsys):
    journal = fetched(certified_work)
    operator._print_rest(journal, None)
    err = capsys.readouterr().err
    assert "1 fetched, 0 failed, 0 pending; 1 responses still to expand" in err
    assert f"science acquire resume --set {journal.path.name}" in err
    journal.append("expanded", seq=1)
    operator._print_rest(journal, None)
    assert capsys.readouterr().err == ""


def test_an_interrupted_command_exits_with_its_closing_line_alone(certified_work, offline, runs, capsys):
    offline["a"] = during_read(1, Origin(BODY), lambda: signalled(runs))
    with pytest.raises((SystemExit, KeyboardInterrupt)) as caught:
        main(command(certified_work, "start", "--plan", planned(certified_work, a="https://a.org/a")))
    out, err = capsys.readouterr()
    assert caught.type is SystemExit and caught.value.code == 130 and "1 pending" in err and err.count("\n") == 1 and len(out.strip()) == 32


def test_a_second_sigterm_still_ends_the_drain(certified_work, runs):
    journal = create(certified_work, {"a": "https://x.org/a"})
    previous, seen = signal.signal(signal.SIGTERM, lambda *_: seen.append(1)), []
    try:
        with pytest.raises(SystemExit), stop_signals_exit(ignore_hangup_once_stopping=True):
            serve(journal, {"x": during_read(1, Origin(BODY), lambda: (
                signalled(runs, signal.SIGTERM), signal.raise_signal(signal.SIGTERM)))})
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert seen == [1]  # it reached the handler that was there before, by default the one that kills


@pytest.mark.parametrize("fault, code", [
    (OSError("no space left"), "internal-error"), (Refused(Refusal("expansion-refused", "drift")), "expansion-refused")])
def test_a_run_that_ends_in_an_error_still_says_what_is_left(certified_work, offline, monkeypatch, capsys, fault, code):
    def fail(journal):
        raise fault

    monkeypatch.setattr(operator, "retrieve_set", fail)
    assert main(command(certified_work, "start", "--plan", planned(certified_work, a="https://a.org/a"))) != 0
    lines = capsys.readouterr().err.splitlines()
    assert "1 pending" in lines[0] and "science acquire resume" in lines[0]
    assert len(lines) == 2 and f'"code":"{code}"' in lines[1]


SLOW_BODY = BODY[:READ] * 200


def slow_download(config, plan):
    """The child process: one response that arrives slowly, announced on stderr once it is under way."""
    class Slow(FramedResponse):
        def read(self, amount=-1):
            under_way = len(self.reads) == 3
            if under_way:
                print("reading", file=sys.stderr, flush=True)
            time.sleep(1 if under_way else 0.02)
            return super().read(amount)

    answer = Slow(data=SLOW_BODY, headers={"ETag": '"v1"'})
    seam = UrlSeam(lambda host, port: ["1.1.1.1"], lambda hop, timeout: Connection(answer))
    operator.retrieve_set = lambda journal: module.retrieve_set(journal, seam=seam)
    return main(["acquire", "start", "--config", config, "--plan", plan])


@pytest.mark.parametrize("signals, reader", [
    ([signal.SIGTERM], "open"), ([signal.SIGHUP, signal.SIGHUP], "open"), ([signal.SIGTERM, signal.SIGHUP], "open"),
    ([signal.SIGINT, signal.SIGHUP, signal.SIGHUP], "open"), ([signal.SIGHUP, signal.SIGHUP], "gone")],
    ids=["terminate", "hang-up-twice", "terminate-then-hang-up", "interrupt-then-hang-up", "no-reader"])
def test_a_real_process_stops_and_its_set_resumes(certified_work, signals, reader):
    """A closed terminal sends SIGHUP twice, from the shell and from the kernel, and takes stderr with it."""
    config = write_config(certified_work)
    home = certified_work / "home"
    home.mkdir()
    env = {"PATH": os.defpath, "HOME": str(home), "XDG_CONFIG_HOME": str(home),
           "PYTHONPATH": str(Path(__file__).parents[1])}
    with subprocess.Popen([sys.executable, __file__, str(config), planned(certified_work, a="https://a.org/a")], env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as child:
        try:
            assert select.select([child.stderr], [], [], 40)[0], "the child did not start reading"
            first = child.stderr.readline()
            assert first == b"reading\n", first + child.stderr.read()
            if reader == "gone":
                child.stderr.close()
                child.stderr = None
            for signum in signals:
                child.send_signal(signum)
                time.sleep(0.1)  # each arrives by itself, during the one-second read
            out, err = child.communicate(timeout=20)
        finally:
            if child.poll() is None:
                child.kill()
    assert child.returncode == 128 + signals[0], err
    token = out.decode().strip()
    assert len(token) == 32
    if reader == "open":
        assert b"1 pending" in err and err.count(b"\n") == 1
    journal = Journal.open(certified_work / "ops", token, repair=True)
    assert told(journal)["a"] == ("pending", None, ["interrupted"])
    size = journal.requests[0].partial.size
    assert 0 < size < len(SLOW_BODY) and size % READ == 0
    origin = Origin(SLOW_BODY)
    serve(journal, {"a": origin})
    assert origin.asked == [size] and stored(journal) == SLOW_BODY


def test_interrupts_wait_for_the_end_of_the_hold():
    for signum, stop in STOPS.items():
        finished = []
        with pytest.raises(stop), stop_signals_exit():
            with interrupts_held():
                signal.raise_signal(signum)
                finished.append(1)
            finished.append(2)
        assert finished == [1]
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_a_hold_keeps_an_ignored_signal_ignored_and_lets_an_error_through():
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        with interrupts_held():
            signal.raise_signal(signal.SIGHUP)
        assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN
        with pytest.raises(OSError, match="disk"), interrupts_held():
            signal.raise_signal(signal.SIGINT)
            raise OSError("disk")
    finally:
        signal.signal(signal.SIGHUP, before)


def test_a_hold_does_nothing_off_the_main_thread():
    entered = []

    def hold():
        with interrupts_held():
            entered.append(signal.getsignal(signal.SIGINT))

    thread = threading.Thread(target=hold)
    thread.start()
    thread.join()
    assert entered == [signal.default_int_handler]


if __name__ == "__main__":
    signal.signal(signal.SIGHUP, signal.SIG_DFL)  # the suite may run under nohup, which ignores it
    sys.exit(slow_download(*sys.argv[1:]))
