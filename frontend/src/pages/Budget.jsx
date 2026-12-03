import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Budget() {
  const [data, setData] = useState(null);
  const [resetInfo, setResetInfo] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/预算").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  const reset = async () => {
    setErr("");
    try {
      const r = await api("/预算/重置", { method: "POST", body: "{}" });
      setResetInfo(r);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  const left = data?.余量 ?? 0;
  const cap = data?.上限 ?? 1;
  const cost = data?.温规扣点 ?? 0;
  const pct = Math.max(0, Math.min(100, (left / cap) * 100));
  const gap = data?.穿零区;
  return (
    <div>
      <h1>预算</h1>
      <p className="lead">
        写前余量与温规扣点并排入格。余量大于0且小于扣点即穿零区：放行还是拒绝只由许写页所选听法裁决，本页数字不自行放行。
      </p>
      {err && <div className="err">{err}</div>}
      <div className="grid">
        <div className="card">
          <h2>余量 / 上限</h2>
          <div className="metric">{left} / {cap}</div>
          <div className="bar" style={{ marginTop: 10 }}><i style={{ width: `${pct}%` }} /></div>
          {left < 0 && <div className="bad" style={{ marginTop: 8 }}>已穿零（听预算页放行的透支）</div>}
        </div>
        <div className="card">
          <h2>温规扣点（旁读）</h2>
          <div className="metric">{cost}</div>
          <div className="muted" style={{ marginTop: 8 }}>
            余量&gt;0：{String(data?.余量大于0)} · 余量够扣点：{String(data?.余量够扣点)}
          </div>
        </div>
        <div className="card">
          <h2>当前听法</h2>
          <div className="metric">{data?.听法 ?? "-"}</div>
          <div className="muted" style={{ marginTop: 8 }}>
            {gap ? "穿零区：0 &lt; 余量 &lt; 扣点" : "非穿零区"}
          </div>
        </div>
      </div>
      {gap && (
        <div className="card" style={{ marginTop: 12, borderColor: "var(--heat)" }}>
          <div className="bad">穿零区：确认余量大于0且小于扣点后，去许写页选听法。听预算页→成功改落点、余量可变少或见底；听温规演算→失败、落点不动、余量保持写前。</div>
        </div>
      )}
      <div className="row">
        <button className="primary" onClick={reset}>重置预算（入重置袋）</button>
        <button onClick={load}>刷新</button>
      </div>
      {resetInfo && (
        <div className="card">
          <h2>最近重置回执</h2>
          <div className="muted">
            写前余量 {resetInfo.写前余量} → 重置后 {resetInfo.余量}/{resetInfo.上限} · 袋：{resetInfo.袋}（不进预算己袋）
          </div>
        </div>
      )}
    </div>
  );
}
