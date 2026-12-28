/* RiskDesk single-page UI. No framework, no build step, no CDN. */
"use strict";

const state = { data: null, view: "chat", botId: null, chats: {}, artifactId: null };

async function api(path, opts) {
  const init = opts
    ? Object.assign({ headers: { "Content-Type": "application/json" } }, opts)
    : undefined;
  const res = await fetch(path, init);
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (e) { /* keep statusText */ }
    throw new Error(msg);
  }
  return res.json();
}

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "html") node.innerHTML = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) {
    if (c == null) continue;
    node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return node;
}

/* ---------- tiny markdown renderer (headings, bold, code, lists, tables) ---------- */

function esc(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function inline(s) {
  return s
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>");
}

function mdToHtml(src) {
  const lines = esc(src).split("\n");
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (/^\s*$/.test(line)) { i++; continue; }
    if (line.startsWith("### ")) { out.push("<h3>" + inline(line.slice(4)) + "</h3>"); i++; continue; }
    if (line.startsWith("## ")) { out.push("<h2>" + inline(line.slice(3)) + "</h2>"); i++; continue; }
    if (line.startsWith("# ")) { out.push("<h2>" + inline(line.slice(2)) + "</h2>"); i++; continue; }
    if (line.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) { rows.push(lines[i]); i++; }
      const cells = r => r.split("|").slice(1, -1).map(c => c.trim());
      let html = "<table><thead><tr>";
      html += cells(rows[0]).map(c => "<th>" + inline(c) + "</th>").join("");
      html += "</tr></thead><tbody>";
      for (const r of rows.slice(1)) {
        if (/^\|[\s\-|:]+\|$/.test(r)) continue;
        html += "<tr>" + cells(r).map(c => "<td>" + inline(c) + "</td>").join("") + "</tr>";
      }
      out.push(html + "</tbody></table>");
      continue;
    }
    if (/^\d+\. /.test(line)) {
      const items = [];
      while (i < lines.length && /^\d+\. /.test(lines[i])) {
        items.push("<li>" + inline(lines[i].replace(/^\d+\. /, "")) + "</li>");
        i++;
      }
      out.push("<ol>" + items.join("") + "</ol>");
      continue;
    }
    if (/^- /.test(line)) {
      const items = [];
      while (i < lines.length && /^- /.test(lines[i])) {
        let body = lines[i].slice(2);
        body = body
          .replace(/^\[ \] /, '<input type="checkbox" disabled> ')
          .replace(/^\[x\] /i, '<input type="checkbox" checked disabled> ');
        items.push("<li>" + inline(body) + "</li>");
        i++;
      }
      out.push("<ul>" + items.join("") + "</ul>");
      continue;
    }
    const para = [];
    while (i < lines.length && !/^\s*$/.test(lines[i]) &&
           !/^(#|\||- |\d+\. )/.test(lines[i])) { para.push(lines[i]); i++; }
    out.push("<p>" + inline(para.join(" ")) + "</p>");
  }
  return out.join("\n");
}

/* ---------- helpers ---------- */

const $ = sel => document.querySelector(sel);
const ws = () => $("#workspace").value;
const user = () => $("#user").value;
const botsInWs = () => state.data.bots.filter(b => b.workspace_id === ws());
const currentBot = () => botsInWs().find(b => b.id === state.botId);
const fmtTime = ts => new Date(ts * 1000).toLocaleString();

function draftTitle(content) {
  const m = content.match(/^#+\s*(?:SOP draft:\s*)?(.+)$/m);
  return m ? m[1].trim() : "New SOP";
}

function slugify(s) {
  return s.toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40) || "new-skill";
}

/* ---------- sidebar ---------- */

function renderBots() {
  const list = $("#bot-list");
  list.innerHTML = "";
  const bots = botsInWs();
  if (!bots.find(b => b.id === state.botId)) state.botId = bots.length ? bots[0].id : null;
  for (const b of bots) {
    const li = el("li", {
      class: b.id === state.botId ? "active" : "",
      onclick: () => { state.botId = b.id; state.view = "chat"; renderBots(); render(); },
    },
      el("div", { class: "b-name" }, b.name),
      el("div", { class: "b-desc" }, b.description || ""));
    list.appendChild(li);
  }
}

function setNav() {
  document.querySelectorAll("#nav button").forEach(btn =>
    btn.classList.toggle("active", btn.dataset.view === state.view));
}

/* ---------- chat ---------- */

function renderEvent(ev) {
  if (ev.type === "tool_call") {
    return el("div", { class: "tool-chip" },
      "⚙ " + ev.name + "(" + JSON.stringify(ev.args) + ")");
  }
  if (ev.type === "tool_result") {
    let pretty = ev.content;
    try { pretty = JSON.stringify(JSON.parse(ev.content), null, 2); } catch (e) { /* raw */ }
    const d = el("details", { class: "tool-result" },
      el("summary", {}, (ev.ok ? "→ result" : "→ denied / failed")),
      el("pre", {}, pretty));
    if (!ev.ok) d.querySelector("summary").className = "fail";
    return d;
  }
  if (ev.type === "final") {
    const box = el("div", { class: "final" }, el("div", { class: "md", html: mdToHtml(ev.content) }));
    const save = el("button", {
      class: "ghost", onclick: async e => {
        const title = draftTitle(ev.content) + " — " + new Date().toLocaleString();
        await api("/api/artifacts", {
          method: "POST",
          body: JSON.stringify({
            workspace_id: ws(), title, content: ev.content,
            created_by: (currentBot() || {}).name || "bot", source: "chat",
          }),
        });
        e.target.textContent = "Saved ✓";
        e.target.disabled = true;
      },
    }, "Save as artifact");
    const asSkill = el("button", {
      class: "ghost", onclick: () => openSkillDialog(ev.content),
    }, "Save as skill");
    const asRoutine = el("button", {
      class: "ghost", onclick: () => openRoutineDialog(ev.content),
    }, "Schedule as routine");
    box.appendChild(el("div", { class: "final-actions" }, save, asSkill, asRoutine));
    return box;
  }
  return el("div", {});
}

function renderMsg(m) {
  if (m.role === "user") return el("div", { class: "msg-user" }, m.text);
  if (m.role === "error") return el("div", { class: "msg-error" }, m.text);
  if (m.role === "pending") return el("div", { class: "pending" }, "working…");
  const box = el("div", { class: "msg-bot" });
  for (const ev of m.events) box.appendChild(renderEvent(ev));
  return box;
}

function renderChat() {
  const main = $("#main");
  main.innerHTML = "";
  const bot = currentBot();
  if (!bot) {
    main.appendChild(el("div", { class: "empty" },
      "No bots in this workspace yet — create one with “+ New”."));
    return;
  }
  const head = el("div", { class: "view-head" },
    el("h1", {}, bot.name),
    el("div", { class: "sub" }, bot.description || ""),
    el("div", { class: "chips" },
      ...bot.tools.map(t => el("span", { class: "chip" }, t)),
      ...bot.skills.map(s => el("span", { class: "chip" }, "skill: " + s))));
  const log = el("div", { class: "chat-log" });
  for (const m of state.chats[bot.id] || []) log.appendChild(renderMsg(m));

  const input = el("input", { placeholder: "Ask " + bot.name + "…", autocomplete: "off" });
  const send = el("button", { class: "primary", type: "submit" }, "Send");
  const form = el("form", {
    onsubmit: async e => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text) return;
      input.value = "";
      const chat = state.chats[bot.id] = state.chats[bot.id] || [];
      chat.push({ role: "user", text });
      chat.push({ role: "pending" });
      renderChat();
      try {
        const res = await api("/api/chat", {
          method: "POST",
          body: JSON.stringify({ workspace_id: ws(), bot_id: bot.id, user: user(), message: text }),
        });
        chat.splice(chat.length - 1, 1, { role: "bot", events: res.events });
      } catch (err) {
        chat.splice(chat.length - 1, 1, { role: "error", text: "Error: " + err.message });
      }
      renderChat();
    },
  }, input, send);

  const tips = bot.tools.length
    ? ["Review alert A-101", "Sweep the open alerts", "Status report"]
    : ["Every morning I go through open alerts, check quote sources for the high-severity ones, and post a summary to the team."];
  const suggest = el("div", { class: "suggest" },
    ...tips.map(s => el("button", { onclick: () => { input.value = s; input.focus(); } }, s)));

  main.appendChild(head);
  main.appendChild(log);
  main.appendChild(el("div", { class: "chat-input" }, suggest, form));
  log.scrollTop = log.scrollHeight;
  input.focus();
}

/* ---------- artifacts ---------- */

async function renderArtifacts() {
  const main = $("#main");
  main.innerHTML = "";
  main.appendChild(el("div", { class: "view-head" },
    el("h1", {}, "Artifacts"),
    el("div", { class: "sub" }, "Reports saved from chats and routine runs — the platform's output shelf.")));
  const res = await api("/api/artifacts?workspace_id=" + encodeURIComponent(ws()));
  const items = res.artifacts;
  if (!items.length) {
    main.appendChild(el("div", { class: "empty" },
      "Nothing here yet. Run a routine or save a chat report."));
    return;
  }
  if (!items.find(a => a.id === state.artifactId)) state.artifactId = items[0].id;
  const listCol = el("div", { class: "list-col" });
  const detailCol = el("div", { class: "detail-col" });
  const show = async id => {
    state.artifactId = id;
    listCol.querySelectorAll(".row").forEach(r =>
      r.classList.toggle("active", r.dataset.id === id));
    const a = await api("/api/artifacts/" + id);
    detailCol.innerHTML = "";
    detailCol.appendChild(el("div", { class: "muted", style: "font-size:12px;margin-bottom:10px" },
      "by " + a.created_by + " · " + a.source + " · " + fmtTime(a.created_at)));
    detailCol.appendChild(el("div", { class: "md", html: mdToHtml(a.content) }));
  };
  for (const a of items) {
    listCol.appendChild(el("div", {
      class: "row" + (a.id === state.artifactId ? " active" : ""),
      "data-id": a.id, onclick: () => show(a.id),
    },
      el("div", { class: "t" }, a.title),
      el("div", { class: "m" }, a.source + " · " + fmtTime(a.created_at))));
  }
  main.appendChild(el("div", { class: "split" }, listCol, detailCol));
  show(state.artifactId);
}

/* ---------- routines ---------- */

async function renderRoutines() {
  const main = $("#main");
  main.innerHTML = "";
  main.appendChild(el("div", { class: "view-head" },
    el("h1", {}, "Routines"),
    el("div", { class: "sub" },
      "Scheduled bot runs. Each run saves its report to Artifacts.")));
  const res = await api("/api/routines?workspace_id=" + encodeURIComponent(ws()));
  const pane = el("div", { class: "pane" });
  if (!res.routines.length) {
    pane.appendChild(el("div", { class: "empty" }, "No routines in this workspace."));
  } else {
    const table = el("table", { class: "grid" },
      el("thead", {}, el("tr", {},
        ...["Routine", "Bot", "Every", "Last run", "Status", ""].map(h => el("th", {}, h)))));
    const tbody = el("tbody");
    for (const r of res.routines) {
      const bot = state.data.bots.find(b => b.id === r.bot_id);
      const runBtn = el("button", {
        class: "ghost",
        onclick: async e => {
          e.target.disabled = true;
          e.target.textContent = "running…";
          try {
            await api("/api/routines/" + r.id + "/run", { method: "POST", body: "{}" });
          } catch (err) { alert(err.message); }
          renderRoutines();
        },
      }, "Run now");
      tbody.appendChild(el("tr", {},
        el("td", {}, el("strong", {}, r.name),
          el("div", { class: "muted", style: "font-size:12px" }, r.prompt)),
        el("td", {}, bot ? bot.name : r.bot_id),
        el("td", {}, (r.interval_minutes >= 60
          ? (r.interval_minutes / 60) + " h" : r.interval_minutes + " min")),
        el("td", {}, r.last_run ? fmtTime(r.last_run) : "—"),
        el("td", { class: r.last_status === "ok" ? "ok" : (r.last_status ? "fail" : "muted") },
          r.last_status || "pending"),
        el("td", {}, runBtn)));
    }
    table.appendChild(tbody);
    pane.appendChild(table);
  }
  main.appendChild(pane);
}

/* ---------- audit ---------- */

async function renderAudit() {
  const main = $("#main");
  main.innerHTML = "";
  main.appendChild(el("div", { class: "view-head" },
    el("h1", {}, "Audit log"),
    el("div", { class: "sub" },
      "Every tool call and every approved save, under the identity of the user who triggered it — denials included.")));
  const res = await api("/api/audit?workspace_id=" + encodeURIComponent(ws()));
  const pane = el("div", { class: "pane" });
  if (!res.audit.length) {
    pane.appendChild(el("div", { class: "empty" }, "No tool calls yet — talk to a bot."));
  } else {
    const table = el("table", { class: "grid" },
      el("thead", {}, el("tr", {},
        ...["Time", "User", "Bot", "Tool", "Args", "OK"].map(h => el("th", {}, h)))));
    const tbody = el("tbody");
    for (const row of res.audit) {
      tbody.appendChild(el("tr", {},
        el("td", { class: "muted" }, fmtTime(row.ts)),
        el("td", {}, row.user),
        el("td", {}, row.bot),
        el("td", { class: "mono" }, row.tool),
        el("td", { class: "mono muted" }, row.args),
        el("td", { class: row.ok ? "ok" : "fail", title: row.detail || "" },
          row.ok ? "✓" : "✗ " + (row.detail || ""))));
    }
    table.appendChild(tbody);
    pane.appendChild(table);
  }
  main.appendChild(pane);
}

/* ---------- tools & skills ---------- */

function renderTools() {
  const main = $("#main");
  main.innerHTML = "";
  main.appendChild(el("div", { class: "view-head" },
    el("h1", {}, "Tools & skills"),
    el("div", { class: "sub" },
      "The tool broker is the only component with data access; bots get an allowlist, the model gets schemas only.")));
  const pane = el("div", { class: "pane" });
  const cards = el("div", { class: "cards" });
  for (const t of state.data.tools) {
    cards.appendChild(el("div", { class: "card" },
      el("span", { class: "ro" }, t.read_only ? "read-only" : "write"),
      el("div", { class: "name" }, t.name),
      el("p", {}, t.description)));
  }
  pane.appendChild(cards);
  pane.appendChild(el("div", { class: "section-title" }, "Skills (reusable SOPs)"));
  for (const s of state.data.skills) {
    pane.appendChild(el("details", { class: "skill" },
      el("summary", {}, s.title + " (" + s.name + ")"),
      el("pre", {}, s.content)));
  }
  main.appendChild(pane);
}

/* ---------- new bot dialog ---------- */

function openBotDialog() {
  const dlg = $("#bot-dialog");
  const toolBox = $("#tool-checks");
  const skillBox = $("#skill-checks");
  toolBox.innerHTML = "";
  skillBox.innerHTML = "";
  for (const t of state.data.tools) {
    toolBox.appendChild(el("label", {},
      el("input", { type: "checkbox", name: "tool", value: t.name }), t.name));
  }
  for (const s of state.data.skills) {
    skillBox.appendChild(el("label", {},
      el("input", { type: "checkbox", name: "skill", value: s.name }), s.name));
  }
  dlg.showModal();
}

async function submitBot(e) {
  e.preventDefault();
  const form = $("#bot-form");
  const body = {
    workspace_id: ws(),
    name: form.elements["name"].value.trim(),
    description: form.elements["description"].value.trim(),
    system_prompt: form.elements["system_prompt"].value.trim(),
    tools: [...form.querySelectorAll('input[name="tool"]:checked')].map(i => i.value),
    skills: [...form.querySelectorAll('input[name="skill"]:checked')].map(i => i.value),
  };
  try {
    const bot = await api("/api/bots", { method: "POST", body: JSON.stringify(body) });
    state.data = await api("/api/state");
    state.botId = bot.id;
    state.view = "chat";
    $("#bot-dialog").close();
    form.reset();
    renderBots();
    render();
  } catch (err) {
    alert(err.message);
  }
}

/* ---------- approve a draft: save as skill / schedule as routine ---------- */

function openSkillDialog(content) {
  const f = $("#skill-form");
  const title = draftTitle(content);
  f.elements["title"].value = title;
  f.elements["name"].value = slugify(title);
  f.elements["content"].value = content;
  $("#skill-dialog").showModal();
}

async function submitSkill(e) {
  e.preventDefault();
  const f = $("#skill-form");
  try {
    await api("/api/skills", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: ws(), user: user(),
        name: f.elements["name"].value.trim(),
        title: f.elements["title"].value.trim(),
        content: f.elements["content"].value,
      }),
    });
    state.data = await api("/api/state");
    $("#skill-dialog").close();
    f.reset();
  } catch (err) {
    alert(err.message);
  }
}

function openRoutineDialog(content) {
  const f = $("#routine-form");
  const sel = f.elements["bot_id"];
  sel.innerHTML = "";
  for (const b of botsInWs()) sel.appendChild(el("option", { value: b.id }, b.name));
  const title = draftTitle(content);
  f.elements["name"].value = title;
  f.elements["prompt"].value =
    'Run the workflow "' + title + '" end to end and produce a report for human review.';
  f.elements["interval_minutes"].value = 1440;
  $("#routine-dialog").showModal();
}

async function submitRoutine(e) {
  e.preventDefault();
  const f = $("#routine-form");
  try {
    await api("/api/routines", {
      method: "POST",
      body: JSON.stringify({
        workspace_id: ws(), user: user(),
        bot_id: f.elements["bot_id"].value,
        name: f.elements["name"].value.trim(),
        prompt: f.elements["prompt"].value.trim(),
        interval_minutes: parseInt(f.elements["interval_minutes"].value, 10),
      }),
    });
    $("#routine-dialog").close();
    f.reset();
    state.view = "routines";
    render();
  } catch (err) {
    alert(err.message);
  }
}

/* ---------- router ---------- */

function render() {
  setNav();
  ({ chat: renderChat, artifacts: renderArtifacts, routines: renderRoutines,
     audit: renderAudit, tools: renderTools }[state.view])();
}

async function boot() {
  const savedTheme = localStorage.getItem("riskdesk-theme") || "light";
  document.documentElement.dataset.theme = savedTheme;
  const tbtn = $("#theme-toggle");
  const setThemeIcon = () => {
    tbtn.textContent = document.documentElement.dataset.theme === "dark" ? "☀️" : "🌙";
  };
  setThemeIcon();
  tbtn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("riskdesk-theme", next);
    setThemeIcon();
  });
  state.data = await api("/api/state");
  $("#provider-tag").textContent = "provider: " + state.data.provider;
  for (const w of state.data.workspaces) {
    $("#workspace").appendChild(el("option", { value: w.id }, w.name));
  }
  // default to the busiest workspace, not the alphabetically first one
  let busiest = null, busiestCount = -1;
  for (const w of state.data.workspaces) {
    const n = state.data.bots.filter(b => b.workspace_id === w.id).length;
    if (n > busiestCount) { busiest = w; busiestCount = n; }
  }
  if (busiest) $("#workspace").value = busiest.id;
  for (const u of state.data.users) {
    $("#user").appendChild(el("option", { value: u }, u));
  }
  $("#workspace").addEventListener("change", () => { renderBots(); render(); });
  document.querySelectorAll("#nav button").forEach(btn =>
    btn.addEventListener("click", () => { state.view = btn.dataset.view; location.hash = btn.dataset.view; render(); }));
  $("#new-bot").addEventListener("click", openBotDialog);
  document.querySelectorAll("button[data-close]").forEach(btn =>
    btn.addEventListener("click", () => document.getElementById(btn.dataset.close).close()));
  $("#bot-form").addEventListener("submit", submitBot);
  $("#skill-form").addEventListener("submit", submitSkill);
  $("#routine-form").addEventListener("submit", submitRoutine);
  const hashView = (location.hash || "").slice(1);
  if (["chat", "artifacts", "routines", "audit", "tools"].includes(hashView)) state.view = hashView;
  renderBots();
  render();
}

boot().catch(err => {
  document.body.innerHTML = '<div class="empty">Failed to load: ' + esc(err.message) + "</div>";
});
