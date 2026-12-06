"use strict";
let conversationId = null;
let attachments = [];
let lastAnalysis = null;
const $ = id => document.getElementById(id);
const chat = $("chat");

/* ---------- API helper (adds optional access key) ---------- */
async function api(path, opts = {}, retry = true) {
  const headers = { ...(opts.headers || {}) };
  const k = sessionStorage.getItem("roxboy_key");
  if (k) headers["X-Access-Key"] = k;
  const r = await fetch(path, { ...opts, headers });
  if (r.status === 401 && retry) {
    const k2 = prompt("Nhập Access Key:");
    if (k2) { sessionStorage.setItem("roxboy_key", k2); return api(path, opts, false); }
  }
  return r;
}

/* ---------- safe Markdown renderer (no innerHTML) ---------- */
function inline(text) {
  const frag = document.createDocumentFragment();
  const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) frag.append(text.slice(last, m.index));
    const t = m[0];
    if (m[1]) { const c = document.createElement("code"); c.textContent = t.slice(1, -1); frag.append(c); }
    else if (m[2]) { const b = document.createElement("strong"); b.textContent = t.slice(2, -2); frag.append(b); }
    else {
      const mm = /^\[([^\]]+)\]\((.+)\)$/.exec(t);
      const a = document.createElement("a");
      a.textContent = mm[1]; a.href = mm[2]; a.target = "_blank"; a.rel = "noopener noreferrer";
      frag.append(a);
    }
    last = m.index + t.length;
  }
  if (last < text.length) frag.append(text.slice(last));
  return frag;
}

function codeBlock(code, lang) {
  const wrap = document.createElement("div"); wrap.className = "codeblock";
  const bar = document.createElement("div"); bar.className = "bar";
  const l = document.createElement("span"); l.textContent = lang || "code";
  const btn = document.createElement("button"); btn.type = "button"; btn.textContent = "Sao chép";
  btn.onclick = async () => {
    try { await navigator.clipboard.writeText(code); btn.textContent = "Đã chép ✓"; }
    catch { btn.textContent = "Không chép được"; }
    setTimeout(() => (btn.textContent = "Sao chép"), 1500);
  };
  bar.append(l, btn);
  const pre = document.createElement("pre"), c = document.createElement("code");
  c.textContent = code; pre.append(c); wrap.append(bar, pre);
  return wrap;
}

function textBlocks(text, root) {
  let para = [], list = null, listType = null;
  const flushPara = () => {
    if (!para.length) return;
    const p = document.createElement("p");
    para.forEach((ln, i) => { if (i) p.append(document.createElement("br")); p.append(inline(ln)); });
    root.append(p); para = [];
  };
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd(); let m;
    if (!line.trim()) { flushPara(); list = null; listType = null; continue; }
    if ((m = /^(#{1,4})\s+(.*)$/.exec(line))) {
      flushPara(); list = null; listType = null;
      const h = document.createElement("h" + (m[1].length + 2)); h.append(inline(m[2])); root.append(h); continue;
    }
    if ((m = /^\s*([-*•]|\d+[.)])\s+(.*)$/.exec(line))) {
      flushPara();
      const type = /\d/.test(m[1]) ? "ol" : "ul";
      if (listType !== type) { list = document.createElement(type); root.append(list); listType = type; }
      const li = document.createElement("li"); li.append(inline(m[2])); list.append(li); continue;
    }
    if (line.startsWith("> ")) {
      flushPara(); list = null; listType = null;
      const q = document.createElement("blockquote"); q.append(inline(line.slice(2))); root.append(q); continue;
    }
    list = null; listType = null; para.push(line);
  }
  flushPara();
}

function renderMarkdown(src) {
  const root = document.createElement("div"); root.className = "md";
  src.split("```").forEach((part, i) => {
    if (i % 2 === 1) {
      const nl = part.indexOf("\n");
      const lang = nl > -1 ? part.slice(0, nl).trim() : "";
      const code = nl > -1 ? part.slice(nl + 1) : part;
      root.append(codeBlock(code.replace(/\n$/, ""), lang));
    } else textBlocks(part, root);
  });
  return root;
}

/* ---------- messages ---------- */
function clearWelcome() { const w = chat.querySelector(".welcome"); if (w) w.remove(); }

function addMessage(role, text, { user = false, error = false, thinking = false, data = null } = {}) {
  clearWelcome();
  const el = document.createElement("div");
  el.className = "message" + (user ? " user" : "") + (error ? " error" : "") + (thinking ? " thinking" : "");
  const label = document.createElement("div"); label.className = "role"; label.textContent = role;
  const body = document.createElement("div");
  if (user || error || thinking) body.textContent = text; else body.append(renderMarkdown(text));
  el.append(label, body);
  if (data) { const t = traceBlock(data); if (t) el.append(t); }
  chat.append(el); chat.scrollTop = chat.scrollHeight;
  return el;
}

function traceBlock(d) {
  const steps = (d.trace || []);
  const skills = (d.skills_used || []);
  if (!steps.length && !skills.length && !(d.notes || []).length) return null;
  const det = document.createElement("details"); det.className = "trace";
  const sum = document.createElement("summary");
  const names = { plan: "lập kế hoạch", answer: "trả lời", review: "kiểm tra & chỉnh", merge: "hợp nhất" };
  sum.textContent = "🧠 " + (steps.map(s => (names[s.step] || s.step.replace("draft:", "bản nháp ")) + (s.ok ? "" : " ✗")).join(" → ") || "chi tiết")
    + (skills.length ? " · skill: " + skills.join(", ") : "");
  det.append(sum);
  (d.notes || []).forEach(n => { const p = document.createElement("div"); p.textContent = "⚠ " + n; det.append(p); });
  if (d.plan) { const pre = document.createElement("pre"); pre.textContent = "Kế hoạch nội bộ:\n" + d.plan; det.append(pre); }
  return det;
}

/* ---------- sidebar / history ---------- */
async function loadBase() {
  try {
    const h = await fetch("/api/health"); if (!h.ok) throw Error();
    $("health").textContent = "● HỆ THỐNG ONLINE";
    const pr = await api("/api/providers"); if (!pr.ok) throw Error();
    const p = await pr.json();
    [...$("provider").options].forEach(o => {
      const x = p.providers.find(v => v.id === o.value);
      if (x) o.textContent = o.value.toUpperCase() + (x.configured ? " · sẵn sàng" : " · chưa có key");
    });
    if ($("skills").options.length === 0) {
      (await (await api("/api/skills")).json()).forEach(s => {
        const o = document.createElement("option"); o.value = s.id; o.textContent = s.name; o.title = s.description;
        $("skills").append(o);
      });
    }
    const history = await (await api("/api/conversations")).json();
    $("history").replaceChildren();
    history.forEach(c => {
      const row = document.createElement("div"); row.className = "row";
      const b = document.createElement("button"); b.textContent = c.title; b.title = c.title;
      b.onclick = () => openConversation(c.id);
      const d = document.createElement("button"); d.className = "del"; d.textContent = "×"; d.title = "Xoá";
      d.onclick = async () => {
        if (!confirm("Xoá cuộc trò chuyện này?")) return;
        await api("/api/conversations/" + c.id, { method: "DELETE" });
        if (conversationId === c.id) { conversationId = null; chat.replaceChildren(); }
        loadBase();
      };
      row.append(b, d); $("history").append(row);
    });
  } catch (e) { $("health").textContent = "● SERVER OFFLINE"; }
}

async function openConversation(id) {
  const r = await api("/api/conversations/" + id); if (!r.ok) return;
  const d = await r.json(); conversationId = id; chat.replaceChildren();
  d.messages.forEach(m => m.role === "user" ? addMessage("Bạn", m.content, { user: true }) : addMessage("ROXBOY", m.content));
}

/* ---------- attachments ---------- */
function renderChips() {
  $("chips").replaceChildren();
  attachments.forEach((a, i) => {
    const c = document.createElement("span"); c.className = "chip"; c.append("📎 " + a.name);
    const x = document.createElement("button"); x.type = "button"; x.textContent = "×";
    x.onclick = () => { attachments.splice(i, 1); renderChips(); };
    c.append(x); $("chips").append(c);
  });
}

async function analyzeFile(file) {
  const fd = new FormData(); fd.append("file", file);
  const r = await api("/api/analyze", { method: "POST", body: fd });
  const d = await r.json();
  if (!r.ok) throw Error(d.detail || "Phân tích thất bại");
  return d;
}

$("attachBtn").onclick = () => $("attach").click();
$("attach").onchange = async e => {
  for (const f of [...e.target.files].slice(0, 4)) {
    try { const d = await analyzeFile(f); attachments.push({ name: d.filename || f.name, content: d.as_text }); }
    catch (err) { addMessage("Lỗi", f.name + ": " + err.message, { error: true }); }
  }
  e.target.value = ""; attachments = attachments.slice(0, 4); renderChips();
};

/* ---------- analyzer panel ---------- */
$("analyzeTab").onclick = () => { $("analyzer").classList.remove("hidden"); };
$("chatTab").onclick = () => { $("analyzer").classList.add("hidden"); $("settings").classList.add("hidden"); };
$("settingsTab").onclick = () => { $("settings").classList.toggle("hidden"); loadSettings(); };

/* ---------- API settings ---------- */
const LABELS = { openai: "OpenAI", claude: "Claude (Anthropic)", gemini: "Gemini (Google)" };
async function loadSettings() {
  const r = await api("/api/settings"); if (!r.ok) return;
  const { providers, diagnostics } = await r.json();
  const box = $("settingsRows"); box.replaceChildren();
  if (diagnostics) { const dg = document.createElement("div"); dg.className = "setmsg"; dg.textContent = diagnostics; box.append(dg); }
  providers.forEach(p => {
    const row = document.createElement("div"); row.className = "setrow";
    const title = document.createElement("b");
    title.textContent = LABELS[p.id] + (p.configured ? "  ✓ " + p.key_hint : "  — chưa có key");
    const key = document.createElement("input"); key.type = "password"; key.autocomplete = "off";
    key.placeholder = "Dán API key mới (để trống = giữ nguyên)";
    const model = document.createElement("input"); model.value = p.model; model.placeholder = "Model";
    const save = document.createElement("button"); save.textContent = "Lưu";
    const test = document.createElement("button"); test.className = "ghost"; test.textContent = "Kiểm tra";
    const del = document.createElement("button"); del.className = "ghost"; del.textContent = "Xoá key";
    const msg = document.createElement("span"); msg.className = "setmsg";
    const send = async (payload, okText) => {
      const res = await api("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider: p.id, ...payload }) });
      const d = await res.json();
      if (!res.ok) { msg.textContent = "✗ " + (d.detail || "Lỗi"); return; }
      msg.textContent = okText; loadBase(); setTimeout(loadSettings, 900);
    };
    save.onclick = () => send({ api_key: key.value, model: model.value }, "✓ Đã lưu");
    del.onclick = () => confirm("Xoá key " + LABELS[p.id] + "?") && send({ clear: true }, "✓ Đã xoá key");
    test.onclick = async () => {
      msg.textContent = "Đang kiểm tra…";
      const res = await api("/api/settings/test", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider: p.id }) });
      const d = await res.json();
      msg.textContent = !res.ok ? "✗ " + (d.detail || "Lỗi") : d.ok ? "✓ Key hoạt động (" + d.model + ")" : "✗ " + d.error;
    };
    row.append(title, key, model, save, test, del, msg); box.append(row);
  });
}
$("upload").onclick = async () => {
  const f = $("file").files[0];
  if (!f) { $("analysisResult").textContent = "Hãy chọn file trước."; return; }
  $("analysisResult").textContent = "Đang phân tích…";
  try {
    const d = await analyzeFile(f); lastAnalysis = d;
    const { as_text, ...rest } = d;
    $("analysisResult").textContent = JSON.stringify(rest, null, 2);
    $("attachResult").classList.remove("hidden");
  } catch (e) { $("analysisResult").textContent = "Lỗi: " + e.message; }
};
$("attachResult").onclick = () => {
  if (!lastAnalysis) return;
  attachments.push({ name: lastAnalysis.filename || "file", content: lastAnalysis.as_text });
  attachments = attachments.slice(-4); renderChips();
  $("analyzer").classList.add("hidden"); $("message").focus();
};

/* ---------- controls ---------- */
$("newChat").onclick = () => { conversationId = null; chat.replaceChildren(); attachments = []; renderChips(); };
$("mode").onchange = e => $("compareOptions").classList.toggle("hidden", e.target.value !== "compare");
document.querySelectorAll("[data-prompt]").forEach(b => b.onclick = () => { $("message").value = b.dataset.prompt; $("message").focus(); });
// Enter sends, Shift+Enter = newline. isComposing keeps Vietnamese IME (Telex/VNI) working.
$("message").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});

/* ---------- send ---------- */
$("composer").onsubmit = async e => {
  e.preventDefault();
  const message = $("message").value.trim(); if (!message) return;
  const mode = $("mode").value;
  const body = {
    message, mode, provider: $("provider").value, conversation_id: conversationId,
    skill_ids: [...$("skills").selectedOptions].map(x => x.value), auto_skills: $("autoSkills").checked,
    compare_providers: [...document.querySelectorAll("#compareOptions input:checked")].map(x => x.value),
    attachments,
  };
  $("message").value = "";
  addMessage("Bạn", message + (attachments.length ? "\n📎 " + attachments.map(a => a.name).join(", ") : ""), { user: true });
  attachments = []; renderChips();
  $("send").disabled = true; $("send").textContent = "Đang xử lý…";
  const wait = addMessage(mode === "smart" || mode === "fusion" ? "ROXBOY đang suy nghĩ" : "ROXBOY đang trả lời", "", { thinking: true });
  try {
    const r = await api("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json(); wait.remove();
    if (!r.ok) {
      if (r.status === 400 && String(d.detail).startsWith("No provider")) { $("settings").classList.remove("hidden"); loadSettings(); }
      throw Error(d.detail || "Yêu cầu thất bại");
    }
    conversationId = d.conversation_id;
    if (d.results) d.results.forEach(x => addMessage(x.provider.toUpperCase() + " · " + x.model, x.answer));
    else addMessage("ROXBOY · " + d.provider + " · " + d.model, d.answer, { data: d });
    loadBase();
  } catch (err) { wait.remove(); addMessage("Lỗi", err.message, { error: true }); }
  finally { $("send").disabled = false; $("send").textContent = "Gửi ↑"; $("message").focus(); }
};

loadBase();
