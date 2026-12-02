"""许可清单为日报指定日期做"发报时 / 现行"两头的覆盖比对。

规则:
- 清单的每行是一条许可: 证号 + 标段 + 消纳场 + 有效起止日(含首尾)。
- 某日某标段某去向有证 <=> 清单里存在 标段/消纳场 相同、且该日落在
  [有效起, 有效止] 内的行。取"全部证号"即该处的覆盖。
- 发报依据 = 发布日报时固定的那份清单; 现存清单 = 此刻已登记的现行清单。
  两者都用同一份日报与同一种覆盖判定, 只是清单版本不同。
"""


def permits_on(permit_rows, biz_date):
    """按 (标段, 消纳场, 日期) 汇总覆盖, 返回 {section: {site: set(证号)}}。"""
    out = {}
    for p in permit_rows:
        if p["start"] <= biz_date <= p["end"]:
            out.setdefault(p["section"], {}).setdefault(p["site"], set()).add(
                p["permit_no"]
            )
    return out


def _covered(coverage, section, site):
    return sorted(coverage.get(section, {}).get(site, ()))


def verify_report(report_sections, biz_date, basis_rows, current_rows):
    """逐标段、逐许可去向比对发报时与现行清单的覆盖。

    report_sections: 日报固定下来的出场行 [{"section","trips","sites"}]
    basis_rows/current_rows: 发报依据 / 现行清单的许可行; None 表示该份资料缺失。

    返回:
      missing: 缺了哪份资料 {"basis": bool, "current": bool}
      sections: 每个标段一行, 每个去向一项:
        {"section", "trips",
         "destinations": [{"site", "basis": [证号], "current": [证号], "status"}]}
      status 取值:
        unchanged      两边都有、证号集合相同(两边都缺证也归此类)
        later_added    发报时无证、现行有证 -> 后来补齐
        later_lost     发报时有证、现行无证 -> 发报后失去依据
      counts: 上述三类在各标段/去向上的计数(每个去向计一次)
    """
    missing = {"basis": basis_rows is None, "current": current_rows is None}
    basis = permits_on(basis_rows or [], biz_date)
    current = permits_on(current_rows or [], biz_date)

    sections, counts = [], {"later_added": 0, "later_lost": 0, "unchanged": 0}
    for row in report_sections:
        destinations = []
        for site in row["sites"]:
            b = _covered(basis, row["section"], site)
            c = _covered(current, row["section"], site)
            if b and not c:
                status = "later_lost"
            elif c and not b:
                status = "later_added"
            else:
                status = "unchanged"
            counts[status] += 1
            destinations.append(
                {"site": site, "basis": b, "current": c, "status": status}
            )
        sections.append(
            {"section": row["section"], "trips": row["trips"],
             "destinations": destinations}
        )
    return {"missing": missing, "sections": sections, "counts": counts}
