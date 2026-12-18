"""Job bindings as a workflow engine hands them over."""
from __future__ import annotations

import pytest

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


def test_a_key_that_is_not_text_is_refused():
    with pytest.raises(CrosswalkError) as caught:
        string_parameters({1: "a"})
    assert caught.value.code == "parameters"
