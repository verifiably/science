"""The mapping record: one line per source occurrence, compound fields and Gene ID corroboration."""
from __future__ import annotations

import itertools

import pytest

from science_crosswalk import Column, CrosswalkError, Policy, Table, about_facet, map_rows, write_mapping
from science_crosswalk.canonical import digest_of, read_lines

from synthetic_release import APPROVED

DATASET = "dataset:sha256:" + "5" * 64
SYMBOL = Column("Gene Symbol", "hgnc.symbol")
SYMBOLS = Column("Gene Symbol", "hgnc.symbol", compound=True, trim=True)
GENE_IDS = Column("ENTREZ_GENE_ID", "ncbigene", compound=True, trim=True)
ENSEMBL = Column("gene_id", "ensembl", "gene-stable")
PREVIOUS = Policy(allow=("exact", "previous"))


def ref(gene):
    return {"id": gene, "release": "2025-09-05"}


def lines_for(index, column, values, policy=Policy(), *, corroboration=None):
    table = Table(DATASET, "annotations.tsv", column, corroboration)
    names = [column.name] + ([corroboration.name] if corroboration else [])
    rows = [(str(number), dict(zip(names, value if isinstance(value, tuple) else (value,), strict=True)))
            for number, value in enumerate(values)]
    return list(map_rows(index, table, rows, policy))


def one(index, column, value, policy=Policy()):
    (line,) = lines_for(index, column, [value], policy)
    return line


def covers(actual, expected):
    """Every field the expected record states is in the actual one, which may say more."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(key in actual and covers(actual[key], value)
                                                for key, value in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(map(covers, actual, expected))
    return actual == expected


# --- the record ---------------------------------------------------------------------------------

def test_a_line_states_its_source_pins_policy_and_ordered_parts(gene_index):
    line = one(gene_index, SYMBOL, "NSD2")
    assert line["source"] == {"dataset": DATASET, "resource": "annotations.tsv", "row": "0", "column": "Gene Symbol"}
    assert (line["original"], line["taxon"], line["tier"], line["prefix"]) == ("NSD2", 9606, "gene", "hgnc.symbol")
    assert line["crosswalks"] == {"gene": gene_index.address}
    assert line["releases"] == {"hgnc": "2025-09-05", "withdrawn_date": "2025-09-02"}
    assert (line["rules"], line["version_rule"]) == (2, "literal")
    assert line["policy"] == Policy().record()
    assert [(part["position"], part["raw"], part["key"]) for part in line["parts"]] == [(0, "NSD2", "hgnc.symbol:NSD2")]
    assert (line["outcome"], line["accepted"], line["reasons"], line["overrides"]) == ("resolved", True, [], [])
    assert line["parts"][0]["selected"] == ref("hgnc:12766")
    assert "candidates" not in line and "split" not in line and "probe" not in line


def test_every_occurrence_gets_a_line_in_source_order_duplicates_included(gene_index):
    lines = lines_for(gene_index, SYMBOL, ["HBA1", "NSD2", "HBA1"])
    assert [(line["source"]["row"], line["original"]) for line in lines] == [("0", "HBA1"), ("1", "NSD2"), ("2", "HBA1")]
    assert {key: value for key, value in lines[0].items() if key != "source"} == {
        key: value for key, value in lines[2].items() if key != "source"}


@pytest.mark.parametrize(("allowed", "shadows"), list(itertools.product([("exact",), ("exact", "previous")], [False, True])))
def test_the_xbp1_record_matches_the_design_example_under_every_flag_combination(gene_index, allowed, shadows):
    for secondary in (False, True):
        policy = Policy(allow=allowed, allow_current_with_shadows=shadows, allow_single_secondary=secondary)
        line = one(gene_index, SYMBOL, "XBP1", policy)
        expected = {
            "source": {"dataset": DATASET, "resource": "annotations.tsv", "row": "0", "column": "Gene Symbol"},
            "original": "XBP1",
            "taxon": 9606, "tier": "gene", "prefix": "hgnc.symbol",
            "crosswalks": {"gene": gene_index.address},
            "releases": {"hgnc": "2025-09-05", "withdrawn_date": "2025-09-02"},
            "rules": 2,
            "policy": {"allow": sorted(allowed), "versions": ["literal"],
                       "allow_current_with_shadows": shadows, "allow_single_secondary": secondary},
            "parts": [{
                "position": 0, "raw": "XBP1", "key": "hgnc.symbol:XBP1", "operation": "literal",
                "outcome": "resolved", "match": "exact", "status": "approved",
                "evidence": [{"role": "complete", "row_key": "hgnc:12801", "field": "symbol"}],
                "selected": {"id": "hgnc:12801", "release": "2025-09-05"},
                "shadowed": [{
                    "reference": {"id": "hgnc:12802", "release": "2025-09-05"},
                    "match": "previous", "status": "approved",
                    "evidence": [{"role": "complete", "row_key": "hgnc:12802", "field": "prev_symbol"}],
                }],
                "candidates": [], "history": [], "replacements": [], "reasons": [],
            }],
            "outcome": "resolved", "accepted": shadows,
            "reasons": [] if shadows else ["current-symbol-shadowed"],
            "overrides": [{"position": 0, "permission": "allow_current_with_shadows",
                           "strict_reason": "current-symbol-shadowed"}] if shadows else [],
        }
        assert covers(line, expected), line


def test_the_lookup_evidence_is_the_same_under_every_policy(gene_index):
    strict = one(gene_index, SYMBOL, "XBP1")
    open_ = one(gene_index, SYMBOL, "XBP1", Policy(allow_current_with_shadows=True))
    assert strict["parts"] == open_["parts"]


# --- the acceptance examples --------------------------------------------------------------------

def test_example_resolved_whsc1_needs_the_previous_permission_and_mmset_the_alias_one(gene_index):
    strict = one(gene_index, SYMBOL, "WHSC1")
    assert (strict["outcome"], strict["accepted"], strict["reasons"]) == ("resolved", False, ["previous-not-allowed"])
    allowed = one(gene_index, SYMBOL, "WHSC1", PREVIOUS)
    part = allowed["parts"][0]
    assert (part["match"], part["status"], part["selected"]) == ("previous", "approved", ref("hgnc:12766"))
    assert (allowed["accepted"], allowed["reasons"], allowed["overrides"]) == (True, [], [])
    alias = one(gene_index, SYMBOL, "MMSET", PREVIOUS)
    assert (alias["parts"][0]["match"], alias["accepted"], alias["reasons"]) == ("alias", False, ["alias-not-allowed"])
    assert one(gene_index, SYMBOL, "MMSET", Policy(allow=("exact", "alias")))["accepted"] is True


def test_example_ambiguous_a_multi_gene_probe_keeps_both_parts_in_order(gene_index):
    line = one(gene_index, Column("Gene Symbol", "hgnc.symbol", compound=True), "HBA2///HBA1",
               Policy(allow=("exact", "previous", "alias"), allow_current_with_shadows=True))
    assert line["split"] == {"delimiter": "///", "trim": False}
    assert [(part["position"], part["raw"], part["selected"]) for part in line["parts"]] == [
        (0, "HBA2", ref("hgnc:4824")), (1, "HBA1", ref("hgnc:4823"))]
    assert (line["outcome"], line["accepted"], line["reasons"], line["overrides"]) == (
        "ambiguous", False, ["multi-gene-probe"], [])
    assert [candidate["reference"] for candidate in line["candidates"]] == [ref("hgnc:4823"), ref("hgnc:4824")]
    assert line["candidates"][0] == {
        "reference": ref("hgnc:4823"), "status": "approved",
        "sources": [{"position": 1, "match": "exact",
                     "evidence": [{"role": "complete", "record": 2, "row_key": "hgnc:4823", "field": "symbol"}]}],
    }


def test_example_not_found_keeps_the_full_key_and_its_version(gene_index):
    line = one(gene_index, ENSEMBL, "ENSG99999999999.15", Policy(versions=("literal", "gene-stable")))
    part = line["parts"][0]
    assert (part["raw"], part["key"], part["version"], part["lookup"]) == (
        "ENSG99999999999.15", "ensembl:ENSG99999999999.15", "15", "ensembl:ENSG99999999999")
    assert (line["outcome"], line["accepted"], line["reasons"]) == ("not-found", False, ["no-hgnc-link"])


def test_a_collapsed_version_needs_the_gene_stable_permission(gene_index):
    strict = one(gene_index, ENSEMBL, "ENSG00000109685.15")
    assert (strict["outcome"], strict["accepted"], strict["reasons"]) == (
        "resolved", False, ["version-collapse-not-allowed"])
    assert one(gene_index, ENSEMBL, "ENSG00000109685.15", Policy(versions=("literal", "gene-stable")))["accepted"]
    assert one(gene_index, ENSEMBL, "ENSG00000109685")["accepted"] is True


@pytest.mark.parametrize(("value", "outcome", "reason"), [
    ("A1S9T", "resolved", "previous-not-allowed"),
    ("UNREL", "ambiguous", "conflicting-history"),
    ("SPLT", "ambiguous", "split-history"),
    ("CHNB", "withdrawn", "retired-entry"),
    ("NOPE", "not-found", "unknown-symbol"),
])
def test_an_unusable_result_is_rejected_with_its_reason_under_every_permission(gene_index, value, outcome, reason):
    line = one(gene_index, SYMBOL, value)
    assert (line["outcome"], line["accepted"], line["reasons"]) == (outcome, False, [reason])
    if outcome != "resolved":
        everything = Policy(allow=("exact", "previous", "alias", "isoform"), versions=("literal", "gene-stable"),
                            allow_current_with_shadows=True, allow_single_secondary=True)
        assert one(gene_index, SYMBOL, value, everything)["accepted"] is False


# --- refused and empty values -------------------------------------------------------------------

@pytest.mark.parametrize(("column", "value", "code"), [
    (Column("id", "hgnc"), "HGNC:12766", "malformed-id"),
    (Column("id", "hgnc"), "012766", "malformed-id"),
    (ENSEMBL, "ENST00000382891", "wrong-tier"),
    (SYMBOL, "CCD#", "malformed-id"),
])
def test_a_refused_value_is_a_rejected_part_with_a_code_and_no_outcome(gene_index, column, value, code):
    line = one(gene_index, column, value)
    (part,) = line["parts"]
    assert (part["position"], part["raw"], part["key"]) == (0, value, f"{column.prefix}:{value}")
    assert part["refusal"]["code"] == code and part["refusal"]["detail"]
    assert "outcome" not in part and "outcome" not in line
    assert (line["accepted"], line["reasons"]) == (False, [code])


def test_an_empty_key_field_is_rejected_as_missing(gene_index):
    line = one(gene_index, SYMBOL, "")
    assert (line["parts"], line["accepted"], line["reasons"]) == ([], False, ["missing-key"])
    assert "outcome" not in line


# --- compound fields ----------------------------------------------------------------------------

def test_declared_trimming_keeps_the_raw_tokens_and_looks_up_the_trimmed_ones(gene_index):
    line = one(gene_index, SYMBOLS, "HBA2 /// HBA1")
    assert line["split"] == {"delimiter": "///", "trim": True}
    assert [(part["raw"], part["key"]) for part in line["parts"]] == [
        ("HBA2 ", "hgnc.symbol:HBA2"), (" HBA1", "hgnc.symbol:HBA1")]
    assert (line["outcome"], line["reasons"]) == ("ambiguous", ["multi-gene-probe"])


def test_without_declared_trimming_a_padded_token_is_refused_and_the_probe_stays_ambiguous(gene_index):
    line = one(gene_index, Column("Gene Symbol", "hgnc.symbol", compound=True), "HBA2 /// HBA1")
    assert [part["refusal"]["code"] for part in line["parts"]] == ["malformed-id", "malformed-id"]
    assert (line["outcome"], line["accepted"], line["reasons"]) == (
        "ambiguous", False, ["multi-gene-probe", "incomplete-field", "malformed-id"])
    assert line["candidates"] == []


def test_distinct_tokens_for_one_locus_are_still_a_multi_gene_probe(gene_index):
    line = one(gene_index, SYMBOLS, "NSD2 /// WHSC1", Policy(allow=("exact", "previous")))
    assert (line["outcome"], line["accepted"], line["reasons"]) == ("ambiguous", False, ["multi-gene-probe"])
    (candidate,) = line["candidates"]
    assert candidate["reference"] == ref("hgnc:12766")
    assert [(source["position"], source["match"]) for source in candidate["sources"]] == [(0, "exact"), (1, "previous")]


def test_the_aggregate_names_the_entries_a_current_symbol_shadows(gene_index):
    line = one(gene_index, SYMBOLS, "XBP1 /// HBA1")
    assert [candidate["reference"]["id"] for candidate in line["candidates"]] == ["hgnc:12801", "hgnc:12802", "hgnc:4823"]
    assert line["candidates"][1] == {
        "reference": ref("hgnc:12802"), "status": "approved",
        "sources": [{"position": 0, "match": "previous", "evidence": line["parts"][0]["shadowed"][0]["evidence"]}],
    }


def test_the_aggregate_keeps_the_union_of_candidates_when_a_token_is_itself_ambiguous(gene_index):
    line = one(gene_index, SYMBOLS, "OLDX /// HBA1")
    assert [candidate["reference"]["id"] for candidate in line["candidates"]] == ["hgnc:303", "hgnc:304", "hgnc:4823"]


def test_identical_tokens_repeat_with_their_positions_and_inherit_one_result(gene_index):
    line = one(gene_index, SYMBOLS, "HBA1 /// HBA1")
    assert [(part["position"], part["selected"]) for part in line["parts"]] == [
        (0, ref("hgnc:4823")), (1, ref("hgnc:4823"))]
    assert (line["outcome"], line["accepted"], line["reasons"]) == ("resolved", True, [])
    assert "candidates" not in line
    shadowed = one(gene_index, SYMBOLS, "XBP1 /// XBP1", Policy(allow_current_with_shadows=True))
    assert [override["position"] for override in shadowed["overrides"]] == [0, 1]


@pytest.mark.parametrize(("value", "codes", "refused"), [
    ("HBA1 /// ", ["empty-part"], 1),
    (" /// HBA1", ["empty-part"], 1),
    ("CCD# /// CCD#", ["malformed-id"], 2),
    ("CCD# /// ", ["malformed-id", "empty-part"], 2),
])
def test_an_empty_or_refused_part_rejects_the_field_as_incomplete_with_no_aggregate_outcome(gene_index, value, codes,
                                                                                           refused):
    line = one(gene_index, SYMBOLS, value, Policy(allow_current_with_shadows=True))
    assert "outcome" not in line and "candidates" not in line
    assert (line["accepted"], line["reasons"]) == (False, ["incomplete-field", *codes])
    assert len(line["parts"]) == 2 and sum("refusal" in part for part in line["parts"]) == refused


def test_a_refused_token_beside_a_different_one_keeps_the_ambiguous_aggregate(gene_index):
    line = one(gene_index, SYMBOLS, "HBA1 /// CCD# /// HBA2")
    assert (line["outcome"], line["reasons"]) == ("ambiguous", ["multi-gene-probe", "incomplete-field", "malformed-id"])
    assert [candidate["reference"]["id"] for candidate in line["candidates"]] == ["hgnc:4823", "hgnc:4824"]


# --- Gene ID as the declared key, with the symbol as corroboration -------------------------------

def probe(index, gene_id, symbol, policy=Policy()):
    return lines_for(index, GENE_IDS, [(gene_id, symbol)], policy, corroboration=SYMBOLS)


def test_a_gene_id_among_the_symbols_approved_hits_is_corroborated_and_used(gene_index):
    key, symbol = probe(gene_index, "7494", "XBP1")
    assert key["probe"] == {"key": "ENTREZ_GENE_ID", "role": "key", "corroboration": "gene-id-corroborated"}
    assert symbol["probe"] == {"key": "ENTREZ_GENE_ID", "role": "corroboration",
                               "corroboration": "gene-id-corroborated"}
    assert (key["source"]["column"], symbol["source"]["column"]) == ("ENTREZ_GENE_ID", "Gene Symbol")
    assert (key["parts"][0]["selected"], key["accepted"], key["reasons"], key["overrides"]) == (
        ref("hgnc:12801"), True, [], [])
    # The symbol keeps its own result and disposition: shadowed, and rejected under the strict policy.
    assert symbol["parts"] == one(gene_index, SYMBOLS, "XBP1")["parts"]
    assert (symbol["outcome"], symbol["accepted"], symbol["reasons"]) == ("resolved", False, ["current-symbol-shadowed"])


def test_a_gene_id_resolves_a_symbol_collision(make_index):
    rows = [row if row[0] not in ("HGNC:303", "HGNC:304") else (*row[:6], row[0][5:], *row[7:]) for row in APPROVED]
    index = make_index(approved=rows)
    key, symbol = probe(index, "304", "OLDX")
    assert (symbol["outcome"], symbol["accepted"], symbol["reasons"]) == ("ambiguous", False, ["multiple-identities"])
    assert (key["probe"]["corroboration"], key["accepted"], key["parts"][0]["selected"]) == (
        "gene-id-corroborated", True, ref("hgnc:304"))


def test_a_gene_id_that_disagrees_with_the_symbol_rejects_both_lines(gene_index):
    key, symbol = probe(gene_index, "3039", "HBA2")
    assert key["probe"]["corroboration"] == symbol["probe"]["corroboration"] == "disagreement"
    assert (key["outcome"], key["accepted"], key["reasons"]) == ("resolved", False, ["gene-id-symbol-disagreement"])
    assert (symbol["outcome"], symbol["accepted"], symbol["reasons"]) == (
        "resolved", False, ["gene-id-symbol-disagreement"])


@pytest.mark.parametrize(("symbol_text", "own"), [("NOPE", ["unknown-symbol"]), ("CHNB", ["retired-entry"])])
def test_a_present_symbol_with_no_approved_hit_leaves_the_gene_id_uncorroborated(gene_index, symbol_text, own):
    key, symbol = probe(gene_index, "7468", symbol_text)
    assert key["probe"]["corroboration"] == "uncorroborated"
    assert (key["outcome"], key["accepted"], key["reasons"]) == ("resolved", False, ["symbol-not-corroborated"])
    assert (symbol["accepted"], symbol["reasons"]) == (False, [*own, "symbol-not-corroborated"])


def test_an_absent_symbol_lets_the_gene_id_stand_alone(gene_index):
    key, symbol = probe(gene_index, "7468", "")
    assert (key["probe"]["corroboration"], key["accepted"], key["reasons"]) == ("symbol-absent", True, [])
    assert (symbol["parts"], symbol["accepted"], symbol["reasons"]) == ([], False, ["absent"])
    assert "outcome" not in symbol


def test_a_missing_gene_id_rejects_the_probe_whatever_the_symbol_says(gene_index):
    key, symbol = probe(gene_index, "", "NSD2")
    assert key["probe"]["corroboration"] == "not-evaluated"
    assert (key["parts"], key["accepted"], key["reasons"]) == ([], False, ["missing-key", "missing-gene-id"])
    assert (symbol["outcome"], symbol["accepted"], symbol["reasons"]) == ("resolved", False, ["missing-gene-id"])


def test_an_unresolved_gene_id_rejects_the_probe(gene_index):
    key, symbol = probe(gene_index, "99999", "NSD2")
    assert (key["outcome"], key["accepted"], key["reasons"]) == (
        "not-found", False, ["no-hgnc-link", "unresolved-gene-id"])
    assert (symbol["accepted"], symbol["reasons"]) == (False, ["unresolved-gene-id"])


def test_several_distinct_tokens_in_either_field_make_the_whole_probe_ambiguous(gene_index):
    key, symbol = probe(gene_index, "3040 /// 3039", "HBA2 /// HBA1")
    assert (key["outcome"], key["reasons"], symbol["outcome"], symbol["reasons"]) == (
        "ambiguous", ["multi-gene-probe"], "ambiguous", ["multi-gene-probe"])
    assert [candidate["reference"]["id"] for candidate in key["candidates"]] == ["hgnc:4823", "hgnc:4824"]
    key, symbol = probe(gene_index, "3040", "HBA2 /// HBA1")
    assert (key["outcome"], key["accepted"], key["reasons"]) == ("resolved", False, ["multi-gene-probe"])
    assert key["probe"]["corroboration"] == "not-evaluated" and "candidates" not in key
    assert (symbol["outcome"], symbol["accepted"]) == ("ambiguous", False)


def test_an_incomplete_field_rejects_the_whole_probe_before_any_policy(gene_index):
    key, symbol = probe(gene_index, "7494", "XBP1 /// ", Policy(allow_current_with_shadows=True))
    assert (key["outcome"], key["accepted"], key["reasons"]) == ("resolved", False, ["incomplete-field"])
    assert (symbol["accepted"], symbol["reasons"]) == (False, ["incomplete-field", "empty-part"])


def test_a_split_symbol_whose_successor_is_the_gene_id_does_not_corroborate_it(gene_index):
    key, symbol = probe(gene_index, "3039", "SPLT")
    assert key["probe"]["corroboration"] == "uncorroborated"
    assert key["parts"][0]["selected"] == ref("hgnc:4823")
    assert (key["accepted"], key["reasons"]) == (False, ["symbol-not-corroborated"])
    assert symbol["accepted"] is False


def test_a_line_the_probe_rejects_records_no_override(gene_index):
    shadows = Policy(allow_current_with_shadows=True)
    assert [override["permission"] for override in one(gene_index, SYMBOL, "XBP1", shadows)["overrides"]] == [
        "allow_current_with_shadows"]
    _, symbol = probe(gene_index, "3039", "XBP1", shadows)
    assert symbol["probe"]["corroboration"] == "disagreement"
    assert (symbol["accepted"], symbol["reasons"], symbol["overrides"]) == (
        False, ["gene-id-symbol-disagreement"], [])


def test_no_permission_accepts_the_symbol_through_the_gene_id(gene_index):
    everything = Policy(allow=("exact", "previous", "alias"), allow_current_with_shadows=True)
    key, symbol = probe(gene_index, "3039", "HBA2", everything)
    assert (key["accepted"], symbol["accepted"]) == (False, False)


# --- job configuration --------------------------------------------------------------------------

def test_a_scheme_of_no_tier_is_refused_with_the_schemes_that_are():
    with pytest.raises(CrosswalkError) as caught:
        Column("s", "taxon")
    assert caught.value.code == "mapping-plan"
    assert "not a key scheme of any tier" in caught.value.detail and "uniprot.isoform" in caught.value.detail


@pytest.mark.parametrize("build", [
    lambda: Column("", "hgnc.symbol"),
    lambda: Column("s", "uniprot", "exact-version"),
    lambda: Table(DATASET, "a.tsv", Column("s", "uniprot")),
    lambda: Column("s", "HGNC"),
    lambda: Column("s", "ensembl"),
    lambda: Column("s", "hgnc.symbol", "gene-stable"),
    lambda: Column("s", "hgnc.symbol", trim=True),
    lambda: Table("input-address", "a.tsv", SYMBOL),
    lambda: Table(DATASET, "", SYMBOL),
    lambda: Table(DATASET, "a.tsv", SYMBOL, GENE_IDS),
    lambda: Table(DATASET, "a.tsv", GENE_IDS, ENSEMBL),
    lambda: Table(DATASET, "a.tsv", GENE_IDS, Column("ENTREZ_GENE_ID", "hgnc.symbol")),
])
def test_an_invalid_declaration_aborts_the_job(build):
    with pytest.raises(CrosswalkError) as caught:
        build()
    assert caught.value.code == "mapping-plan"


@pytest.mark.parametrize(("rows", "code"), [
    ([("0", {})], "missing-column"),
    ([("0", {"Gene Symbol": None})], "mapping-input"),
    ([(0.5, {"Gene Symbol": "NSD2"})], "mapping-input"),
    ([("0", {"Gene Symbol": "NSD2"}), ("0", {"Gene Symbol": "HBA1"})], "duplicate-row"),
])
def test_a_malformed_input_row_aborts_the_job(gene_index, rows, code):
    with pytest.raises(CrosswalkError) as caught:
        list(map_rows(gene_index, Table(DATASET, "annotations.tsv", SYMBOL), rows, Policy()))
    assert caught.value.code == code


# --- writing and reconciling --------------------------------------------------------------------

VALUES = [("7494", "XBP1"), ("3040 /// 3039", "HBA2 /// HBA1"), ("", "NSD2"), ("7468", ""), ("7468", "NSD2 /// "),
          ("7494", "XBP1")]


def test_the_written_mapping_reconciles_occurrences_and_is_reproducible(gene_index, tmp_path):
    lines = lines_for(gene_index, GENE_IDS, VALUES, corroboration=SYMBOLS)
    summary = write_mapping(tmp_path / "a" / "mapping.jsonl", lines, occurrences=12)
    data = (tmp_path / "a" / "mapping.jsonl").read_bytes()
    assert summary == {"occurrences": 12, "accepted": 3, "rejected": 9, "parts": 13, "bytes": len(data),
                       "sha256": digest_of(data)}
    assert read_lines(tmp_path / "a" / "mapping.jsonl", table="mapping") == lines
    again = lines_for(gene_index, GENE_IDS, VALUES, corroboration=SYMBOLS)
    write_mapping(tmp_path / "b.jsonl", iter(again), occurrences=12)
    assert (tmp_path / "b.jsonl").read_bytes() == data


def test_a_miscounted_input_is_refused_and_nothing_is_written(gene_index, tmp_path):
    lines = lines_for(gene_index, SYMBOL, ["NSD2", "HBA1"])
    with pytest.raises(CrosswalkError) as caught:
        write_mapping(tmp_path / "mapping.jsonl", lines, occurrences=3)
    assert caught.value.code == "reconciliation" and not (tmp_path / "mapping.jsonl").exists()


def damaged(line, change):
    copy = {**line, "parts": [dict(part) for part in line["parts"]]}
    change(copy)
    return copy


@pytest.mark.parametrize("change", [
    lambda line: line["parts"].pop(0),
    lambda line: line["parts"][1].update(position=2),
    lambda line: line["parts"][0].update(raw="HBA2"),
    lambda line: line.update(original="HBA2 /// HBA1 /// NSD2"),
    lambda line: line.update(accepted=True),
    lambda line: line.pop("accepted"),
])
def test_a_line_whose_tokens_do_not_rebuild_its_original_is_refused(gene_index, tmp_path, change):
    line = one(gene_index, SYMBOLS, "HBA2 /// HBA1")
    with pytest.raises(CrosswalkError) as caught:
        write_mapping(tmp_path / "mapping.jsonl", [damaged(line, change)], occurrences=1)
    assert caught.value.code == "reconciliation" and not (tmp_path / "mapping.jsonl").exists()


@pytest.mark.parametrize("change", [
    lambda line: line["parts"].append(dict(line["parts"][0], position=1, raw="")),
    lambda line: line.update(outcome="ambiguous"),
    lambda line: line["parts"][0].update(outcome="absent"),
])
def test_an_accepted_line_is_one_resolved_part_of_a_plain_column(gene_index, tmp_path, change):
    line = one(gene_index, SYMBOL, "HBA1")
    assert write_mapping(tmp_path / "kept.jsonl", [line], occurrences=1)["accepted"] == 1
    with pytest.raises(CrosswalkError) as caught:
        write_mapping(tmp_path / "mapping.jsonl", [damaged(line, change)], occurrences=1)
    assert caught.value.code == "reconciliation" and not (tmp_path / "mapping.jsonl").exists()


# --- exported references ------------------------------------------------------------------------

def test_the_about_facet_lists_each_accepted_reference_once_in_order(gene_index):
    lines = lines_for(gene_index, GENE_IDS, [("7494", "XBP1"), ("3039", "HBA1"), ("7494", "XBP1"), ("3040", "HBA1"),
                                             ("7468", "")], corroboration=SYMBOLS)
    assert about_facet(gene_index, lines) == [ref("hgnc:12766"), ref("hgnc:12801"), ref("hgnc:4823")]


def test_a_probe_without_its_gene_id_exports_no_reference(gene_index):
    # The symbol resolves, but a probe is rejected whole when its key is missing.
    lines = probe(gene_index, "", "NSD2") + lines_for(gene_index, SYMBOL, ["HBA1"])
    assert about_facet(gene_index, lines) == [ref("hgnc:4823")]


def test_the_about_facet_takes_the_gene_id_when_the_symbol_now_names_another_entry(make_index):
    # XBP1 is XBP1P1's previous symbol, so it corroborates XBP1P1's Gene ID while resolving to XBP1.
    approved = tuple((*row[:6], "100000001", *row[7:]) if row[0] == "HGNC:12802" else row for row in APPROVED)
    index = make_index(approved=approved)
    key, symbol = probe(index, "100000001", "XBP1", Policy(allow_current_with_shadows=True))
    assert (key["accepted"], symbol["accepted"]) == (True, True)
    assert (key["parts"][0]["selected"], symbol["parts"][0]["selected"]) == (ref("hgnc:12802"), ref("hgnc:12801"))
    assert about_facet(index, [key, symbol]) == [ref("hgnc:12802")]


def test_an_empty_about_facet_is_never_emitted(gene_index):
    with pytest.raises(CrosswalkError) as caught:
        about_facet(gene_index, lines_for(gene_index, SYMBOL, ["NOPE", "WHSC1"]))
    assert caught.value.code == "empty-facet"


def test_an_exported_reference_at_another_release_is_refused(gene_index):
    (line,) = lines_for(gene_index, SYMBOL, ["NSD2"])
    line["parts"][0]["selected"] = {"id": "hgnc:12766", "release": "2024-01-01"}
    with pytest.raises(CrosswalkError) as caught:
        about_facet(gene_index, [line])
    assert caught.value.code == "reference-release"
