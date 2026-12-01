import { useEffect, useState } from "react";
import { api } from "../api.js";

export default function Audit() {
  const [rows, setRows] = useState([]);
  useEffect(() => { api("/audit").then(setRows); }, []);
  return (
    <section className="card">
      <h2>Audit log</h2>
      <p className="hint">Who did what and when. No personal data is written here.</p>
      <table>
        <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i}><td className="nowrap">{new Date(r.at).toLocaleString()}</td><td>{r.actor}</td><td>{r.action}</td>
            <td className="small">{r.target}</td><td className="small">{JSON.stringify(r.details)}</td></tr>
        ))}</tbody>
      </table>
    </section>
  );
}
