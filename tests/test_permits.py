"""许可清单解析与查证比对测试。"""

import pytest

from tripcheck.parsing import ParseError, parse_permits
from tripcheck.permits import permits_on, verify_report


HDR = "证号,标段,消纳场,有效起,有效止\n"


def test_parse_permits_header_and_dates():
    rows = parse_permits(HDR + "P1,一,东,2026-11-01,2026-12-31\n")
    assert rows == [{
        "permit_no": "P1", "section": "一", "site": "东",
        "start": "2026-11-01", "end": "2026-12-31",
    }]


def test_parse_permits_header_only_is_empty_list():
    assert parse_permits(HDR.rstrip("\n")) == []
    assert parse_permits("证号,标段,消纳场,有效起,有效止") == []


def test_parse_permits_rejects_bad_rows():
    with pytest.raises(ParseError, match="不是有效日期"):
        parse_permits(HDR + "P1,一,东,2026-13-01,2026-12-31\n")
    with pytest.raises(ParseError, match="早于有效起"):
        parse_permits(HDR + "P1,一,东,2026-12-31,2026-11-01\n")
    with pytest.raises(ParseError, match="证号为空"):
        parse_permits(HDR + ",一,东,2026-11-01,2026-12-31\n")


def test_parse_permits_no_header_uses_column_order():
    rows = parse_permits("P1,一,东,2026-11-01,2026-12-31\n")
    assert rows[0]["permit_no"] == "P1" and rows[0]["site"] == "东"


def test_inclusive_date_bounds():
    rows = [{"permit_no": "P1", "section": "一", "site": "东",
             "start": "2026-12-01", "end": "2026-12-03"}]
    cov = permits_on(rows, "2026-12-01")
    assert cov["一"]["东"] == {"P1"}
    assert permits_on(rows, "2026-11-30") == {}
    assert permits_on(rows, "2026-12-03")["一"]["东"] == {"P1"}
    assert permits_on(rows, "2026-12-04") == {}


def test_verify_later_added_and_lost():
    report_sections = [{"section": "一", "trips": 10, "sites": ["东", "西"]}]
    basis = [{"permit_no": "P1", "section": "一", "site": "东",
              "start": "2026-11-01", "end": "2026-12-31"}]
    current = [{"permit_no": "P2", "section": "一", "site": "西",
                "start": "2026-11-01", "end": "2026-12-31"}]
    r = verify_report(report_sections, "2026-12-01", basis, current)
    assert r["missing"] == {"basis": False, "current": False}
    d = {x["site"]: x for x in r["sections"][0]["destinations"]}
    assert d["东"]["status"] == "later_lost" and d["东"]["basis"] == ["P1"]
    assert d["西"]["status"] == "later_added" and d["西"]["current"] == ["P2"]
    assert r["counts"] == {"later_added": 1, "later_lost": 1, "unchanged": 0}


def test_verify_unchanged_both_present_and_both_absent():
    report_sections = [{"section": "一", "trips": 10, "sites": ["东", "西"]}]
    basis = [{"permit_no": "P1", "section": "一", "site": "东",
              "start": "2026-11-01", "end": "2026-12-31"}]
    r = verify_report(report_sections, "2026-12-01", basis, basis)
    d = {x["site"]: x for x in r["sections"][0]["destinations"]}
    assert d["东"]["status"] == "unchanged" and d["东"]["current"] == ["P1"]
    assert d["西"]["status"] == "unchanged" and not d["西"]["basis"]


def test_verify_lists_all_overlapping_permits():
    report_sections = [{"section": "一", "trips": 10, "sites": ["东"]}]
    rows = [
        {"permit_no": "P1", "section": "一", "site": "东",
         "start": "2026-11-01", "end": "2026-12-31"},
        {"permit_no": "P2", "section": "一", "site": "东",
         "start": "2026-12-01", "end": "2026-12-02"},
    ]
    r = verify_report(report_sections, "2026-12-01", rows, rows)
    assert r["sections"][0]["destinations"][0]["basis"] == ["P1", "P2"]


def test_verify_missing_material_flags():
    report_sections = [{"section": "一", "trips": 10, "sites": ["东"]}]
    r = verify_report(report_sections, "2026-12-01", None, [])
    assert r["missing"] == {"basis": True, "current": False}
    r = verify_report(report_sections, "2026-12-01", [], None)
    assert r["missing"] == {"basis": False, "current": True}
