"""Offline maintenance uses one explicit config and the paired kernel."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest
from nodes.core.write_plan import CreateOp
from beliefs import root
from beliefs.consulted import CorpusPins
from beliefs.contract.base import BASE_REPIN
from beliefs.identity import v1
from beliefs.permit import Authority, WritePermit
from beliefs.world.registry import CorpusManifest, Fresh, WorldConfig, manifest_bytes

from science import config
from science.refusal import Refused

WORLD = "f" * 32


def settings(work, extra="", roots='["a"]'):
    path = work / "world.toml"
    path.write_text(f"""world_id = "{WORLD}"
world_root = "world"
corpus_roots = {roots}
operations_root = "ops"
store_root = "store"
coordination = false
contracts = []
domains = []
{extra}
""")
    return path


@pytest.mark.parametrize("fault", ["config", "ancestor", "world", "a", "write", "parent",
                                  "sharing", "ambiguous", "selector", "keep", "fetch", "accept"])
def test_raw_roots_before_claims(tmp_path, monkeypatch, fault):
    for name in ("world", "a", "b"):
        (tmp_path / name).mkdir()
    link = tmp_path / "alias"
    link.symlink_to(tmp_path / "a")
    extra = {"write": 'write_root = "alias"', "sharing": 'sharing_root = "sharing"',
             "selector": 'write_root = "b"', "keep": 'keep = ["bad"]',
             "fetch": 'fetch = {policy="bad"}', "accept": 'accept = [7]'}.get(fault, "")
    path = settings(tmp_path, extra, '["a","b"]' if fault == "ambiguous" else '["a"]')
    if fault == "config":
        other = tmp_path / "other"
        other.symlink_to(path)
        path = other
    if fault == "ancestor":
        alias = tmp_path / "dir"
        alias.symlink_to(tmp_path)
        path = alias / path.name
    if fault in ("world", "a"):
        path.write_text(path.read_text().replace(f'"{fault}"', '"alias"'))
    if fault == "parent":
        path.write_text(path.read_text().replace('"a"', '"b/../a"'))
    monkeypatch.setattr(config, "rebuild_pairs", lambda *a: pytest.fail("sharing touched"))
    monkeypatch.setattr(config, "WorldConfig", lambda *a, **kw: pytest.fail("normalized"))
    with pytest.raises(Refused):
        config.load_repin_config(path)


def test_one_parse_and_inert_policies(tmp_path, monkeypatch):
    path = settings(tmp_path, f'accept = ["{WORLD}"]\nkeep = ["{WORLD}"]\nfetch = {{policy="fetch"}}')
    for name in ("world", "a"):
        (tmp_path / name).mkdir()
    read = Path.read_bytes
    reads = []
    def once(p):
        if p == path:
            reads.append(p)
        return read(p)
    monkeypatch.setattr(Path, "read_bytes", once)
    args = config.load_repin_config(path)
    assert reads == [path]
    assert args.write_root == tmp_path / "a"
    assert args.corpus_roots == (args.write_root,)
    assert not (tmp_path / "ops").exists()


def manifest(p):
    return manifest_bytes(CorpusManifest(2, p.name * 32, CorpusPins(BASE_REPIN[0], {})))


@pytest.mark.parametrize("writer", [True, False])
def test_diagnostics(tmp_path, writer):
    cfg = config.load_config(settings(tmp_path, 'write_root = "a"', '["a","b"]'))
    p = tmp_path / ("a" if writer else "b")
    p.mkdir()
    m = p / "corpus.yaml"
    m.write_bytes(manifest(p))
    check = config.require_write_root_pins if writer else config.mount_profiles
    with pytest.raises(Refused, match="science-repin-base prepare"):
        check(cfg)
    assert m.read_bytes() == manifest(p)


def run(work, *args):
    script = Path(sys.executable).with_name("science-repin-base")
    return subprocess.run([str(script), *map(str, args)], env={"HOME": str(work), "PATH": "/usr/bin:/bin"},
                          cwd=work, capture_output=True, timeout=30)


def test_console(certified_work):
    work = certified_work
    cfg = settings(work, 'write_root = "a"', '["a","b"]')
    auth = Authority(WritePermit.full(), "Ada")
    world = WorldConfig(work / "world", WORLD, (work / "a", work / "b"))
    root.init_world_root(world, authority=auth)
    opened = root.open_world(world, authority=auth)
    for p in world.corpus_roots:
        root.init_corpus_root(p, authority=auth)
        root.durable_executor_factory()(p).execute([CreateOp("corpus.yaml", manifest(p))])
        opened.admit(p, provenance=Fresh())
    common = ["--config", cfg, "--actor", "Ada"]
    for argv in [[], ["prepare"], ["prepare", "--actor", "Ada"], ["prepare", "--config", cfg],
                 ["prepare", *common, "--target", "x"], ["apply", *common]]:
        bad = run(work, *argv)
        assert bad.returncode != 0 and not bad.stdout
    prepared = run(work, "prepare", *common)
    assert prepared.returncode == 0, prepared.stderr
    data = prepared.stdout
    assert v1.encode(v1.decode(data)) == data and len(json.loads(data)["corpora"]) == 2
    digest = sha256(data).hexdigest()
    assert digest.encode() in prepared.stderr
    request = work / "request"
    request.write_bytes(data)
    def apply(actor="Ada", expected=digest):
        return run(work, "apply", "--config", cfg, "--actor", actor, "--request", request, "--sha256", expected)
    for bad in (apply("Other"), apply(expected="0"*64)):
        assert bad.returncode and not bad.stdout
    assert (work / "a/corpus.yaml").read_bytes() == manifest(work / "a")
    receipt = apply()
    assert receipt.returncode == 0, receipt.stderr
    assert v1.encode(v1.decode(receipt.stdout)) == receipt.stdout
    again = apply()
    assert again.returncode == 0 and receipt.stdout == again.stdout
    assert not (work / "ops").exists()
    assert not (work / "store").exists()
