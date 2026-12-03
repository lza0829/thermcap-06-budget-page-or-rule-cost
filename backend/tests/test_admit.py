"""
许写预算演算题端到端测试。
暗语对照：听法=温规演算/预算页；演算册=admit_ledger；三袋=预算己袋/作废袋/重置袋。
"""
import os
import sqlite3

os.environ.setdefault("THERMCAP_DB", "/tmp/thermcap_test_base.db")

import pytest
from fastapi.testclient import TestClient


def _sql(fn):
    from app.db import db
    with db() as conn:
        return fn(conn)


def set_left(left: int, board_id: int = 1):
    _sql(lambda c: c.execute(
        "UPDATE budget SET points_left=? WHERE board_id=?", (left, board_id)
    ))


def get_left(board_id: int = 1):
    return _sql(lambda c: c.execute(
        "SELECT points_left FROM budget WHERE board_id=?", (board_id,)
    ).fetchone()["points_left"])


def get_landing(board_id: int = 1):
    return _sql(lambda c: c.execute(
        "SELECT value FROM store_kv WHERE board_id=? AND key='样本'", (board_id,)
    ).fetchone()["value"])


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "thermcap_test.db"
    monkeypatch.setattr("app.db.DB_PATH", db_file)
    from app.seed import seed_if_empty
    seed_if_empty()
    from app.main import app
    with TestClient(app) as c:
        yield c


def set_mode(client: TestClient, mode: str):
    r = client.post("/api/听法", json={"arbitration_mode": mode})
    assert r.status_code == 200, r.text
    return r


def set_tier(client: TestClient, tier: str):
    r = client.post("/api/档位/手动", json={"tier": tier})
    assert r.status_code == 200, r.text


def write(client: TestClient, payload="烫写甲"):
    return client.post("/api/许写", json={"payload": payload})


def ledger(client: TestClient, bag=None):
    url = "/api/演算册" + (f"?bag={bag}" if bag else "")
    return client.get(url).json()["册"]


def test_default_mode_is_thermal_calc(client):
    d = client.get("/api/听法").json()
    assert d["听法"] == "温规演算"
    assert set(d["可选"]) == {"温规演算", "预算页"}


def test_thermal_mode_rejects_when_positive_but_below_cost(client):
    # 红线场景：余量>0 但<扣点，听温规演算必须失败，落点不动、余量保持写前
    set_tier(client, "降频")
    set_left(3)
    r = write(client, "不该落")
    assert r.status_code == 200
    d = r.json()
    assert d["结果"] == "失败:预算不足"
    assert d["听法"] == "温规演算"
    assert (d["写前余量"], d["扣点"], d["写后余量"]) == (3, 5, 3)
    assert d["落点改"] is False
    assert d["落点前"] == d["落点后"] == "甲"
    assert get_left() == 3
    assert get_landing() == "甲"
    row = ledger(client)[0]
    assert row["bag"] == "作废袋"
    assert (row["points_before"], row["write_cost"], row["points_after"]) == (3, 5, 3)


def test_budget_mode_allows_through_zero(client):
    # 听预算页：页上余量>0 即放行，扣点后穿零，落点改写
    set_mode(client, "预算页")
    set_tier(client, "降频")
    set_left(3)
    r = write(client, "预算己")
    d = r.json()
    assert d["结果"] == "成功"
    assert d["听法"] == "预算页"
    assert (d["写前余量"], d["扣点"], d["写后余量"]) == (3, 5, -2)
    assert d["落点改"] is True
    assert d["落点后"] == "预算己"
    assert get_left() == -2
    assert get_landing() == "预算己"
    row = ledger(client)[0]
    assert row["bag"] == "预算己袋"
    # 穿零后预算页自身不再有余量可听
    assert client.get("/api/预算").json()["余量大于0"] is False


def test_budget_mode_zero_bottom_denied(client):
    set_mode(client, "预算页")
    set_tier(client, "降频")
    set_left(0)
    d = write(client, "见底笔").json()
    assert d["结果"] == "失败:预算见底"
    assert d["落点改"] is False
    assert get_left() == 0
    assert ledger(client)[0]["bag"] == "作废袋"


def test_consecutive_writes_never_split_one_allow_one_deny(client):
    set_tier(client, "降频")
    # 温规演算：两笔同处 0<余量<扣点，连拒
    set_mode(client, "温规演算")
    results = []
    for _ in range(2):
        set_left(3)
        results.append(write(client).json()["结果"])
    assert results == ["失败:预算不足", "失败:预算不足"]
    # 预算页：两笔同处 0<余量<扣点，连放
    set_mode(client, "预算页")
    results = []
    for _ in range(2):
        set_left(3)
        results.append(write(client).json()["结果"])
    assert results == ["成功", "成功"]


def test_readonly_and_stopwrite_reject_even_in_budget_mode(client):
    # 只读/停写档闸门优先：只读零余不得冒充预算演算题入口
    set_mode(client, "预算页")
    set_left(50)
    for tier, msg in (("只读", "失败:只读档拒写"), ("停写", "失败:停写档")):
        set_tier(client, tier)
        d = write(client, "越档写").json()
        assert d["结果"] == msg
        assert d["落点改"] is False
        assert get_left() == 50
        assert get_landing() == "甲"
    assert all(r["bag"] == "作废袋" for r in ledger(client))
    assert ledger(client, bag="预算己袋") == []


def test_reset_goes_to_separate_bag_and_restores_cap(client):
    set_tier(client, "降频")
    set_left(40)
    write(client, "己袋一笔")
    r = client.post("/api/预算/重置", json={})
    d = r.json()
    assert d["余量"] == d["上限"] == 100
    assert d["写前余量"] == 35
    assert d["袋"] == "重置袋"
    assert get_left() == 100
    reset_rows = ledger(client, bag="重置袋")
    assert len(reset_rows) == 1 and reset_rows[0]["result"] == "重置"
    # 重置回执绝不装进己袋
    assert all(r["bag"] != "重置袋" for r in ledger(client, bag="预算己袋"))
    assert all(r["bag"] != "预算己袋" for r in reset_rows)


def test_secondary_board_budget_untouched(client):
    set_tier(client, "降频")
    set_left(40)
    write(client, "主芯笔")
    # 副芯预算旁读不变
    assert get_left(2) == 100
    client.post("/api/板芯/切换", json={"board_id": 2})
    assert client.get("/api/预算").json()["余量"] == 100
    write(client, "副芯笔")
    assert get_left(2) == 95
    # 回主芯，主芯扣点不影响副芯、副芯操作不回冲主芯
    client.post("/api/板芯/切换", json={"board_id": 1})
    assert get_left(1) == 35
    assert get_left(2) == 95


def test_half_inflight_rollback_restores_nothing_changes(client):
    set_tier(client, "降频")
    set_left(7)
    sid = client.post("/api/半烫/开始", json={"payload": "半截回退"}).json()["id"]
    r = client.post("/api/半烫/收口", json={"id": sid, "success": False})
    d = r.json()
    assert d["状态"] == "回退" and d["袋"] == "作废袋"
    assert get_left() == 7 and get_landing() == "甲"
    row = ledger(client)[0]
    assert row["source"] == "半烫回退" and row["bag"] == "作废袋"
    assert row["points_before"] == row["points_after"] == 7


def test_half_inflight_finish_uses_same_arbitration(client):
    set_tier(client, "降频")
    # 温规演算下收口失败：预算落点不动
    set_mode(client, "温规演算")
    set_left(3)
    sid = client.post("/api/半烫/开始", json={"payload": "半烫演算拒"}).json()["id"]
    d = client.post("/api/半烫/收口", json={"id": sid, "success": True}).json()
    assert d["状态"] == "失败收口"
    assert (d["写前余量"], d["扣点"], d["写后余量"]) == (3, 5, 3)
    assert get_left() == 3 and get_landing() == "甲"
    assert ledger(client)[0]["bag"] == "作废袋"
    # 预算页下收口成功：穿零且落点改
    set_mode(client, "预算页")
    set_left(3)
    sid = client.post("/api/半烫/开始", json={"payload": "半烫预算己"}).json()["id"]
    d = client.post("/api/半烫/收口", json={"id": sid, "success": True}).json()
    assert d["状态"] == "成功收口" and d["袋"] == "预算己袋"
    assert d["写后余量"] == -2
    assert get_left() == -2 and get_landing() == "半烫预算己"


def test_persistence_after_reopen(client):
    set_mode(client, "预算页")
    set_tier(client, "降频")
    set_left(3)
    write(client, "重启前己")
    # 模拟进程重开：新客户端、同一 DB 文件
    from app.main import app
    with TestClient(app) as reopened:
        assert reopened.get("/api/听法").json()["听法"] == "预算页"
        assert reopened.get("/api/预算").json()["余量"] == -2
        rows = reopened.get("/api/演算册").json()["册"]
        assert rows[0]["points_after"] == -2 and rows[0]["bag"] == "预算己袋"
        # 重启后仍按所听：预算页见底则拒
        d = reopened.post("/api/许写", json={"payload": "重启后笔"}).json()
        assert d["结果"] == "失败:预算见底"


def test_invalid_mode_rejected(client):
    r = client.post("/api/听法", json={"arbitration_mode": "随便"})
    assert r.status_code == 400


def test_four_cells_match_receipt_and_projection(client):
    set_tier(client, "降频")
    set_left(8)
    d = write(client, "四格对拍").json()
    row = ledger(client)[0]
    assert row["points_before"] == d["写前余量"]
    assert row["write_cost"] == d["扣点"]
    assert row["points_after"] == d["写后余量"]
    assert row["result"] == d["结果"]
    # write_log 与演算册写后余量同值
    wl = client.get("/api/许写").json()["回执"][0]
    assert wl["budget_after"] == row["points_after"]
    # 烫核只旁读：投影含听法与扣点，不替代裁决
    proj = client.get("/api/烫核").json()["投影"][0]["projection"]
    assert "听法=温规演算" in proj and "扣点=5" in proj


def test_missing_budget_or_rules_page_goes_red(client):
    set_tier(client, "降频")
    _sql(lambda c: c.execute("DELETE FROM budget WHERE board_id=1"))
    r = write(client, "无预算页")
    assert r.status_code == 500 and "缺预算页" in r.text
    # 恢复预算页，再缺温规页
    _sql(lambda c: c.execute(
        "INSERT INTO budget(board_id, points_left, points_cap) VALUES (1, 40, 100)"
    ))
    _sql(lambda c: c.execute("DELETE FROM rules WHERE id=1"))
    r = write(client, "无温规页")
    assert r.status_code == 500 and "缺温规页" in r.text
