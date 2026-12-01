import { useEffect, useState } from "react";
import { api, DEMO_ORGS, getKey, setKey } from "./api.js";
import Library from "./pages/Library.jsx";
import Roles from "./pages/Roles.jsx";
import Audit from "./pages/Audit.jsx";
import Shared from "./pages/Shared.jsx";

export default function App() {
  const shared = window.location.pathname.match(/^\/shared\/(.+)$/);
  return shared ? <Shared token={shared[1]} /> : <Main />;
}

function Main() {
  const [tab, setTab] = useState("library");
  const [key, setOrgKey] = useState(getKey());
  const [me, setMe] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setMe(null); setError("");
    api("/me").then(setMe).catch((e) => setError(e.message));
  }, [key]);

  function switchOrg(k) { setKey(k); setOrgKey(k); }

  return (
    <div className="app">
      <header className="top">
        <div className="brand">Resume Matcher</div>
        <nav>
          {[["library", "Library"], ["roles", "Roles & search"], ["audit", "Audit log"]].map(([id, label]) => (
            <button key={id} className={tab === id ? "tab on" : "tab"} onClick={() => setTab(id)}>{label}</button>
          ))}
        </nav>
        <div className="org">
          <label>Organisation</label>
          <select value={key} onChange={(e) => switchOrg(e.target.value)}>
            {DEMO_ORGS.map((o) => <option key={o.key} value={o.key}>{o.name}</option>)}
          </select>
          {me && <span className={me.ai === "fake" ? "pill warn" : "pill"}>AI: {me.ai === "fake" ? "offline demo" : me.model}</span>}
        </div>
      </header>
      {error && <div className="banner error">{error}. Run <code>uv run python -m backend.seed</code> to create the demo organisations.</div>}
      <main key={key}>
        {me && tab === "library" && <Library />}
        {me && tab === "roles" && <Roles />}
        {me && tab === "audit" && <Audit />}
      </main>
    </div>
  );
}
