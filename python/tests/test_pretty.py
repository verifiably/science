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


@pytest.mark.parametrize(("flag", "no_color", "setting", "isatty", "expected"), [
    ("always", None, None, False, True),
    ("always", "1", "never", False, True),
    ("never", None, "always", True, False),
    ("auto", None, None, True, True),
    ("auto", "", None, True, True),
    ("auto", "0", None, True, False),
    ("auto", "1", "always", True, False),
    ("auto", None, "always", False, False),
    (None, "1", "always", True, False),
    (None, "0", "always", True, False),
    (None, "", "always", False, True),
    (None, None, "always", False, True),
    (None, None, "auto", True, True),
    (None, None, "auto", False, False),
    (None, None, "never", True, False),
    (None, None, "", True, False),
    (None, None, None, True, False),
])
def test_color_follows_the_shared_precedence(flag, no_color, setting, isatty, expected):
    environ = {key: value for key, value in (("NO_COLOR", no_color), ("SCIENCE_COLOR", setting)) if value is not None}

    assert color_enabled(flag, environ, isatty=isatty) is expected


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


def test_a_named_value_with_several_identifiers_stays_whole():
    divergent = f"divergent: first @{REV}; second @{UID}"
    report = (KeyVals("projects", ((f"coord:{ROOT}", divergent),), named=True),)

    assert render_pretty(report, Presentation(width=200)) == f"projects\n  {divergent}  coord:{ROOT}\n"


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
