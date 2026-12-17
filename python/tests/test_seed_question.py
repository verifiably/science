"""The seed-question skill keeps its packaged content, its light defaults and its limits."""
import re

from science.loader import COMMANDS_ROOT, REPO_ROOT, production_tree

SKILL = REPO_ROOT / "skills" / "seed-question"
FILES = ("SKILL.md", "passes.md", "visit.md", "screening.md", "resume.md")


def _text(name: str) -> str:
    return (SKILL / name).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section(name: str, title: str) -> str:
    """The body of one `## ` or `### ` section of a skill file."""
    for block in re.split(r"^#{2,3} ", _text(name), flags=re.MULTILINE)[1:]:
        heading, _, body = block.partition("\n")
        if heading.strip() == title:
            return body
    raise AssertionError(f"{name}: no section {title!r}")


def test_seed_question_is_packaged_byte_for_byte(tmp_path):
    from science.adapters import build_adapter
    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    assert {path.name for path in SKILL.iterdir()} == set(FILES)
    for name in FILES:
        packaged = tmp_path / "skills" / "seed-question" / name
        assert (SKILL / name).read_bytes() == packaged.read_bytes(), name


def test_skill_links_each_of_its_guides():
    text = _text("SKILL.md")
    for name in FILES[1:]:
        assert f"]({name})" in text, name


def test_every_command_the_skill_names_ships():
    """Backticked words that are not commands are listed, so a misspelt command fails."""
    other = {"quarry", "knowledge", "read", "subjects", "evidence", "units", "observer", "about"}
    named = set()
    for name in FILES:
        named |= set(re.findall(r"`([a-z][a-z-]+)(?: [^`]*)?`", _text(name)))
    commands = {path.parent.name for path in COMMANDS_ROOT.glob("*/command.toml")}
    assert named - commands <= other | {"research", "sha"}, named - commands - other
    assert {"decide", "exposure-event", "exposure-log", "revise", "record", "note",
            "source", "reservation-assignment", "reservation-head", "views"} <= named


def test_keeping_the_question_alone_can_complete_sketch():
    start = _flat(_section("SKILL.md", "Start here"))
    assert "Follow `../discuss/question-capture.md` and stop." in start
    assert "Approval of a wording alone ends at capture" in start
    assert "Every pass is optional" in _flat(_text("SKILL.md"))


def test_a_visit_takes_one_permission_and_leaves_one_receipt():
    visit = _flat(_section("SKILL.md", "The visit"))
    assert "Get permission** for the whole visit at once" in visit
    assert "nothing more per pass, per batch or at the close" in visit
    assert "one receipt covering every pass" in visit
    assert "write no second receipt" in _flat(_section("visit.md", "The receipt"))
    assert "A later visit needs a new grant" in _flat(_section("visit.md", "The grant"))


def test_the_seven_laws_are_all_present():
    laws = re.findall(r"^\d\. \*\*([^*]+)\*\*", _section("SKILL.md", "Seven laws"), re.MULTILINE)
    assert laws == ["Approve before effects.", "Account for every look", "Respect existing roles",
                    "Keep the program's readers separate", "Leave the question recoverable",
                    "Supersede by name.", "Verify each claim"]
    assert "lists every change of wording" in _flat(_section("SKILL.md", "Seven laws"))


def test_sketch_reads_no_measurements_and_draws_no_default_holdout():
    data = _flat(_section("passes.md", "Data"))
    assert "Measured values stay closed to Sketch, even for an open unit" in data
    assert "Draw no holdout by default" in data
    outline = _flat(_section("visit.md", "The outline"))
    assert "Not read: measured values" in outline
    assert "Write no holdback statement" in _flat(_section("SKILL.md", "Leaving Sketch"))


def test_reserving_protects_unresolved_aliases_and_needs_its_own_approval():
    body = _flat(_section("passes.md", "Reserving from metadata"))
    assert "donor identifiers with a verified common meaning" in body
    assert "It never establishes one" in body
    assert "Keep every unresolved match protected" in body
    assert "a grant that does not name it does not cover it" in body
    assert "ten title candidates per unit" in body


def test_outline_grant_and_receipt_hold_their_fields():
    outline = _flat(_section("visit.md", "The outline"))
    for field in ("Question:", "World:", "Project:", "Passes:", "Sources and caps:", "Not read:",
                  "Checked:", "Readers:", "Writes:", "Limits:", "Ends:"):
        assert field in outline, field
    grant = _flat(_section("visit.md", "The grant"))
    for field in ("Stage entry: Sketch", "(Sketch outline)", "Reads:", "Writes:", "pinned:"):
        assert field in grant, field
    receipt = _flat(_section("visit.md", "The receipt"))
    for field in ("Focus:", "Grant:", "Amendments:", "Ended by:", "Supersedes:", "Passes:",
                  "Not reached:", "Deferred:", "Reservation:", "Records:", "Outstanding:", "Next:"):
        assert field in receipt, field


def test_the_batch_payload_is_one_the_kernel_accepts():
    """The template, filled in, is canonical: both channels decode through the kernel."""
    import json

    from beliefs.reservation import exposure_event_from_facet

    block = re.search(r"^    (\{\"schema_version\".*?\}\})$", _section("visit.md", "Batches"),
                      re.MULTILINE | re.DOTALL).group(1)
    for old, new in (("source:<digest>", "source:" + "a" * 64),
                     ("coord:<question>@<revision>", f"coord:{'1' * 32}@{'2' * 32}"),
                     ("coord:<grant>@<revision>", f"coord:{'3' * 32}/{'4' * 32}@{'5' * 32}"),
                     ("<exposing, or non-exposing under the program's rule>", "exposing"),
                     ("<UTC second or day>", "2026-12-17"),
                     ("<person or model>", "agent/reader")):
        assert old in block, old
        block = block.replace(old, new)
    facet = json.loads(block)["facet"] | {"recorded_by": "agent/recorder"}
    facet["class"] = "title-search"
    facet["evidence"] = sorted(facet["evidence"])
    event = exposure_event_from_facet(facet)
    assert event.channel == "read" and len(event.evidence) == 2
    unfound = exposure_event_from_facet(facet | {"channel": "knowledge", "subjects": []})
    assert unfound.subjects == ()
    text = _flat(_section("visit.md", "Batches"))
    assert "`knowledge` channel with no subjects" in text


def test_a_screening_reader_returns_no_result_and_names_the_reserved_cohort():
    text = _flat(_text("screening.md"))
    assert "Use this only where" in text
    assert "name **that cohort's source** as a subject beside the article's" in text
    assert "Return no finding, direction, effect" in text
    assert "a missing accession clears nothing" in text


def test_ordinary_literature_needs_no_screening_and_lists_unreached_articles():
    text = _flat(_section("passes.md", "Literature"))
    assert "needs no clearance per article and no separate reader" in text
    assert "could not be reached, most useful first" in text
    assert "List deliberate deferrals separately" in text


def test_readback_opens_the_records_the_listings_only_name():
    """`notes` and `exposure-log` print no body and no evidence, so each candidate is read."""
    text = _flat(_section("resume.md", "Where to look"))
    assert "the listings print names only" in text
    assert "`record --address <event>`" in text and "prints no evidence" in text
    assert "with no subjects" in text
    cold = _flat(_section("resume.md", "A cold resume"))
    assert "no files, tracker, web or conversation" in cold
    assert "routine passes do not need it" in cold


def test_no_private_origin_enters_a_record_unasked():
    text = _flat(_section("SKILL.md", "Boundaries and preconditions"))
    assert "Before including a private thought id or a quotation from one, ask, each time" in text
    assert "never select a project yourself" in text


def test_neighbouring_skills_and_the_stage_reference_name_the_skill():
    skills = REPO_ROOT / "skills"
    for path in (skills / "discuss" / "question-capture.md", skills / "research-handoffs" / "SKILL.md"):
        assert "`../seed-question/SKILL.md`" in path.read_text(encoding="utf-8"), path.name
    assert "Sketch outline" in (skills / "research-handoffs" / "grant.md").read_text(encoding="utf-8")
    stages = (REPO_ROOT / "docs" / "research-stages.md").read_text(encoding="utf-8")
    sketch = _flat(stages.split("\n### Sketch\n", 1)[1].split("\n### ", 1)[0])
    assert "`seed-question`" in sketch
    assert "awaits its amendment" not in sketch and "disposable-world limit" not in sketch
