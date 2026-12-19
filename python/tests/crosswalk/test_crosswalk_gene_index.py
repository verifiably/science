"""Loading G: every structural check runs before the first lookup."""
from __future__ import annotations

import json

import pytest

import refs
from refs.registry import Amendment, LocalScheme
from science_crosswalk import CrosswalkError, build_genes, dataset_address, load_genes, project_approved
from science_crosswalk.canonical import digest_of, encode_line, read_lines
from science_crosswalk.genes import index as gene_index_module

from corruption import unlocated
from synthetic_release import APPROVED

NAMES = ("genes/exclusions.jsonl", "genes/manifest.json", "genes/rows.jsonl")


@pytest.fixture
def genes(make_release, tmp_path):
    """A built G under a staging root, with its address."""
    release = make_release()
    root = tmp_path / "inputs"
    build_genes(release.root, root, hgnc_dataset=release.address, hgnc_release="2025-09-05",
                withdrawn_date="2025-09-02")
    return root, address_of(root)


def address_of(root):
    return dataset_address(digest_of((root / name).read_bytes()) for name in NAMES)


def reseal(root, *, rows=None, exclusions=None, manifest=None):
    """Rewrite G with edited rows, exclusions or manifest fields, restating the file entries and row
    counts so that only the edit under test is wrong. Returns the new address."""
    document = json.loads((root / "genes/manifest.json").read_text(encoding="utf-8"))
    for name, records in (("genes/rows.jsonl", rows), ("genes/exclusions.jsonl", exclusions)):
        if records is not None:
            (root / name).write_bytes(b"".join(encode_line(record) for record in records))
    for entry in document["files"]:
        data = (root / entry["name"]).read_bytes()
        entry.update(bytes=len(data), sha256=digest_of(data), records=data.count(b"\n"))
    by_name = {entry["name"]: entry for entry in document["files"]}
    document["counts"]["rows"] = by_name["genes/rows.jsonl"]["records"]
    document["counts"]["exclusions"] = by_name["genes/exclusions.jsonl"]["records"]
    if manifest is not None:
        manifest(document)
    (root / "genes/manifest.json").write_bytes(encode_line(document))
    return address_of(root)


def rows_of(root):
    return read_lines(root / "genes/rows.jsonl", table="rows")


def edit_row(root, gene, change):
    rows = rows_of(root)
    for row in rows:
        if row["id"] == gene:
            change(row)
    return reseal(root, rows=rows)


def test_a_built_crosswalk_loads_into_an_index(genes):
    root, address = genes
    index = load_genes(root, expected=address)
    assert index.address == address
    assert index.releases == {"hgnc": "2025-09-05", "withdrawn_date": "2025-09-02"}
    assert index.rules == 2
    assert index.rows["hgnc:12766"]["symbol"] == "NSD2"
    assert [(hit.gene, hit.field) for hit in index.symbols["XBP1"]] == [
        ("hgnc:12801", "symbol"), ("hgnc:12802", "prev_symbol")]
    assert [(hit.gene, hit.field) for hit in index.symbols["A1S9T"]] == [
        ("hgnc:12469", "prev_symbol"), ("hgnc:6", "withdrawn_symbol")]
    # Two distinct targets on one key are valid and load.
    assert index.ensembl["ensembl:ENSG00000000303"] == ("hgnc:303", "hgnc:304")
    assert index.ncbigene["ncbigene:7468"] == ("hgnc:12766",)
    # A label outside the grammar is display evidence only: never an index key.
    assert "CCD#" not in index.symbols and "H4/n" not in index.symbols
    assert index.registry_fingerprints == (refs.Registry.default().fingerprint,) * 2


def test_merge_paths_are_settled_at_load(genes):
    root, address = genes
    index = load_genes(root, expected=address)
    assert index.merges["hgnc:6"].terminal == "hgnc:12469"
    assert index.merges["hgnc:6"].edges == (("hgnc:6", "hgnc:12469"),)
    assert index.merges["hgnc:101"].terminal == "hgnc:200"
    assert index.merges["hgnc:101"].edges == (("hgnc:101", "hgnc:102"), ("hgnc:102", "hgnc:200"))
    # A path that reaches a withdrawn entry or a split has no approved terminal.
    assert index.merges["hgnc:141"].terminal is None
    assert index.merges["hgnc:141"].edges == (("hgnc:141", "hgnc:142"),)
    assert index.merges["hgnc:131"].terminal is None
    assert index.merges["hgnc:121"].edges == ()


def test_the_index_cannot_be_changed_after_validation(genes):
    root, address = genes
    index = load_genes(root, expected=address)
    with pytest.raises(TypeError):
        index.rows["hgnc:1"] = {}
    with pytest.raises(TypeError):
        index.rows["hgnc:12766"]["symbol"] = "OTHER"
    with pytest.raises(AttributeError):
        index.address = "dataset:sha256:" + "0" * 64


def test_a_different_address_than_expected_is_refused(genes):
    root, _ = genes
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected="dataset:sha256:" + "0" * 64)
    assert caught.value.code == "identity"


def test_a_changed_file_is_refused_even_under_its_new_address(genes):
    root, _ = genes
    path = root / "genes/rows.jsonl"
    path.write_bytes(path.read_bytes().replace(b'"symbol":"NSD2"', b'"symbol":"NSD3"'))
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address_of(root))
    assert (caught.value.code, caught.value.table, caught.value.key) == ("file-digest", "manifest", "genes/rows.jsonl")


def test_a_missing_file_is_refused(genes):
    root, address = genes
    (root / "genes/exclusions.jsonl").unlink()
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address)
    assert caught.value.code == "unreadable"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda m: m.update(schema="science-crosswalk/genes/9"), "schema"),
        (lambda m: m.update(rules=1), "rules-version"),
        (lambda m: m.update(taxon=10090), "taxon"),
        (lambda m: m["releases"].update(hgnc="2025-10-01"), "release-disagreement"),
        (lambda m: m["vocabularies"]["hgnc"].update(release="2024-01-01"), "release-disagreement"),
        (lambda m: m["counts"].update(rows=3), "count-mismatch"),
        (lambda m: m["registry"]["schemes"]["hgnc.symbol"].update(pattern="^[A-Z]+$"), "registry-mismatch"),
        (lambda m: m.pop("coverage"), "schema"),
        (lambda m: m["files"].reverse(), "schema"),
        (lambda m: m["files"].pop(), "schema"),
        (lambda m: m.update(files={}), "schema"),
    ],
)
def test_a_manifest_that_disagrees_with_its_package_is_refused(genes, change, code):
    root, _ = genes
    address = reseal(root, manifest=change)
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address)
    assert (caught.value.code, caught.value.table) == (code, "manifest")


@pytest.mark.parametrize(
    ("change", "key"),
    [
        (lambda m: m["source"].pop("files"), "source.files"),
        (lambda m: m["source"]["files"][1].pop("date"), "source.files[1]"),
        (lambda m: m["source"]["files"][0].update(role=["complete"]), "source.files[0]"),
        (lambda m: m["counts"].pop("rows"), "counts.rows"),
        (lambda m: m["counts"].update(complete=[]), "counts.complete.records"),
        (lambda m: m["registry"].pop("schemes"), "registry.schemes"),
        (lambda m: m["vocabularies"].pop("hgnc"), "vocabularies.hgnc"),
        (lambda m: m["coverage"].pop("retirements_through"), "coverage.retirements_through"),
        (lambda m: m["releases"].update(hgnc=20250905), "releases.hgnc"),
        (lambda m: m["releases"].pop("withdrawn_date"), "releases.withdrawn_date"),
        (lambda m: m["files"].__setitem__(0, "genes/exclusions.jsonl"), "files"),
    ],
)
def test_a_missing_or_mistyped_manifest_value_is_refused_by_its_place(genes, change, key):
    root, _ = genes
    address = reseal(root, manifest=change)
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address)
    assert (caught.value.code, caught.value.table, caught.value.key) == ("schema", "manifest", key)


def test_no_corrupt_manifest_row_or_exclusion_escapes_as_a_bare_error(genes):
    root, _ = genes
    kept = {name: (root / name).read_bytes() for name in NAMES}

    def restore():
        for name, data in kept.items():
            (root / name).write_bytes(data)

    def read_manifest(manifest):
        restore()
        (root / "genes/manifest.json").write_bytes(encode_line(manifest))
        load_genes(root, expected=address_of(root))

    bare, refused = unlocated(json.loads(kept["genes/manifest.json"]), read_manifest)
    assert bare == [] and refused > 400

    rows = rows_of(root)
    for place, row in enumerate(rows):
        if row["id"] not in ("hgnc:12766", "hgnc:131"):
            continue

        def read_row(changed, place=place):
            restore()
            load_genes(root, expected=reseal(root, rows=[*rows[:place], changed, *rows[place + 1:]]))

        bare, refused = unlocated(row, read_row)
        assert bare == [] and refused > 100

    exclusions = read_lines(root / "genes/exclusions.jsonl", table="exclusions")

    def read_exclusion(changed):
        restore()
        load_genes(root, expected=reseal(root, exclusions=[changed, *exclusions[1:]]))

    bare, refused = unlocated(exclusions[0], read_exclusion)
    assert bare == [] and refused > 40


@pytest.mark.parametrize(
    ("gene", "change", "code"),
    [
        ("hgnc:12766", lambda r: r.update(id="hgnc:012766"), "malformed-id"),
        ("hgnc:12766", lambda r: r.update(id="HGNC:12766"), "malformed-id"),
        ("hgnc:12766", lambda r: r.update(id="hgnc:99"), "unsorted"),
        ("hgnc:12766", lambda r: r.update(taxon=10090), "taxon"),
        ("hgnc:12766", lambda r: r.update(status="reserved"), "unknown-status"),
        ("hgnc:12766", lambda r: r.update(status="merged"), "cardinality"),
        ("hgnc:12766", lambda r: r["replacements"].append({"id": "hgnc:4823", "symbol": "HBA1", "status": "approved"}),
         "cardinality"),
        ("hgnc:6", lambda r: r.update(replacements=[]), "cardinality"),
        ("hgnc:6", lambda r: r.update(status="split"), "cardinality"),
        ("hgnc:121", lambda r: r["replacements"].append({"id": "hgnc:300", "symbol": "OTHER", "status": "approved"}),
         "cardinality"),
        ("hgnc:6", lambda r: r["replacements"][0].update(id="hgnc:99999"), "dangling-replacement"),
        ("hgnc:6", lambda r: r["replacements"][0].update(status="withdrawn"), "replacement-status-mismatch"),
        ("hgnc:6", lambda r: r["replacements"][0].update(symbol="UBE1"), "replacement-symbol-mismatch"),
        ("hgnc:102", lambda r: r["replacements"][0].update(id="hgnc:101", symbol="CONV", status="merged"),
         "replacement-cycle"),
        ("hgnc:131", lambda r: r["replacements"].reverse(), "unsorted"),
        ("hgnc:131", lambda r: r["replacements"].append(dict(r["replacements"][0])), "unsorted"),
        ("hgnc:12766", lambda r: r.update(aliases=["TRX5", "MMSET"]), "unsorted"),
        ("hgnc:12766", lambda r: r.update(aliases=["MMSET", "MMSET"]), "unsorted"),
        ("hgnc:12766", lambda r: r.update(previous=["WHS C1"]), "non-canonical-key"),
        ("hgnc:12766", lambda r: r.update(symbol="NSD 2"), "unexcluded-label"),
        ("hgnc:12766", lambda r: r.update(ensembl=["ensembl:ENSG00000109685.15"]), "non-canonical-key"),
        ("hgnc:12766", lambda r: r.update(ensembl=["ensembl:ENST00000109685"]), "non-canonical-key"),
        ("hgnc:12766", lambda r: r.update(ncbigene=["ncbigene:07468"]), "non-canonical-key"),
        ("hgnc:12766", lambda r: r.update(ncbigene=["NCBIGene:7468"]), "non-canonical-key"),
        ("hgnc:12766", lambda r: r.pop("collapsed"), "row-fields"),
        ("hgnc:12766", lambda r: r.update(extra=1), "row-fields"),
        ("hgnc:12766", lambda r: r.update(source={"role": "withdrawn", "record": 1}), "conflicting-state"),
        ("hgnc:6", lambda r: r.update(aliases=["OLD"]), "conflicting-state"),
        ("hgnc:12766", lambda r: r.update(source={"role": "complete", "record": 0}), "row-fields"),
    ],
)
def test_a_corrupt_row_is_refused_with_its_table_key_and_position(genes, gene, change, code):
    root, _ = genes
    address = edit_row(root, gene, change)
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address)
    assert (caught.value.code, caught.value.table) == (code, "rows")
    assert caught.value.key is not None
    assert caught.value.positions


def test_a_repeated_row_key_is_refused(genes):
    root, _ = genes
    rows = rows_of(root)
    address = reseal(root, rows=[*rows[:1], rows[0], *rows[1:]])
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address)
    assert caught.value.code == "duplicate-key"


def test_a_manifest_of_two_records_is_refused(genes):
    root, _ = genes
    path = root / "genes/manifest.json"
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address_of(root))
    assert (caught.value.code, caught.value.table) == ("schema", "manifest")


@pytest.mark.parametrize("change", [{"note": "extra"}, {"reason": "unwanted"}])
def test_an_exclusion_outside_its_schema_is_refused(genes, change):
    root, _ = genes
    exclusions = read_lines(root / "genes/exclusions.jsonl", table="exclusions")
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=reseal(root, exclusions=[dict(exclusions[0], **change), *exclusions[1:]]))
    assert (caught.value.code, caught.value.table, caught.value.key) == ("exclusion-fields", "exclusions", "line 1")


def test_an_excluded_label_must_still_fail_the_grammar_and_name_a_row(genes):
    root, _ = genes
    exclusions = read_lines(root / "genes/exclusions.jsonl", table="exclusions")
    parses_now = [dict(exclusions[0], raw="FINE"), exclusions[1]]
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=reseal(root, exclusions=parses_now))
    assert (caught.value.code, caught.value.table) == ("exclusion-parses", "exclusions")
    orphan = [dict(exclusions[0], owner="hgnc:99999"), exclusions[1]]
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=reseal(root, exclusions=orphan))
    assert caught.value.code == "exclusion-owner"
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=reseal(root, exclusions=exclusions[::-1]))
    assert caught.value.code == "unsorted"
    # The retired entry's own label is outside the grammar, so its exclusion must be present.
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=reseal(root, exclusions=exclusions[:1]))
    assert (caught.value.code, caught.value.key) == ("unexcluded-label", "hgnc:151")


def test_a_newer_registry_with_the_same_gene_schemes_loads_and_records_both_fingerprints(genes):
    root, address = genes
    built = refs.Registry.default()
    newer = built.with_local([LocalScheme("zz-crosswalk-test", "A scheme no gene key uses", None, None, "test")])
    assert newer.fingerprint != built.fingerprint
    index = load_genes(root, expected=address, registry=newer)
    assert index.registry_fingerprints == (built.fingerprint, newer.fingerprint)


def test_a_registry_that_parses_gene_keys_differently_is_refused(genes):
    root, address = genes
    built = refs.Registry.default()
    pattern = built.scheme("hgnc.symbol").pattern
    changed = built.with_amendments({"hgnc.symbol": Amendment("^[A-Z0-9]+$", pattern, "test")})
    with pytest.raises(CrosswalkError) as caught:
        load_genes(root, expected=address, registry=changed)
    assert (caught.value.code, caught.value.table) == ("registry-mismatch", "manifest")


def test_the_approved_projection_is_one_canonical_id_per_line(genes, tmp_path):
    root, address = genes
    out = tmp_path / "v" / "hgnc-approved.txt"
    count = project_approved(root, out, gene_crosswalk=address)
    lines = out.read_bytes().decode("utf-8").split("\n")
    assert lines[-1] == ""
    assert lines[:-1] == sorted(f"hgnc:{row[0].removeprefix('HGNC:')}" for row in APPROVED)
    assert count == len(APPROVED)
    assert "hgnc:6" not in lines
    with pytest.raises(CrosswalkError) as caught:
        project_approved(root, tmp_path / "w.txt", gene_crosswalk="dataset:sha256:" + "0" * 64)
    assert caught.value.code == "identity"
    assert not (tmp_path / "w.txt").exists()


@pytest.mark.parametrize("stray", ["genes/stray.txt", "stray.txt", "other/rows.jsonl"])
def test_the_approved_projection_refuses_a_staged_file_the_crosswalk_does_not_hold(genes, tmp_path, stray):
    root, address = genes
    (root / stray).parent.mkdir(exist_ok=True)
    (root / stray).write_text("x\n", encoding="utf-8")
    out = tmp_path / "v" / "hgnc-approved.txt"
    with pytest.raises(CrosswalkError) as caught:
        project_approved(root, out, gene_crosswalk=address)
    assert (caught.value.code, caught.value.table, caught.value.key) == ("unlisted-file", "inputs", stray)
    assert not out.parent.exists()


class CountedRows(dict):
    """Rows that count how often one is looked up."""

    lookups = 0

    def __getitem__(self, key):
        self.lookups += 1
        return super().__getitem__(key)


def test_settling_a_ladder_of_splits_takes_steps_linear_in_its_entries():
    # Every level splits into both entries of the next, so the number of paths doubles with each level.
    levels = 14
    rows = CountedRows()
    for level in range(levels):
        for side in "ab":
            successors = [{"id": f"{level + 1}{other}"} for other in "ab"] if level + 1 < levels else []
            rows[f"{level}{side}"] = {"id": f"{level}{side}", "status": "split" if successors else "approved",
                                      "replacements": successors, "source": {}}
    paths = gene_index_module._merge_paths(rows)
    assert len(paths) == 2 * (levels - 1) and all(path.terminal is None for path in paths.values())
    assert rows.lookups <= 4 * len(rows)


def test_a_new_withdrawn_file_changes_the_crosswalk_but_not_the_approved_list(make_release, tmp_path):
    first = make_release()
    later = make_release(retired=(("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBA1|Approved"),))
    lists = []
    addresses = []
    for number, release in enumerate((first, later)):
        root = tmp_path / f"g{number}"
        build_genes(release.root, root, hgnc_dataset=release.address, hgnc_release="2025-09-05",
                    withdrawn_date="2025-09-02")
        addresses.append(address_of(root))
        project_approved(root, tmp_path / f"v{number}.txt", gene_crosswalk=addresses[-1])
        lists.append((tmp_path / f"v{number}.txt").read_bytes())
    assert addresses[0] != addresses[1]
    assert lists[0] == lists[1]
