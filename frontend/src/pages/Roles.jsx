import { useEffect, useState } from "react";
import { api } from "../api.js";
import Results from "./Results.jsx";

const TYPES = ["product", "it services", "startup", "fintech", "consulting", "enterprise", "public sector"];
const lines = (s) => s.split("\n").map((x) => x.trim()).filter(Boolean);

export default function Roles() {
  const [roles, setRoles] = useState([]);
  const [role, setRole] = useState(null);
  const [draft, setDraft] = useState({ title: "", jd_text: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [runId, setRunId] = useState(null);

  async function load() { setRoles(await api("/roles")); }
  useEffect(() => { load(); }, []);

  async function open(id) { setRunId(null); setMsg(""); const r = await api(`/roles/${id}`); setRole(r); if (r.runs[0]) setRunId(r.runs[0].id); }

  async function create() {
    setBusy(true); setMsg("");
    try {
      const r = await api("/roles", { method: "POST", body: draft });
      setDraft({ title: "", jd_text: "" });
      await load(); await open(r.id);
      if (r.notes?.length) setMsg(r.notes.join(" "));
    } catch (e) { setMsg(e.message); }
    setBusy(false);
  }

  return (
    <div className="split">
      <aside className="card">
        <h2>Roles</h2>
        {roles.map((r) => (
          <div key={r.id} className={role && role.id === r.id ? "item on" : "item"} onClick={() => open(r.id)}>
            <b>{r.title}</b><div className="small">{r.criteria.must_have.length} must-haves · v{r.criteria_version}</div>
          </div>
        ))}
        <h3>New role</h3>
        <input placeholder="Job title" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
        <textarea rows={8} placeholder="Paste the job description, or write a short brief"
          value={draft.jd_text} onChange={(e) => setDraft({ ...draft, jd_text: e.target.value })} />
        <button className="primary" disabled={busy || draft.title.length < 2 || draft.jd_text.length < 20} onClick={create}>
          {busy ? "Reading the JD…" : "Create role (AI drafts the criteria)"}
        </button>
        {msg && <div className="banner">{msg}</div>}
      </aside>
      <div className="grow">
        {role ? (
          <>
            <Criteria key={role.id + role.criteria_version} role={role} onSaved={(r) => { setRole({ ...role, ...r }); load(); }}
              onRun={setRunId} />
            {runId && <Results key={runId} runId={runId} roleId={role.id} onRerun={setRunId} />}
          </>
        ) : <div className="card hint">Create a role or pick one on the left.</div>}
      </div>
    </div>
  );
}

function Criteria({ role, onSaved, onRun }) {
  const c = role.criteria;
  const [f, setF] = useState({
    title: c.title, must: c.must_have.join("\n"), nice: c.nice_to_have.join("\n"), loc: c.location.join(", "),
    min: c.min_years ?? "", max: c.max_years ?? "", types: c.company_types,
  });
  const [scope, setScope] = useState(null);
  const [batches, setBatches] = useState([]);
  const [run, setRun] = useState({ top_x: 20, top_y: 5, batch: "" });
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const body = () => ({
    title: f.title, must_have: lines(f.must), nice_to_have: lines(f.nice),
    location: f.loc.split(",").map((x) => x.trim()).filter(Boolean),
    min_years: f.min === "" ? null : Number(f.min), max_years: f.max === "" ? null : Number(f.max), company_types: f.types,
  });

  useEffect(() => { api("/batches").then(setBatches); }, []);
  useEffect(() => {                      // live count of resumes that pass the filters (no AI)
    const t = setTimeout(() => api(`/roles/${role.id}/scope`, { method: "POST", body: { ...body(), batch: run.batch || null } })
      .then((r) => setScope(r.in_scope)).catch(() => setScope(null)), 300);
    return () => clearTimeout(t);
  }, [f.loc, f.min, f.max, f.types, run.batch]);

  async function save() {
    setMsg("");
    try { onSaved(await api(`/roles/${role.id}/criteria`, { method: "PUT", body: body() })); setMsg("Saved."); return true; }
    catch (e) { setMsg(e.message); return false; }
  }

  async function search() {
    setBusy(true);
    if (await save()) {
      try { const r = await api(`/roles/${role.id}/runs`, { method: "POST", body: { ...run, batch: run.batch || null } }); onRun(r.run_id); }
      catch (e) { setMsg(e.message); }
    }
    setBusy(false);
  }

  const toggle = (t) => setF({ ...f, types: f.types.includes(t) ? f.types.filter((x) => x !== t) : [...f.types, t] });
  return (
    <section className="card">
      <h2>{role.title} <span className="small">criteria v{role.criteria_version}</span></h2>
      <details><summary className="small">Job description</summary><pre className="text">{role.jd_text}</pre></details>
      <div className="row">
        <div className="col">
          <label>Must-haves (one per line, max 8, count double)</label>
          <textarea rows={6} value={f.must} onChange={(e) => setF({ ...f, must: e.target.value })} />
          <label>Nice-to-haves (one per line, max 6)</label>
          <textarea rows={4} value={f.nice} onChange={(e) => setF({ ...f, nice: e.target.value })} />
        </div>
        <div className="col">
          <label>Title</label>
          <input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
          <label>Locations (comma separated; empty = anywhere)</label>
          <input value={f.loc} onChange={(e) => setF({ ...f, loc: e.target.value })} />
          <div className="row tight">
            <div><label>Min years</label><input type="number" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} /></div>
            <div><label>Max years</label><input type="number" value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} /></div>
          </div>
          <label>Company type (any of)</label>
          <div className="chips">{TYPES.map((t) => (
            <span key={t} className={f.types.includes(t) ? "chip pick on" : "chip pick"} onClick={() => toggle(t)}>{t}</span>
          ))}</div>
          <div className="scope">{scope === null ? "…" : <><b>{scope}</b> resumes pass these filters</>} <span className="small">(counted without any AI)</span></div>
        </div>
      </div>
      <div className="row tight runbar">
        <div><label>Check the closest X</label><input type="number" min="1" max="50" value={run.top_x} onChange={(e) => setRun({ ...run, top_x: Number(e.target.value) })} /></div>
        <div><label>Highlight top Y</label><input type="number" min="1" value={run.top_y} onChange={(e) => setRun({ ...run, top_y: Number(e.target.value) })} /></div>
        <div><label>Scope</label>
          <select value={run.batch} onChange={(e) => setRun({ ...run, batch: e.target.value })}>
            <option value="">Whole library</option>
            {batches.map((b) => <option key={b.batch} value={b.batch}>{b.batch} ({b.resumes})</option>)}
          </select></div>
        <button onClick={save}>Save criteria</button>
        <button className="primary" disabled={busy} onClick={search}>{busy ? "Starting…" : "Run search"}</button>
      </div>
      {msg && <div className={msg === "Saved." ? "banner" : "banner error"}>{msg}</div>}
    </section>
  );
}
