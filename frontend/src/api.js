// Every call to the backend goes through here. The org key decides which company's data we see.
export const DEMO_ORGS = [
  { name: "Acme Recruiting", key: "acme-demo-key" },
  { name: "Globex Talent", key: "globex-demo-key" },
];

export function getKey() {
  try { return localStorage.getItem("orgKey") || DEMO_ORGS[0].key; } catch { return DEMO_ORGS[0].key; }
}
export function setKey(k) {
  try { localStorage.setItem("orgKey", k); } catch { /* private window: keep it in memory only */ }
}

export async function api(path, { method = "GET", body, form } = {}) {
  const headers = { "X-Org-Key": getKey(), "X-User": "recruiter" };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const res = await fetch("/api" + path, { method, headers, body: payload });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new Error((data && data.detail && (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))) || res.statusText);
  return data;
}

// Check 1 of 7: done in the browser before anything is sent (the server checks again).
export const MAX_MB = 5;
export function browserCheck(file) {
  const ext = file.name.toLowerCase().split(".").pop();
  if (!["pdf", "docx"].includes(ext)) return "only PDF or DOCX files are accepted";
  if (file.size === 0) return "the file is empty";
  if (file.size > MAX_MB * 1024 * 1024) return `larger than ${MAX_MB} MB`;
  return null;
}
