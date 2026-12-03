from __future__ import annotations
import sqlite3
from app.services.common import now

# 听法二选一，一次只听一种
MODE_THERMAL = "温规演算"
MODE_BUDGET = "预算页"
ARBITRATION_MODES = (MODE_THERMAL, MODE_BUDGET)
DEFAULT_MODE = MODE_THERMAL

LANDING_KEY = "样本"

# 三袋：成功许写进己袋，重置进重置袋，一切拒写/回退进作废袋
BAG_ADMIT = "预算己袋"
BAG_RESET = "重置袋"
BAG_VOID = "作废袋"

SOURCE_WRITE = "许写"
SOURCE_HALF_FINISH = "半烫收口"
SOURCE_HALF_ROLLBACK = "半烫回退"
SOURCE_RESET = "预算重置"

_LEDGER_COLS = (
    "board_id", "source", "bag", "arbitration_mode", "tier_seen",
    "points_before", "write_cost", "points_after", "result",
    "landing_before", "landing_after", "payload", "at",
)


class MissingPage(RuntimeError):
    """缺预算页或温规页：对拍先红。"""


def get_mode(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT arbitration_mode FROM rules WHERE id=1").fetchone()
    if not row:
        raise MissingPage("缺温规页：对拍先红")
    mode = row["arbitration_mode"]
    return mode if mode in ARBITRATION_MODES else DEFAULT_MODE


def set_mode(conn: sqlite3.Connection, mode: str) -> str:
    if mode not in ARBITRATION_MODES:
        raise ValueError("未知听法，仅支持：温规演算 / 预算页")
    conn.execute("UPDATE rules SET arbitration_mode=? WHERE id=1", (mode,))
    return mode


def _rules_row(conn: sqlite3.Connection) -> sqlite3.Row:
    row = conn.execute(
        "SELECT write_cost, arbitration_mode FROM rules WHERE id=1"
    ).fetchone()
    if not row:
        raise MissingPage("缺温规页：对拍先红")
    return row


def _budget_row(conn: sqlite3.Connection, board_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT points_left, points_cap FROM budget WHERE board_id=?", (board_id,)
    ).fetchone()
    if not row:
        raise MissingPage("缺预算页：对拍先红")
    return row


def get_landing(conn: sqlite3.Connection, board_id: int) -> str | None:
    row = conn.execute(
        "SELECT value FROM store_kv WHERE board_id=? AND key=?", (board_id, LANDING_KEY)
    ).fetchone()
    return row["value"] if row else None


def _record(conn: sqlite3.Connection, **fields) -> dict:
    fields["at"] = now()
    conn.execute(
        f"INSERT INTO admit_ledger({','.join(_LEDGER_COLS)}) "
        f"VALUES ({','.join('?' * len(_LEDGER_COLS))})",
        [fields[c] for c in _LEDGER_COLS],
    )
    return fields


def record_reset(conn: sqlite3.Connection, board_id: int, before: int, cap: int) -> dict:
    """重置 6 甲：回执进重置袋，绝不装进己袋。"""
    mode = get_mode(conn)
    landing = get_landing(conn, board_id)
    return _record(
        conn,
        board_id=board_id, source=SOURCE_RESET, bag=BAG_RESET,
        arbitration_mode=mode, tier_seen="-", points_before=before,
        write_cost=0, points_after=cap, result="重置",
        landing_before=landing, landing_after=landing, payload="",
    )


def admit_write(
    conn: sqlite3.Connection, board_id: int, tier: str, payload: str, source: str
) -> dict:
    """
    本笔许写的唯一裁决口。一次只听一种：
      温规演算：写前余量 < 扣点即拒，落点不动，余量保持写前值；
      预算页  ：只看页上余量 > 0 即放行，扣点后允许穿零/见底，落点改写。
    只读/停写档与听法无关，一律拒写进作废袋。
    """
    rules = _rules_row(conn)
    budget = _budget_row(conn, board_id)
    mode = rules["arbitration_mode"]
    if mode not in ARBITRATION_MODES:
        mode = DEFAULT_MODE
    cost = int(rules["write_cost"])
    before = int(budget["points_left"])
    landing_before = get_landing(conn, board_id)

    def finish(*, ok: bool, result: str, bag: str) -> dict:
        after = before if not ok else before - cost
        landing_after = landing_before
        if ok:
            conn.execute(
                "UPDATE budget SET points_left=? WHERE board_id=?", (after, board_id)
            )
            conn.execute(
                "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
                "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
                (board_id, LANDING_KEY, payload),
            )
            landing_after = payload
        entry = _record(
            conn,
            board_id=board_id, source=source, bag=bag,
            arbitration_mode=mode, tier_seen=tier, points_before=before,
            write_cost=cost, points_after=after, result=result,
            landing_before=landing_before, landing_after=landing_after,
            payload=payload,
        )
        ledger_id = int(conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"])
        return {
            "结果": result,
            "听法": mode,
            "袋": bag,
            "档位": tier,
            "写前余量": before,
            "扣点": cost,
            "写后余量": after,
            "落点改": ok,
            "落点前": landing_before,
            "落点后": landing_after,
            "册id": ledger_id,
        }

    # 档位闸门优先：只读档余量题不得冒充本题入口
    if tier == "停写":
        return finish(ok=False, result="失败:停写档", bag=BAG_VOID)
    if tier == "只读":
        return finish(ok=False, result="失败:只读档拒写", bag=BAG_VOID)

    if mode == MODE_BUDGET:
        # 听预算页数字：页上余量 > 0 即放行，穿零/见底皆可
        allowed = before > 0
        result_ok = "成功"
        result_no = "失败:预算见底"
    else:
        # 听温规演算：余量不够扣点即拒
        allowed = before >= cost
        result_ok = "成功"
        result_no = "失败:预算不足"

    if allowed:
        return finish(ok=True, result=result_ok, bag=BAG_ADMIT)
    # 零余与演算拒绝都写作废条，不进己袋
    return finish(ok=False, result=result_no, bag=BAG_VOID)


def record_rollback(
    conn: sqlite3.Connection, board_id: int, tier: str, payload: str
) -> dict:
    """半截失败回退：落点不动、预算不动，只写作废条。"""
    rules = _rules_row(conn)
    budget = _budget_row(conn, board_id)
    mode = rules["arbitration_mode"]
    if mode not in ARBITRATION_MODES:
        mode = DEFAULT_MODE
    cost = int(rules["write_cost"])
    before = int(budget["points_left"])
    landing = get_landing(conn, board_id)
    return _record(
        conn,
        board_id=board_id, source=SOURCE_HALF_ROLLBACK, bag=BAG_VOID,
        arbitration_mode=mode, tier_seen=tier, points_before=before,
        write_cost=cost, points_after=before, result="回退",
        landing_before=landing, landing_after=landing, payload=payload,
    )


def list_ledger(
    conn: sqlite3.Connection,
    board_id: int | None = None,
    bag: str | None = None,
    limit: int = 100,
) -> list[dict]:
    sql = "SELECT * FROM admit_ledger WHERE 1=1"
    args: list = []
    if board_id is not None:
        sql += " AND board_id=?"
        args.append(board_id)
    if bag:
        sql += " AND bag=?"
        args.append(bag)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in conn.execute(sql, args).fetchall()]
