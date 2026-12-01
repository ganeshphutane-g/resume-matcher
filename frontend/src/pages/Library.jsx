import { Fragment, useEffect, useRef, useState } from "react";
import { api, browserCheck } from "../api.js";

const STATUS_HELP = {
  queued: "waiting for the background worker", processing: "being read now", ready: "searchable",
  duplicate: "same as another file", not_resume: "not a resume", needs_ocr: "scanned image, no text",
  failed: "could not be processed", blocked: "person asked to be deleted",
};

export default function Library() {
  const [rows, setRows] = useState([]);
  const [summary, setSummary] = useState({});
  const [picked, setPicked] = useState([]);
  const [rejected, setRejected] = useState([]);
  const [lastUpload, setLastUpload] = useState(null);
  const [folder, setFolder] = useState("sample_resumes");
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);
  const input = useRef();

  async function load() {
    const [r, s] = await Promise.all([api("/resumes"), api("/resumes/summary")]);
    setRows(r); setSummary(s);
  }
  useEffect(() => { load(); }, []);
  const working = (summary.queued || 0) + (summary.processing || 0);
  useEffect(() => {                       // refresh while the worker still has files to read
    if (!working) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [working]);

  function choose(e) {
    const files = [...e.target.files];
    setPicked(files.filter((f) => !browserCheck(f)));
    setRejected(files.filter((f) => browserCheck(f)).map((f) => ({ file_name: f.name, error: browserCheck(f) })));
  }

  async function upload() {
    if (!picked.length) return;
    setBusy(true); setMsg("");
    const form = new FormData();
    picked.forEach((f) => form.append("files", f));
    try {
      setLastUpload(await api("/resumes/upload", { method: "POST", form }));
      setPicked([]); input.current.value = "";
      await load();
    } catch (e) { setMsg(e.message); }
    setBusy(false);
  }

  async function importFolder() {
    setBusy(true); setMsg("");
    try { setLastUpload(await api("/resumes/import-folder", { method: "POST", body: { path: folder } })); await load(); }
    catch (e) { setMsg(e.message); }
    setBusy(false);
  }

  async function erase() {
    if (!email || !confirm(`Delete every resume of ${email} and block future imports?`)) return;
    const r = await api("/privacy/erase", { method: "POST", body: { email } });
    setMsg(`Deleted ${r.deleted} resume(s) for ${email}. Future imports of this person are blocked.`);
    setEmail(""); load();
  }

  async function remove(id) {
    if (!confirm("Delete this resume and everything about it?")) return;
    await api(`/resumes/${id}`, { method: "DELETE" }); load();
  }

  async function view(id) {
    setOpen(open && open.id === id ? null : await api(`/resumes/${id}`));
  }

  const counts = ["ready", "queued", "processing", "duplicate", "not_resume", "needs_ocr", "failed", "blocked"];
  return (
    <div>
      <section className="card">
        <h2>Add resumes</h2>
        <div className="row">
          <div className="col">
            <h3>Upload files</h3>
            <input ref={input} type="file" multiple accept=".pdf,.docx" onChange={choose} />
            <button className="primary" disabled={!picked.length || busy} onClick={upload}>
              Upload {picked.length || ""} file{picked.length === 1 ? "" : "s"}
            </button>
            <p className="hint">PDF or DOCX, up to 5 MB each. Checked here first, then again on the server.</p>
          </div>
          <div className="col">
            <h3>Import a folder</h3>
            <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="folder inside the project" />
            <button disabled={busy} onClick={importFolder}>Import folder</button>
            <p className="hint">Stands in for a shared drive or an unzipped ATS export.</p>
          </div>
        </div>
        {rejected.length > 0 && (
          <div className="banner error">Not sent: {rejected.map((r) => `${r.file_name} (${r.error})`).join(", ")}</div>
        )}
        {lastUpload && (
          <div className="banner">
            Batch "{lastUpload.batch}": {lastUpload.files.filter((f) => f.status === "queued").length} queued,{" "}
            {lastUpload.files.filter((f) => f.status === "duplicate").length} exact duplicates,{" "}
            {lastUpload.files.filter((f) => f.status === "rejected").length} rejected
            {lastUpload.files.filter((f) => f.status === "rejected").map((f) => (
              <div key={f.file_name} className="small">✕ {f.file_name}: {f.error}</div>
            ))}
          </div>
        )}
        {msg && <div className="banner">{msg}</div>}
      </section>

      <section className="card">
        <h2>Library</h2>
        <div className="chips">
          {counts.filter((k) => summary[k]).map((k) => (
            <span key={k} className={`chip st-${k}`} title={STATUS_HELP[k]}>{k.replace("_", " ")}: {summary[k]}</span>
          ))}
          {working > 0 && <span className="small">The background worker is reading files. This list updates by itself.</span>}
        </div>
        <table>
          <thead><tr><th>File</th><th>Status</th><th>Headline</th><th>Years</th><th>Location</th><th>Skills</th><th></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <Fragment key={r.id}>
                <tr>
                  <td><a onClick={() => r.status === "ready" && view(r.id)}>{r.file_name}</a><div className="small">{r.batch}</div></td>
                  <td><span className={`chip st-${r.status}`}>{r.status.replace("_", " ")}</span>
                    {r.error && <div className="small">{r.error}</div>}</td>
                  <td>{r.headline}</td>
                  <td>{r.total_years ?? ""}</td>
                  <td>{r.location}</td>
                  <td className="small">{r.skills.join(", ")}</td>
                  <td className="nowrap">
                    {r.status === "failed" && <button onClick={() => api(`/resumes/${r.id}/retry`, { method: "POST" }).then(load)}>Retry</button>}
                    <button className="ghost" onClick={() => remove(r.id)}>Delete</button>
                  </td>
                </tr>
                {open && open.id === r.id && (
                  <tr className="detail"><td colSpan={7}>
                    <div className="row">
                      <div className="col">
                        <h3>Contact (encrypted, recruiter only)</h3>
                        <p>{open.contact?.name}<br />{open.contact?.email}<br />{open.contact?.phone}</p>
                        <h3>Profile built by the AI</h3>
                        <pre>{JSON.stringify(open.profile, null, 2)}</pre>
                      </div>
                      <div className="col">
                        <h3>What the AI sees (personal details removed)</h3>
                        <pre className="text">{open.text_redacted}</pre>
                      </div>
                    </div>
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="hint">No resumes yet. Upload files or import the folder <code>sample_resumes</code>.</p>}
      </section>

      <section className="card">
        <h2>Delete a candidate's data (GDPR / DPDP)</h2>
        <div className="row tight">
          <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="candidate's email" />
          <button className="danger" onClick={erase}>Delete everything about this person</button>
        </div>
      </section>
    </div>
  );
}
