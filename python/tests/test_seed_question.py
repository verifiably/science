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
    other = {"quarry", "knowledge", "read", "subjects", "evidence", "units", "observer", "about",
             "inputs", "account", "exposing"}
    named = set()
    for name in FILES:
        named |= set(re.findall(r"`([a-z][a-z-]+)(?: [^`]*)?`", _text(name)))
    commands = {path.parent.name for path in COMMANDS_ROOT.glob("*/command.toml")}
    assert named - commands <= other | {"research", "sha"}, named - commands - other
    assert {"decide", "exposure-event", "exposure-log", "project-claim", "revise", "record", "note",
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


def test_reservation_criteria_do_not_select_pilot_units():
    first = _flat(_section("passes.md", "Reserving from metadata").split("\n2. ")[0])
    assert "protection roster" in first and "metadata" in first
    assert "before reading counts" in first and "If counts came first" in first
    assert "pilot eligibility" in first and "date completeness" in first
    assert "close Sketch" in first and "Explore" in first


def test_sketch_exit_requires_empirical_preparation():
    leaving = _flat(_section("SKILL.md", "Leaving Sketch"))
    assert "before choosing" in leaving and "cutoffs" in leaving
    assert "Probe and Confirm" in leaving and "Explore basis" in leaving
    assert "separate" in leaving and "return to Explore" in leaving
    assert "`../research-handoffs/SKILL.md`" in leaving
    assert "published results" in leaving and "next unit check" in leaving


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
                  "Not reached:", "Deferred:", "Reservation:", "Records:",
                  "Verified project: <coord:<root>@<revision>", "Outstanding:", "Next:"):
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
    assert "Use this only where the program restricts indirect exposure" in text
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
    assert "its `account` names the approval and the release policy" in text
    cold = _flat(_section("resume.md", "A cold resume"))
    assert "no files, tracker, web or conversation" in cold
    assert "routine passes do not need it" in cold


def test_every_note_decision_and_task_of_the_thread_names_the_question():
    """`resume.md` tells one thread from another by this line alone."""
    opening = _flat(_text("passes.md").split("\n## ", 1)[0])
    assert "every `note`, `decide` and `task` body opens with `Focus: coord:<question>@<revision>`" in opening
    assert "`Focus` line names this question" in _flat(_section("resume.md", "Where to look"))


def test_a_reservation_records_its_approval_and_policy_before_the_assignment():
    steps = re.findall(r"^\d\. (?:[^\n]*(?:\n {3,}[^\n]*)*)", _section("passes.md", "Reserving from metadata"),
                       re.MULTILINE)
    body = [_flat(step) for step in steps]
    decide = next(i for i, step in enumerate(body) if "`decide`" in step)
    policy = next(i for i, step in enumerate(body) if step.split(". ", 1)[1].startswith("`note`"))
    assign = next(i for i, step in enumerate(body) if "`reservation-assignment`" in step)
    assert decide < policy < assign
    assert "the owner's words" in body[decide] and "roster's digest" in body[decide]
    assert "release conditions" in body[policy] and "who can release" in body[policy]
    assert "`account`" in body[assign] and "`inputs`" in body[assign]


def test_an_approval_given_during_a_visit_is_a_new_decision():
    grant = _flat(_section("visit.md", "The grant"))
    assert "Any approval given during the visit is a new `decide`" in grant
    assert "before the act it covers" in grant and "`Amendments`" in grant


def test_the_query_boundary_is_stated_alike_everywhere():
    wording = "a project's or the question's query"
    for text in (_section("SKILL.md", "Boundaries and preconditions"), _section("passes.md", "World"),
                 _section("visit.md", "The grant"),
                 (REPO_ROOT / "docs" / "development.md").read_text(encoding="utf-8")):
        assert wording in _flat(text)


def test_events_cite_a_grant_only_where_one_was_recorded():
    batches = _flat(_section("visit.md", "Batches"))
    assert "the pinned question, and the pinned grant where one was recorded" in batches
    assert "With no grant, put the task and the outline's digest in the account" in batches


def test_a_return_receipt_relates_to_the_earlier_ones():
    assert "Earlier visits:" in _flat(_section("visit.md", "The receipt"))
    assert "every visit receipt that no later record supersedes, newest first" in _flat(
        _section("resume.md", "Where to look"))


def test_preparation_needs_no_permission_and_world_reads_are_not_looks():
    laws = _flat(_section("SKILL.md", "Seven laws"))
    assert "The stage note, the thread readback and the unit check are preparation" in laws
    assert "Reading world records is not a look at data" in laws


def test_screening_follows_the_program_and_asks_once_where_it_is_silent():
    text = _flat(_section("passes.md", "Literature"))
    assert "ask the owner once, in the outline's `Readers` line" in text
    assert "or a reserved cohort could appear" not in text


def test_reviewer_checks_the_combined_map():
    assert "have the reviewer check the combined map" in _flat(_section("SKILL.md", "The visit"))


def test_dropped_leads_stay_in_the_workspace_tracker():
    framing = _flat(_section("passes.md", "Framing"))
    assert "Record a dropped or shelved lead on the visit's task in the workspace's tracker" in framing
    assert "Leave the world `task` unchanged" in framing


def test_reservation_approval_is_pinned_even_without_a_shared_grant():
    grant = _flat(_section("visit.md", "The grant"))
    assert "Even on a disposable world, record reservation approval with `decide`" in grant
    steps = _flat(_section("passes.md", "Reserving from metadata"))
    assert "On every world, `decide` records that approval" in steps
    assert "the pinned decision and policy note in `account`" in steps


def test_world_results_reach_the_next_unit_check():
    laws = _flat(_section("SKILL.md", "Seven laws"))
    assert "list the result and the units in the receipt" in laws
    assert "A record that reports results on protected data is closed like its article" in laws
    leaving = _flat(_section("SKILL.md", "Leaving Sketch"))
    assert "Include results learned from world records and the units they concern" in leaving
    check = _flat(_section("passes.md", "The check before a look"))
    assert "Check earlier receipts for results on these units" in check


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


def test_preparation_reads_records_and_never_the_pages_themselves():
    """The unit check needs no grant, so it may not reach what a grant would cover."""
    check = _flat(_section("passes.md", "The check before a look"))
    assert "The check reads records of roles and of looks" in check
    assert "the task's own batch log and earlier attempts" in check
    assert "and a sibling task's notes and batch log" in check
    assert "is itself a look" in check and "waits for the permission" in check
    assert ("A page read by mistake is a look: tell the person, name it in the outline, record it "
            "as earlier work once permission covers it, and name it in the receipt") in check
    assert "Preparation reads records about data, never its pages or files" in _flat(
        _section("SKILL.md", "Seven laws"))


def test_aliases_before_permission_come_from_records_and_the_person():
    check = _flat(_section("passes.md", "The check before a look"))
    assert "Before permission, aliases are those the world's records and the person give" in check
    assert "Searching a catalog for more is a look to put in the outline" in check
    assert "protected from that moment and checked before the next look" in check


def test_no_command_reads_a_closed_file():
    laws = _flat(_section("SKILL.md", "Seven laws"))
    assert "Closed means no command reads the contents" in laws
    assert "not a count, a search or a conversion, even when its output is discarded" in laws


def test_a_suspected_alias_is_looked_for_beyond_the_reservation_head():
    check = _flat(_section("passes.md", "The check before a look"))
    assert "and the policy note and receipts for suspected aliases" in check
    assert "`reservation-head` alone misses it" in check
    where = _flat(_section("resume.md", "Where to look"))
    assert "The head lists assigned units only" in where
    assert "A suspected alias stays protected through the policy note and the receipts" in where


def test_screening_binds_people_and_keeps_its_check_outside_the_analysis():
    who = _flat(_section("screening.md", "Who may read what"))
    assert "Take titles from a listing that says nothing of what the articles report" in who
    assert "A file name, authors or a year beside a title are no bar" in who
    assert "a person who will analyse reads no uncleared article and no unchecked block" in who
    assert "An article with no identifier cannot be a `source`" in who
    brief = _flat(_section("screening.md", "The brief"))
    assert 'Write the blocks and the closing line to <file>, and reply only "done"' in brief
    assert "Give one block per article" in brief and "Return one block per article" not in brief
    assert "the check goes to a second fresh session" in brief


def test_an_interrupted_visit_is_repaired_under_the_ordinary_outline():
    interrupted = _flat(_section("visit.md", "An interrupted visit"))
    assert ("After the grant has ended, a repair is a later visit. Ask for it with the ordinary "
            "outline") in interrupted
    assert "`Passes: none; repair and close`" in interrupted
    assert "`Earlier work`" in interrupted
    assert 'ends "this grant covers its claim and the receipt only"' in interrupted
    assert "closes both visits, giving `Grant` and `Ended by` once for each" in interrupted
    assert "Other unfinished visits met on the way are not yours to repair" in interrupted
    assert "`Outstanding`" in interrupted


def test_a_receipt_names_how_each_visit_ended_and_what_it_overtakes():
    receipt = _flat(_section("visit.md", "The receipt"))
    assert "the repair is done" in receipt
    assert "interrupted after <UTC time of its last record>; closed by this receipt" in receipt
    assert "each statement of theirs this visit settles, corrects or overtakes, quoted" in receipt
    assert "adds `, visit <n>`, counting from 2" in _flat(_section("visit.md", "The grant"))


def test_a_batch_has_one_observer_and_its_effect_follows_the_program():
    batches = _flat(_section("visit.md", "Batches"))
    assert "Two observers make two events, prior knowledge included" in batches
    assert "where the rule is silent, write `exposing`" in batches
    assert "a screening reader's reading" in batches
    assert "A look whose hits or files have no record" in batches
    definition = _flat(_section("passes.md", "Definition"))
    assert "One event per observer" in definition
    assert "A return records only what is new since the thread's last such event" in definition


def test_data_and_literature_keep_to_the_agreed_search_and_mark_derived_numbers():
    data = _flat(_section("passes.md", "Data"))
    assert "An accession recalled from memory is prior knowledge" in data
    assert "only where the outline's sources and caps cover it" in data
    text = _flat(_section("passes.md", "Literature"))
    assert "Give the sort order with each query" in text
    assert "a permission says what may be read, never how it is fetched" in text
    assert "read off a figure or computed from published numbers is yours" in text
