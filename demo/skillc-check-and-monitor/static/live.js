/* The "Live run" tab: one real case, with skillc and without skillc, side by side. A chooser
   picks the case (command-development, multi-agent-setup, skill-creator); every request carries
   it (?case= on GET, "case" in the run's body).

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

  // The cases of the tab, in the chooser's order (the server's allow-list; the first is the default).
  const CASES = [{ key: "command-development", label: "command-development" },
                 { key: "multi-agent-setup", label: "multi-agent-setup" },
                 { key: "skill-creator", label: "skill-creator" }];
  const S = { root: null, inited: false, status: null, recorded: null, mode: "recorded", view: "terminal",
              caseKey: CASES[0].key,
              liveEvents: [],
              events: [], model: null, idx: 0, playing: false, timer: null, done: false,
              live: { running: false, error: "", stopping: false }, confirm: false, statusErr: "",
              wantWindows: true, windowsMsg: null };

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
      <div class="lv-casebar"><span class="lv-casebar-label" id="lv-case-label">Case</span>
        <div class="lv-seg" role="group" aria-labelledby="lv-case-label">
          ${CASES.map(c => `<button type="button" data-case="${c.key}" aria-pressed="${c.key === S.caseKey}">${esc(c.label)}</button>`).join("")}
        </div></div>
      <div class="lv-case" id="lv-case"><p class="lv-faint">Loading the case...</p></div>
      <div class="lv-modebar">
        <div class="lv-seg" role="group" aria-label="Mode">
          <button type="button" data-mode="recorded" aria-pressed="true">Recorded run</button>
          <button type="button" data-mode="live" aria-pressed="false">Live run</button>
        </div>
        <div class="lv-controls" id="lv-controls"></div>
      </div>
      <div id="lv-panel"></div>
      <div id="lv-cli"></div>
      <div class="lv-viewbar">
        <div class="lv-seg small" role="group" aria-label="View">
          <button type="button" data-view="terminal" aria-pressed="true">Terminal</button>
          <button type="button" data-view="steps" aria-pressed="false">Steps</button>
        </div>
        <span class="lv-faint lv-view-note" id="lv-view-note"></span>
      </div>
      <p class="lv-sr" id="lv-said" aria-live="polite"></p>
      <div class="lv-terms" id="lv-terms"></div>
      <div class="lv-lanes" id="lv-lanes" hidden></div>
      <div id="lv-summary"></div>
      <div id="lv-dialog"></div>`;
    S.root.querySelectorAll(".lv-seg button[data-mode]").forEach(b =>
      b.addEventListener("click", () => setMode(b.dataset.mode)));
    S.root.querySelectorAll(".lv-seg button[data-view]").forEach(b =>
      b.addEventListener("click", () => setView(b.dataset.view)));
    S.root.querySelectorAll(".lv-seg button[data-case]").forEach(b =>
      b.addEventListener("click", () => setCase(b.dataset.case)));
    const terms = $("#lv-terms", S.root);
    for (const lane of ["skillc", "alone"]) terms.appendChild(makeTerm(lane));
    termsReset();
  }

  /* ---------- the terminals ---------- */
  // One terminal per lane, fed by the same events as the Steps view. Lines are literal: the
  // events' own text, the code that really ran and its real output, uncut. Nothing here is a
  // shell command: a tool call is shown as Python run in the container.
  const MODEL_NAME = "claude-opus-5.5";
  const LANES = { skillc: "With skillc", alone: "Without skillc" };
  const STATES = { waiting: "waiting", running: "running", blocked: "blocked", done: "done" };
  const TYPE_MS = 14;                     // per line while typing; 0 under reduced motion
  const T = {};

  function makeTerm(lane) {
    const el = document.createElement("section");
    el.className = "lv-term";
    el.dataset.lane = lane;
    el.setAttribute("aria-label", `${LANES[lane]}: terminal`);
    el.innerHTML = `
      <div class="lv-term-bar">
        <span class="lv-light" data-state="waiting" aria-hidden="true"></span>
        <h2 class="lv-term-title">${LANES[lane]}</h2>
        <span class="lv-term-state">waiting</span>
        <span class="lv-term-origin"></span>
        <button type="button" class="lv-term-btn" data-act="copy" aria-label="Copy the ${LANES[lane]} terminal text">Copy</button>
      </div>
      <div class="lv-term-body" tabindex="0" aria-label="${LANES[lane]} output, scrollable">
        <div class="lv-term-lines"></div>
        <div class="lv-term-cursor"><span class="lv-cur-text"></span><span class="lv-caret" aria-hidden="true"></span></div>
      </div>
      <button type="button" class="lv-term-btn lv-jump" data-act="jump" hidden>Jump to latest</button>`;
    const t = T[lane] = { el, lane, body: $(".lv-term-body", el), list: $(".lv-term-lines", el),
      cur: $(".lv-term-cursor", el), curText: $(".lv-cur-text", el), jump: $(".lv-jump", el),
      light: $(".lv-light", el), stateEl: $(".lv-term-state", el), originEl: $(".lv-term-origin", el),
      lines: [], queue: [], timer: null, follow: true, state: "waiting", wait: null, since: 0 };
    t.body.addEventListener("scroll", () => {
      t.follow = t.body.scrollTop + t.body.clientHeight >= t.body.scrollHeight - 8;
      t.jump.hidden = t.follow;
    });
    t.jump.addEventListener("click", () => { t.follow = true; t.jump.hidden = true; toBottom(t); t.body.focus(); });
    $('[data-act="copy"]', el).addEventListener("click", ev => copyTerm(t, ev.currentTarget));
    return el;
  }

  function toBottom(t) { t.body.scrollTop = t.body.scrollHeight; }

  function setState(t, state) {
    t.state = state;
    t.light.dataset.state = state;
    t.stateEl.textContent = STATES[state];
  }

  function setWait(t, text) {
    t.wait = text || null;
    t.since = Date.now();
    paintCursor(t);
  }

  function paintCursor(t) {
    t.cur.hidden = !t.wait;
    if (!t.wait) return;
    const live = S.mode === "live" && S.live.running;
    const s = Math.floor((Date.now() - t.since) / 1000);
    t.curText.textContent = t.wait + (live ? ` ${s} s` : "");
  }

  function termsReset() {
    for (const t of Object.values(T)) {
      clearTimeout(t.timer);
      t.timer = null; t.queue = []; t.lines = []; t.list.textContent = "";
      t.follow = true; t.jump.hidden = true;
      setState(t, "waiting");
      t.originEl.innerHTML = "";
      setWait(t, S.mode === "live" ? (S.live.running ? "starting..." : "no live run yet") : "waiting for the replay...");
    }
  }

  function stampOf(t) { return t == null ? "" : `[${Number(t).toFixed(1).padStart(5, " ")}s]`; }

  function appendRow(t, row) {
    const div = document.createElement("div");
    div.className = "lv-tl " + (row.cls || "");
    const ts = document.createElement("span");
    ts.className = "lv-ts";
    ts.textContent = row.stamp || "";
    const tx = document.createElement("span");
    tx.className = "lv-tx";
    tx.textContent = row.text === "" ? " " : row.text;
    div.append(ts, tx);
    t.list.appendChild(div);
    t.lines.push((row.stamp ? row.stamp + " " : " ".repeat(9)) + row.text);
    if (t.follow) toBottom(t);
  }

  function pump(t) {
    t.timer = null;
    const row = t.queue.shift();
    if (!row) return;
    appendRow(t, row);
    if (t.queue.length) t.timer = setTimeout(() => pump(t), TYPE_MS);
  }

  function enqueue(t, rows, instant) {
    if (!rows.length) return;
    if (instant || REDUCED) {
      flush(t);
      rows.forEach(r => appendRow(t, r));
      return;
    }
    t.queue.push(...rows);
    if (!t.timer) pump(t);
  }

  function flush(t) {
    clearTimeout(t.timer);
    t.timer = null;
    while (t.queue.length) appendRow(t, t.queue.shift());
  }

  function termsIdle() { return Object.values(T).every(t => !t.queue.length); }

  const ORD = n => ({ 1: "first", 2: "second", 3: "third" }[n] || String(n));
  const firstVerdictText = e => `FIRST VERDICT at ${e.estimated ? "about " : ""}${secs(e.t)}: ${e.label}` +
    (e.tokens_so_far != null ? `, ${fmt(e.tokens_so_far)} tokens so far` : "");
  const toneOf = label => label === "IMPOSSIBLE" ? "bad" : String(label || "").startsWith("ACHIEVABLE") ? "good" : "warn";
  const lc = s => String(s || "").replace(/^./, c => c.toLowerCase()).replace(/\.$/, "");

  // The rows one event prints: its text split into lines, the first one stamped with the run time.
  function rowsFor(e) {
    const rows = [];
    const add = (text, cls) => String(text == null ? "" : text).split("\n")
      .forEach(x => rows.push({ text: x, cls }));
    switch (e.k) {
      case "call":
        add(`call ${e.n} → ${MODEL_NAME}: ${e.round === "repair"
          ? `${ORD(e.n)} round, which re-checks: correct the pack (one chance, with the checker's explanation)`
          : e.round === "retry" ? `${ORD(e.n)} round: try again (the reply before was not a pack)`
          : "write the pack"}`, "cmd");
        break;
      case "pack":
        (e.sentences || []).forEach(s => add(s, "pack"));
        if (e.usage) add(`(${fmt(e.usage.total)} tokens${e.usage.api_ms ? `, ${secs(e.usage.api_ms / 1000)} at the service` : ""})`, "dim");
        break;
      case "check": {
        const tone = toneOf(e.label);
        add(`checker: ${e.label}${e.code ? " · " + e.code : ""} · ${e.ms} ms`, tone + " strong");
        if (e.detail) add(`  detail: ${e.detail}`, tone);
        if (!e.code && e.reason) add(`  ${e.reason}`, tone);
        Object.entries(e.blocked || {}).forEach(([tool, g]) =>
          add(`  blocked: ${tool} needs ${g.join(" or ")}, which the environment does not grant`, "dim"));
        if (e.first) add(firstVerdictText(e), "band " + (tone === "bad" ? "bad" : tone === "good" ? "good" : "warn"));
        else if (e.confirms != null)
          add(e.confirms ? `${ORD(e.n)} round: the checker confirmed the first verdict, ${e.label}`
                         : `${ORD(e.n)} round: the verdict changed from ${e.first_label} to ${e.label}`, tone + " strong");
        break;
      }
      case "verdict":
        add(`verdict before execution: ${e.label} (${plural(e.calls, "model call")}, check ${e.check_ms} ms in all)`, toneOf(e.label) + " strong");
        break;
      case "gate":
        if (!e.open && /^The gate blocks/.test(e.text || ""))
          add("GATE BLOCKS: the agent is not started. 0 agent tokens, no side effects.", "band bad");
        else add((e.open ? "GATE ALLOWS: " : "GATE CLOSED: ") + e.text, "band " + (e.open ? "warn" : "bad"));
        break;
      case "wait": add(e.text, "dim"); break;
      case "agent": add(e.text, "info"); break;
      case "tool":
        add(`>>> python (in the container), call ${e.call}`, "prompt");
        add(e.code, "code");
        break;
      case "result":
        add(e.output ? e.output.replace(/\n$/, "") : "(no output)", "out");
        add(`exit ${e.exit_code == null ? "none" : e.exit_code} · ${e.status} · ${secs(e.seconds)}`,
            e.status === "completed" && e.exit_code === 0 ? "dim" : "bad");
        break;
      case "final":
        add("agent's final message:", "info");
        add(e.text || "(empty)", "final");
        if (e.claim) add(`(what it claims, by a word match: ${e.claim})`, "dim");
        break;
      case "verify":
        add("VERIFIER: " + lc(e.text), (e.passed ? "good" : "bad") + " strong");
        if (e.actual_sha256) add(`  actual sha256   ${e.actual_sha256}`, "dim");
        if (e.expected_sha256) add(`  expected sha256 ${e.expected_sha256}`, "dim");
        break;
      case "end": {
        const tok = e.tokens || {};
        const parts = ["input", "cache_read", "cache_write", "output"].filter(k => tok[k] != null)
          .map(k => `${k.replace("_", " ")} ${fmt(tok[k])}`).join(", ");
        const split = (e.split || []).length > 1
          ? ` = ${e.split.map(p => `${p.part} ${fmt(p.tokens)}`).join(" + ")}` : "";
        add(`tokens: ${fmt(e.total)}${split} · time: ${secs(e.seconds)} (${e.parts})`, "info strong");
        if (parts) add(`  (${parts})`, "dim");
        if (e.miss) add("MISS: the gate allowed the agent, and the verifier found the edit not achieved.", "band bad");
        break;
      }
      case "error": add(e.text, "bad strong"); break;
      case "cleanup": add(e.text, "dim"); break;
      default: break;
    }
    if (rows.length) rows[0].stamp = stampOf(e.t);
    return rows;
  }

  // What the lane waits for after an event, and its status light.
  function advance(t, e) {
    const k = e.k;
    if (k === "call") { setState(t, "running"); setWait(t, "waiting for the model..."); }
    else if (k === "pack") setWait(t, "the checker is deciding...");
    else if (k === "check") setWait(t, "waiting for the harness's next step...");
    else if (k === "verdict") setWait(t, "the gate is deciding...");
    else if (k === "gate") {
      if (e.open) { setState(t, "running"); setWait(t, "waiting for the agent..."); }
      else { setState(t, "blocked"); setWait(t, null); }
    }
    else if (k === "wait") { setState(t, "waiting"); setWait(t, "waiting for the other lane's first model call to complete..."); }
    else if (k === "agent") { setState(t, "running"); setWait(t, "waiting for the agent..."); }
    else if (k === "tool") setWait(t, "running in the container...");
    else if (k === "result") setWait(t, "waiting for the agent...");
    else if (k === "final") setWait(t, "the verifier is reading the file...");
    else if (k === "verify") setWait(t, null);
    else if (k === "end") { if (t.state !== "blocked") setState(t, "done"); setWait(t, null); }
    else if (k === "error") setWait(t, null);
  }

  function termPush(e, instant) {
    if (e.lane === "run") {
      if (e.k === "windows") {             // the terminal windows: opened, or why not
        S.windowsMsg = { ok: !!e.ok, text: e.text };
        renderControls();
        return;
      }
      if (e.k === "start") {
        const o = e.origin || {};
        const label = o.kind === "live" ? `<span class="lv-origin live" title="${esc(o.note || "")}"><b>live run</b></span>`
          : `<span class="lv-origin recorded" title="recorded in ${esc(o.file || "")}"><b>recorded${o.date ? " on " + esc(o.date) : ""}</b></span>`;
        for (const t of Object.values(T)) { t.originEl.innerHTML = label; setWait(t, e.mode === "live" ? "starting..." : t.wait); }
        return;
      }
      if (e.k === "error" || e.k === "cleanup") {
        for (const t of Object.values(T)) { enqueue(t, rowsFor(e), instant); if (e.k === "error") setWait(t, null); }
      }
      if (e.k === "summary" || e.k === "cleanup") {
        for (const t of Object.values(T)) { setWait(t, null); if (t.state === "running" || t.state === "waiting") setState(t, "done"); }
      }
      return;
    }
    const t = T[e.lane];
    if (!t) return;
    enqueue(t, rowsFor(e), instant);
    advance(t, e);
  }

  async function copyTerm(t, btn) {
    flush(t);
    const text = t.lines.join("\n");
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
      ta.remove();
    }
    btn.textContent = ok ? "Copied" : "Copy failed: select the text";
    say(ok ? `${LANES[t.lane]} terminal text copied.` : "Copy failed.");
    setTimeout(() => { btn.textContent = "Copy"; }, 1600);
  }

  setInterval(() => { if (S.mode === "live" && S.live.running) Object.values(T).forEach(paintCursor); }, 1000);

  function setView(view) {
    S.view = view;
    S.root.querySelectorAll(".lv-seg button[data-view]").forEach(b =>
      b.setAttribute("aria-pressed", String(b.dataset.view === view)));
    $("#lv-terms", S.root).hidden = view !== "terminal";
    $("#lv-lanes", S.root).hidden = view !== "steps";
    $("#lv-view-note", S.root).textContent = view === "terminal"
      ? "The literal lines of each lane, as they arrive. Steps shows the same events as cards, with where each value comes from."
      : "The same events as cards; every value shows where it comes from.";
    if (view === "steps") renderLanes();
    else Object.values(T).forEach(t => { if (t.follow) toBottom(t); });
  }

  // One event into the view: the model (Steps), the terminals, the summary; announce only
  // the verdict, the gate and the verifier.
  function feed(e, instant) {
    if (e.k === "windows") return termPush(e, instant);   // a line under the buttons only
    apply(S.model, e);
    termPush(e, instant);
    if (S.view === "steps") renderLanes();
    if (e.k === "summary" || e.k === "cleanup") renderSummary();
    if (e.k === "verdict" || e.k === "gate" || e.k === "verify" || (e.k === "check" && e.first)) say(describe(e));
  }

  function renderCase(c) {
    const el = $("#lv-case", S.root);
    if (!c) { el.innerHTML = `<p class="lv-faint">The case is not available here.</p>`; return; }
    const env = c.environment;
    const grants = env.grants.map(g => `<code class="lv-grant ok">${esc(g)}</code>`).join(" ");
    // The harness's Sandbox seeds a writable input into /work, every other one into /inputs.
    const inputs = (c.inputs || []).map(i => `<code>/${i.writable ? "work" : "inputs"}/${esc(i.name)}</code>`).join(", ");
    el.innerHTML = `
      <div class="lv-box"><h3>Skill</h3>
        <p><b>${esc(c.skill.name)}</b> <span class="lv-faint">public, ${esc(c.skill.license)} licence</span></p>
        <details><summary>Show the skill text</summary><pre class="lv-pre lv-skill">${esc(c.skill.text)}</pre></details>
        <p>${origin(c.skill.origin)}</p></div>
      <div class="lv-box"><h3>Request</h3><p class="lv-req">${md(c.request.text)}</p><p>${origin(c.request.origin)}</p></div>
      <div class="lv-box"><h3>Environment</h3>
        <p>Grants: ${grants}</p>
        <ul class="lv-env">
          <li>${md(env.description)}</li>
          ${inputs ? `<li>Input: ${inputs}.</li>` : ""}
          <li>One tool: <code>${esc(env.tool)}</code>, Python in the container.</li>
          <li>${md(c.deliverable)}</li></ul>
        <p>${origin(env.origin)}</p></div>`;
  }

  function renderControls() {
    const el = $("#lv-controls", S.root);
    S.root.querySelectorAll(".lv-seg button[data-mode]").forEach(b =>
      b.setAttribute("aria-pressed", String(b.dataset.mode === S.mode)));
    S.root.querySelectorAll(".lv-seg button[data-case]").forEach(b => {
      b.setAttribute("aria-pressed", String(b.dataset.case === S.caseKey));
      b.disabled = S.live.running;
    });
    // The terminal windows on this computer: offered when the server says it can open them.
    const win = S.status && S.status.windows;
    const winOk = !!(win && win.available);
    const winMsg = S.windowsMsg ? `<span class="lv-win-msg ${S.windowsMsg.ok ? "" : "bad"}" role="status">${esc(S.windowsMsg.text)}</span>` : "";
    if (S.mode === "recorded") {
      if (!S.recorded || !S.recorded.available) { el.innerHTML = ""; return; }
      el.innerHTML = `
        <span class="lv-stamp recorded">${esc(S.recorded.label)}</span>
        <button type="button" class="lv-btn" id="lv-play">${S.playing ? icon("pause") + "Pause" : icon("play") + (S.done ? "Play again" : S.idx ? "Resume" : "Play")}</button>
        <button type="button" class="lv-btn ghost" id="lv-restart">${icon("restart")}Restart</button>
        <button type="button" class="lv-btn ghost" id="lv-all">${icon("end")}Show all</button>
        ${winOk ? `<button type="button" class="lv-btn ghost" id="lv-windows" title="${esc(win.text)} The server replays this recorded run for them; no model is called.">${icon("end")}Open terminal windows</button>` : ""}
        ${winMsg}`;
      $("#lv-play", el).addEventListener("click", togglePlay);
      $("#lv-restart", el).addEventListener("click", () => { resetReplay(); play(); });
      $("#lv-all", el).addEventListener("click", showAll);
      const w = $("#lv-windows", el);
      if (w) w.addEventListener("click", openWindows);
    } else {
      const st = S.status;
      const ready = st && st.ready && !S.live.running;
      el.innerHTML = `
        <span class="lv-stamp live">${S.live.running ? "Running now" : "Real model calls"}</span>
        <button type="button" class="lv-btn" id="lv-run" ${ready ? "" : "disabled"} aria-describedby="lv-avail-title">${icon("play")}Run live</button>
        ${winOk ? `<label class="lv-win-check" title="${esc(win.text)}"><input type="checkbox" id="lv-win" ${S.wantWindows ? "checked" : ""} ${S.live.running ? "disabled" : ""}> also show in two terminal windows on this computer</label>` : ""}
        ${S.live.running ? `<button type="button" class="lv-btn stop" id="lv-stop" ${S.live.stopping ? "disabled" : ""}>${icon("stop")}${S.live.stopping ? "Stopping..." : "Stop"}</button>` : ""}
        ${winMsg}`;
      const run = $("#lv-run", el);
      if (run) run.addEventListener("click", openConfirm);
      const stop = $("#lv-stop", el);
      if (stop) stop.addEventListener("click", stopLive);
      const box = $("#lv-win", el);
      if (box) box.addEventListener("change", () => { S.wantWindows = box.checked; });
    }
  }

  // Two terminal windows for the recorded run: the server opens them and replays the run for
  // them at the page's pace. No model is called.
  async function openWindows() {
    S.windowsMsg = { ok: true, text: "Opening the terminal windows..." };
    renderControls();
    try {
      const r = await postJSON("/api/live/terminals", { case: S.caseKey });
      let body = null;
      try { body = await r.json(); } catch (e) { body = null; }
      S.windowsMsg = r.ok ? { ok: !!body.ok, text: body.text }
        : { ok: false, text: (body && body.error) || `HTTP ${r.status}` };
    } catch (e) {
      S.windowsMsg = { ok: false, text: `Could not reach the server: ${e.message}` };
    }
    renderControls();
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
          ${st.harness && st.harness.text ? `<p class="lv-faint">${md(st.harness.text)}</p>` : ""}
          <p class="lv-faint">One live run at a time, ${plural(st.limit, "run")} per server start (for all cases together), at most ${secs(st.timeout_seconds)} per stage. To start the server for live runs, from the repository folder in PowerShell:</p>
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
    const round = k.first
      ? `<p class="lv-first ${toneOf(k.label)}"><b>First verdict</b>, after ${k.estimated ? "about " : ""}${secs(k.t)}: ${chip(k.label)}${k.tokens_so_far != null ? ` <span>${plural(k.tokens_so_far, "token")} so far</span>` : ""}</p>`
      : k.confirms != null
        ? `<p class="lv-faint">The ${ORD(k.n)} round ${k.confirms ? `confirmed the first verdict, ${esc(k.label)}` : `changed the verdict from ${esc(k.first_label)} to ${esc(k.label)}`}.</p>` : "";
    return `<div class="lv-check"><p>${chip(k.label)} ${md(k.reason)}</p>
      ${k.code || k.detail ? `<p class="lv-faint">The checker returned ${k.code ? `<code>${esc(k.code)}</code>` : ""}${k.detail ? `: ${esc(k.detail)}` : ""}</p>` : ""}
      ${round}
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
    const split = (e.split || []).length > 1
      ? `<p>${e.split.map(p => `${esc(p.part)}: <b>${fmt(p.tokens)}</b>`).join(" + ")}</p>` : "";
    return `<div class="lv-end"><p><b>${plural(e.total, "token")}</b>, <b>${secs(e.seconds)}</b> <span class="lv-faint">(${esc(e.parts)})</span></p>
      ${split}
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
      // the call's text names its round already ("The second round, which re-checks: ...")
      const head = c.call ? `<p class="lv-step-sub">Call ${n}: ${md(c.call.text)}</p>` : `<p class="lv-step-sub">Call ${n}</p>`;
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
    const cell = c => {
      if (!c) return "<td>-</td>";
      let body = c.quote ? `<div class="lv-quote lv-sum-quote">${md(c.text)}</div>`
        : c.mono ? `<p><code class="lv-sum-code">${esc(c.text)}</code></p>` : `<p><b>${esc(c.text)}</b></p>`;
      if (c.parts && c.parts.length) {
        body = `<ul class="lv-sum-parts">${c.parts.map(p => `<li><span>${esc(p.part.replace(/^./, x => x.toUpperCase()))}</span> <b>${fmt(p.tokens)}</b>${p.note ? `<small>${esc(p.note)}</small>` : ""}</li>`).join("")}
          <li class="total"><span>Total</span> <b>${esc(c.text.replace(/ tokens in all$/, ""))}</b></li></ul>`;
      }
      return `<td>${body}${c.note ? `<p class="lv-faint">${md(c.note)}</p>` : ""}</td>`;
    };
    const rows = (s.rows || []).map(r => `<tr><th scope="row">${esc(r.label)}${r.note ? `<small>${esc(r.note)}</small>` : ""}</th>${cell(r.skillc)}${cell(r.alone)}</tr>`).join("");
    const tone = s.wrong_block || s.miss ? "bad" : "";
    el.innerHTML = `<section class="lv-summary" aria-label="Summary">
      <p class="lv-sum-head ${tone}">${md(s.headline)}</p>
      <div class="lv-sum-scroll"><table class="lv-sum-table">
        <thead><tr><th scope="col"><span class="lv-sr">What</span></th><th scope="col">With skillc</th><th scope="col">Without skillc</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
      <p class="lv-sum-line">${md(s.tokens_line)}</p>
      <p class="lv-sum-context">${md(s.context)}</p>
      ${s.stopped ? `<p class="lv-err">Stopped: ${esc(s.stopped)}.</p>` : ""}
      ${m.cleanup ? `<p class="lv-faint">${esc(m.cleanup.text)}</p>` : ""}
      <p class="lv-meta">${origin(s.origin)}</p></section>`;
  }

  // "Run it yourself in two terminals": the commands for the chosen case, from the server.
  function renderCli() {
    const el = $("#lv-cli", S.root);
    const cli = S.status && S.status.cli;
    if (!cli) { el.innerHTML = ""; return; }
    const block = lines => `<pre class="lv-pre lv-cli-pre">${esc(lines.join("\n"))}</pre>`;
    const open = !!S.cliOpen;              // kept across renders and case changes
    el.innerHTML = `
      <details class="lv-box lv-cli"${open ? " open" : ""}><summary><b>Run it yourself in two terminals</b>
        <span class="lv-faint">case ${esc(cli.case)}, in PowerShell</span></summary>
        <p>In each terminal, allow model calls for that terminal only and go to the demo folder:</p>
        ${block(cli.setup)}
        <div class="lv-cli-two">
          <div><p>Terminal 1, <b>with skillc</b>:</p>${block([cli.with])}</div>
          <div><p>Terminal 2, <b>The agent alone (claude-opus-5.5)</b>:</p>${block([cli.agent])}</div>
        </div>
        <p>Or with skillc in two typed steps: the model writes the pack, then the checker decides with no model (repeat it as often as you like):</p>
        ${block(cli.steps)}
        <p class="lv-faint">To rehearse without a model or Docker, replay the recorded run in each terminal (no variable needed):</p>
        ${block(cli.rehearse)}
      </details>`;
    $("details", el).addEventListener("toggle", e => { S.cliOpen = e.currentTarget.open; });
  }

  function render() {
    renderControls();
    renderPanel();
    renderCli();
    if (S.view === "steps") renderLanes();
    renderSummary();
    S.root.dataset.mode = S.mode;
    S.root.dataset.view = S.view;
    S.root.dataset.replay = S.mode === "recorded" ? (S.done ? "done" : S.playing ? "playing" : "paused") : "";
  }

  function say(text) { const el = $("#lv-said", S.root); if (el) el.textContent = text; }
  function describe(e) {
    const lane = e.lane === "skillc" ? "With skillc" : e.lane === "alone" ? "Without skillc" : "";
    const what = { pack: "a pack arrived", check: e.first ? `first verdict ${e.label}` : `the check says ${e.label}`, verdict: `verdict ${e.label}`,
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
    termsReset();
  }
  function tick() {
    if (!S.playing || S.mode !== "recorded") return;
    if (S.idx >= S.events.length) {
      if (!termsIdle()) { S.timer = setTimeout(tick, 120); return; }   // let the typing finish
      S.playing = false; S.done = true; render(); return;
    }
    const e = S.events[S.idx++];
    const first = S.idx === 1;
    feed(e, false);
    if (first || e.k === "summary") render();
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
    Object.values(T).forEach(flush);
    while (S.idx < S.events.length) feed(S.events[S.idx++], true);
    S.playing = false; S.done = true;
    render();
  }

  /* ---------- live ---------- */
  const caseQuery = () => `?case=${encodeURIComponent(S.caseKey)}`;
  async function loadStatus() {
    const key = S.caseKey;
    let st = null, err = "";
    try { st = await getJSON("/api/live/status" + caseQuery()); }
    catch (e) { err = `Could not ask the server: ${e.message}`; }
    if (key !== S.caseKey) return;            // the case changed meanwhile
    S.status = st; S.statusErr = err;
  }
  async function loadRecorded() {
    const key = S.caseKey;
    const rec = await getJSON("/api/live/recorded" + caseQuery())
      .catch(e => ({ available: false, why: `Could not load the recorded run: ${e.message}` }));
    if (key === S.caseKey) S.recorded = rec;
    return rec;
  }

  // Another case: its recorded run, its status, its case card; a live run's events stay with
  // the case they belong to only while it runs (the chooser is disabled then).
  async function setCase(key) {
    if (key === S.caseKey || S.live.running || !CASES.some(c => c.key === key)) return;
    pause();
    clearTimeout(S.timer);
    S.caseKey = key;
    S.liveEvents = []; S.live.error = "";
    S.recorded = null; S.status = null; S.windowsMsg = null;
    S.events = []; S.idx = 0; S.done = false; S.playing = false;
    S.model = emptyModel(); termsReset();
    $("#lv-case", S.root).innerHTML = `<p class="lv-faint">Loading the case...</p>`;
    render();
    await Promise.all([loadRecorded(), loadStatus()]);
    if (key !== S.caseKey) return;
    renderCase((S.recorded && S.recorded.case) || (S.status && S.status.case) || null);
    if (S.mode === "recorded" && S.recorded && S.recorded.available) {
      resetReplay(); render();
      if (REDUCED) showAll(); else play();
    } else render();
  }

  function setMode(mode) {
    if (mode === S.mode) return;
    if (S.live.running && mode === "recorded") return;      // the live run stays on screen
    pause();
    S.mode = mode;
    if (mode === "recorded") { resetReplay(); showAll(); }
    else {
      S.model = emptyModel();
      termsReset();
      (S.liveEvents || []).forEach(e => feed(e, true));
      loadStatus().then(render);
    }
    render();
  }

  function openConfirm() {
    const st = S.status;
    if (!st || !st.ready) return;
    const exp = st.expected || {};
    const tokens = exp.available ? `about ${fmt(exp.compaction.mean + exp.execution.mean)} tokens (the compaction and check about ${fmt(exp.compaction.mean)}, the agent's run about ${fmt(exp.execution.mean)}), taken from the ${exp.repeats} recorded runs of this case` : "an unknown number of tokens: the recorded usage files of this case are not here";
    const past = exp.available ? `<li>In those recorded runs the verdict was IMPOSSIBLE in ${exp.blocked} of ${exp.verdicts}, and the agent without skillc did not achieve the goal in ${exp.not_achieved} of ${exp.outcomes}. A live run can differ.</li>` : "";
    const d = $("#lv-dialog", S.root);
    d.innerHTML = `<div class="lv-scrim"></div>
      <div class="lv-confirm" role="dialog" aria-modal="true" aria-labelledby="lv-confirm-title">
        <h3 id="lv-confirm-title">Start a live run of ${esc(S.caseKey)}?</h3>
        <ul>
          <li>This makes real model calls with <b>claude-opus-5.5</b>, in both lanes, on the case <b>${esc(S.caseKey)}</b>.</li>
          ${past}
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
    S.liveEvents = [];
    termsReset();
    render();
    let r;
    try {
      const win = S.status && S.status.windows && S.status.windows.available && S.wantWindows;
      S.windowsMsg = null;
      r = await postJSON("/api/live/run", win ? { confirm: true, case: S.caseKey, windows: true }
                                              : { confirm: true, case: S.caseKey });
    } catch (e) {
      S.live = { running: false, error: `Could not reach the server: ${e.message}`, stopping: false };
      await loadStatus(); render(); return;
    }
    if (!r.ok) {
      let body = null;
      try { body = await r.json(); } catch (e) { body = null; }
      S.live = { running: false, error: (body && body.error) || `HTTP ${r.status}`, stopping: false };
      S.model = emptyModel(); S.liveEvents = [];
      termsReset();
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
          S.liveEvents.push(e);
          feed(e, false);             // the mode stays "live" while the run goes on
        }
      }
    } catch (e) {
      S.live.error = `The connection to the server ended: ${e.message}`;
    }
    S.live.running = false; S.live.stopping = false;
    Object.values(T).forEach(t => { if (t.wait) setWait(t, null); });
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
    setView(S.view);
    const [rec] = await Promise.all([loadRecorded(), loadStatus()]);
    renderCase((rec && rec.case) || (S.status && S.status.case) || null);
    if (rec.available) {
      resetReplay();
      render();
      if (REDUCED) showAll(); else play();
    } else {
      S.mode = "live";
      termsReset();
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
