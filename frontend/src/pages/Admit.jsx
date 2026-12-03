import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api";

export default function Admit() {
  const [data, setData] = useState(null);
  const [arb, setArb] = useState(null);
  const [payload, setPayload] = useState("烫写甲");
  const [last, setLast] = useState(null);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try {
      const [w, a] = await Promise.all([api("/许写"), api("/听法")]);
      setData(w);
      setArb(a);
      setErr("");
    } catch (e) {
      setErr(String(e.message || e));
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const chooseMode = async (mode) => {
    try {
      await api("/听法", { method: "POST", body: JSON.stringify({ arbitration_mode: mode }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  const submit = async () => {
    setErr("");
    try {
      const r = await api("/许写", { method: "POST", body: JSON.stringify({ payload }) });
      setLast(r);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  const mode = arb?.听法;
  const left = arb?.当前余量 ?? 0;
  const cost = arb?.温规扣点 ?? 0;
  const inGap = arb?.穿零区; // 0 < 余量 < 扣点：本题裂缝区

  return (
    <div>
      <h1>许写</h1>
      <p className="lead">
        一次只听一种。听预算页：页上余量&gt;0即放行，扣点后可穿零见底；听温规演算：余量不够扣点即拒，落点不动、余量保持写前。
        只读/停写档与听法无关，一律拒写。
      </p>
      {err && <div className="err">{err}</div>}

      <div className="card">
        <h2>本笔听谁（二选一）</h2>
        <div className="row">
          {["温规演算", "预算页"].map((m) => (
            <button key={m} className={m === mode ? "primary" : ""} onClick={() => chooseMode(m)}>
              听{m}
            </button>
          ))}
          <span className="muted">当前听法：{mode || "-"}</span>
        </div>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <h2>写前对拍（并排入格）</h2>
        <div className="grid">
          <div>
            <div className="muted">写前余量（预算页数字）</div>
            <div className="metric">{left}</div>
          </div>
          <div>
            <div className="muted">温规扣点（旁读）</div>
            <div className="metric">{cost}</div>
          </div>
          <div>
            <div className="muted">本笔裁决预览</div>
            <div className="metric">{inGap ? (mode === "预算页" ? "放行(穿零)" : "拒绝") : left >= cost ? "放行" : left > 0 ? "见底/不足" : "见底"}</div>
          </div>
        </div>
        {inGap && (
          <div className="err" style={{ marginTop: 8 }}>
            余量大于0且小于扣点：听预算页则本笔成功、落点改写、余量可穿零；听温规演算则本笔失败、落点不动、余量保持写前。连续两笔不得一放一拒。
          </div>
        )}
      </div>

      <div className="row">
        <input value={payload} onChange={(e) => setPayload(e.target.value)} />
        <button className="primary" onClick={submit}>申请许写</button>
        <button onClick={load}>刷新</button>
      </div>

      {last && (
        <div className="card">
          <h2>最近回执（四格同窗）</h2>
          <div className={String(last.结果).startsWith("成功") ? "ok" : "bad"} style={{ fontSize: 16 }}>{last.结果}</div>
          <div className="grid" style={{ marginTop: 8 }}>
            <div><span className="muted">写前余量 </span>{last.写前余量}</div>
            <div><span className="muted">扣点 </span>{last.扣点}</div>
            <div><span className="muted">写后余量 </span>
              <span className={last.写后余量 < 0 ? "bad" : ""}>{last.写后余量}</span>
            </div>
            <div><span className="muted">袋 </span>{last.袋}</div>
          </div>
          <div className="muted" style={{ marginTop: 8 }}>
            档位 {last.档位} · 听法 {last.听法} · 落点 {last.落点前 ?? "∅"} → {last.落点改 ? last.落点后 : "未改"}
          </div>
        </div>
      )}

      <div className="card" style={{ marginTop: 12 }}>
        <h2>落点</h2>
        <table>
          <thead><tr><th>键</th><th>值</th></tr></thead>
          <tbody>
            {(data?.落点 || []).map((r) => <tr key={r.key}><td>{r.key}</td><td>{r.value}</td></tr>)}
          </tbody>
        </table>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h2>回执列表</h2>
        <table>
          <thead><tr><th>结果</th><th>载荷</th><th>所见档</th><th>预算后</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.回执 || []).map((r) => (
              <tr key={r.id}><td>{r.result}</td><td>{r.payload}</td><td>{r.tier_seen}</td><td>{r.budget_after}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
