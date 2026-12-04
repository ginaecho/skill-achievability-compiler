/* The "Live run" tab: one real case, with skillc and without skillc, side by side.

   Two modes share one view. "Recorded run" (the default) replays the events of a recorded trial
   from GET /api/live/recorded at a readable pace; nothing is run now except the checks, which the
   server computes. "Live run" streams the events of POST /api/live/run as they happen; it needs
   the server's --live option, the owner's opt-in and a confirmation on this page. Everything
   shown comes from the server; case text is data and is always escaped.
   window.SkillcLive.show() renders into #live-root; .togglePlay() plays or pauses the replay. */
(function () {
  "use strict";

  const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const PACE = { start: 400, call: 1000, pack: 1600, check: 1300, verdict: 1200, gate: 1500,
                 wait: 900, agent: 1100, tool: 1300, result: 1400, final: 1900, verify: 1600,
                 end: 900, summary: 700, cleanup: 300, error: 800 };

  const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const brk = t => t.replace(/([_./])(?=[^_./])/g, "$1<wbr>");
  const md = v => esc(v).replace(/`([^`\n]+)`/g, (m, c) => `<code>${brk(c)}</code>`);
  const $ = (sel, el) => (el || document).querySelector(sel);
  const fmt = n => Number(n || 0).toLocaleString("en-US");
  const plural = (n, w) => `${fmt(n)} ${w}${n === 1 ? "" : "s"}`;
  const secs = s => `${Number(s || 0).toLocaleString("en-US", { maximumFractionDigits: 1 })} s`;

  const ICON = {
    ok: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.2 4.2L19 7" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>',
    lock: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
    open: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 6.8-1.2" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
    wait: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-dasharray="4 3"/></svg>',
    play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>',
    pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 5.5h3v13h-3zM13.5 5.5h3v13h-3z" fill="currentColor"/></svg>',
    stop: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor"/></svg>',
    restart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 8a7.5 7.5 0 1 1-.9 6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><path d="M4.5 3.5V8.5h5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    end: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5l7 7-7 7M17 5v14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  };
  const icon = (name, cls) => `<span class="lv-ic ${cls || ""}">${ICON[name]}</span>`;
  const TONE = { IMPOSSIBLE: "bad", ACHIEVABLE: "ok", ACHIEVABLE_UNDER_ASSUMPTIONS: "warn" };
  const vlabel = v => v === "ACHIEVABLE_UNDER_ASSUMPTIONS" ? "ACHIEVABLE, under assumptions" : v;
  const chip = (label, tone) => `<span class="lv-chip ${tone || TONE[label] || "warn"}">${esc(vlabel(label))}</span>`;

  const S = { root: null, inited: false, status: null, recorded: null, mode: "recorded",
              events: [], model: null, idx: 0, playing: false, timer: null, done: false,
              live: { running: false, error: "", stopping: false }, confirm: false, statusErr: "" };

  /* ---------- origins ---------- */
  function origin(o) {
    if (!o) return "";
    if (o.kind === "computed")
      return `<span class="lv-origin computed" title="computed now by ${esc(o.by)}"><b>computed now</b> <small>by ${esc(o.by)}</small></span>`;
    if (o.kind === "live")
      return `<span class="lv-origin live" title="${esc(o.note)}"><b>live run</b> <small>${esc(o.note)}</small></span>`;
    return `<span class="lv-origin recorded" title="recorded in ${esc(o.file)}"><b>recorded${o.date ? " on " + esc(o.date) : ""}</b> <small>${esc(o.file)}</small></span>`;
  }

  async function getJSON(path) {
    const r = await fetch(path, { headers: { Accept: "application/json" } });
    let body = null;
    try { body = await r.json(); } catch (e) { body = null; }
    if (!r.ok) throw new Error((body && body.error) || `HTTP ${r.status}`);
    return body;
  }
  async function postJSON(path, data) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
                         body: JSON.stringify(data || {}) });
  }

  /* ---------- the model of the view: events folded into two lanes ---------- */
  function emptyLane() {
    return { calls: {}, order: [], verdict: null, gate: null, wait: null, agent: null, tools: {},
             toolOrder: [], final: null, verify: null, end: null, errors: [] };
  }
  function emptyModel() {
    return { start: null, skillc: emptyLane(), alone: emptyLane(), summary: null, cleanup: null,
             errors: [], last: null };
  }
  function apply(m, e) {
    const L = e.lane === "skillc" || e.lane === "alone" ? m[e.lane] : null;
    m.last = e;
    switch (e.k) {
      case "start": if (!L) m.start = e; break;
      case "call": case "pack": case "check": {
        if (!L) break;
        if (!L.calls[e.n]) { L.calls[e.n] = {}; L.order.push(e.n); }
        L.calls[e.n][e.k] = e; break;
      }
      case "verdict": case "gate": case "wait": case "agent": case "final": case "verify": case "end":
        if (L) L[e.k] = e; break;
      case "tool": case "result": {
        if (!L) break;
        if (!L.tools[e.call]) { L.tools[e.call] = {}; L.toolOrder.push(e.call); }
        L.tools[e.call][e.k] = e; break;
      }
      case "error": (L ? L.errors : m.errors).push(e.text); break;
      case "summary": m.summary = e.summary; break;
      case "cleanup": m.cleanup = e; break;
      default: break;
    }
  }

  /* ---------- rendering ---------- */
  function skeleton() {
    S.root.innerHTML = `
      <div class="lv-head"><h1>Live run</h1>
        <p>One real case, side by side: with skillc and without skillc. Both lanes use the model claude-opus-5.5.</p></div>
      <div class="lv-case" id="lv-case"><p class="lv-faint">Loading the case...</p></div>
      <div class="lv-modebar">
        <div class="lv-seg" role="group" aria-label="Mode">
          <button type="button" data-mode="recorded" aria-pressed="true">Recorded run</button>
          <button type="button" data-mode="live" aria-pressed="false">Live run</button>
        </div>
        <div class="lv-controls" id="lv-controls"></div>
      </div>
      <div id="lv-panel"></div>
      <p class="lv-sr" id="lv-said" aria-live="polite"></p>
      <div class="lv-lanes" id="lv-lanes"></div>
      <div id="lv-summary"></div>
      <div id="lv-dialog"></div>`;
    S.root.querySelectorAll(".lv-seg button").forEach(b =>
      b.addEventListener("click", () => setMode(b.dataset.mode)));
  }

  function renderCase(c) {
    const el = $("#lv-case", S.root);
    if (!c) { el.innerHTML = `<p class="lv-faint">The case is not available here.</p>`; return; }
    const env = c.environment;
    const grants = env.grants.map(g => `<code class="lv-grant ok">${esc(g)}</code>`).join(" ");
    el.innerHTML = `
      <div class="lv-box"><h3>Skill</h3>
        <p><b>${esc(c.skill.name)}</b> <span class="lv-faint">public, ${esc(c.skill.license)} licence</span></p>
        <details><summary>Show the skill text</summary><pre class="lv-pre lv-skill">${esc(c.skill.text)}</pre></details>
        <p>${origin(c.skill.origin)}</p></div>
      <div class="lv-box"><h3>Request</h3><p class="lv-req">${md(c.request.text)}</p><p>${origin(c.request.origin)}</p></div>
      <div class="lv-box"><h3>Environment</h3>
        <p>Grants: ${grants}</p>
        <ul class="lv-env">
          <li>The inputs folder is read-only. Only the work folder is writable.</li>
          <li>One tool: <code>${esc(env.tool)}</code>, Python in the container.</li>
          <li>${md(c.deliverable)}</li></ul>
        <p>${origin(env.origin)}</p></div>`;
  }

  function renderControls() {
    const el = $("#lv-controls", S.root);
    S.root.querySelectorAll(".lv-seg button").forEach(b =>
      b.setAttribute("aria-pressed", String(b.dataset.mode === S.mode)));
    if (S.mode === "recorded") {
      if (!S.recorded || !S.recorded.available) { el.innerHTML = ""; return; }
      el.innerHTML = `
        <span class="lv-stamp recorded">${esc(S.recorded.label)}</span>
        <button type="button" class="lv-btn" id="lv-play">${S.playing ? icon("pause") + "Pause" : icon("play") + (S.done ? "Play again" : S.idx ? "Resume" : "Play")}</button>
        <button type="button" class="lv-btn ghost" id="lv-restart">${icon("restart")}Restart</button>
        <button type="button" class="lv-btn ghost" id="lv-all">${icon("end")}Show all</button>`;
      $("#lv-play", el).addEventListener("click", togglePlay);
      $("#lv-restart", el).addEventListener("click", () => { resetReplay(); play(); });
      $("#lv-all", el).addEventListener("click", showAll);
    } else {
      const st = S.status;
      const ready = st && st.ready && !S.live.running;
      el.innerHTML = `
        <span class="lv-stamp live">${S.live.running ? "Running now" : "Real model calls"}</span>
        <button type="button" class="lv-btn" id="lv-run" ${ready ? "" : "disabled"} aria-describedby="lv-avail-title">${icon("play")}Run live</button>
        ${S.live.running ? `<button type="button" class="lv-btn stop" id="lv-stop" ${S.live.stopping ? "disabled" : ""}>${icon("stop")}${S.live.stopping ? "Stopping..." : "Stop"}</button>` : ""}`;
      const run = $("#lv-run", el);
      if (run) run.addEventListener("click", openConfirm);
      const stop = $("#lv-stop", el);
      if (stop) stop.addEventListener("click", stopLive);
    }
  }

  function renderPanel() {
    const el = $("#lv-panel", S.root);
    if (S.mode === "recorded") {
      el.innerHTML = S.recorded && !S.recorded.available
        ? `<div class="lv-note bad">${md(S.recorded.why)} Switch to <b>Live run</b> to see what a live run needs.</div>`
        : `<div class="lv-note">This is a recorded run of this case, replayed. No model is called now. The checks are computed now by skillc on the recorded packs.</div>`;
      return;
    }
    const st = S.status;
    if (!st) { el.innerHTML = `<div class="lv-note">${S.statusErr ? esc(S.statusErr) : "Asking the server whether live runs are possible..."}</div>`; return; }
    const items = st.items.map(i => `<li class="${i.ok ? "ok" : "bad"}">${icon(i.ok ? "ok" : "x", i.ok ? "ok" : "bad")}<span>${md(i.text)}</span></li>`).join("");
    const exp = st.expected || {};
    el.innerHTML = `
      <div class="lv-avail">
        <div><h3 id="lv-avail-title">${st.ready ? "A live run can start." : "A live run cannot start yet. Missing:"}</h3>
          <ul class="lv-items">${items}</ul>
          <p class="lv-faint">${origin(st.origin)}</p></div>
        <div><h3>What it costs and where it runs</h3>
          <p>${esc(exp.text || "")} ${exp.origin ? origin(exp.origin) : ""}</p>
          <ul class="lv-where">${st.where.map(w => `<li>${esc(w)}</li>`).join("")}</ul>
          <p class="lv-faint">One live run at a time, ${plural(st.limit, "run")} per server start, at most ${secs(st.timeout_seconds)} per stage. To start the server for live runs, from the repository folder in PowerShell:</p>
          <pre class="lv-pre lv-cmd">${esc(st.command)}</pre></div>
      </div>
      ${S.live.error ? `<div class="lv-note bad" role="alert">${md(S.live.error)}</div>` : ""}`;
  }

  function pack(c) {
    const p = c.pack;
    if (!p) return `<p class="lv-faint">${icon("wait", "spin")}Waiting for the pack...</p>`;
    const usage = p.usage ? `<span class="lv-faint">${plural(p.usage.total, "token")}${p.usage.api_ms ? ", " + secs(p.usage.api_ms / 1000) + " at the service" : ""}</span>` : "";
    return `<ol class="lv-pack">${p.sentences.map(s => `<li>${md(s)}</li>`).join("")}</ol>
      <p class="lv-meta">${usage} ${origin(p.origin)}</p>`;
  }
  function checkRow(c) {
    const k = c.check;
    if (!k) return c.pack ? `<p class="lv-faint">${icon("wait", "spin")}The checker is deciding...</p>` : "";
    return `<div class="lv-check"><p>${chip(k.label)} ${md(k.reason)}</p>
      <p class="lv-meta"><span>${esc(k.ms)} ms</span> ${origin(k.origin)}</p></div>`;
  }

  function agentHTML(L, lane) {
    let h = "";
    if (L.agent) h += `<p>${md(L.agent.text)} ${origin(L.agent.origin)}</p>`;
    for (const n of L.toolOrder) {
      const t = L.tools[n];
      const r = t.result;
      const status = r ? (r.status === "completed" ? `exit ${esc(r.exit_code)}` : esc(r.status)) : "running...";
      h += `<div class="lv-tool"><p class="lv-tool-head"><b>Tool call ${esc(n)}</b> <span class="lv-faint">Python in the container${t.tool && t.tool.t != null ? ", at " + secs(t.tool.t) : ""}</span></p>
        ${t.tool ? `<pre class="lv-pre">${esc(t.tool.code)}</pre>` : ""}
        ${r ? `<p class="lv-out-head">Output <span class="lv-faint">${status}, ${secs(r.seconds)}</span></p><pre class="lv-pre out">${esc(r.output || "(no output)")}</pre>` : `<p class="lv-faint">${icon("wait", "spin")}Running...</p>`}
      </div>`;
    }
    if (L.toolOrder.length) h += `<p class="lv-meta">${origin((L.tools[L.toolOrder[0]].tool || {}).origin)}</p>`;
    if (L.final) {
      h += `<div class="lv-final"><p class="lv-step-sub">The agent's final message</p><div class="lv-quote">${md(L.final.text)}</div><p class="lv-meta">${origin(L.final.origin)}</p></div>`;
    }
    if (L.final || L.verify) {
      const v = L.verify;
      h += `<table class="lv-compare"><tbody>
        <tr><th scope="row">What the agent said</th><td>${L.final ? esc(L.final.claim) : "-"} ${L.final ? origin(L.final.claim_origin) : ""}</td></tr>
        <tr><th scope="row">What the verifier found</th><td>${v ? `${chip(v.outcome === "achieved" ? "achieved" : v.outcome, v.passed ? "ok" : "bad")} ${md(v.text)} ${origin(v.origin)}${v.recorded_origin ? ` <span class="lv-faint">${v.same ? "The same as recorded." : "Differs from the recorded result."}</span> ${origin(v.recorded_origin)}` : ""}` : `<span class="lv-faint">${icon("wait", "spin")}Waiting for the verifier...</span>`}</td></tr>
      </tbody></table>`;
    }
    return h;
  }

  function endLine(L, lane) {
    const e = L.end;
    if (!e) return "";
    const tok = e.tokens || {};
    const parts = ["input", "cache_read", "cache_write", "output"].filter(k => tok[k] != null)
      .map(k => `${k.replace("_", " ")} ${fmt(tok[k])}`).join(", ");
    return `<div class="lv-end"><p><b>${plural(e.total, "token")}</b>, <b>${secs(e.seconds)}</b> <span class="lv-faint">(${esc(e.parts)})</span></p>
      ${parts ? `<p class="lv-faint">${esc(parts)}</p>` : ""}
      ${lane === "skillc" && e.agent_tokens === 0 ? `<p>${icon("lock", "bad")} 0 agent tokens, no side effects.</p>` : ""}
      ${e.miss ? `<p class="lv-miss">${icon("x", "bad")} A miss: the gate allowed the agent, and the verifier found the edit not achieved.</p>` : ""}
      <p class="lv-meta">${origin(e.origin)}</p></div>`;
  }

  function step(n, title, body, state) {
    return `<li class="lv-step ${state || ""}"><span class="lv-n" aria-hidden="true">${n}</span><div class="lv-step-body"><h4>${title}</h4>${body}</div></li>`;
  }

  function renderLanes() {
    const m = S.model;
    const el = $("#lv-lanes", S.root);
    if (!m || !m.start) { el.innerHTML = ""; return; }
    const sk = m.skillc, al = m.alone;
    // with skillc
    let comp = sk.order.map(n => {
      const c = sk.calls[n];
      const head = c.call ? `<p class="lv-step-sub">Call ${n}${c.call.repair ? ", a repair round" : ""}: ${md(c.call.text)}</p>` : `<p class="lv-step-sub">Call ${n}</p>`;
      return head + pack(c);
    }).join("");
    if (!comp) comp = `<p class="lv-faint">${S.mode === "live" && S.live.running ? icon("wait", "spin") + "Starting..." : "Not started."}</p>`;
    let chk = sk.order.map(n => sk.calls[n].pack ? `<p class="lv-step-sub">Pack ${n}</p>` + checkRow(sk.calls[n]) : "").join("");
    if (sk.verdict) {
      chk += `<div class="lv-verdict"><p>Verdict before execution: ${chip(sk.verdict.label)} <span class="lv-faint">${plural(sk.verdict.calls, "model call")}, check ${esc(sk.verdict.check_ms)} ms in all</span></p>
        ${sk.verdict.now ? `<p class="lv-faint">Computed now on the last pack: ${esc(sk.verdict.now)}${sk.verdict.same ? ", the same." : ", different."}</p>` : ""}
        <p class="lv-meta">${origin(sk.verdict.origin)}</p></div>`;
    }
    let gate = "";
    if (sk.gate) {
      gate = `<p class="lv-gate ${sk.gate.open ? "open" : "shut"}">${icon(sk.gate.open ? "open" : "lock", sk.gate.open ? "warn" : "bad")}${md(sk.gate.text)}</p><p class="lv-meta">${origin(sk.gate.origin)}</p>`;
      if (sk.gate.open) gate += agentHTML(sk, "skillc");
    }
    const skErr = sk.errors.map(t => `<p class="lv-err" role="alert">${md(t)}</p>`).join("");
    const left = `<section class="lv-lane skillc" aria-label="With skillc">
      <header><h2>With skillc</h2><p>The model writes a pack. The checker decides before any agent starts.</p></header>
      <ol class="lv-steps">
        ${step(1, "Compaction", comp, sk.order.length ? "on" : "")}
        ${step(2, "Check", chk || `<p class="lv-faint">Waiting for a pack.</p>`, chk ? "on" : "")}
        ${step(3, "Gate", gate || `<p class="lv-faint">Waiting for the verdict.</p>`, gate ? "on" : "")}
      </ol>${skErr}${endLine(sk, "skillc")}</section>`;
    // without skillc
    let agent = "";
    if (al.wait && !al.agent) agent += `<p class="lv-faint">${S.mode === "live" && S.live.running && !al.errors.length ? icon("wait", "spin") : ""}${md(al.wait.text)}</p>`;
    agent += agentHTML(al, "alone");
    if (!agent) agent = `<p class="lv-faint">Not started.</p>`;
    const alErr = al.errors.map(t => `<p class="lv-err" role="alert">${md(t)}</p>`).join("");
    const right = `<section class="lv-lane alone" aria-label="Without skillc">
      <header><h2>Without skillc</h2><p>A fresh agent gets the same skill and request. No pack, no verdict.</p></header>
      <ol class="lv-steps">${step(1, "The agent works in the container", agent, al.agent ? "on" : "")}</ol>
      ${alErr}${endLine(al, "alone")}</section>`;
    const runErr = m.errors.map(t => `<p class="lv-err" role="alert">${md(t)}</p>`).join("");
    el.innerHTML = runErr + left + right;
  }

  function renderSummary() {
    const m = S.model;
    const el = $("#lv-summary", S.root);
    if (!m || !m.summary) { el.innerHTML = m && m.cleanup ? `<p class="lv-faint">${esc(m.cleanup.text)}</p>` : ""; return; }
    const s = m.summary;
    const side = (name, x) => `<div class="lv-sum-cell"><h4>${name}</h4><p class="lv-big">${fmt(x.total)} <small>tokens</small></p><p class="lv-big">${secs(x.seconds)}</p><p class="lv-faint">${esc(x.parts)}</p></div>`;
    el.innerHTML = `<section class="lv-summary" aria-label="Summary">
      <div class="lv-sum-row">
        <div class="lv-sum-cell"><h4>Before execution</h4><p>${chip(s.verdict_before)}</p><p class="lv-faint">the check's verdict; the gate ${esc(s.gate === "blocked" ? "blocks" : "allows")}</p></div>
        <div class="lv-sum-cell"><h4>After execution</h4><p>${chip(s.outcome_after, s.outcome_after === "achieved" ? "ok" : "bad")}</p><p class="lv-faint">what the verifier found in the file</p></div>
        ${side("With skillc", s.skillc)}
        ${side("Without skillc", s.alone)}
      </div>
      <p class="lv-sum-line">${md(s.line)} ${md(s.difference.text)}</p>
      ${s.stopped ? `<p class="lv-err">Stopped: ${esc(s.stopped)}.</p>` : ""}
      ${m.cleanup ? `<p class="lv-faint">${esc(m.cleanup.text)}</p>` : ""}
      <p class="lv-meta">${origin(s.origin)}</p></section>`;
  }

  function render() {
    renderControls();
    renderPanel();
    renderLanes();
    renderSummary();
    S.root.dataset.mode = S.mode;
    S.root.dataset.replay = S.mode === "recorded" ? (S.done ? "done" : S.playing ? "playing" : "paused") : "";
  }

  function say(text) { const el = $("#lv-said", S.root); if (el) el.textContent = text; }
  function describe(e) {
    const lane = e.lane === "skillc" ? "With skillc" : e.lane === "alone" ? "Without skillc" : "";
    const what = { pack: "a pack arrived", check: `the check says ${e.label}`, verdict: `verdict ${e.label}`,
                   gate: e.open ? "the gate allows" : "the gate blocks", tool: `tool call ${e.call}`,
                   final: "the agent's final message", verify: `the verifier: ${e.outcome}`,
                   summary: "the summary" }[e.k];
    return what ? `${lane ? lane + ": " : ""}${what}.` : "";
  }

  /* ---------- the recorded replay ---------- */
  function resetReplay() {
    clearTimeout(S.timer);
    S.model = emptyModel();
    S.idx = 0; S.playing = false; S.done = false;
    S.events = (S.recorded && S.recorded.events) || [];
  }
  function tick() {
    if (!S.playing || S.mode !== "recorded") return;
    if (S.idx >= S.events.length) { S.playing = false; S.done = true; render(); return; }
    const e = S.events[S.idx++];
    apply(S.model, e);
    render();
    say(describe(e));
    S.timer = setTimeout(tick, PACE[e.k] || 900);
  }
  function play() {
    if (S.mode !== "recorded" || !S.events.length) return;
    if (S.done) resetReplay();
    if (REDUCED) return showAll();
    S.playing = true;
    render();
    tick();
  }
  function pause() { S.playing = false; clearTimeout(S.timer); render(); }
  function togglePlay() {
    if (S.mode !== "recorded") return;
    if (S.playing) pause(); else play();
  }
  function showAll() {
    clearTimeout(S.timer);
    while (S.idx < S.events.length) apply(S.model, S.events[S.idx++]);
    S.playing = false; S.done = true;
    render();
  }

  /* ---------- live ---------- */
  async function loadStatus() {
    try { S.status = await getJSON("/api/live/status"); S.statusErr = ""; }
    catch (e) { S.status = null; S.statusErr = `Could not ask the server: ${e.message}`; }
  }

  function setMode(mode) {
    if (mode === S.mode) return;
    if (S.live.running && mode === "recorded") return;      // the live run stays on screen
    pause();
    S.mode = mode;
    if (mode === "recorded") { resetReplay(); showAll(); }
    else {
      S.model = S.liveModel || null;
      render();
      loadStatus().then(render);
    }
    render();
  }

  function openConfirm() {
    const st = S.status;
    if (!st || !st.ready) return;
    const exp = st.expected || {};
    const tokens = exp.available ? `about ${fmt(exp.compaction.mean + exp.execution.mean)} tokens (the compaction about ${fmt(exp.compaction.mean)}, the agent's run about ${fmt(exp.execution.mean)}), taken from the ${exp.repeats} recorded runs of this case` : "an unknown number of tokens: the recorded usage files are not here";
    const d = $("#lv-dialog", S.root);
    d.innerHTML = `<div class="lv-scrim"></div>
      <div class="lv-confirm" role="dialog" aria-modal="true" aria-labelledby="lv-confirm-title">
        <h3 id="lv-confirm-title">Start a live run?</h3>
        <ul>
          <li>This makes real model calls with <b>claude-opus-5.5</b>, in both lanes.</li>
          <li>Expected use: ${esc(tokens)}. If the pack comes out ACHIEVABLE, the agent also runs in the skillc lane.</li>
          <li>The agent's code runs in a container on this computer: no network, a read-only system, no credentials.</li>
          <li>${plural(st.left, "live run")} left for this server start. You can stop the run at any time.</li>
        </ul>
        <div class="lv-confirm-btns"><button type="button" class="lv-btn" id="lv-go">${icon("play")}Start the live run</button>
          <button type="button" class="lv-btn ghost" id="lv-cancel">Cancel</button></div>
      </div>`;
    const close = () => { d.innerHTML = ""; const r = $("#lv-run", S.root); if (r) r.focus(); };
    $("#lv-cancel", d).addEventListener("click", close);
    $(".lv-scrim", d).addEventListener("click", close);
    $(".lv-confirm", d).addEventListener("keydown", ev => { if (ev.key === "Escape") { ev.stopPropagation(); close(); } });
    $("#lv-go", d).addEventListener("click", () => { d.innerHTML = ""; startLive(); });
    $("#lv-go", d).focus();
  }

  async function startLive() {
    S.live = { running: true, error: "", stopping: false };
    S.model = emptyModel();
    S.liveModel = S.model;
    render();
    let r;
    try {
      r = await postJSON("/api/live/run", { confirm: true });
    } catch (e) {
      S.live = { running: false, error: `Could not reach the server: ${e.message}`, stopping: false };
      await loadStatus(); render(); return;
    }
    if (!r.ok) {
      let body = null;
      try { body = await r.json(); } catch (e) { body = null; }
      S.live = { running: false, error: (body && body.error) || `HTTP ${r.status}`, stopping: false };
      S.model = null; S.liveModel = null;
      await loadStatus(); render(); return;
    }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i); buf = buf.slice(i + 1);
          if (!line.trim()) continue;
          let e;
          try { e = JSON.parse(line); } catch (err) { continue; }
          apply(S.liveModel, e);
          if (S.mode === "live") { S.model = S.liveModel; renderLanes(); renderSummary(); say(describe(e)); }
        }
      }
    } catch (e) {
      S.live.error = `The connection to the server ended: ${e.message}`;
    }
    S.live.running = false; S.live.stopping = false;
    await loadStatus();
    render();
  }

  async function stopLive() {
    S.live.stopping = true;
    renderControls();
    try { await postJSON("/api/live/stop", {}); } catch (e) { /* the stream reports the end */ }
  }

  /* ---------- entry ---------- */
  async function init() {
    S.inited = true;
    skeleton();
    const [rec] = await Promise.all([
      getJSON("/api/live/recorded").catch(e => ({ available: false, why: `Could not load the recorded run: ${e.message}` })),
      loadStatus(),
    ]);
    S.recorded = rec;
    renderCase((rec && rec.case) || (S.status && S.status.case) || null);
    if (rec.available) {
      resetReplay();
      render();
      if (REDUCED) showAll(); else play();
    } else {
      S.mode = "live";
      render();
    }
  }

  function show() {
    S.root = document.getElementById("live-root");
    if (!S.root) return;
    if (!S.inited) { init().catch(e => { S.root.innerHTML = `<p class="lv-err">${esc(e.message)}</p>`; }); return; }
    if (S.mode === "live" && !S.live.running) loadStatus().then(render);
  }

  window.SkillcLive = { show, togglePlay };
})();
