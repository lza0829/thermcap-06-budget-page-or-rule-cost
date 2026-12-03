from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.common import now, row_dict
from app.services import thermal as th
from app.services import admit as am

router = APIRouter()


class WriteIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)


class LoadIn(BaseModel):
    delta_c: float = 8.0


class CoolTickIn(BaseModel):
    seconds: int = 5


class RulesIn(BaseModel):
    up_celsius: float | None = None
    down_celsius: float | None = None
    cool_seconds: int | None = None
    write_cost: int | None = None
    frozen: str | None = None


class TierIn(BaseModel):
    tier: str


class BoardIn(BaseModel):
    board_id: int


class InflightIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)


class InflightFinishIn(BaseModel):
    id: int
    success: bool = True


class ModeIn(BaseModel):
    arbitration_mode: str


@router.get("/探温")
def list_probes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM probes WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        return {"板芯": bid, "探头": [row_dict(r) for r in rows], "最高": th.max_probe_c(conn, bid)}


@router.get("/档位")
def get_tier():
    with db() as conn:
        bid = th.active_board_id(conn)
        return {"板芯": bid, "档位": th.get_tier(conn, bid)}


@router.post("/档位/手动")
def set_tier_manual(body: TierIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        rules = th.get_rules(conn)
        if rules and rules["frozen"] == "是":
            raise HTTPException(400, "温规已冻结，拒手动改档")
        th.set_tier(conn, bid, body.tier, "手动")
        th.refresh_verify(conn, bid)
        return {"板芯": bid, "档位": body.tier}


@router.get("/许写")
def list_writes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM write_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        kv = conn.execute(
            "SELECT key, value FROM store_kv WHERE board_id=?", (bid,)
        ).fetchall()
        return {"板芯": bid, "回执": [row_dict(r) for r in rows], "落点": [row_dict(r) for r in kv]}


@router.post("/许写")
def do_write(body: WriteIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        tier = th.get_tier(conn, bid)
        try:
            decision = am.admit_write(conn, bid, tier, body.payload, am.SOURCE_WRITE)
        except am.MissingPage as exc:
            raise HTTPException(500, str(exc))
        # write_log 保留兼容；budget_after 与演算册写后余量同值
        conn.execute(
            "INSERT INTO write_log(board_id, payload, result, tier_seen, budget_after, at) "
            "VALUES (?,?,?,?,?,?)",
            (bid, body.payload, decision["结果"], tier, decision["写后余量"], now()),
        )
        th.add_event(conn, bid, "许写", f"{decision['结果']}|{decision['听法']}|{body.payload}")
        th.refresh_verify(conn, bid)
        return {
            "结果": decision["结果"],
            "听法": decision["听法"],
            "袋": decision["袋"],
            "档位": tier,
            "写前余量": decision["写前余量"],
            "扣点": decision["扣点"],
            "写后余量": decision["写后余量"],
            "预算余": decision["写后余量"],
            "落点改": decision["落点改"],
            "落点前": decision["落点前"],
            "落点后": decision["落点后"],
            "册id": decision["册id"],
        }


@router.get("/听法")
def get_arbitration():
    with db() as conn:
        try:
            mode = am.get_mode(conn)
        except am.MissingPage as exc:
            raise HTTPException(500, str(exc))
        left, cap = th.get_budget(conn, th.active_board_id(conn))
        rules = th.get_rules(conn)
        cost = int(rules["write_cost"]) if rules else 0
        return {
            "听法": mode,
            "可选": list(am.ARBITRATION_MODES),
            "当前余量": left,
            "温规扣点": cost,
            "余量大于0": left > 0,
            "余量够扣点": left >= cost,
            "穿零区": 0 < left < cost,
        }


@router.post("/听法")
def set_arbitration(body: ModeIn):
    with db() as conn:
        try:
            mode = am.set_mode(conn, body.arbitration_mode)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        bid = th.active_board_id(conn)
        th.add_event(conn, bid, "改听法", mode)
        th.refresh_verify(conn, bid)
        return {"听法": mode}


@router.get("/演算册")
def get_ledger(bag: str | None = None, limit: int = 100):
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = am.list_ledger(conn, board_id=bid, bag=bag, limit=limit)
        return {"板芯": bid, "册": rows, "三袋": [am.BAG_ADMIT, am.BAG_VOID, am.BAG_RESET]}


@router.get("/负载")
def list_load():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM load_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        return {"板芯": bid, "记录": [row_dict(r) for r in rows]}


@router.post("/负载/加压")
def load_up(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = float(body.delta_c)
        conn.execute(
            "UPDATE probes SET celsius = celsius + ?, at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "加压", delta, "成功", now()),
        )
        th.add_event(conn, bid, "加压", f"+{delta}")
        th.maybe_auto_tier(conn, bid)
        # start cool clock if heated
        cool_sec = int(th.get_rules(conn)["cool_seconds"])
        conn.execute(
            "UPDATE cool_state SET remain_sec=? WHERE board_id=?", (cool_sec, bid)
        )
        th.refresh_verify(conn, bid)
        return {"最高": th.max_probe_c(conn, bid), "档位": th.get_tier(conn, bid)}


@router.post("/负载/卸压")
def load_down(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = abs(float(body.delta_c))
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "卸压", -delta, "成功", now()),
        )
        th.add_event(conn, bid, "卸压", f"-{delta}")
        th.maybe_auto_tier(conn, bid)
        th.refresh_verify(conn, bid)
        return {"最高": th.max_probe_c(conn, bid), "档位": th.get_tier(conn, bid)}


@router.get("/冷却")
def get_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "冷却": row_dict(row)}


@router.post("/冷却/滴答")
def cool_tick(body: CoolTickIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        remain = max(0, int(row["remain_sec"]) - max(0, int(body.seconds)))
        conn.execute("UPDATE cool_state SET remain_sec=? WHERE board_id=?", (remain, bid))
        # also gently cool temperature
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (max(1.0, body.seconds * 0.4), now(), bid),
        )
        th.maybe_auto_tier(conn, bid)
        th.add_event(conn, bid, "冷却滴答", f"剩余{remain}")
        th.refresh_verify(conn, bid)
        return {"剩余秒": remain, "档位": th.get_tier(conn, bid), "最高": th.max_probe_c(conn, bid)}


@router.get("/预算")
def get_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        left, cap = th.get_budget(conn, bid)
        rules = th.get_rules(conn)
        cost = int(rules["write_cost"]) if rules else 0
        try:
            mode = am.get_mode(conn)
        except am.MissingPage as exc:
            raise HTTPException(500, str(exc))
        return {
            "板芯": bid,
            "余量": left,
            "上限": cap,
            "温规扣点": cost,
            "听法": mode,
            "余量大于0": left > 0,
            "余量够扣点": left >= cost,
            "穿零区": 0 < left < cost,
        }


@router.post("/预算/重置")
def reset_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT points_left, points_cap FROM budget WHERE board_id=?", (bid,)).fetchone()
        if not row:
            raise HTTPException(500, "缺预算页：对拍先红")
        before = int(row["points_left"])
        cap = int(row["points_cap"])
        conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (cap, bid))
        am.record_reset(conn, bid, before, cap)
        th.add_event(conn, bid, "预算重置", f"{before}->{cap}")
        th.refresh_verify(conn, bid)
        return {"余量": cap, "上限": cap, "写前余量": before, "袋": am.BAG_RESET}


@router.get("/板芯")
def list_boards():
    with db() as conn:
        rows = conn.execute("SELECT * FROM boards ORDER BY id").fetchall()
        return {"板芯": [row_dict(r) for r in rows]}


@router.post("/板芯/切换")
def switch_board(body: BoardIn):
    with db() as conn:
        exists = conn.execute("SELECT id FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "板芯不存在")
        conn.execute("UPDATE boards SET active='否'")
        conn.execute("UPDATE boards SET active='是' WHERE id=?", (body.board_id,))
        th.add_event(conn, body.board_id, "切板芯", "")
        th.refresh_verify(conn, body.board_id)
        return {"当前": body.board_id}


@router.get("/温规")
def get_rules():
    with db() as conn:
        return {"温规": row_dict(th.get_rules(conn))}


@router.post("/温规")
def set_rules(body: RulesIn):
    with db() as conn:
        cur = th.get_rules(conn)
        if cur and cur["frozen"] == "是" and body.frozen != "否":
            # allow unfreeze
            if body.up_celsius is not None or body.down_celsius is not None or body.cool_seconds is not None or body.write_cost is not None:
                raise HTTPException(400, "冻结中拒改阈值")
        fields = []
        vals = []
        for k in ("up_celsius", "down_celsius", "cool_seconds", "write_cost", "frozen"):
            v = getattr(body, k)
            if v is not None:
                fields.append(f"{k}=?")
                vals.append(v)
        if not fields:
            raise HTTPException(400, "无改动")
        conn.execute(f"UPDATE rules SET {', '.join(fields)} WHERE id=1", vals)
        bid = th.active_board_id(conn)
        th.add_event(conn, bid, "改温规", ",".join(fields))
        th.refresh_verify(conn, bid)
        return {"温规": row_dict(th.get_rules(conn))}


@router.get("/烫迹")
def list_events():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM events WHERE board_id=? ORDER BY id DESC LIMIT 50", (bid,)
        ).fetchall()
        return {"板芯": bid, "事件": [row_dict(r) for r in rows]}


@router.get("/半烫")
def list_inflight():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? ORDER BY id DESC", (bid,)
        ).fetchall()
        return {"板芯": bid, "在途": [row_dict(r) for r in rows]}


@router.post("/半烫/开始")
def inflight_start(body: InflightIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        tier = th.get_tier(conn, bid)
        cur = conn.execute(
            "SELECT id FROM inflight WHERE board_id=? AND state='在途' LIMIT 1", (bid,)
        ).fetchone()
        if cur:
            raise HTTPException(400, "已有半烫在途")
        conn.execute(
            "INSERT INTO inflight(board_id, payload, state, tier_at_start, at) VALUES (?,?,?,?,?)",
            (bid, body.payload, "在途", tier, now()),
        )
        th.add_event(conn, bid, "半烫开始", body.payload)
        th.refresh_verify(conn, bid)
        row = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? AND state='在途'", (bid,)
        ).fetchone()
        return row_dict(row)


@router.post("/半烫/收口")
def inflight_finish(body: InflightFinishIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM inflight WHERE id=?", (body.id,)).fetchone()
        if not row or row["board_id"] != bid:
            raise HTTPException(404, "半烫行不存在")
        if row["state"] != "在途":
            raise HTTPException(400, "非在途")
        tier_now = th.get_tier(conn, bid)
        try:
            if body.success:
                # 成功收口与普通许写同一裁决口：听法一致、四格入册、袋分类一致
                decision = am.admit_write(
                    conn, bid, tier_now, row["payload"], am.SOURCE_HALF_FINISH
                )
                state = "成功收口" if decision["落点改"] else "失败收口"
                detail = (
                    f"{decision['结果']}|起档{row['tier_at_start']}|现档{tier_now}"
                    f"|写前{decision['写前余量']}|扣点{decision['扣点']}"
                    f"|写后{decision['写后余量']}|{decision['袋']}"
                )
            else:
                # 半截失败回退：预算与落点同回写前，只留作废条
                am.record_rollback(conn, bid, tier_now, row["payload"])
                state = "回退"
                detail = "主动失败:预算落点同回"
        except am.MissingPage as exc:
            raise HTTPException(500, str(exc))
        conn.execute("UPDATE inflight SET state=? WHERE id=?", (state, body.id))
        th.add_event(conn, bid, "半烫收口", f"{state}|{detail}")
        th.refresh_verify(conn, bid)
        if body.success:
            return {
                "状态": state,
                "说明": detail,
                "现档": tier_now,
                "听法": decision["听法"],
                "袋": decision["袋"],
                "写前余量": decision["写前余量"],
                "扣点": decision["扣点"],
                "写后余量": decision["写后余量"],
            }
        return {"状态": state, "说明": detail, "现档": tier_now, "袋": am.BAG_VOID}


@router.get("/烫核")
def get_verify():
    with db() as conn:
        bid = th.active_board_id(conn)
        th.refresh_verify(conn, bid)
        rows = conn.execute(
            "SELECT * FROM verify_proj WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        return {
            "板芯": bid,
            "投影": [row_dict(r) for r in rows],
            "档位": th.get_tier(conn, bid),
            "最高": th.max_probe_c(conn, bid),
            "预算": th.get_budget(conn, bid),
        }


@router.get("/急冷")
def get_force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "急冷": row_dict(row)}


@router.post("/急冷")
def force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        conn.execute(
            "UPDATE cool_state SET remain_sec=0, forced='是', fan='强风' WHERE board_id=?",
            (bid,),
        )
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - 20.0), at=? WHERE board_id=? AND alive='是'",
            (now(), bid),
        )
        th.maybe_auto_tier(conn, bid)
        th.add_event(conn, bid, "急冷", "强风")
        th.refresh_verify(conn, bid)
        return {
            "最高": th.max_probe_c(conn, bid),
            "档位": th.get_tier(conn, bid),
            "冷却": row_dict(
                conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
            ),
        }
