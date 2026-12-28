"""The research-handoffs skill keeps its packaged content, its record order and its limits."""
import re

import pytest
import yaml

from science.loader import COMMANDS_ROOT, REPO_ROOT, production_tree

SKILL = REPO_ROOT / "skills" / "research-handoffs"
FILES = ("SKILL.md", "explore.md", "probe.md", "confirm.md", "grant.md", "cases.md", "downloads.md")


def _text(name: str) -> str:
    return (SKILL / name).read_text(encoding="utf-8")


def _section(name: str, title: str) -> str:
    """The body of one `## ` section of a skill file."""
    for block in re.split(r"^## ", _text(name), flags=re.MULTILINE)[1:]:
        heading, _, body = block.partition("\n")
        if heading.strip() == title:
            return body
    raise AssertionError(f"{name}: no section {title!r}")


def _steps(body: str) -> list[str]:
    """The numbered steps of a section, each with its continuation lines."""
    return re.findall(r"^\d+\. [^\n]*(?:\n {3,}[^\n]*)*", body, flags=re.MULTILINE)


def _commands(body: str) -> list[str]:
    """The command each numbered step opens with, in order."""
    return re.findall(r"^\d+\. `([a-z][a-z-]*)", body, flags=re.MULTILINE)


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_research_handoffs_is_packaged_byte_for_byte(tmp_path):
    from science.adapters import build_adapter
    build_adapter(production_tree(), COMMANDS_ROOT, REPO_ROOT / "skills", tmp_path)
    for name in FILES:
        source = SKILL / name
        packaged = tmp_path / "skills" / "research-handoffs" / name
        assert source.is_file() and packaged.is_file(), name
        assert source.read_bytes() == packaged.read_bytes(), name


def test_skill_links_each_handoff_file():
    text = _text("SKILL.md")
    for name in FILES[1:]:
        assert f"]({name})" in text, name


def test_steps_name_shipped_commands():
    named = set()
    for name in FILES:
        named.update(_commands(_text(name)))
    assert {"decide", "exposure-event", "note", "claim", "run", "assess", "project-claim",
            "record", "reservation-head", "reservation-assignment", "spec"} <= named
    for command in named:
        assert (COMMANDS_ROOT / command / "command.toml").is_file(), command


def test_unit_check_reads_identity_assignments_and_history():
    body = _section("SKILL.md", "The unit check")
    assert _commands(body) == ["record", "reservation-head", "exposure-log"]
    assert "--scope <proposition>" in _flat(_steps(body)[1])


def test_probe_records_its_grant_and_earlier_looks_before_the_pre_statement():
    """The grant, then earlier looks, then the pre-statement, then a fresh unit check
    just before access; the readout event, the successor and the result note follow."""
    assert _commands(_section("probe.md", "Steps")) == [
        "decide", "exposure-event", "note", "reservation-head", "exposure-event",
        "reservation-assignment", "note"]
    steps = _steps(_section("probe.md", "Steps"))
    assert "before any access" in _flat(steps[4])
    assert "immediately before access" in _flat(steps[5])
    assert "other than by this visit's own writes in step 4" in _flat(steps[5])


def test_probe_reports_precision_and_writes_no_assessment():
    template = _flat(_section("probe.md", "The pre-statement"))
    for field in ("What was seen:", "Alternatives:", "Quantity:", "Method:",
                  "Units to spend:", "Unseen afterwards:", "Reservation terms:",
                  "History:", "No decision rule, no assessment."):
        assert field in template, field
    result = _flat(_steps(_section("probe.md", "Steps"))[-1])
    assert "standard errors" in result and "effective sample sizes" in result
    assert "assess" not in _commands(_section("probe.md", "Steps"))


def test_confirm_mints_claim_and_spec_after_its_grant_looks_handoff_and_reservation():
    assert _commands(_section("confirm.md", "Steps")) == [
        "decide", "acquire-import", "exposure-event", "note", "reservation-assignment",
        "claim", "reservation-head", "run", "assess", "reservation-assignment"]
    steps = [_flat(step) for step in _steps(_section("confirm.md", "Steps"))]
    claim = next(step for step in steps if step.startswith("10. `claim`"))
    assert "`claim` and then `spec`" in claim and "before any test read" in claim
    compare = next(step for step in steps if step.startswith("11. "))
    assert "immediately before access" in compare and "Stop on any mismatch" in compare
    assert "`assess` and then `verify`" in steps[12]


def test_confirm_handoff_is_sized_reviewed_and_pinned():
    template = _flat(_section("confirm.md", "The handoff"))
    for field in ("Prediction:", "Counts against it:", "Independent data:",
                  "Published results on those data:", "Reservation:", "Noise from:",
                  "fallback, because Probe was skipped", "Limits of transfer:",
                  "contradiction-only", "Calibration:", "the same noise source",
                  "Review:", "Draft spec: sha256", "Workflow tree:", "Entrypoint:",
                  "Targets:", "Environment:", "Calibration receipt: sha256",
                  "Use of reserved units:"):
        assert field in template, field
    sizing = _flat(_steps(_section("confirm.md", "Steps"))[1])
    assert "for both the sizing and the calibration" in sizing
    assert "A simulation alone cannot supply the noise estimate" in sizing
    assert "If it can do neither, stop" in sizing


def test_confirm_compares_execution_with_the_pins():
    table = _section("confirm.md", "The execution comparison")
    for row in ("Spec", "Workflow tree", "Entrypoint", "Targets", "Environment", "Dataset"):
        assert f"| {row} |" in table, row
    assert "A replay alone cannot show" in _flat(table)


def test_amendment_is_checked_approved_and_recorded_before_the_successor_spec():
    body = _section("confirm.md", "Amendments")
    steps = [_flat(step) for step in _steps(body)]
    assert "independent check" in steps[0]
    assert "explicit approval" in steps[1]
    assert steps[2].startswith("3. `decide`")
    assert "Off a shared world, record it on the task" in steps[2]
    assert steps[3].startswith("4. `spec --supersedes")
    assert "post-look" in _flat(body)


def test_claim_guards_the_query_read_and_verifies_after():
    body = _section("grant.md", "Claim each event")
    assert _commands(body) == ["exposure-event", "record", "project-claim", "record"]
    assert "the grant must cover" in _flat(body)
    _, read, write, check = map(_flat, _steps(body))
    assert "`uid:`" in read and "keeps every clause unchanged" in read
    assert "--target <project>" in write and "--address <event address>" in write
    assert "--expected-revision <uid from step 2>" in write and "--query" not in write
    assert "stale-revision" in write and "Resume an interrupted claim" in write
    assert "exposure-log --claimed" in check
    assert "verified project revision" in check and "receipt" in check


def test_claim_already_present_at_the_guarded_read_skips_the_write():
    claim = _steps(_section("grant.md", "Claim each event"))
    read = _flat(claim[1])
    assert "only predicate is `addresses`" in read and "other addresses" in read
    assert read.index("skip step 3") < read.index("adds one")
    assert "verify" in read and "step 4" in read
    resume = _flat(_section("grant.md", "Resume an interrupted claim"))
    receipt = _flat(_section("grant.md", "Close the visit"))
    case = _flat(_section("cases.md", "An event lands but its claim fails"))
    for text in (resume, receipt, case):
        assert all(outcome in text for outcome in ("already claimed", "repaired", "outstanding"))


def test_cold_resume_verifies_a_listed_claim_without_an_earlier_query():
    """A fresh session that finds the claim listed never ran step 2 of the claim, so it has
    no earlier clauses to compare; it checks the full query and the listing at one revision."""
    listed = _flat(_steps(_section("grant.md", "Resume an interrupted claim"))[2])
    assert "Follow all pages before taking absence as unclaimed" in listed
    assert "step 4 of “Claim each event”" not in listed
    assert "`record --address <project>`" in listed and "complete query" in listed
    assert "only predicate is `addresses`" in listed
    assert "`claimed by`" in listed and "same revision" in listed
    assert "no earlier query to compare" in listed
    assert "without writing" in listed and "`already claimed`" in listed
    assert "When both show the claim at one revision it is `already claimed`" in listed
    assert "When both show it absent, go to step 4" in listed
    assert "If the revisions differ, the query moved between the reads" in listed
    assert "`outstanding`" in listed and "stop" in listed


def test_an_unclaimed_event_blocks_a_program_until_its_assignment_considers_it():
    for path in (COMMANDS_ROOT / "exposure-event" / "prompt.md", REPO_ROOT / "docs" / "commands.md",
                 REPO_ROOT / "docs" / "exposure-and-reservation.md"):
        text = _flat(path.read_text(encoding="utf-8"))
        assert re.search(r"stops on it until that program's assignment considers it", text), path.name


def test_exposure_event_prompt_names_the_claim_that_follows():
    prompt = _flat((COMMANDS_ROOT / "exposure-event" / "prompt.md").read_text(encoding="utf-8"))
    assert "unattributed" in prompt and "--block-on unattributed" in prompt
    assert "project-claim" in prompt and "--expected-revision" in prompt
    assert "`exposure-log --claimed`" in prompt and "every page" in prompt


def test_interrupted_claim_is_repaired_without_reminting():
    body = _section("grant.md", "Resume an interrupted claim")
    assert "exposure-event" not in _commands(body)
    assert "steps 2 to 4" in _flat(body)
    assert "Never mint the event again" in _flat(body)
    assert "new authority" in _flat(body)


def test_grant_names_its_bounds_and_the_receipt_its_records():
    grant = _flat(_section("grant.md", "The grant"))
    for field in ("Not retrospective", "in these words:", "Handoff: sha256", "Reads:",
                  "Inputs to hold:", "Writes:", "Limits:", "Ends:",
                  "cannot authorize a scientific amendment", "never gives permission retroactively"):
        assert field in grant, field
    receipt = _flat(_section("grant.md", "Close the visit"))
    for field in ("Grant:", "Amendments:", "Ended by:", "Records:",
                  "Verified project: <coord:<root>@<revision>", "Execution comparison:", "Outstanding:", "never revives it"):
        assert field in receipt, field


def test_shared_world_requires_the_guard_before_the_first_write():
    guard = _flat(_section("SKILL.md", "Guarded claims"))
    assert "before the first write" in guard and "project-claim" in guard and "--expected-revision" in guard
    assert "stop" in guard and "grant" in guard
    for name in FILES:
        assert "interim restriction" not in _flat(_text(name)), name


def test_explore_names_its_data_and_stops_on_a_reserved_alias():
    body = _flat(_section("explore.md", "Adding to the list"))
    assert "stop: no read until" in body
    assert "the other task's handoff is revisited" in body
    steps = _steps(_section("explore.md", "Steps"))
    split = _flat(steps[3])
    assert "before any value is read" in split and "`non-exposing`" in split
    assert _commands(_section("explore.md", "Steps")) == [
        "derive", "reservation-head", "exposure-event"]
    recheck = _flat(steps[4])
    assert "immediately before access" in recheck and "Stop if" in recheck
    assert "other than by this visit's own writes in step 4" in recheck
    assert _flat(steps[5]).startswith("6. Look")
    assert "recheck" in body


def test_explore_split_names_its_commands_in_order():
    split = _flat(_steps(_section("explore.md", "Steps"))[3])
    assert split.index("`derive`") < split.index("`reservation-assignment`") < split.index(
        "`exposure-event`")


def test_handoff_description_reaches_research_without_a_stage():
    _, frontmatter, body = _text("SKILL.md").split("---", 2)
    description = yaml.safe_load(frontmatter)["description"]
    assert "picking up research" in description
    assert "read real data or set rules for it" in description
    assert "no stage" in description
    assert "before choosing a cutoff" in _flat(body.split("\n## ", 1)[0])


def test_pickup_distinguishes_new_and_continuing_work():
    guide = (REPO_ROOT / "docs/research-stages.md").read_text(encoding="utf-8")
    heading = "Declare the stage on the task"
    for section in (guide.split("## " + heading)[1].split("\n## ")[0], _section("SKILL.md", heading)):
        pickup = _flat(section)
        assert "With no source, use `none`" not in pickup and "then `none`" not in pickup
        assert "before opening a table" in pickup and "Start a new pilot in Explore" in pickup
        assert pickup.index("nearest ancestor") < pickup.index("Default research stage:")
        assert "explicit `none` ends" in pickup and "Never stamp `undeclared`" in pickup
        assert "`project.root`" in pickup and "private overlay" in pickup
        assert "continuing study" in pickup and "approved protocol" in pickup
        assert "research stage: none — tooling only" in pickup and "Sketch" in pickup
        assert "own note" in pickup and "close the visit" in pickup


def test_explore_separates_curation_and_comparison():
    template = _flat(_section("explore.md", "The read list"))
    assert "Purpose:" in template and "datasets to compare" in template
    assert "data cards" in template and "unresolved issues" in template
    steps = _steps(_section("explore.md", "Steps"))
    assert "owner judges" in _flat(steps[1]) and "exact list" in _flat(steps[2])
    change = _flat(_section("explore.md", "Adding to the list"))
    assert "curation alone" in change and "even if the units" in change
    assert "owner's approval" in change
    off_world = _flat(_section("grant.md", "Off a shared world"))
    assert "Explore read list" in off_world and "draft sha256" in off_world
    record = _flat(_section("explore.md", "Curation"))
    assert "observations, interpretations and advice" in record
    assert "affected units" in record and "weaker claim" in record
    assert "no package" in record and "without a lead" in _flat(_section("explore.md", "Leaving"))


def test_exclusions_need_reasons_even_without_a_cutoff():
    guide = (REPO_ROOT / "docs/research-stages.md").read_text(encoding="utf-8")
    explore = guide.split("\n### Explore\n")[1].split("\n### ")[0]
    for instructions in (explore, _section("explore.md", "Curation")):
        assert "each exclusion and its reason" in _flat(instructions)
    example = _section("cases.md", "Pickup and curation").split("**Possible duplicates.**")[1]
    assert "which assay it kept and why" in _flat(example.split("\n\n")[0])


@pytest.mark.parametrize("name,title,stage,recheck", [
    ("probe.md", "The pre-statement", "Probe", 6),
    ("confirm.md", "The handoff", "Confirm", 11),
])
def test_both_freezes_require_an_explore_basis(name, title, stage, recheck):
    template = _section(name, title)
    assert "Explore basis:" in template
    basis = _flat(template.split("Explore basis:", 1)[1].split("What was seen:", 1)[0])
    for field in ("visit", "batch log", "data version", "units", "measurements",
                  "transformations", "cutoffs", "limits", "unseen"):
        assert field in basis
    steps = [_flat(step) for step in _steps(_section(name, "Steps"))]
    assert "Explore basis" in steps[0] and "before fixing" in steps[0]
    assert "Explore basis" in steps[recheck - 1]
    assert "material change" in _flat(_text(name)) and "recheck" in _flat(_text(name))
    guide = (REPO_ROOT / "docs/research-stages.md").read_text(encoding="utf-8")
    entry = guide.split(f"\n### {stage}\n")[1].split("\n#")[0]
    assert "Explore basis" in entry
    if stage == "Confirm":
        assert "even after Probe" in _flat(entry)
        assert "Explore basis" in _steps(_section(name, "Amendments"))[0]


def test_independent_units_stay_unseen():
    guide = (REPO_ROOT / "docs/research-stages.md").read_text(encoding="utf-8")
    for section in (_section("SKILL.md", "Explore basis"), guide.split("## Explore basis")[1]):
        basis = _flat(section.split("\n## ")[0])
        assert "replication" in basis and "each materially different data type" in basis
        assert "file-only" in basis and "Never backdate" in basis
        assert "metadata" in basis and "unexecuted workflow" in basis
        assert "aliases" in basis and "derived copies" in basis
        assert "Never open the proposed independent units" in basis
        assert "return to Explore" in basis and "leave the freeze pending" in basis
    trail = (REPO_ROOT / "docs/exposure-and-reservation.md").read_text(encoding="utf-8")
    assert "Explore basis" in trail
    assert "post-look assessment" in _flat(trail) and "cannot serve as independent" in _flat(trail)


def test_cases_cover_the_six_design_cases():
    titles = re.findall(r"^## (.+)$", _text("cases.md"), flags=re.MULTILINE)
    assert titles == [
        "A parent changes stage while a child is paused",
        "Explore adds an alias of a sibling's reserved cohort",
        "A file-only Explore goes straight to Confirm",
        "A disposable Probe ends and a sibling later selects the same units",
        "The estimator changes after approval",
        "An event lands but its claim fails",
        "Pickup and curation",
        "Readiness for independent looks",
    ]


def test_pickup_and_curation_cases_identify_the_next_action():
    cases = _section("cases.md", "Pickup and curation")
    for situation, action in (
        ("Surgery dates", "Start in Explore"),
        ("Possible duplicates", "record how the program counted"),
        ("Ongoing solar study", "keep both aligned outcomes sealed"),
        ("Two cohorts", "wait for the owner"),
        ("Tool becomes a pilot", "declare the change"),
        ("Benchmark", "tooling only"),
        ("Linked project", "private overlay"),
        ("Outlier review", "accept the plot"),
    ):
        example = cases.split(f"**{situation}.**", 1)
        assert len(example) == 2 and action in _flat(example[1].split("\n\n", 1)[0]), situation


def test_formal_cases_distinguish_transferable_preparation_from_exposure():
    inherited = _flat(_section("cases.md", "A parent changes stage while a child is paused"))
    assert "Explore basis" in inherited and "return to Explore" in inherited
    direct = _flat(_section("cases.md", "A file-only Explore goes straight to Confirm"))
    assert "Explore basis" in direct and "alias" in direct and "stop" in direct
    cases = _flat(_section("cases.md", "Readiness for independent looks"))
    assert "inherited Confirm" in cases and "only independent sample" in cases
    assert "catalog" in cases and "different measurement" in cases and "pending" in cases
    assert "separate sample" in cases and "Probe approval" in cases


def test_unit_check_reads_every_exposure_event_not_only_by_subject():
    """A knowledge event names units and no subject, so a subject filter alone misses it."""
    body = _flat(_section("SKILL.md", "The unit check"))
    assert "every page of the unfiltered `exposure-log`" in body
    assert "events with no subjects included" in body
    assert "`exposure-log --subject <address>` narrows the list as an aid only" in body
    assert "`record --address <event>`" in body


def test_recheck_is_recorded_beside_the_approved_draft_not_in_it():
    body = _flat(_section("SKILL.md", "The unit check"))
    assert "The first check goes in the draft" in body
    assert "recorded separately against the approved draft's digest" in body
    assert "leaves the approval standing" in body


def test_claims_and_recovery_use_the_grant_project_not_the_selection():
    claim = _flat(_section("grant.md", "Claim each event"))
    assert "`project-show`" in claim and "the grant's project" in claim
    assert "`exposure-log --claimed --project <grant project>`" in claim
    assert "`claimed by`" in claim
    resume = _section("grant.md", "Resume an interrupted claim")
    first = _flat(_steps(resume)[0])
    assert "`project-show`" in first and "stop" in first
    assert "`exposure-log --claimed --project <grant project>`" in _flat(resume)
    close = _flat(_section("grant.md", "Close the visit"))
    assert "in the grant's project" in close


def test_files_only_needs_no_project_and_stops_before_world_records():
    boundaries = _flat(_section("SKILL.md", "Boundaries and preconditions"))
    assert "Choose the route first" in boundaries
    assert "Files only needs no selected project" in boundaries
    for name in ("probe.md", "confirm.md"):
        opening = _flat(_text(name).split("\n## ", 1)[0])
        assert "On files only, stop at the approved draft" in opening, name
        template = _section(name, "The pre-statement" if name == "probe.md" else "The handoff")
        assert "files only" not in template, name


def test_confirm_holds_input_bytes_not_only_their_declaration():
    hold = _flat(_steps(_section("confirm.md", "Steps"))[5])
    assert "`dataset-declare` records pins and holds no bytes" in hold
    assert "`fetch`" in hold
    grant = _flat(_section("grant.md", "What a grant covers"))
    assert "acquiring or fetching the bytes" in grant


def test_confirm_allows_a_reasoned_probe_skip_beyond_the_last_sample():
    sizing = _flat(_steps(_section("confirm.md", "Steps"))[1])
    assert "Skip the Probe only" not in sizing
    assert "must be skipped when it would spend the only independent sample" in sizing
    assert "may be skipped for another stated reason" in sizing


def test_files_only_split_and_proceed_lines_match_the_route():
    split = _flat(_steps(_section("explore.md", "Steps"))[3])
    assert "On files only, the split's runs, assignment and event need a world" in split
    route = _flat(_section("SKILL.md", "Which world"))
    assert "Probe and Confirm cannot" in route and "stop at the approved draft" in route


def test_world_and_project_checks_name_commands_that_report_them():
    grant = _flat(_text("grant.md"))
    assert "in the grant's world" not in grant
    assert grant.count("the `world:` line `views` prints") >= 2


def test_cases_follow_the_corrected_routes():
    straight = _flat(_section("cases.md", "A file-only Explore goes straight to Confirm"))
    assert "On a disposable world no shared-world grant or query claim applies" in straight
    repair = _flat(_section("cases.md", "An event lands but its claim fails"))
    assert "`exposure-log --claimed --project <grant project>`" in repair
    assert "`project-show`" in repair


def test_the_claimed_by_row_stands_for_the_whole_listing():
    """`exposure-log --claimed` prints one `claimed by` row in its summary, none per event."""
    check = _flat(_steps(_section("grant.md", "Claim each event"))[3])
    assert "under a summary whose one `claimed by` row names the grant's project" in check
    assert "an event has none of its own" in check
    listed = _flat(_steps(_section("grant.md", "Resume an interrupted claim"))[2])
    assert "one `claimed by` row, for every event listed" in listed


def test_a_receipt_can_close_an_interrupted_visit_with_its_repair():
    close = _flat(_section("grant.md", "Close the visit"))
    assert "interrupted after <UTC time of its last record>; closed by this receipt" in close
    assert "gives `Grant` and `Ended by` once for each" in close
    assert "the repair is done" in close
    assert "A repair's line ends `this grant covers its claim and the receipt only`" in _flat(
        _section("grant.md", "The grant"))


def test_a_later_visit_on_one_task_is_told_apart_by_name():
    assert "adds `, visit <n>`, counting from 2, to the grant's name and to the receipt's" in _flat(
        _section("grant.md", "The grant"))


def test_the_unit_check_looks_for_a_suspected_alias_beyond_the_head():
    """No assignment lists a suspected alias until the owner decides, at any stage."""
    head = _flat(_steps(_section("SKILL.md", "The unit check"))[1])
    assert "The head lists assigned units only" in head
    assert "read the policy note the assignment's `account` names, and earlier receipts" in head


def test_an_export_from_a_shared_world_is_file_acquisition_with_its_own_limits():
    """The owner's rule of 2026-12-26: no grant, yet the reservation check, the read list and the log all remain."""
    guide = (REPO_ROOT / "docs/research-stages.md").read_text(encoding="utf-8")
    permissions = _flat(guide.split("\n## Permissions and receipts\n")[1].split("\n## ")[0])
    files_only = _flat(_section("SKILL.md", "Which world").split("- **Files only**")[1].split("\n\n")[0])
    for rule, lead, check in (
            (permissions, "On a file-only visit, copying held datasets out of a shared world with `export-run`",
             "[check the actual units](#before-any-look)"),
            (files_only, "On this route, copying held datasets out of a shared world with the attended `export-run`",
             "do the unit check")):
        sentence = rule[rule.index(lead):]
        assert "`export-run` or `export-dataset`" in sentence
        assert "is file acquisition: it writes nothing to that world and needs no shared-world grant." in sentence
        approval = (f"Before the export, {check} and get the owner's approval of the Sketch outline or "
                    "Explore read list that names each export.")
        assert approval in sentence
        assert sentence.index(approval) < sentence.index("Then enter each export in the task's batch account.")
        assert "The stage's limits still bind what is read from the copy: Sketch reads no measured values." in sentence


def test_the_export_rule_covers_only_the_two_export_commands_on_files():
    """A grant is still what a shared-world visit and every write there need."""
    which = _section("SKILL.md", "Which world")
    shared = _flat(which.split("- **Shared world**")[1].split("\n- **")[0])
    assert "Writes there need a grant" in shared and "export" not in shared
    off_world = _flat(_section("grant.md", "Off a shared world"))
    assert off_world.startswith(
        "Files and disposable worlds need no shared-world grant. Copying held datasets out of a shared world "
        "for files-only work needs no shared-world grant either, under the limits in `SKILL.md` (\"Which world\"). "
        "Record each owner decision on the task")
    for name in FILES[1:]:
        assert "export-run" not in _text(name) and "export-dataset" not in _text(name), name


def test_a_files_only_sketch_follows_the_export_rule_through_its_outline():
    """The owner's ruling on the Sketch case: the outline names the export; nothing else about Sketch loosens."""
    seed = (REPO_ROOT / "skills" / "seed-question" / "SKILL.md").read_text(encoding="utf-8")
    routes = seed.split("\n## Routes\n")[1].split("\n## ")[0]
    files_only = _flat(routes.split("- **Files only:**")[1])
    assert ("Copying held datasets out of a shared world needs no shared-world grant on this route, under the "
            "export rule in `../research-handoffs/SKILL.md` (\"Which world\")") in files_only
    assert "the unit check and the owner's approval of an outline that names each export come first" in files_only
    assert "each export enters the batch account" in files_only
    assert "measured values in the copy stay closed" in files_only
    assert "export-run" not in seed and "export-dataset" not in seed


def _shell_lines(text: str) -> list[str]:
    """The command lines of a text's `sh` blocks, comments removed."""
    blocks = re.findall(r"^ *```sh\n(.*?)^ *```", text, flags=re.MULTILINE | re.DOTALL)
    return [line.split(" #")[0].strip() for block in blocks for line in block.splitlines() if line.strip()]


def test_download_commands_parse_and_cover_the_whole_route():
    """Every `science` line an agent would copy is one this version accepts, in working order."""
    from science.cli import build_parser

    parser = build_parser(production_tree())
    lines = [line for line in _shell_lines(_text("downloads.md")) if line.startswith("science ")]
    parsed = [parser.parse_args(line.split()[1:]) for line in lines]
    assert [args.command for args in parsed] == [
        "acquire-start", "acquire-status", "acquire-resume", "acquire-export"]
    assert parsed[1].files


def test_download_static_plan_is_accepted():
    """The hand-written plan is copied as it stands, so it must be a plan `start` takes."""
    from science.acquisition.plan import parse_plan

    [example] = re.findall(r"^ *```json\n(.*?)^ *```", _text("downloads.md"), flags=re.MULTILINE | re.DOTALL)
    plan = parse_plan(example.encode(), max_requests=10)
    assert [seed.name for seed in plan.seeds] == ["matrix.txt.gz", "samples.txt"]
    assert plan.seeds[0].expected and not plan.seeds[1].expected


def test_download_defaults_match_the_configured_limits():
    from science.acquisition.bounds import AcquisitionBounds

    text = _flat(_text("downloads.md"))
    defaults = AcquisitionBounds()
    assert f"{defaults.max_response_bytes // 2**20} MiB" in text
    assert f"{defaults.max_total_bytes // 2**30} GiB" in text


def test_downloads_grant_no_look_and_replace_scratch_scripts():
    text = _flat(_text("downloads.md"))
    assert "Do not write a download script" in text
    assert "A download is not permission to open a file" in text
    assert "Fetch only files that the approved read list or handoff names" in text
    assert "On a shared world the grant must cover acquiring them" in text
    assert "Do the unit check first and the recheck just before opening them" in text
    assert "report the gap" in text


def test_download_completeness_covers_undiscovered_files():
    """A traversal can have nothing failed or pending while responses still name unseen files."""
    text = _flat(_text("downloads.md"))
    assert "exit 0 even when files failed" in text
    assert ("complete when `failed`, `pending` and `active` are all 0 and there is no `expansion` entry"
            ) in text
    assert "`unexpanded`" in text and "--max-requests" in text


def test_download_digest_claims_stop_at_what_the_plan_supplies():
    assert "only where the plan gives `expected`" in _flat(_text("downloads.md"))
    cohort = _flat((REPO_ROOT / "skills" / "transcriptomics" / "cohort-qa.md").read_text(encoding="utf-8"))
    assert "checks digests" not in cohort


def test_confirm_inputs_are_sealed_without_a_readable_copy():
    fetching, exporting = _flat(_section("downloads.md", "Steps")).split(" 3. ")
    assert "science acquire export" not in fetching
    assert "science acquire export" in exporting and "Do not export a set you will seal for a Confirm" in exporting
    assert "without exporting them" in _flat(_steps(_section("confirm.md", "Steps"))[5])


def test_stages_that_take_files_point_to_the_download_steps():
    explore = _steps(_section("explore.md", "Steps"))
    assert "](downloads.md)" in explore[2] and explore[2].index("approval") < explore[2].index("downloads.md")
    confirm = _steps(_section("confirm.md", "Steps"))
    assert "](downloads.md)" in confirm[5]
    cohort = REPO_ROOT / "skills" / "transcriptomics" / "cohort-qa.md"
    assert "`../research-handoffs/downloads.md`" in cohort.read_text(encoding="utf-8")


def test_agent_guide_names_the_download_route():
    guide = _flat((REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8"))
    assert "`science acquire start --plan FILE`" in guide
    assert "skills/research-handoffs/downloads.md" in guide
