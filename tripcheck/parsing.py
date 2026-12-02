"""上传表格(CSV 文本)解析。

出场表: 标段, 车次, 许可去向   (许可去向多个用 | 、 ; / 分隔)
收车表: 消纳场, 收车数
许可清单: 证号, 标段, 消纳场, 有效起, 有效止   (起止日含首尾)
首行是中文表头时自动识别并按列名取列, 否则按上述顺序取列。
"""

import csv
import io
import re
from datetime import datetime


class ParseError(ValueError):
    """表格内容不合法。"""


def _read_rows(text):
    text = (text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if "," not in text and "\t" in text:  # 兼容制表符分隔
        text = text.replace("\t", ",")
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if not rows:
        raise ParseError("表格为空")
    return rows


def _is_int(s):
    return bool(re.fullmatch(r"\d+", s.strip()))


def _to_int(s, lineno):
    if not _is_int(s):
        raise ParseError(f"第{lineno}行: 车次/收车数须为非负整数, 实际为「{s.strip()}」")
    return int(s.strip())


def _find_col(header, aliases, default):
    for i, h in enumerate(header):
        if h.strip() in aliases:
            return i
    return default


def _split_sites(cell):
    return [s.strip() for s in re.split(r"[|、;；/]+", cell) if s.strip()]


def _parse(text, ncols, col_aliases, build, allow_empty=False):
    rows = _read_rows(text)
    header = None
    if not _is_int(rows[0][1] if len(rows[0]) > 1 else ""):
        header = rows.pop(0)
    cols = tuple(
        _find_col(header, aliases, default) if header else default
        for aliases, default in zip(col_aliases, range(ncols))
    )
    out, errors = [], []
    for lineno, r in enumerate(rows, start=2 if header else 1):
        try:
            if len(r) <= max(cols):
                raise ParseError(f"第{lineno}行: 列数不足(需要{ncols}列)")
            out.append(build(r, cols, lineno))
        except ParseError as e:
            errors.append(str(e))
    if errors:
        msg = "; ".join(errors[:5])
        if len(errors) > 5:
            msg += f" 等{len(errors)}处错误"
        raise ParseError(msg)
    if not out and not allow_empty:
        raise ParseError("表格没有数据行")
    return out


def parse_departures(text):
    """解析出场表 -> [{"section", "trips", "sites"}]"""

    def build(r, cols, lineno):
        section = r[cols[0]].strip()
        if not section:
            raise ParseError(f"第{lineno}行: 标段为空")
        trips = _to_int(r[cols[1]], lineno)
        sites = _split_sites(r[cols[2]])
        if not sites:
            raise ParseError(f"第{lineno}行: 许可去向为空")
        return {"section": section, "trips": trips, "sites": sites}

    return _parse(
        text,
        3,
        [
            {"标段", "标段名称", "section"},
            {"车次", "出场车次", "车次数", "trips"},
            {"许可去向", "许可消纳场", "去向", "消纳场"},
        ],
        build,
    )


def parse_receipts(text):
    """解析收车表 -> [{"site", "count"}]"""

    def build(r, cols, lineno):
        site = r[cols[0]].strip()
        if not site:
            raise ParseError(f"第{lineno}行: 消纳场为空")
        return {"site": site, "count": _to_int(r[cols[1]], lineno)}

    return _parse(
        text,
        2,
        [
            {"消纳场", "场地", "场", "site"},
            {"收车数", "收车", "收车车次", "数量", "车次", "count"},
        ],
        build,
    )


_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d")


def _to_date(s, lineno, label):
    s = s.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ParseError(f"第{lineno}行: {label}「{s}」不是有效日期(请用 YYYY-MM-DD)")


def parse_permits(text):
    """解析许可清单 -> [{"permit_no", "section", "site", "start", "end"}]。

    start/end 输出为 YYYY-MM-DD, 均为含首尾的有效期端点; 本函数只认行,
    起止先后由 check_permits() 统一校验, 以便整份清单一次性报错。
    只有表头、没有任何数据行的清单是合法的"已登记的空清单"。
    """

    def build(r, cols, lineno):
        permit_no = r[cols[0]].strip()
        section = r[cols[1]].strip()
        site = r[cols[2]].strip()
        if not permit_no:
            raise ParseError(f"第{lineno}行: 证号为空")
        if not section:
            raise ParseError(f"第{lineno}行: 标段为空")
        if not site:
            raise ParseError(f"第{lineno}行: 消纳场为空")
        start = _to_date(r[cols[3]], lineno, "有效起")
        end = _to_date(r[cols[4]], lineno, "有效止")
        if end < start:
            raise ParseError(f"第{lineno}行: 有效止({end})早于有效起({start})")
        return {
            "permit_no": permit_no,
            "section": section,
            "site": site,
            "start": start.isoformat(),
            "end": end.isoformat(),
        }

    rows = _read_rows(text)
    header = None
    if not _looks_like_date_row(rows[0]):
        header = rows.pop(0)
    cols = tuple(
        _find_col(header, aliases, default) if header else default
        for aliases, default in zip(
            [
                {"证号", "许可证号", "许可编号", "编号", "permit_no", "permit"},
                {"标段", "标段名称", "section"},
                {"消纳场", "许可消纳场", "场地", "场", "site"},
                {"有效起", "有效起始日", "起始日", "开始日", "start"},
                {"有效止", "有效终止日", "终止日", "结束日", "end"},
            ],
            range(5),
        )
    )
    out, errors = [], []
    for lineno, r in enumerate(rows, start=2 if header else 1):
        try:
            if len(r) <= max(cols):
                raise ParseError(f"第{lineno}行: 列数不足(需要5列)")
            out.append(build(r, cols, lineno))
        except ParseError as e:
            errors.append(str(e))
    if errors:
        msg = "; ".join(errors[:5])
        if len(errors) > 5:
            msg += f" 等{len(errors)}处错误"
        raise ParseError(msg)
    return out


def _looks_like_date_row(row):
    """首行第4列不是日期 -> 视为表头。"""
    if len(row) <= 3:
        return False
    s = row[3].strip()
    return any(_try_date(s, fmt) for fmt in _DATE_FORMATS)


def _try_date(s, fmt):
    try:
        datetime.strptime(s, fmt)
        return True
    except ValueError:
        return False
