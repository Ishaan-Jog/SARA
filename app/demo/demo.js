"use strict";
const el = id => document.getElementById(id);
let token, report, offset = 0;
const notice = text => { el("notice").textContent = text; };

async function request(path, body) {
  const headers = {"Content-Type": "application/json"};
  if (token) headers.Authorization = "Bearer " + token;
  const response = await fetch(path, {
    headers, method: body ? "POST" : "GET", body: JSON.stringify(body)
  });
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

function listen(id, type, handler) {
  el(id).addEventListener(type, async event => {
    event.preventDefault();
    const button = event.submitter || event.currentTarget;
    button.disabled = true;
    notice("");
    try { await handler(); }
    catch (error) {
      notice(error.message === "401" ? "Check your credentials or sign in again."
        : "Could not complete this request. Check your details and try again.");
    } finally { button.disabled = false; }
  });
}

async function events() {
  const level = el("severity").value;
  const rows = await request("/security/events?limit=10&offset=" + offset +
    (level ? "&severity=" + encodeURIComponent(level) : ""));
  const list = el("events");
  list.replaceChildren();
  if (!rows.length) list.textContent = "No events here.";
  for (const row of rows) {
    const item = document.createElement("article");
    const detail = document.createElement("small");
    item.textContent = row.reason_code.replaceAll("_", " ") + " · " + row.severity;
    detail.textContent = [new Date(row.created_at).toLocaleString(), row.source,
      "Actor " + (row.actor_id ?? "—"), row.action, row.decision,
      row.complaint_id ? "Report " + row.complaint_id : ""].filter(Boolean).join(" · ");
    item.append(detail);
    list.append(item);
  }
}

listen("credentials", "submit", async () => {
  const password = el("password").value;
  el("password").value = "";
  token = (await request("/auth/login", {username: el("username").value, password})).access_token;
  const me = await request("/auth/me");
  el("identity").textContent = "Account " + me.id + " · " + me.role;
  el("login").hidden = true;
  el("logout").hidden = false;
  if (me.role === "admin") {
    el("admin").hidden = false;
    await events();
  } else if (me.role === "citizen") {
    for (const c of [{name: "Choose a category", code: ""}, ...await request("/categories")])
      el("category").add(new Option(c.name, c.code));
    el("citizen").hidden = false;
  } else notice("This demo is for citizens and administrators.");
});
el("logout").onclick = () => location.reload();
el("message").oninput = () => { el("confirm").hidden = true; report = null; };
listen("extract", "submit", async () => {
  const value = el("message").value;
  const result = await request("/intake/extract", {text: value});
  if (el("message").value !== value) return;
  report = result.report_id;
  const draft = result.draft;
  for (const field of ["title", "description", "urgency"]) el(field).value = draft[field] ?? "";
  el("category").value = draft.category_code ?? "";
  for (const field of ["locality", "taluka"]) el(field).value = draft.location[field] ?? "";
  el("pin").value = draft.location.pincode ?? "";
  el("missing").textContent = (result.requires_review ? "A staff member will review your report. " : "") +
    (result.missing_fields.length ? "Please complete: " + result.missing_fields.map(f =>
      f.replace("location.", "").replace("_code", "")).join(", ") : "Check all details before submitting.");
  el("confirm").hidden = false;
  el("confirm").scrollIntoView();
});
listen("confirm", "submit", async () => {
  const payload = {
    title: el("title").value, description: el("description").value,
    category_code: el("category").value, urgency: Number(el("urgency").value),
    location: {locality: el("locality").value, taluka: el("taluka").value, pincode: el("pin").value}
  };
  const saved = await request("/intake/confirm", {report_id: report, confirmed: true, payload});
  el("confirm").hidden = true;
  el("message").value = "";
  const me = await request("/auth/me");
  notice("Report #" + saved.id + " · " + saved.department + " · " + saved.status + " · Account role: " + me.role);
  window.scrollTo(0, 0);
});
listen("refresh", "click", async () => { offset = 0; await events(); });
listen("severity", "change", async () => { offset = 0; await events(); });
listen("next", "click", async () => { offset += 10; await events(); });
listen("prev", "click", async () => { offset = Math.max(0, offset - 10); await events(); });
