import json
from dataclasses import replace
from pathlib import Path

import pytest

from science.loader import COMMANDS_ROOT, REPO_ROOT, production_tree
from science.schema import DeclarationError


def _tree_files(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_generated_tree_matches_committed(tmp_path):
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    assert _tree_files(tmp_path) == _tree_files(REPO_ROOT / "adapters" / "claude-code")



def test_assumption_sweep_authored_files_are_packaged(tmp_path):
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    source = REPO_ROOT / "skills" / "sweep-assumptions"
    packaged = tmp_path / "skills" / "sweep-assumptions"
    for name in ("SKILL.md", "report-template.md"):
        assert (packaged / name).is_file()
        assert (packaged / name).read_bytes() == (source / name).read_bytes()


def test_skill_carries_preamble_and_prompt(tmp_path):
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    skill = (tmp_path / "skills" / "status" / "SKILL.md").read_text()
    assert "one world" in skill
    assert "Run `status`" in skill
    claim = (tmp_path / "skills" / "project-claim" / "SKILL.md").read_text()
    assert (COMMANDS_ROOT / "project-claim" / "prompt.md").read_text().strip() in claim
    assert skill.startswith("---\n")


def test_mcp_json_has_no_machine_paths(tmp_path):
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    server = json.loads((tmp_path / ".mcp.json").read_text())["mcpServers"]["science"]
    assert server == {"command": "science", "args": ["mcp", "serve"]}
    assert "/home/" not in json.dumps(server) and "/mnt/" not in json.dumps(server)


def test_authored_skill_collision_refuses(tmp_path):
    from science.adapters import build_adapter

    skills = tmp_path / "authored"
    (skills / "status").mkdir(parents=True)
    with pytest.raises(DeclarationError, match="collides with a generated command skill"):
        build_adapter(production_tree(), COMMANDS_ROOT, skills, tmp_path / "out")


def test_collision_refusal_preserves_existing_output(tmp_path):
    from science.adapters import build_adapter

    skills = tmp_path / "authored"
    (skills / "status").mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()
    sentinel = out / "sentinel"
    sentinel.write_text("keep")

    with pytest.raises(DeclarationError, match="collides with a generated command skill"):
        build_adapter(production_tree(), COMMANDS_ROOT, skills, out)

    assert sentinel.read_text() == "keep"


def test_authored_skill_symlink_refusal_preserves_existing_output(tmp_path):
    from science.adapters import build_adapter

    skills = tmp_path / "authored"
    skill = skills / "extra"
    skill.mkdir(parents=True)
    target = tmp_path / "outside"
    target.write_text("outside")
    (skill / "linked").symlink_to(target)
    out = tmp_path / "out"
    out.mkdir()
    sentinel = out / "sentinel"
    sentinel.write_text("keep")

    with pytest.raises(DeclarationError, match="symlink"):
        build_adapter(production_tree(), COMMANDS_ROOT, skills, out)

    assert sentinel.read_text() == "keep"


def _existing_output(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    sentinel = out / "sentinel"
    sentinel.write_text("keep")
    return out, sentinel


def test_preamble_symlink_refusal_preserves_existing_output(tmp_path):
    import shutil

    from science.adapters import build_adapter

    commands = tmp_path / "commands"
    shutil.copytree(COMMANDS_ROOT, commands)
    preamble = commands / "PREAMBLE.md"
    target = tmp_path / "outside-preamble"
    preamble.replace(target)
    preamble.symlink_to(target)
    declarations = tuple(
        replace(declaration, directory=commands / declaration.name)
        for declaration in production_tree()
    )
    out, sentinel = _existing_output(tmp_path)

    with pytest.raises(DeclarationError, match="symlink"):
        build_adapter(declarations, commands, REPO_ROOT / "skills", out)

    assert sentinel.read_text() == "keep"


def test_handler_validation_precedes_output_mutation(tmp_path):
    from science.adapters import build_adapter

    declaration = replace(production_tree()[0], name="missing-handler-module")
    out, sentinel = _existing_output(tmp_path)

    with pytest.raises(DeclarationError, match="cannot import"):
        build_adapter((declaration,), COMMANDS_ROOT, REPO_ROOT / "skills", out)

    assert sentinel.read_text() == "keep"


def test_command_source_must_be_contained_by_commands_root(tmp_path):
    import shutil

    from science.adapters import build_adapter

    outside = tmp_path / "outside" / "status"
    shutil.copytree(COMMANDS_ROOT / "status", outside)
    declaration = replace(production_tree()[0], directory=outside)
    out, sentinel = _existing_output(tmp_path)

    with pytest.raises(DeclarationError, match="contained"):
        build_adapter((declaration,), COMMANDS_ROOT, REPO_ROOT / "skills", out)

    assert sentinel.read_text() == "keep"


def test_missing_prompt_refusal_preserves_existing_output(tmp_path):
    import shutil

    from science.adapters import build_adapter

    commands = tmp_path / "commands"
    shutil.copytree(COMMANDS_ROOT, commands)
    declarations = tuple(
        replace(declaration, directory=commands / declaration.name)
        for declaration in production_tree()
    )
    (commands / "status" / "prompt.md").unlink()
    out, sentinel = _existing_output(tmp_path)

    with pytest.raises(DeclarationError, match="prompt"):
        build_adapter(declarations, commands, REPO_ROOT / "skills", out)

    assert sentinel.read_text() == "keep"


def test_preamble_states_the_selected_project_rule(tmp_path):
    """selection landed, so the preamble states the
    rule itself — how the project is chosen, what reads through it, and what
    needs one."""
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    skill = (tmp_path / "skills" / "status" / "SKILL.md").read_text()
    # The adapter preserves the preamble's line breaks; the prose assertions
    # are about sentences, so compare with whitespace normalized. The
    # byte-for-byte check stays in test_generated_tree_matches_committed.
    prose = " ".join(skill.split())
    assert "no project can be selected yet" not in prose
    assert "The current project is chosen with `project-select`." in prose
    assert ("A command that enumerates the world reads through the selected project's query, "
            "and sees the whole world when none is selected") in prose
    assert "a command given an identity answers for that identity whatever is selected" in prose
    assert ("Questions, hypotheses and topics are shared across projects: asking one needs no "
            "selection") in prose
    assert "A task, decision or note needs a selected project; a fact does not." in prose
    assert "Corpus writes are kernel acts that return their own records" in prose
    assert "session writes return the selection they recorded." in prose


def _frontmatter_name(skill_md: Path) -> str | None:
    lines = skill_md.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "---", skill_md
    for line in lines[1 : lines.index("---", 1)]:
        if line.startswith("name:"):
            return line.removeprefix("name:").strip()
    return None


def test_packaged_authored_skills_name_their_directory(tmp_path):
    """A harness discovers a skill as skills/<name>/SKILL.md whose name is <name>."""
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    authored = sorted(p.name for p in (REPO_ROOT / "skills").iterdir() if p.is_dir())
    assert {"transcriptomics", "ml", "statistics", "study-design", "research-protocol"} <= set(authored)
    for name in authored:
        skill_md = tmp_path / "skills" / name / "SKILL.md"
        assert skill_md.is_file(), name
        assert _frontmatter_name(skill_md) == name


# Guides an authored skill names by path although another repository ships them.
_GUIDES_SHIPPED_ELSEWHERE = {"practices/microarray-qa/guide.md"}


def _guide_references(text: str) -> list[str]:
    """Relative Markdown link targets and backticked .md paths, in either form."""
    import re

    links = [
        target for target in re.findall(r"\]\(([^)\s]+)\)", text)
        if "://" not in target and not target.startswith(("#", "mailto:"))
    ]
    ticked = re.findall(r"`([A-Za-z0-9_./-]+\.md(?:#[^`\s]*)?)`", text)
    return links + ticked


def test_packaged_guide_references_resolve(tmp_path):
    """A link target or backticked .md path in an authored skill names a packaged file."""
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    packaged = (tmp_path / "skills").resolve()
    authored = [p.name for p in (REPO_ROOT / "skills").iterdir() if p.is_dir()]
    sources = sorted(s for name in authored for s in (packaged / name).rglob("*.md"))
    checked = 0
    for source in sources:
        for reference in _guide_references(source.read_text(encoding="utf-8")):
            path = reference.split("#", 1)[0]
            if path in _GUIDES_SHIPPED_ELSEWHERE:
                continue
            checked += 1
            target = (source.parent / path).resolve()
            assert target.is_file() and target.is_relative_to(packaged), (
                f"{source}: {reference}")
    assert checked >= 60


def test_packaged_protocol_and_design_guides_are_reachable(tmp_path):
    """A shipped guide must also be reachable from each entry point that needs it."""
    from science.adapters import build_adapter

    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    skills = tmp_path / "skills"
    design = skills / "study-design"
    statistics = skills / "statistics"
    protocol = skills / "research-protocol" / "SKILL.md"
    router = design / "SKILL.md"
    power = design / "power-floor-acknowledgement.md"
    safeguards = design / "prereg-defensive-instrumentation.md"
    amendment = design / "prereg-amendment-vs-fresh.md"

    routes = {
        router: {power, safeguards, amendment},
        design / "estimator-certification.md": {safeguards},
        design / "replicate-count-justification.md": {power},
        design / "bias-vs-variance-decomposition.md": {power},
        design / "sensitivity-arbitration.md": {power},
        statistics / "survival-and-hierarchical-models.md": {power},
        statistics / "time-series-and-longitudinal-models.md": {power},
        statistics / "likelihood-model-comparison.md": {power},
        statistics / "population-genetics-likelihood.md": {power},
        protocol: {router, skills / "research-handoffs" / "SKILL.md"},
    }
    for source, required in routes.items():
        paths = _guide_references(source.read_text(encoding="utf-8"))
        targets = {(source.parent / path.split("#")[0]).resolve() for path in paths}
        assert required <= targets, (source, required - targets)


def test_authored_skills_carry_no_retired_output_boilerplate():
    """Retired Frictionless output-package guidance stays out of shipped skills."""
    retired = ("datapackage.json", "frictionless.md", "data-management/",
               "science inquiry", "critique-approach", "INDEX.md")
    for source in sorted((REPO_ROOT / "skills").rglob("*.md")):
        text = source.read_text(encoding="utf-8")
        for marker in retired:
            assert marker not in text, f"{source}: {marker}"


def _frontmatter(source: Path) -> dict:
    import yaml

    text = source.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    return yaml.safe_load(text.split("---", 2)[1])


def test_authored_skill_frontmatter_keys_are_declared():
    """Authored skill files carry a name, a description and at most their sources."""
    for source in sorted((REPO_ROOT / "skills").rglob("*.md")):
        extra = set(_frontmatter(source)) - {"name", "description", "sources"}
        assert not extra, f"{source}: {sorted(extra)}"


def test_authored_skill_sources_are_attributed():
    """Each cited source resolves in its own skill's sources.yaml, licence notice included."""
    import yaml

    registries = {}
    cited: dict[str, set[str]] = {}
    for source in sorted((REPO_ROOT / "skills").rglob("*.md")):
        keys = _frontmatter(source).get("sources", [])
        if not keys:
            continue
        skill = source.relative_to(REPO_ROOT / "skills").parts[0]
        registry_path = REPO_ROOT / "skills" / skill / "sources.yaml"
        assert registry_path.is_file(), f"{source}: no {registry_path.name} beside its skill"
        registry = registries.setdefault(
            skill, yaml.safe_load(registry_path.read_text(encoding="utf-8")))
        for key in keys:
            assert key in registry, f"{source}: {key}"
            cited.setdefault(skill, set()).add(key)
    assert {"statistics", "study-design"} <= set(registries)
    for skill, registry in registries.items():
        assert set(registry) == cited[skill], skill
        for key, entry in registry.items():
            assert entry["title"] and entry["authors"] and entry["url"], (skill, key)
            if "license" in entry:
                assert entry.get("attribution_notice"), (skill, key)
    assert registries["statistics"]["baygent-skills"]["license"] == "MIT"
    shared = set(registries["statistics"]) & set(registries["study-design"])
    assert "baygent-skills" in shared
    for key in shared:
        assert registries["statistics"][key] == registries["study-design"][key], key
