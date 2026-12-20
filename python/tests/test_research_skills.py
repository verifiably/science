"""Authored research skills retain their exact packaged content."""
import yaml

from science.loader import COMMANDS_ROOT, REPO_ROOT, production_tree


def test_discuss_is_packaged_byte_for_byte(tmp_path):
    from science.adapters import build_adapter
    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    for name in ("SKILL.md", "discussion-structure.md", "question-capture.md"):
        source = REPO_ROOT / "skills" / "discuss" / name
        packaged = tmp_path / "skills" / "discuss" / name
        assert source.is_file() and packaged.is_file()
        assert source.read_bytes() == packaged.read_bytes()


def _capture_sections():
    """The capture reference's sections, each with the commands its numbered steps open with."""
    import re
    text = (REPO_ROOT / "skills" / "discuss" / "question-capture.md").read_text()
    sections = {}
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        title, _, body = block.partition("\n")
        steps = re.findall(r"^\d+\. `([a-z][a-z-]*)", body, flags=re.MULTILINE)
        sections[title.strip()] = steps
    return sections


def test_discuss_links_its_capture_reference():
    text = (REPO_ROOT / "skills" / "discuss" / "SKILL.md").read_text()
    assert "](question-capture.md)" in text


def test_capture_records_the_approval_before_each_write():
    """Each write path records its `decide` before the write the approval covers; only a
    project that does not exist yet is minted ahead of its decision."""
    writes = {"project", "project-select", "decide", "question", "include", "revise"}
    sections = _capture_sections()
    ordered = {title: [step for step in steps if step in writes] for title, steps in sections.items()}
    assert ordered["A new question"] == ["decide", "question", "include"]
    assert ordered["A standing question"] == ["decide", "include"]
    assert ordered["A standing question that selects records"] == ["decide", "revise"]
    assert ordered["No project selected"] == ["project", "project-select", "decide"]
    assert all(not steps for title, steps in ordered.items() if title not in {
        "A new question", "A standing question", "A standing question that selects records",
        "No project selected"})


def test_capture_guards_the_approved_project_revision():
    import re
    text = (REPO_ROOT / "skills" / "discuss" / "question-capture.md").read_text()
    section = text.split("## A standing question that selects records")[1].split("## ")[0]
    steps = re.findall(r"^\d+\. `revise [^\n]*(?:\n   [^\n]*)*", section, flags=re.MULTILINE)
    step, = (" ".join(step.split()) for step in steps)
    assert "--expected-revision <approved project uid>" in step
    assert "stale-revision" in step and "fresh approval" in step
    assert "disposable world only" not in section
    assert "no record is known" in " ".join(section.split())


def test_capture_steps_name_shipped_commands():
    steps = {step for steps in _capture_sections().values() for step in steps}
    assert {"decide", "question", "include", "views", "record", "revise"} <= steps
    for step in steps:
        assert (COMMANDS_ROOT / step / "command.toml").is_file(), step


def test_skill_frontmatter_names_match_directories():
    for path in (REPO_ROOT / "skills").glob("*/SKILL.md"):
        text = path.read_text()
        assert text.startswith("---\n")
        assert yaml.safe_load(text.split("---", 2)[1])["name"] == path.parent.name


def test_research_topic_is_packaged_byte_for_byte(tmp_path):
    from science.adapters import build_adapter
    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    for name in ("SKILL.md", "literature-evaluation.md"):
        source = REPO_ROOT / "skills" / "research-topic" / name
        packaged = tmp_path / "skills" / "research-topic" / name
        assert source.is_file() and packaged.is_file()
        assert source.read_bytes() == packaged.read_bytes()


def test_research_paper_is_packaged_byte_for_byte(tmp_path):
    from science.adapters import build_adapter
    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    for name in ("SKILL.md", "literature-evaluation.md", "statement-extraction.md"):
        source = REPO_ROOT / "skills" / "research-paper" / name
        packaged = tmp_path / "skills" / "research-paper" / name
        assert source.is_file() and packaged.is_file()
        assert source.read_bytes() == packaged.read_bytes()


def test_research_paper_frontmatter_describes_promotion():
    text = (REPO_ROOT / "skills" / "research-paper" / "SKILL.md").read_text()
    assert text.startswith("---\n")
    frontmatter = yaml.safe_load(text.split("---", 2)[1])
    assert frontmatter["name"] == "research-paper"
    description = frontmatter["description"]
    assert isinstance(description, str) and description.strip()
    assert "promote" in description.lower() and "without re-reading" in description.lower()


def test_shared_rule_files_are_byte_equal():
    root = REPO_ROOT / "skills"
    assert (root / "research-topic/literature-evaluation.md").read_bytes() == (
        root / "research-paper/literature-evaluation.md").read_bytes()


def test_no_skill_links_into_another_skill():
    import re
    for path in (REPO_ROOT / "skills").glob("*/*.md"):
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", path.read_text()):
            assert not target.startswith("../") and "/../" not in target, (path, target)


def test_the_fixture_paper_states_one_identifier():
    import re
    from science.lookup import identifiers
    path = REPO_ROOT / "python/tests/fixtures/research/synthetic-paper.md"
    assert path.is_file()
    text = path.read_text()
    doi = re.search(r"^DOI: (\S+)$", text, re.MULTILINE).group(1)
    assert identifiers(doi=doi) == {"doi": "10.99999/synthetic.research-paper.1"}
    assert re.findall(r"10\.\d{4,9}/[^\s]+", text) == [doi]
    assert not re.search(r"\b(?:PMID|PMCID|ISBN|accession|GSE\d+|GSM\d+|SRR\d+|PRJNA\d+)\b", text, re.IGNORECASE)


def test_capture_settles_inclusion_order_and_a_combined_approval():
    text = " ".join((REPO_ROOT / "skills" / "discuss" / "question-capture.md").read_text().split())
    assert "leaves the project's revision where it was" in text
    assert "finish them one at a time, in the order shown" in text
    assert "it is kept as a question only by its own capture" in text
    assert "`The same answer approved <n> proposals.`" in text


def test_a_permission_adds_no_retrieval_route_to_the_paper_skill():
    text = " ".join((REPO_ROOT / "skills" / "research-paper" / "SKILL.md").read_text().split())
    assert "changes what may be read, not these routes" in text
