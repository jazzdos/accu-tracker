"""Register header layouts, decoding and truncation checks."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from accu_tracker.schema import (
    REGISTER_COLUMNS,
    REGISTER_LAYOUTS,
    check_complete,
    check_header,
    decode_register,
    parse_header,
    source_columns,
)

FIXTURE = Path(__file__).parent / "fixtures" / "register_header_layouts.txt"


def _fixture_rows() -> list[list[str]]:
    with FIXTURE.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


@pytest.mark.parametrize("row", _fixture_rows(), ids=lambda row: f"{len(row)}-columns")
def test_every_real_layout_is_accepted_and_mapped(row: list[str]) -> None:
    check_header(row)
    mapping = source_columns(row)
    assert set(mapping) <= set(REGISTER_COLUMNS)
    assert sorted(mapping.values()) == sorted(row)


def test_layout_map_matches_the_real_headers() -> None:
    rows = _fixture_rows()
    assert [tuple(row) for row in rows] == list(REGISTER_LAYOUTS.values())
    assert [len(row) for row in rows] == [56, 58, 65, 71, 73, 75]


def test_renamed_columns_map_to_the_canonical_header() -> None:
    mapping = source_columns(list(REGISTER_LAYOUTS["2024-04"]))
    assert (
        mapping["Supplementary project information"]
        == "Carbon Estimation Area Supplementary information"
    )
    mapping = source_columns(list(REGISTER_LAYOUTS["2025-07"]))
    assert (
        mapping["Significantly Involved Person(s), Description of involvement"]
        == "Significantly involved persons"
    )


def test_unknown_column_is_named() -> None:
    with pytest.raises(ValueError, match="Mystery column"):
        check_header([*REGISTER_LAYOUTS["2024-04"], "Mystery column"])


def test_unknown_column_on_the_newest_layout_is_named() -> None:
    columns = [*REGISTER_LAYOUTS["2026-11"], "Mystery column"]
    with pytest.raises(ValueError, match=r"missing \[\], extra \['Mystery column'\]"):
        check_header(columns)


def test_newest_layout_is_the_previous_one_plus_two_columns() -> None:
    added = {"Vegetation fuel type mapping file URL", "Declaration statements"}
    newest = REGISTER_LAYOUTS["2026-11"]
    assert newest == tuple(REGISTER_COLUMNS)
    assert tuple(c for c in newest if c not in added) == REGISTER_LAYOUTS["2026-09"]
    assert (newest.index("Vegetation fuel type mapping file URL") + 1) == 21
    assert (newest.index("Declaration statements") + 1) == 29


def test_renamed_key_column_names_both_sides() -> None:
    columns = [
        "Project Title" if column == "Project Name" else column
        for column in REGISTER_LAYOUTS["2024-04"]
    ]
    with pytest.raises(ValueError, match="Project Title") as caught:
        check_header(columns)
    assert "Project Name" in str(caught.value)


def test_missing_key_column_is_rejected() -> None:
    columns = [column for column in REGISTER_LAYOUTS["2024-04"] if column != "Project ID"]
    with pytest.raises(ValueError, match=r"missing \['Project ID'\]"):
        check_header(columns)


def test_reordered_columns_are_rejected() -> None:
    columns = list(REGISTER_LAYOUTS["2026-09"])
    columns[0], columns[1] = columns[1], columns[0]
    with pytest.raises(ValueError, match="reordered=True"):
        check_header(columns)


def test_empty_header_is_rejected() -> None:
    with pytest.raises(ValueError):
        check_header([])


def test_decode_drops_a_utf8_bom() -> None:
    assert decode_register(b"\xef\xbb\xbfabc") == "abc"


def test_decode_falls_back_to_cp1252() -> None:
    assert decode_register(b"a\x96b") == "a–b"


def test_decode_rejects_bytes_that_are_neither() -> None:
    with pytest.raises(ValueError, match="neither UTF-8 nor cp1252"):
        decode_register(b"\xff\x81")


def test_parse_header_converts_csv_errors() -> None:
    with pytest.raises(ValueError):
        parse_header(b'"' + b"x" * 200_000)


def test_complete_register_passes() -> None:
    check_complete(b"a,b\n1,2\n3,4\n")


def test_header_alone_passes() -> None:
    check_complete(b"a,b\n")


def test_blank_line_between_rows_passes() -> None:
    check_complete(b"a,b\n1,2\n\n3,4\n")


def test_crlf_line_endings_pass() -> None:
    check_complete(b"a,b\r\n1,2\r\n3,4\r\n")


def test_short_last_row_is_truncated() -> None:
    with pytest.raises(ValueError, match="register is truncated: row 3 has"):
        check_complete(b"a,b\n1,2\n3\n")


def test_cut_inside_a_quoted_cell_is_truncated() -> None:
    with pytest.raises(ValueError, match="truncated"):
        check_complete(b'a,b\n1,2\n3,"cut off here')


def test_missing_final_line_ending_is_truncated() -> None:
    with pytest.raises(ValueError, match="no line ending"):
        check_complete(b"a,b\n1,2\n3,4")
