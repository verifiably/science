"""Pretty output: the report laid out for a person, with decoration added last."""
from __future__ import annotations

import re
import tomllib

import pytest

from science.loader import REPO_ROOT
from science.pretty import Presentation, color_enabled, envelope_text, render_pretty, restyle_text
from science.report import Finding, Heading, KeyVals, PinBlock, RecordBlock, SelectionBlock, Text

SGR = re.compile(r"\x1b\[[0-9;]*m")
ROOT, LOCAL, REV, UID = "98c541f3f9dfc9afef59fb7ab1829435", "ae5f812fb40b5ffbf68162ed046e91ea", \
    "c720278ed8f5a6f6736f4cde1913ee8e", "259e868ede8afddf106e5a745c016f33"
PLAIN = Presentation(width=100)
COLOR = Presentation(width=100, color=True)

EVERY_BLOCK = (
    Heading("World status"),
    KeyVals("corpora", (("a", "known=True live=True present=False"), ("b", "known=True live=True present=True"))),
    Finding("warning coverage independent-ref: missing root", corpus_id="a"),
    KeyVals("records in a", (("question", "12"), ("holdings-observation", "3"), ("note", "0"))),
    KeyVals("next", (("proposition:p1", "assess the first proposition"),), omitted=2),
    Finding("the epoch is stale"),
    RecordBlock(UID, f"question:{ROOT}.{LOCAL}.{REV}", "question", "Does expression variability rise with age?",
                (f"address: coord:{ROOT}/{LOCAL}", f"pinned: coord:{ROOT}/{LOCAL}@{REV}")),
    Text(f"selected through coord:{ROOT} for this invocation only"),
    SelectionBlock(f"coord:{ROOT}@{REV}", "Expression variability and age"),
    SelectionBlock(None, None),
    PinBlock("corpus-a", "marker-1", f"artifact:{UID}", ROOT, LOCAL, "source-x", "/srv/store", "admitted", "mounted"),
)


def _expected_color(flag, no_color, setting, isatty):
    """The colour table in ops `docs/cli-conventions.md`, row by row."""
    if flag == "always":
        return True  # explicit always: a terminal or a pipe, even with nonempty NO_COLOR
    if flag == "never":
        return False
    if no_color:
        return False  # nonempty NO_COLOR, "0" included, with auto or with no flag
    if flag == "auto":
        return isatty
    choice = setting or "never"  # no flag: the application setting, then the command default
    return choice == "always" or (choice == "auto" and isatty)


@pytest.mark.parametrize("flag", [None, "auto", "always", "never"])
@pytest.mark.parametrize("isatty", [False, True], ids=["pipe", "terminal"])
@pytest.mark.parametrize("no_color", [None, "", "0", "1"])
@pytest.mark.parametrize("setting", [None, "", "auto", "always", "never"])
def test_color_follows_the_shared_precedence(flag, isatty, no_color, setting):
    environ = {key: value for key, value in (("NO_COLOR", no_color), ("SCIENCE_COLOR", setting)) if value is not None}

    assert color_enabled(flag, environ, isatty=isatty) is _expected_color(flag, no_color, setting, isatty)


def test_the_color_rows_the_conventions_name():
    assert color_enabled("always", {"NO_COLOR": "1", "SCIENCE_COLOR": "never"}, isatty=False) is True
    assert color_enabled("never", {"SCIENCE_COLOR": "always"}, isatty=True) is False
    assert color_enabled("auto", {"NO_COLOR": ""}, isatty=True) is True
    assert color_enabled("auto", {"NO_COLOR": "0"}, isatty=True) is False
    assert color_enabled("auto", {"SCIENCE_COLOR": "always"}, isatty=False) is False
    assert color_enabled(None, {"NO_COLOR": "0", "SCIENCE_COLOR": "always"}, isatty=True) is False
    assert color_enabled(None, {"NO_COLOR": "", "SCIENCE_COLOR": "always"}, isatty=False) is True
    assert color_enabled(None, {"SCIENCE_COLOR": "auto"}, isatty=False) is False
    assert color_enabled(None, {}, isatty=True) is False


@pytest.mark.parametrize("flag", [None, "always", "never", "auto"])
def test_an_unknown_color_setting_fails_whatever_the_flag(flag):
    with pytest.raises(ValueError, match="SCIENCE_COLOR"):
        color_enabled(flag, {"SCIENCE_COLOR": "sometimes"}, isatty=True)


def test_names_lead_and_addresses_follow_in_a_block_its_handler_marked_named():
    report = (Heading("Projects"), KeyVals("projects", (
        (f"coord:{ROOT}", f"Expression variability and age @{REV}"),
        (f"coord:{LOCAL}", f"heliophysics @{UID} (selected)"),
    ), named=True))

    assert render_pretty(report, Presentation(width=120)) == (
        "Projects\n"
        f"  {'Expression variability and age':<30}  coord:{ROOT} @{REV}\n"
        f"  {'heliophysics (selected)':<30}  coord:{LOCAL} @{UID}\n"
    )


def test_hidden_identifiers_leave_only_the_names_of_a_named_block():
    report = (Heading("Project: health"),
              KeyVals("project", (("address", f"coord:{ROOT}"), ("revised", "2026-12-01"))),
              KeyVals("questions", ((f"coord:{LOCAL}", f"Does expression vary with age? @{REV}"),), named=True),
              KeyVals("recent", ((f"coord:{ROOT}/{LOCAL}", "2026-12-01 note — Stage outcome"),), named=True),
              KeyVals("unevaluated", ((f"coord:{UID}", "question Q — refused"),)))

    assert render_pretty(report, Presentation(width=100, identifiers=False)) == (
        "Project: health\n"
        "project\n"
        f"  address  coord:{ROOT}\n"
        "  revised  2026-12-01\n"
        "\n"
        "questions\n"
        "  Does expression vary with age?\n"
        "\n"
        "recent\n"
        "  2026-12-01 note — Stage outcome\n"
        "\n"
        "unevaluated\n"
        f"  coord:{UID}  question Q — refused\n"
    )


def test_a_hidden_identifier_row_wraps_under_its_first_line():
    report = (KeyVals("questions", ((f"coord:{LOCAL}", "Within one tissue, does expression vary more at older ages?"),),
                      named=True),)

    assert render_pretty(report, Presentation(width=40, identifiers=False)) == (
        "questions\n  Within one tissue, does expression\n      vary more at older ages?\n")


def test_a_named_value_with_several_identifiers_stays_whole():
    divergent = f"divergent: first @{REV}; second @{UID}"
    report = (KeyVals("projects", ((f"coord:{ROOT}", divergent),), named=True),)

    assert render_pretty(report, Presentation(width=200)) == f"projects\n  {divergent}  coord:{ROOT}\n"


def test_a_named_value_with_several_identifiers_keeps_them_when_identifiers_are_hidden():
    """Each identifier tells two tips of one name apart, so hiding them would hide the divergence."""
    divergent = f"divergent: first @{REV}; first @{UID}"
    report = (KeyVals("questions", ((f"coord:{ROOT}", divergent), (f"coord:{LOCAL}", f"second @{REV}")), named=True),)

    assert render_pretty(report, Presentation(width=200, identifiers=False)) == (
        f"questions\n  {divergent}\n  second\n")


def test_identifier_keys_alone_do_not_reorder_a_block_or_lose_its_findings():
    """A corpus id is 32 hex like an address; only the handler's mark moves a name forward."""
    report = (KeyVals("corpora", ((ROOT, "known=True live=True present=False"), (LOCAL, "known=True live=True present=True"))),
              Finding("warning coverage: missing root", corpus_id=ROOT))

    assert render_pretty(report, PLAIN) == (
        "corpora\n"
        f"  {ROOT}  known=True live=True present=False\n"
        "    ! warning coverage: missing root\n"
        f"  {LOCAL}  known=True live=True present=True\n"
    )


def test_a_named_corpora_block_keeps_its_findings():
    report = (KeyVals("corpora", ((ROOT, f"primary @{REV}"),), named=True),
              Finding("warning coverage: missing root", corpus_id=ROOT))

    assert render_pretty(report, Presentation(width=120)) == (
        "corpora\n"
        f"  primary  {ROOT} @{REV}\n"
        "! warning coverage: missing root\n"
    )


def test_text_prints_line_by_line_and_is_never_reflowed():
    """A `Text` block can be a stored document (`run-output`): its lines are its format."""
    document = "gene\tlog2fc\tp\nTP53\t1.2\t0.01\n\n    an indented line  with  two  spaces " + "x" * 60 + "\n"

    assert render_pretty((Heading("Output"), Text(document)), Presentation(width=40)) == "Output\n" + document
    assert render_pretty((Text("one line, no newline"),), Presentation(width=10)) == "one line, no newline\n"
    painted = render_pretty((Text(document),), Presentation(width=40, color=True))
    assert SGR.sub("", painted) == document


def test_an_identifier_row_too_wide_for_the_terminal_continues_under_its_label():
    report = (KeyVals("projects", ((f"coord:{ROOT}", f"Expression variability and age @{REV}"),), named=True),)

    assert render_pretty(report, Presentation(width=60)) == (
        "projects\n"
        "  Expression variability and age\n"
        f"      coord:{ROOT} @{REV}\n"
    )


def test_a_finding_stays_with_the_corpus_it_qualifies_and_counts_align_right():
    text = render_pretty(EVERY_BLOCK, PLAIN)

    assert text.index("  a  known=True") < text.index("    ! warning coverage") < text.index("  b  known=True")
    assert text.count("missing root") == 1
    counts = (("question", "12"), ("holdings-observation", "3"), ("note", "0"))
    assert "".join(f"  {kind:<20}  {count:>2}\n" for kind, count in counts) in text
    assert "  … 2 more propositions\n" in text
    assert "\n! the epoch is stale\n" in text


def test_a_record_leads_with_its_title_and_keeps_whole_identifiers():
    text = render_pretty(EVERY_BLOCK, PLAIN)

    assert "[question] Does expression variability rise with age?\n" in text
    assert f"  question:{ROOT}.{LOCAL}.{REV}\n  uid={UID}\n" in text
    assert f"  note:{ROOT}.{REV}  uid={UID}\n" in render_pretty(
        (RecordBlock(UID, f"note:{ROOT}.{REV}", "note", "A note"),), Presentation(width=120))
    assert f"  address: coord:{ROOT}/{LOCAL}\n" in text
    assert f"  pinned:\n      coord:{ROOT}/{LOCAL}@{REV}\n" in text
    assert "selected  Expression variability and age\n" in text
    assert "selected  none\n" in text
    assert "[pin] corpus-a mounted\n" in text and "  takes effect at the next session open\n" in text


@pytest.mark.parametrize("width", [28, 60, 100, 200])
def test_color_changes_no_visible_cell(width):
    plain = render_pretty(EVERY_BLOCK, Presentation(width=width))
    for truecolor in (False, True):
        painted = render_pretty(EVERY_BLOCK, Presentation(width=width, color=True, truecolor=truecolor))
        assert "\x1b[" in painted
        assert SGR.sub("", painted) == plain


@pytest.mark.parametrize("width", [28, 60])
def test_a_narrow_terminal_never_splits_an_identifier(width):
    text = render_pretty(EVERY_BLOCK, Presentation(width=width))

    for identifier in (f"question:{ROOT}.{LOCAL}.{REV}", f"coord:{ROOT}/{LOCAL}@{REV}", f"uid={UID}"):
        assert identifier in text
    assert all(len(line) <= width or re.search(r"[0-9a-f]{32}", line) for line in text.splitlines())


def test_identifiers_take_the_muted_role_and_findings_the_caution_role():
    palette = tomllib.loads((REPO_ROOT / "tools" / "palette.toml").read_text())
    muted, caution = palette["role"]["muted"], palette["role"]["caution"]
    painted = render_pretty(EVERY_BLOCK, COLOR)

    assert f"\x1b[{muted['sgr']}muid={UID}\x1b[0m" in painted
    assert f"\x1b[38;5;{caution['xterm']}m! the epoch is stale\x1b[0m" in painted
    assert "\x1b[1mWorld status\x1b[0m" in painted
    red, green, blue = (int(caution["rgb"][index:index + 2], 16) for index in (1, 3, 5))
    assert f"\x1b[38;2;{red};{green};{blue}m! the epoch is stale" in render_pretty(
        EVERY_BLOCK, Presentation(width=100, color=True, truecolor=True))


def test_the_palette_copy_is_version_one_with_the_three_status_roles():
    palette = tomllib.loads((REPO_ROOT / "tools" / "palette.toml").read_text())

    assert palette["version"] == 1
    assert {"alert", "caution", "muted"} <= set(palette["role"])


def test_restyling_canonical_text_only_mutes_identifiers():
    canonical = f"[question] question:{ROOT}.{REV} uid={UID}\nA title\n"

    assert restyle_text(canonical, PLAIN) == canonical
    painted = restyle_text(canonical, COLOR)
    assert SGR.sub("", painted) == canonical
    assert f"\x1b[2muid={UID}\x1b[0m" in painted and "\x1b[2mA title" not in painted


def test_a_refusal_reads_as_a_sentence_with_its_code_detail_and_invocation():
    payload = {"invocation_id": "caller_id", "workflow_environment": "env-key",
               "refusal": {"code": "kernel-refused", "message": "the rule is not held",
                           "data": {"kind": "RuleNotHeld", "requires": ["a", "b"]}}}

    assert envelope_text(payload, PLAIN, show_invocation=False) == (
        "refused (kernel-refused): the rule is not held\n"
        "  kind: RuleNotHeld\n"
        '  requires: ["a", "b"]\n'
        "  invocation caller_id\n"
        "  workflow environment env-key\n"
    )
    assert SGR.sub("", envelope_text(payload, COLOR, show_invocation=False)) == envelope_text(
        payload, PLAIN, show_invocation=False)


def test_a_successful_envelope_prints_the_invocation_only_when_asked():
    assert envelope_text({"invocation_id": "abc"}, PLAIN, show_invocation=False) == ""
    assert envelope_text({"invocation_id": "abc"}, PLAIN, show_invocation=True) == "invocation abc\n"
    assert envelope_text({"invocation_id": "abc", "workflow_environment": "k"}, PLAIN, show_invocation=False) == (
        "workflow environment k\n")
    assert envelope_text({"error": {"code": "internal-error", "message": "Internal error"}, "invocation_id": "abc"},
                         PLAIN, show_invocation=False) == "error (internal-error): Internal error\n  invocation abc\n"


def test_pretty_renders_artifact_and_confirmation_blocks():
    from science.report import ArtifactBlock, ConfirmationBlock

    digest = "a" * 64
    corpus = "b" * 32
    url = "https://example.test/publication"
    at = "2026-12-07T21:30:15Z"
    artifact = ArtifactBlock("catalog", digest, 42, url, None, None, "followed", at)
    confirmation = ConfirmationBlock(corpus, "c" * 32, digest, "d" * 32, "coord:published", url, "validated", at)
    report = render_pretty((artifact, confirmation), Presentation(width=110))
    assert "[artifact]" in report and "followed" in report
    assert "[confirmation]" in report and "validated" in report
    assert url in report and digest in report and corpus in report
