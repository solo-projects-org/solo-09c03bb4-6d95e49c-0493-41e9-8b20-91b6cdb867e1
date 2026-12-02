"""查证页与许可清单页面流程测试。"""

import pytest

from tripcheck.app import create_app

DATE = "2026-12-01"
DEP = "标段,车次,许可去向\n一标段,10,东郊\n"
REC = "消纳场,收车数\n东郊,10\n"
PERMITS = (
    "证号,标段,消纳场,有效起,有效止\n"
    "P-OLD,一标段,东郊,2026-11-01,2026-12-31\n"
)
PERMITS_EMPTY = "证号,标段,消纳场,有效起,有效止\n"


@pytest.fixture()
def client(tmp_path):
    app = create_app(db_path=str(tmp_path / "test.db"))
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def body(resp):
    return resp.get_data(as_text=True)


def upload_permits(client, text):
    resp = client.post("/permits/upload", data={"text": text}, follow_redirects=True)
    return resp.get_data(as_text=True)


def publish_ready_report(client, date=DATE):
    client.post("/upload", data={"kind": "departures", "biz_date": date, "text": DEP})
    client.post("/upload", data={"kind": "receipts", "biz_date": date, "text": REC})
    client.post("/reconcile", data={"biz_date": date})
    return client.post("/publish", data={"biz_date": date}, follow_redirects=True)


def verify(client, date=DATE):
    return body(client.get(f"/verify?date={date}"))


# ---- 清单页 ----


def test_permits_page_empty_state(client):
    page = body(client.get("/permits"))
    assert "尚未登记任何许可清单" in page


def test_permit_upload_registers_full_list(client):
    page = upload_permits(client, PERMITS)
    assert "许可清单已整份更换" in page
    assert "P-OLD" in page and "一标段" in page and "东郊" in page


def test_header_only_list_is_empty_permit_list(client):
    page = upload_permits(client, PERMITS_EMPTY)
    assert "已登记空清单" in page
    page = body(client.get("/permits"))
    assert "空清单" in page


def test_bad_permit_row_keeps_last_list(client):
    upload_permits(client, PERMITS)
    page = upload_permits(client, "证号,标段,消纳场,有效起,有效止\nP1,一,东,abc,2026-12-31\n")
    assert "解析失败" in page
    # 上次生效的清单仍在
    page = body(client.get("/permits"))
    assert "P-OLD" in page


def test_permit_sample_button(client):
    page = body(client.post("/permits/sample", follow_redirects=True))
    assert "已载入许可清单样例" in page and "P-2026-0001" in page


# ---- 查证页 ----


def test_verify_without_report_explains(client):
    page = verify(client)
    assert "没有" in page and "已发布" in page and "无法查证" in page


def test_verify_missing_basis_when_published_without_list(client):
    publish_ready_report(client)
    page = body(client.get("/verify?date=" + DATE))
    assert "暂不能完成比对" in page
    assert "发布时尚未登记许可清单" in page
    assert "补发一次日报" in page


def test_verify_missing_current_when_no_list_registered(client):
    publish_ready_report(client)  # 发布时无清单 -> 缺发报依据与现行清单
    page = body(client.get("/verify?date=" + DATE))
    assert "至今尚未登记任何许可清单" in page


def test_verify_publish_after_list_fixes_basis(client):
    upload_permits(client, PERMITS)
    publish_ready_report(client)
    page = body(client.get("/verify?date=" + DATE))
    assert "两次都有证" in page
    assert "P-OLD" in page


def test_verify_later_lost_after_switching_list(client):
    upload_permits(client, PERMITS)
    publish_ready_report(client)
    # 发报后整份更换为空清单 -> 原来有证的去向失去依据
    upload_permits(client, PERMITS_EMPTY)
    page = body(client.get("/verify?date=" + DATE))
    assert "发报后失去依据 1 个去向" in page
    assert "P-OLD" in page       # 发报时覆盖证号仍在列
    assert "两次都有证" not in page


def test_verify_later_added_after_switching_list(client):
    # 发报时清单没有 一标段-东郊 的有效证(日期在有效期外), 之后换上覆盖该日的证
    upload_permits(client, (
        "证号,标段,消纳场,有效起,有效止\n"
        "P-TEMP,一标段,东郊,2026-12-02,2026-12-31\n"
    ))
    publish_ready_report(client)
    upload_permits(client, (
        "证号,标段,消纳场,有效起,有效止\n"
        "P-NEW,一标段,东郊,2026-12-01,2026-12-31\n"
    ))
    page = body(client.get("/verify?date=" + DATE))
    assert "后来补齐 1 个去向" in page
    assert "P-NEW" in page
    assert "两次都缺证" not in page


def test_verify_overlapping_permits_both_listed(client):
    upload_permits(client, (
        "证号,标段,消纳场,有效起,有效止\n"
        "P-A,一标段,东郊,2026-11-01,2026-12-31\n"
        "P-B,一标段,东郊,2026-12-01,2026-12-01\n"
    ))
    publish_ready_report(client)
    page = body(client.get("/verify?date=" + DATE))
    assert "P-A" in page and "P-B" in page
    assert "两次都有证" in page


def test_failed_publish_keeps_last_report_basis(client):
    upload_permits(client, PERMITS)
    publish_ready_report(client)
    # 换清单后再试一次发布但未配平 -> 失败, 查证仍用上次已发布日报及其依据
    upload_permits(client, PERMITS_EMPTY)
    client.post("/upload", data={"kind": "receipts", "biz_date": DATE,
                                "text": "消纳场,收车数\n东郊,8\n"})
    client.post("/reconcile", data={"biz_date": DATE})
    assert "发布失败" in body(client.post("/publish", data={"biz_date": DATE},
                                          follow_redirects=True))
    page = body(client.get("/verify?date=" + DATE))
    assert "P-OLD" in page and "发报后失去依据" in page
    assert "两次都有证" not in page


def test_same_day_republish_takes_new_basis(client):
    upload_permits(client, PERMITS)
    publish_ready_report(client)
    # 同日重发: 期间换过清单, 重发成功应固定"这次发报"时的现行清单
    upload_permits(client, (
        "证号,标段,消纳场,有效起,有效止\n"
        "P-NEW,一标段,东郊,2026-12-01,2026-12-31\n"
    ))
    publish_ready_report(client)
    page = body(client.get("/verify?date=" + DATE))
    assert "P-NEW" in page and "P-OLD" not in page
    assert "两次都有证" in page


def test_verify_uses_inclusive_end_date(client):
    # 有效期止为日报当天 -> 含首尾, 仍算有证
    upload_permits(client, (
        "证号,标段,消纳场,有效起,有效止\n"
        "P-EDGE,一标段,东郊,2026-11-01,2026-12-01\n"
    ))
    publish_ready_report(client)
    page = body(client.get("/verify?date=" + DATE))
    assert "P-EDGE" in page and "两次都有证" in page


def test_verify_cross_date_isolation(client):
    """查证按日期取对应日报, 不受其他日期影响。"""
    other = "2026-12-02"
    publish_ready_report(client, date=DATE)
    assert "已发布" in verify(client, date=DATE)
    assert "没有" in verify(client, date=other)


def test_verify_page_can_replace_list_in_place(client):
    upload_permits(client, PERMITS)
    publish_ready_report(client)
    page = body(client.post("/permits/upload", data={
        "text": PERMITS_EMPTY, "next": "verify", "biz_date": DATE,
    }, follow_redirects=True))
    assert "已登记空清单" in page
    assert "发报后失去依据 1 个去向" in page  # 直接回到查证页并重查


def test_verify_merges_duplicate_section_rows(client):
    """日报按合并后的标段留据: 同一标段多行只查一次, 车次为累加值。"""
    client.post("/permits/upload", data={"text": (
        "证号,标段,消纳场,有效起,有效止\n"
        "P-X,一标段,东郊,2026-12-01,2026-12-31\n"
    )})
    client.post("/upload", data={"kind": "departures", "biz_date": DATE,
                                "text": "标段,车次,许可去向\n"
                                        "一标段,5,东郊\n一标段,5,东郊|西郊\n"})
    client.post("/upload", data={"kind": "receipts", "biz_date": DATE,
                                "text": "消纳场,收车数\n东郊,10\n西郊,0\n"})
    client.post("/reconcile", data={"biz_date": DATE})
    client.post("/publish", data={"biz_date": DATE})
    page = body(client.get("/verify?date=" + DATE))
    assert page.count("一标段 · 10 车次") == 1
    assert "P-X" in page
