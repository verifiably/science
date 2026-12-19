"""Canonical JSON lines and dataset addresses for crosswalk packages."""
from __future__ import annotations

import pytest

from beliefs.dataset import DatasetDeclaration, ResourceDeclaration
from beliefs.dataset import dataset_address as beliefs_dataset_address
from science_crosswalk import CrosswalkError, dataset_address
from science_crosswalk.canonical import digest_of, encode_line, read_document, read_lines, write_lines


def test_lines_are_compact_sorted_utf8_with_a_final_newline(tmp_path):
    path = tmp_path / "rows.jsonl"
    write_lines(path, [{"b": 1, "a": "é"}, {"a": None}])
    assert path.read_bytes() == '{"a":"é","b":1}\n{"a":null}\n'.encode("utf-8")
    assert read_lines(path, table="rows") == [{"a": "é", "b": 1}, {"a": None}]


def test_a_float_is_refused_on_write_and_on_read(tmp_path):
    with pytest.raises(CrosswalkError) as caught:
        encode_line({"a": 1.5})
    assert caught.value.code == "float-value"
    path = tmp_path / "rows.jsonl"
    path.write_bytes(b'{"a":1.5}\n')
    with pytest.raises(CrosswalkError) as caught:
        read_lines(path, table="rows")
    assert caught.value.code == "float-value"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b'{"a":1,"a":2}\n', "duplicate-field"),
        (b'{"b":1,"a":2}\n', "non-canonical"),
        (b'{"a": 1}\n', "non-canonical"),
        (b'{"a":1}', "missing-final-newline"),
        (b'{"a":1}\r\n', "non-canonical"),
        (b'{"a":"\xff"}\n', "not-utf8"),
        (b'[1]\n', "not-an-object"),
        (b'{"a":1}\n\n', "non-canonical"),
    ],
)
def test_a_non_canonical_file_is_refused_with_its_line(tmp_path, raw, code):
    path = tmp_path / "rows.jsonl"
    path.write_bytes(raw)
    with pytest.raises(CrosswalkError) as caught:
        read_lines(path, table="rows")
    assert caught.value.code == code
    assert caught.value.table == "rows"


@pytest.mark.parametrize("raw", [
    b'{"a":"\\ud800"}\n',
    b'{"a":' + b"9" * 5000 + b"}\n",
    b'{"a":' + b"[" * 3000 + b"]" * 3000 + b"}\n",
    b'{"a":' + b"[" * 100_000 + b"]" * 100_000 + b"}\n",
], ids=["a lone surrogate", "an over-long integer", "nesting", "deeper nesting"])
def test_a_line_json_or_utf8_cannot_hold_is_refused_with_its_place(tmp_path, raw):
    path = tmp_path / "rows.jsonl"
    path.write_bytes(raw)
    with pytest.raises(CrosswalkError) as caught:
        read_lines(path, table="rows")
    assert (caught.value.code, caught.value.table, caught.value.key) == ("non-canonical", "rows", "line 1")


@pytest.mark.parametrize("raw", [b"", b'{"a":1}\n{"a":2}\n'])
def test_a_document_is_exactly_one_record(tmp_path, raw):
    path = tmp_path / "manifest.json"
    path.write_bytes(raw)
    with pytest.raises(CrosswalkError) as caught:
        read_document(path, table="manifest")
    assert (caught.value.code, caught.value.table) == ("non-canonical", "manifest")
    path.write_bytes(b'{"a":1}\n')
    assert read_document(path, table="manifest") == {"a": 1}


def test_the_dataset_address_is_the_one_beliefs_computes():
    digests = [digest_of(b"one"), digest_of(b"two"), digest_of(b"one")]
    declaration = DatasetDeclaration(tuple(ResourceDeclaration(f"r{i}", d) for i, d in enumerate(digests)))
    assert dataset_address(digests) == beliefs_dataset_address(declaration)
    assert dataset_address(digests).startswith("dataset:sha256:")


def test_an_empty_digest_set_has_no_address():
    with pytest.raises(CrosswalkError) as caught:
        dataset_address([])
    assert caught.value.code == "empty-inventory"
