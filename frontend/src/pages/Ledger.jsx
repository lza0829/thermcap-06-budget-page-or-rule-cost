import React, { useEffect, useState } from "react";
import { api } from "../api";

const BAGS = ["全部", "预算己袋", "作废袋", "重置袋"];

export default function Ledger() {
  const [data, setData] = useState(null);
  const [bag, setBag] = useState("全部");
  const [err, setErr] = useState("");
  const load = (b = bag) =>
    api("/演算册" + (b === "全部" ? "" : `?bag=${encodeURIComponent(b)}`))
      .then(setData)
      .catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const pick = (b) => { setBag(b); load(b); };
  const rows = data?.册 || [];
  const latest = rows[0];
  return (
    <div>
      <h1>演算册</h1>
      <p className="lead">
        写前余量、温规扣点、写后余量、回执成败四格同窗，进程重开仍可读。
        预算己袋只装成功许写；重置回执在重置袋；拒写与回退在作废袋，作废条不进己袋。
      </p>
      {err && <div className="err">{err}</div>}
      {latest && (
        <div className="grid">
          {[
            ["写前余量", latest.points_before],
            ["温规扣点", latest.write_cost],
            ["写后余量", latest.points_after],
            ["回执", latest.result],
          ].map(([k, v]) => (
            <div className="card" key={k}>
              <h2>{k}</h2>
              <div className="metric">{v}</div>
              <div className="muted">{latest.bag} · {latest.arbitration_mode}</div>
            </div>
          ))}
        </div>
      )}
      <div className="row">
        {BAGS.map((b) => (
          <button key={b} className={b === bag ? "primary" : ""} onClick={() => pick(b)}>{b}</button>
        ))}
        <button onClick={() => load()}>刷新</button>
      </div>
      <div className="card">
        <table>
          <thead>
            <tr>
              <th>时间</th><th>来源</th><th>听法</th><th>档位</th>
              <th>写前余量</th><th>扣点</th><th>写后余量</th><th>回执</th>
              <th>袋</th><th>落点前→后</th><th>载荷</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.at}</td>
                <td>{r.source}</td>
                <td>{r.arbitration_mode}</td>
                <td>{r.tier_seen}</td>
                <td>{r.points_before}</td>
                <td>{r.write_cost}</td>
                <td className={r.points_after < 0 ? "bad" : ""}>{r.points_after}</td>
                <td className={String(r.result).startsWith("成功") || r.result === "重置" ? "ok" : "bad"}>{r.result}</td>
                <td>{r.bag}</td>
                <td>{r.landing_before ?? "∅"} → {r.landing_after ?? "∅"}</td>
                <td>{r.payload || "-"}</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={11} className="muted">空袋</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
