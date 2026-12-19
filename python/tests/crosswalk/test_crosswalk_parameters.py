"""Job bindings as a workflow engine hands them over."""
from __future__ import annotations

import pytest
from snakemake.cli import parse_config

from science_crosswalk import CrosswalkError, Policy, string_parameters


def test_strings_pass_through_and_parsed_scalars_return_to_their_bound_spelling():
    # Snakemake 9 turns exactly `True`, `False` and an empty value into True, False and None.
    config = {"inputs": "inputs", "out": ".", "hgnc_release": "2025-09-05", "allow": "exact,previous",
              "allow_current_with_shadows": "true", "symbol_column": None, "key_split": True, "row_column": False}
    assert string_parameters(config) == {
        "inputs": "inputs", "out": ".", "hgnc_release": "2025-09-05", "allow": "exact,previous",
        "allow_current_with_shadows": "true", "symbol_column": "", "key_split": "True", "row_column": "False"}
    assert string_parameters({}) == {}


def test_a_permission_bound_in_another_spelling_is_refused_not_coerced():
    bindings = string_parameters({"allow_single_secondary": True})
    with pytest.raises(CrosswalkError) as caught:
        Policy.from_parameters(bindings)
    assert caught.value.code == "policy"


@pytest.mark.parametrize("value", [7468, 1.5, ["a"], {"a": "b"}])
def test_a_value_whose_bound_spelling_is_lost_is_refused(value):
    with pytest.raises(CrosswalkError) as caught:
        string_parameters({"key_column": value})
    assert caught.value.code == "parameters" and caught.value.key == "key_column"


@pytest.mark.parametrize(("bound", "arrives"), [
    # These reach the library as they were bound.
    ("Gene Symbol", "Gene Symbol"), ("Symbol#2", "Symbol#2"), ("3' end", "3' end"), ("a:b", "a:b"), ("Gene & !Symbol", "Gene & !Symbol"),
    ("exact,previous", "exact,previous"), ("2025-09-05", "2025-09-05"), ("null", "null"), ("true", "true"),
    ("dataset:sha256:" + "0" * 64, "dataset:sha256:" + "0" * 64), ("", ""), ("True", "True"), ("False", "False"),
    # Snakemake rewrites these before the library sees them.
    ("Symbol #2", "Symbol"), ('"Symbol #2"', "Symbol"), ('"Symbol"', "Symbol"), ("Symbol'", "Symbol"), ("''", ""),
    (" Symbol ", "Symbol"), ("Gene\nSymbol", "Gene Symbol"), ("!tag Symbol", "Symbol"), ("&anchor Symbol", "Symbol"),
    ("---", ""), ("--- Symbol", "Symbol"), ("|", ""), ("'True'", "True"), (" 'Symbol #2'", " 'Symbol #2"),
    ("Gene\n\nSymbol", "Gene\nSymbol"),
    # Text YAML cannot read is handed over as it stands.
    ("a: b: c", "a: b: c"), ("& Symbol", "& Symbol"),
])
def test_what_snakemake_leaves_of_a_text_binding(bound, arrives):
    assert string_parameters(parse_config([f"key_column={bound}"])) == {"key_column": arrives}


@pytest.mark.parametrize("text", [
    "Symbol #2", "'Symbol'", '"Symbol"', "3' end", " Symbol ", "!tag Symbol", "&anchor Symbol", "- Symbol", "Symbol: 2",
    "Symbol:", "[Symbol]", "{Symbol}", "---", "|", "# Symbol", "7468", "0042", "nan", "True", "null", "", "a\\b", "a\tb",
])
def test_single_quotes_with_a_space_outside_them_carry_any_one_line_text(text):
    bound = " '" + text.replace("'", "''") + "' "
    assert string_parameters(parse_config([f"key_column={bound}"])) == {"key_column": text}


@pytest.mark.parametrize("bound", ["7468", "0042", "1e5", "nan", "Symbol: 2", "Symbol:", "- Symbol", "[Symbol]", "{Symbol}"])
def test_a_binding_snakemake_reads_as_a_number_or_a_collection_is_refused(bound):
    with pytest.raises(CrosswalkError) as caught:
        string_parameters(parse_config([f"key_column={bound}"]))
    assert (caught.value.code, caught.value.key) == ("parameters", "key_column")


def test_a_key_that_is_not_text_is_refused():
    with pytest.raises(CrosswalkError) as caught:
        string_parameters({1: "a"})
    assert caught.value.code == "parameters"


def test_a_uniprot_release_bound_bare_is_refused_with_the_way_to_bind_it():
    # Python reads 2026_04 as the integer 202604, and so does Snakemake.
    with pytest.raises(CrosswalkError) as caught:
        string_parameters(parse_config(["uniprot_release=2026_04"]))
    assert (caught.value.code, caught.value.key) == ("parameters", "uniprot_release")
    assert "single quotes with a space outside each" in caught.value.detail
    assert string_parameters(parse_config(["uniprot_release= '2026_04' "])) == {"uniprot_release": "2026_04"}
