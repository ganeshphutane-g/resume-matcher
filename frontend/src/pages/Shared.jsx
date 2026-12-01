import { useEffect, useState } from "react";
import { Evidence } from "./Results.jsx";

export default function Shared({ token }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch(`/api/shared/${token}`).then(async (r) => (r.ok ? setData(await r.json()) : setError((await r.json()).detail)));
  }, [token]);
  if (error) return <div className="app"><div className="card banner error">{error}</div></div>;
  if (!data) return <div className="app"><div className="card">Loading…</div></div>;
  return (
    <div className="app">
      <header className="top"><div className="brand">Resume Matcher</div><span className="pill">Shared shortlist · read only</span></header>
      <section className="card">
        <h2>{data.title}</h2>
        <p className="small">Contact details are hidden. This link expires on {new Date(data.expires_at).toLocaleDateString()}.</p>
        {data.candidates.map((c) => (
          <div key={c.resume_id} className="cand">
            <div className="cand-head">
              <div className="rank">#{c.rank}</div>
              <div className="who"><b>{c.name}</b><div className="small">{c.headline} · {c.total_years} yrs · {c.location}</div>
                {c.gaps.length > 0 && <div className="gaps">Missing must-haves: {c.gaps.join(", ")}</div>}</div>
              <div className="big">{c.score}<span className="small">/100</span></div>
            </div>
            <Evidence c={c} />
          </div>
        ))}
        {!data.candidates.length && <p className="hint">No candidates shortlisted yet.</p>}
      </section>
    </div>
  );
}
