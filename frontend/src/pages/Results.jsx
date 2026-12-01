import { useEffect, useState } from "react";
import { api } from "../api.js";

export function Evidence({ c, onChange }) {
  return (
    <table className="evidence">
      <thead><tr><th>Criterion</th><th>Score</th><th>Evidence from the resume</th><th>Why</th></tr></thead>
      <tbody>
        {c.evidence.map((e) => {
          const o = c.overrides[e.text];
          const s = o ? o.score : e.score;
          return (
            <tr key={e.id}>
              <td><b>{e.text}</b><div className="small">{e.must ? "must-have (x2)" : "nice-to-have"}</div></td>
              <td>
                <span className={`score s${s}`}>{s}/2</span>
                {onChange && (
                  <select value="" onChange={(ev) => onChange(e.text, Number(ev.target.value))} title="I disagree">
                    <option value="">change…</option><option value="0">0 none</option><option value="1">1 partly</option><option value="2">2 clearly</option>
                  </select>
                )}
                {o && <div className="small changed">changed by {o.by} (AI said {e.score}){o.note ? `: ${o.note}` : ""}</div>}
              </td>
              <td>{e.quote ? <q>{e.quote}</q> : <span className="small">no quote</span>}</td>
              <td className="small">{e.reason}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export default function Results({ runId, roleId, onRerun }) {
  const [view, setView] = useState(null);
  const [open, setOpen] = useState({});
  const [link, setLink] = useState(null);
  const [error, setError] = useState("");

  async function load() { try { setView(await api(`/runs/${runId}`)); } catch (e) { setError(e.message); } }
  useEffect(() => { load(); }, [runId]);
  const running = view && view.run.status === "running";
  useEffect(() => {                         // results appear as the worker finishes each candidate
    if (!running) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [running]);

  if (error) return <div className="card banner error">{error}</div>;
  if (!view) return <div className="card">Loading…</div>;
  const { run, stats, candidates } = view;

  async function override(c, criterion, score) {
    const note = prompt(`Why change "${criterion}" to ${score}? (optional)`) ?? "";
    await api(`/runs/${run.id}/candidates/${c.resume_id}/override`, { method: "PUT", body: { criterion, score, note } });
    load();
  }
  async function star(c) {
    await api(`/roles/${roleId}/shortlist/${c.resume_id}`, { method: c.shortlisted ? "DELETE" : "POST" });
    load();
  }
  async function share() {
    const r = await api(`/runs/${run.id}/share`, { method: "POST", body: { days: 7 } });
    setLink({ ...r, full: window.location.origin + r.url });
  }
  async function rerun() {
    const r = await api(`/roles/${roleId}/runs`, { method: "POST", body: { top_x: run.top_x, top_y: run.top_y, batch: run.batch } });
    onRerun(r.run_id);
  }

  const shortlisted = candidates.filter((c) => c.shortlisted).length;
  return (
    <section className="card">
      <div className="row between">
        <h2>Results {running && <span className="pill warn">scoring… {stats.done}/{stats.candidates}</span>}</h2>
        <div className="row tight">
          <button onClick={rerun}>Run again</button>
          <button disabled={!shortlisted} onClick={share}>Share shortlist ({shortlisted})</button>
        </div>
      </div>
      <div className="stats">
        <span><b>{stats.in_scope}</b> passed filters</span>
        <span><b>{stats.candidates}</b> closest checked</span>
        <span><b>{stats.ai_calls}</b> AI calls</span>
        <span><b>{stats.reused}</b> reused (free)</span>
        <span><b>{(stats.tokens_in + stats.tokens_out).toLocaleString()}</b> tokens</span>
        <span><b>${stats.cost_usd.toFixed(4)}</b> (≈ ₹{(stats.cost_usd * 85).toFixed(2)})</span>
      </div>
      {link && (
        <div className="banner">Read-only link for the hiring manager (expires {new Date(link.expires_at).toLocaleDateString()}):{" "}
          <a href={link.full} target="_blank">{link.full}</a></div>
      )}
      {candidates.map((c) => (
        <div key={c.resume_id} className={c.highlighted ? "cand top" : "cand"}>
          <div className="cand-head" onClick={() => setOpen({ ...open, [c.resume_id]: !open[c.resume_id] })}>
            <div className="rank">{c.rank ? `#${c.rank}` : "…"}
              {c.prev_rank && c.rank && c.prev_rank !== c.rank && (
                <span className={c.prev_rank > c.rank ? "up" : "down"}>{c.prev_rank > c.rank ? "▲" : "▼"}{Math.abs(c.prev_rank - c.rank)}</span>)}
            </div>
            <div className="who">
              <b>{c.name || c.file_name}</b> {c.is_new && <span className="pill new">New</span>}
              {c.highlighted && <span className="pill top">Top {run.top_y}</span>}
              <div className="small">{c.headline} · {c.total_years} yrs · {c.location || "location unknown"} · similarity {c.similarity}</div>
              {c.gaps.length > 0 && <div className="gaps">Missing must-haves: {c.gaps.join(", ")}</div>}
              {c.status !== "done" && <div className="small">{c.status === "failed" ? `failed: ${c.error}` : "waiting for the AI…"}</div>}
            </div>
            <div className="big">{c.score ?? "–"}<span className="small">/100</span></div>
            <button className={c.shortlisted ? "star on" : "star"} onClick={(e) => { e.stopPropagation(); star(c); }}>★</button>
          </div>
          {open[c.resume_id] && c.status === "done" && (
            <>
              <Evidence c={c} onChange={(crit, s) => override(c, crit, s)} />
              <p className="small">Score = points earned ÷ points possible × 100. Must-haves count double. {c.from_cache ? "Answer reused from an earlier search (no AI call)." : ""}</p>
            </>
          )}
        </div>
      ))}
    </section>
  );
}
