import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Half() {
  const [data, setData] = useState(null);
  const [payload, setPayload] = useState("半烫乙");
  const [last, setLast] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/半烫").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const start = async () => {
    setErr("");
    try {
      await api("/半烫/开始", { method: "POST", body: JSON.stringify({ payload }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  const finish = async (id, success) => {
    setErr("");
    try {
      const r = await api("/半烫/收口", { method: "POST", body: JSON.stringify({ id, success }) });
      setLast(r);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>半烫</h1>
      <p className="lead">
        半截在途写。成功收口走与许写同一裁决口（同听法、同四格、同袋）；回退则预算与落点同回写前，只留作废条。
      </p>
      {err && <div className="err">{err}</div>}
      <div className="row">
        <input value={payload} onChange={(e) => setPayload(e.target.value)} />
        <button className="primary" onClick={start}>开始半烫</button>
        <button onClick={load}>刷新</button>
      </div>
      {last && (
        <div className="card">
          <h2>最近收口</h2>
          <div className={String(last.状态).startsWith("成功") ? "ok" : "bad"}>{last.状态}</div>
          {last.写前余量 !== undefined && (
            <div className="grid" style={{ marginTop: 8 }}>
              <div><span className="muted">写前余量 </span>{last.写前余量}</div>
              <div><span className="muted">扣点 </span>{last.扣点}</div>
              <div><span className="muted">写后余量 </span>
                <span className={last.写后余量 < 0 ? "bad" : ""}>{last.写后余量}</span>
              </div>
              <div><span className="muted">袋 </span>{last.袋}</div>
            </div>
          )}
          <div className="muted" style={{ marginTop: 8 }}>{last.说明}</div>
        </div>
      )}
      <div className="card" style={{ marginTop: 12 }}>
        <table>
          <thead><tr><th>载荷</th><th>状态</th><th>起档</th><th>操作</th></tr></thead>
          <tbody>
            {(data?.在途 || []).map((r) => (
              <tr key={r.id}>
                <td>{r.payload}</td>
                <td>{r.state}</td>
                <td>{r.tier_at_start}</td>
                <td>
                  {r.state === "在途" && (
                    <>
                      <button onClick={() => finish(r.id, true)}>成功收口</button>{" "}
                      <button onClick={() => finish(r.id, false)}>回退</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
