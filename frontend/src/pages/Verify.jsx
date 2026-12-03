import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/烫核").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  return (
    <div>
      <h1>烫核</h1>
      <p className="lead">探温、档位、预算、扣点与听法投影放在一屏。烫核只旁读，不得用投影替代许写裁决；裁决只认许写页所选听法。</p>
      {err && <div className="err">{err}</div>}
      <div className="grid">
        <div className="card"><h2>档位</h2><div className="metric">{data?.档位 ?? "-"}</div></div>
        <div className="card"><h2>最高℃</h2><div className="metric">{data?.最高?.toFixed?.(1) ?? "-"}</div></div>
        <div className="card"><h2>预算</h2><div className="metric">{data?.预算 ? `${data.预算[0]}/${data.预算[1]}` : "-"}</div></div>
        <div className="card"><h2>投影听法（旁读）</h2><div className="metric" style={{ fontSize: 18 }}>{(data?.投影?.[0]?.projection.match(/听法=([^;]+)/) || [])[1] ?? "-"}</div></div>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h2>投影</h2>
        <table>
          <thead><tr><th>种类</th><th>投影</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.投影 || []).map((r) => (
              <tr key={r.id}><td>{r.kind}</td><td>{r.projection}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><button onClick={load}>刷新烫核</button></div>
    </div>
  );
}
