"""The fixture world helpers' one launcher-TOML serializer and one bootstrap."""
import tomllib
from pathlib import Path

import pytest

from beliefs.world.registry import load_manifest
from helpers.world import (
    FIXTURE_AUTHORITY,
    STORE_IDS,
    build_fixture_world,
    build_world_without_coordination,
    pins_for,
    toml_value,
    write_cli_config,
    write_launcher_toml,
)
from science.config import load_config

ODD = 'a "quoted" \\back\x7fslash\nline'


def test_toml_value_round_trips_strings_paths_and_nesting(tmp_path):
    settings = {"text": ODD, "path": Path(ODD), "none": None, "flag": True, "count": 3,
                "items": [ODD, None], "table": {"name": ODD, "size": 0}}
    path = write_launcher_toml(tmp_path / "x.toml", settings)
    assert tomllib.loads(path.read_text(encoding="utf-8")) == {
        "text": ODD, "path": ODD, "none": False, "flag": True, "count": 3,
        "items": [ODD, False], "table": {"name": ODD, "size": 0}}


def test_toml_value_refuses_a_type_without_a_toml_form():
    with pytest.raises(TypeError, match="no TOML form for object"):
        toml_value(object())


def test_write_cli_config_escapes_a_world_under_an_odd_directory(certified_work):
    work = certified_work / 'odd "quoted" \\dir\x7f'
    work.mkdir()
    cfg = load_config(write_cli_config(work))
    assert cfg.world.world_root == work / "world"
    assert cfg.store_root == work / "store"


@pytest.mark.parametrize("build,reducer", [(build_fixture_world, True), (build_world_without_coordination, False)])
def test_the_bootstrap_records_the_store_and_installs_the_reducer_unless_asked_not_to(
        certified_work, build, reducer):
    from beliefs.errors import RuleNotHeld
    from beliefs.root import open_world
    from science.config import ReadContext
    from science.holdings import reduced_heads
    cfg = build(certified_work)
    assert certified_work in STORE_IDS
    pins = load_manifest(cfg.write_root).profile
    assert pins == pins_for(cfg.profile)
    assert ("coordination" in pins.domains) is reducer
    world = open_world(cfg.world, authority=FIXTURE_AUTHORITY)
    corpora = frozenset(mount.corpus_id for mount in ReadContext.open(cfg).mounts())
    if reducer:
        reduced_heads(world, corpora)
    else:
        with pytest.raises(RuleNotHeld):
            reduced_heads(world, corpora)
