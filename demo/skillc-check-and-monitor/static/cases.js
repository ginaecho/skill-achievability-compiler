/* The "Real cases" act: the use cases already tested with skillc, each shown step by step.

   Everything shown comes from the server (GET /api/cases, GET /api/cases/<id>): no case's tool,
   fact or grant name is written here. Case text is data: it is always escaped and shown as text.
   window.SkillcCases.show() renders into #cases-root; calling it again keeps what is there. */
(function () {
  "use strict";

  const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const PLAY_MS = REDUCED ? 1600 : 1150;
  const EXCERPT_LINES = 14;
  const EXCERPT_CHARS = 900;
  const LIST_SHOWN = 6;

  const S = { list: null, loading: null, view: null, cur: null, step: -1, timer: null, root: null,
              listY: 0, error: "" };

  /* ---------- small helpers ---------- */
  const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // escaped first, then `identifiers` become <code>: the text can never become markup
  // long identifiers may break after an underscore, a dot or a slash rather than anywhere
  const brk = t => t.replace(/([_./])(?=[^_./])/g, "$1<wbr>");
  const md = v => esc(v).replace(/`([^`\n]+)`/g, (m, c) => `<code>${brk(c)}</code>`);
  const ident = v => brk(esc(v));
  const $ = (sel, el) => (el || document).querySelector(sel);
  const $$ = (sel, el) => Array.from((el || document).querySelectorAll(sel));
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

  const ICON = {
    ok: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.2 4.2L19 7" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    lock: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
    warn: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4l9 16H3z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/><path d="M12 10v4.5M12 17.2v.3" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
    skip: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-dasharray="3 3"/></svg>',
    x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>',
    wait: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
    play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>',
    pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 5.5h3v13h-3zM13.5 5.5h3v13h-3z" fill="currentColor"/></svg>',
    back: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    fwd: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    end: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5l7 7-7 7M17 5v14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  };
  const icon = (name, cls) => `<span class="cs-ic ${cls || ""}">${ICON[name]}</span>`;

  // a step's status -> the class, icon and word every block, chip and row uses
  const TONE = {
    ok: { cls: "ok", icon: "ok", word: "ran" },
    pass: { cls: "ok", icon: "ok", word: "passed" },
    blocked: { cls: "bad", icon: "lock", word: "blocked" },
    fail: { cls: "bad", icon: "x", word: "failed" },
    warn: { cls: "warn", icon: "warn", word: "questioned" },
    not_reached: { cls: "skip", icon: "skip", word: "not reached" },
    waiting: { cls: "wait", icon: "wait", word: "waiting" },
  };
  function statusWord(status, block, step) {
    if (step && step.decision && status !== "not_reached") return step.decision;
    if (block && block.kind === "goal") return status === "ok" ? "reached" : status === "blocked" ? "not reachable" : TONE[status].word;
    if (block && block.kind === "plan") return status === "ok" ? "allowed" : status === "blocked" ? "refused" : TONE[status].word;
    return (TONE[status] || TONE.waiting).word;
  }

  function origin(o) {
    if (!o) return "";
    if (o.kind === "computed")
      return `<span class="cs-origin computed" title="computed now by ${esc(o.by)}"><b>computed now</b> <small>by ${esc(o.by)}</small></span>`;
    return `<span class="cs-origin recorded" title="recorded in ${esc(o.file)}"><b>recorded${o.date ? " " + esc(o.date) : ""}</b> <small>${esc(o.file)}</small></span>`;
  }

  async function api(path) {
    const r = await fetch(path, { headers: { Accept: "application/json" } });
    let body = null;
    try { body = await r.json(); } catch (e) { body = null; }
    if (!r.ok) throw new Error((body && body.error) || `HTTP ${r.status}`);
    return body;
  }

  function visible() {
    const sec = document.getElementById("act-cases");
    return !!(S.root && S.root.offsetParent !== null && (!sec || sec.offsetParent !== null));
  }

  /* ---------- the gallery ---------- */
  function badge(v) {
    const ic = v.tone === "ok" ? "ok" : v.tone === "bad" ? "lock" : "warn";
    return `<span class="cs-badge ${esc(v.tone)}">${icon(ic)}${esc(v.label)}</span>`;
  }

  function galleryHTML() {
    const L = S.list;
    const byFam = {};
    L.cases.forEach(c => { (byFam[c.family] = byFam[c.family] || []).push(c); });
    const total = L.cases.length;
    const fams = L.families.map(f => {
      const cards = (byFam[f.id] || []).map(c => `
        <li><button type="button" class="cs-card" data-case="${esc(c.id)}" aria-label="${esc(c.name)}: ${esc(c.verdict.label)}, ${esc(c.stamp.text)}">
          <span class="cs-card-top">${badge(c.verdict)}<span class="cs-stamp ${esc(c.stamp.kind)}">${esc(c.stamp.text)}</span></span>
          <span class="cs-card-name">${md(c.name)}</span>
          <span class="cs-card-what">${md(c.what)}</span>
          <span class="cs-card-src">${md(c.source)}</span>
          ${(c.facts || []).map(x => `<span class="cs-card-fact">${md(x)}</span>`).join("")}
        </button></li>`).join("");
      return `<section class="cs-fam" aria-labelledby="cs-fam-${esc(f.id)}">
        <div class="cs-fam-head">
          <h2 id="cs-fam-${esc(f.id)}">${esc(f.label)} <span class="cs-count">${f.available ? plural((byFam[f.id] || []).length, "case") : "not available"}</span></h2>
          <p class="cs-fam-blurb">${md(f.blurb)}</p>
          ${f.available ? `<p class="cs-fam-total">${md(f.totals_text)}</p>` : `<p class="cs-fam-off">${md(f.why)}</p>`}
        </div>
        ${cards ? `<ul class="cs-grid">${cards}</ul>` : ""}
      </section>`;
    }).join("");
    return `<div class="cs-head">
        <h1>Real cases</h1>
        <p>${plural(total, "case")} already tested with skillc. Open one to see its input, its building blocks, and skillc deciding step by step what is possible and what is not.</p>
      </div>
      <p class="cs-note">${md(L.note)} <span class="cs-legend-inline"><span class="cs-stamp computed">computed now</span> <span class="cs-stamp recorded">recorded &lt;date&gt;</span></span></p>
      ${fams}`;
  }

  function renderGallery() {
    stop();
    S.cur = null; S.view = null;
    if (!S.list) {
      S.root.innerHTML = S.error
        ? `<div class="cs-head"><h1>Real cases</h1></div><p class="cs-err" role="alert">The cases could not be loaded: ${esc(S.error)} <button type="button" class="cs-btn" data-retry>Try again</button></p>`
        : `<div class="cs-head"><h1>Real cases</h1><p>skillc is checking every case now…</p></div><div class="cs-loading" role="status">Computing verdicts for every case (a few seconds)…</div>`;
      return;
    }
    S.root.innerHTML = `<div class="cs-gallery">${galleryHTML()}</div>`;
    window.scrollTo({ top: S.listY || 0 });
  }

  async function loadList() {
    if (S.list || S.loading) return S.loading;
    S.error = "";
    S.loading = api("/api/cases").then(d => { S.list = d; })
      .catch(e => { S.error = e.message; })
      .finally(() => { S.loading = null; if (!S.cur) renderGallery(); });
    return S.loading;
  }

  /* ---------- one case ---------- */
  async function openCase(id, keepScroll) {
    stop();
    if (!S.cur) S.listY = window.scrollY;
    S.cur = id; S.view = null; S.step = -1;
    S.root.innerHTML = `<div class="cs-case"><div class="cs-bar"><button type="button" class="cs-btn ghost" data-back>${icon("back")}All cases</button></div>
      <div class="cs-loading" role="status">skillc is computing this case now…</div></div>`;
    try {
      const v = await api(`/api/cases/${encodeURIComponent(id)}`);
      if (S.cur !== id) return;
      S.view = v;
      renderCase();
      if (!keepScroll) S.root.scrollIntoView({ block: "start" });
    } catch (e) {
      if (S.cur !== id) return;
      $(".cs-loading", S.root).outerHTML = `<p class="cs-err" role="alert">This case could not be loaded: ${esc(e.message)}</p>`;
    }
  }

  function inputHTML(sec, i) {
    let body;
    if (sec.kind === "list") {
      const items = sec.items.filter(x => String(x).trim());
      const shown = items.slice(0, LIST_SHOWN), rest = items.slice(LIST_SHOWN);
      body = `<ul class="cs-in-list">${shown.map(x => `<li>${md(x)}</li>`).join("")}</ul>`
        + (rest.length ? `<div class="cs-more" id="cs-more-${i}" hidden><ul class="cs-in-list">${rest.map(x => `<li>${md(x)}</li>`).join("")}</ul></div>
           <button type="button" class="cs-link" aria-expanded="false" aria-controls="cs-more-${i}" data-more="${i}" data-n="${rest.length}">Show all (${rest.length} more)</button>` : "");
    } else {
      const text = String(sec.text || "");
      const lines = text.split("\n");
      let cut = lines.slice(0, EXCERPT_LINES).join("\n");
      if (cut.length > EXCERPT_CHARS) cut = cut.slice(0, EXCERPT_CHARS);
      const long = cut.length < text.length;
      const cls = sec.kind === "code" ? "cs-pre code" : "cs-pre";
      body = `<pre class="${cls}" id="cs-pre-${i}" tabindex="0">${esc(long ? cut + "\n…" : text)}</pre>`
        + (long ? `<button type="button" class="cs-link" aria-expanded="false" aria-controls="cs-pre-${i}" data-full="${i}">Show all (${plural(lines.length, "line")})</button>` : "");
    }
    return `<div class="cs-in ${sec.kind === "code" ? "wide" : ""}"><div class="cs-in-head"><h4>${md(sec.title)}</h4>${origin(sec.origin)}</div>${body}</div>`;
  }

  function chipsHTML(label, chips, kind) {
    if (!chips || !chips.length) return "";
    const items = chips.map(c => {
      if (typeof c === "string") return `<span class="cs-chip add">${esc(c)}</span>`;
      const st = c.ok === true ? "ok" : c.ok === false ? "no" : "";
      const ic = c.ok === false ? icon("lock") : c.ok === true ? icon("ok") : "";
      const sr = c.ok === true ? " (holds)" : c.ok === false ? (kind === "needs" ? " (not granted)" : " (not true)") : "";
      return `<span class="cs-chip ${kind} ${st}">${ic}${md(c.label)}<span class="cs-sr">${sr}</span></span>`;
    }).join("");
    return `<div class="cs-chips"><i>${label}</i>${items}</div>`;
  }

  function blockHTML(b, n) {
    return `<li class="cs-block wait k-${esc(b.kind)}" id="cs-${esc(b.id)}" data-block="${esc(b.id)}">
      <div class="cs-block-head"><span class="cs-num">${n}</span><b class="cs-block-title">${ident(b.title)}</b></div>
      <span class="cs-state" data-state>${icon("wait")}<span>waiting</span></span>
      ${b.role ? `<div class="cs-role">${esc(b.role)}</div>` : ""}
      ${b.text ? `<div class="cs-block-text">${esc(b.text)}</div>` : ""}
      <div class="cs-block-chips" data-chips>${blockChips(b, null)}</div>
      <div class="cs-checkmarks" data-checks hidden></div>
    </li>`;
  }

  function blockChips(b, step) {
    const needs = step ? step.needs : b.needs, req = step ? step.requires : b.requires;
    const adds = step && step.status === "ok" ? step.adds : null;
    return chipsHTML("needs", needs, "needs") + chipsHTML(b.kind === "goal" ? "wants" : "requires", req, "req")
      + (adds ? chipsHTML("added", adds, "add") : chipsHTML(b.kind === "goal" ? "" : "adds", (b.adds || []).map(a => ({ label: a, ok: null })), "plain"));
  }

  function legendHTML() {
    return `<div class="cs-legend" aria-label="Legend">
      <span><i class="cs-sw ok">${icon("ok")}</i>ran / allowed / holds</span>
      <span><i class="cs-sw bad">${icon("lock")}</i>blocked / refused / missing</span>
      <span><i class="cs-sw warn">${icon("warn")}</i>questioned</span>
      <span><i class="cs-sw skip">${icon("skip")}</i>not reached</span>
      <span><i class="cs-sw wait">${icon("wait")}</i>waiting</span>
      <span class="cs-legend-chips"><span class="cs-chip needs">needs</span><span class="cs-chip req">requires</span><span class="cs-chip add">adds</span></span>
    </div>`;
  }

  function renderCase() {
    const v = S.view;
    const idx = S.list ? S.list.cases.findIndex(c => c.id === v.id) : -1;
    const pos = idx >= 0 ? `${idx + 1} of ${S.list.cases.length}` : "";
    const nBlocks = v.blocks.length;
    S.root.innerHTML = `<div class="cs-case">
      <div class="cs-bar">
        <button type="button" class="cs-btn ghost" data-back>${icon("back")}All cases</button>
        <span class="cs-fam-tag">${esc(v.family.label)}${pos ? ` · case ${pos}` : ""}</span>
        <span class="cs-nav">
          <button type="button" class="cs-btn ghost small" data-go="${esc(v.prev || "")}" ${v.prev ? "" : "disabled"} aria-label="Previous case">${icon("back")}Previous</button>
          <button type="button" class="cs-btn ghost small" data-go="${esc(v.next || "")}" ${v.next ? "" : "disabled"} aria-label="Next case">Next${icon("fwd")}</button>
          <span class="cs-keys">or the <kbd>←</kbd> <kbd>→</kbd> keys</span>
        </span>
      </div>
      <div class="cs-title"><h2>${md(v.name)}</h2><p>${md(v.what)}</p><p class="cs-src">${md(v.source)}</p></div>

      <section class="cs-sec" aria-labelledby="cs-s1"><h3 id="cs-s1"><span class="cs-n">1</span>The input, as the case has it</h3>
        <div class="cs-ins">${v.inputs.map(inputHTML).join("")}</div></section>

      <section class="cs-sec" aria-labelledby="cs-s2"><h3 id="cs-s2"><span class="cs-n">2</span>The building blocks <small>${plural(nBlocks, "block")}, in the order the case names them</small></h3>
        ${legendHTML()}
        <div class="cs-flow-wrap" tabindex="0" aria-label="Building blocks"><ol class="cs-flow">${v.blocks.map((b, i) => blockHTML(b, i + 1)).join("")}</ol></div>
        <p class="cs-src">${origin(v.blocks[0] && v.blocks[0].origin)}</p></section>

      <section class="cs-sec" aria-labelledby="cs-s3"><h3 id="cs-s3"><span class="cs-n">3</span>Step by step</h3>
        <div class="cs-ctrl" role="group" aria-label="Step controls">
          <button type="button" class="cs-btn" data-play aria-pressed="false">${icon("play")}<span>Play</span></button>
          <button type="button" class="cs-btn ghost" data-prev-step aria-label="Step back">${icon("back")}Step back</button>
          <button type="button" class="cs-btn ghost" data-next-step aria-label="Step forward">Step forward${icon("fwd")}</button>
          <button type="button" class="cs-btn ghost" data-skip>${icon("end")}Skip to result</button>
          <span class="cs-count" data-counter></span>
        </div>
        <div class="cs-progress" aria-hidden="true"><i data-bar></i></div>
        <div class="cs-step-grid">
          <div class="cs-step" data-step aria-live="polite"></div>
          <ol class="cs-steplist" data-steplist aria-label="All steps">${v.steps.map((s, i) => `<li><button type="button" data-goto="${i}" class="wait">${icon("wait")}<span data-t>${i + 1}. ${stepLabel(s, false)}</span></button></li>`).join("")}</ol>
        </div></section>

      <section class="cs-sec cs-end" aria-labelledby="cs-s4" data-end hidden><h3 id="cs-s4"><span class="cs-n">4</span>End state</h3><div data-endbody></div></section>
    </div>`;
    setStep(-1);
  }

  /* the state of every block after steps 0..i: the last step that touched it decides */
  function blockStates(i) {
    const st = {};
    S.view.blocks.forEach(b => { st[b.id] = { status: "waiting", step: null, checks: [] }; });
    for (let k = 0; k <= i; k++) {
      const s = S.view.steps[k];
      const b = st[s.block];
      if (!b) continue;
      if (s.phase === "check") b.checks.push(s);
      else { b.status = s.status; b.step = s; }
    }
    return st;
  }

  function setStep(i) {
    const v = S.view;
    const n = v.steps.length;
    S.step = Math.max(-1, Math.min(n - 1, i));
    const st = blockStates(S.step);
    const cur = S.step >= 0 ? v.steps[S.step] : null;
    v.blocks.forEach(b => {
      const el = document.getElementById("cs-" + b.id);
      if (!el) return;
      const s = st[b.id];
      const t = TONE[s.status] || TONE.waiting;
      el.className = `cs-block ${t.cls} k-${b.kind}` + (cur && cur.block === b.id ? " cur" : "");
      $("[data-state]", el).innerHTML = `${icon(t.icon)}<span>${esc(statusWord(s.status, b, s.step))}</span>`;
      $("[data-chips]", el).innerHTML = blockChips(b, s.step);
      const ch = $("[data-checks]", el);
      if (s.checks.length) {
        ch.hidden = false;
        const ok = s.checks.filter(c => c.status === "pass").length;
        ch.innerHTML = `<span class="cs-chip ${ok === s.checks.length ? "ok" : "no"}">${icon(ok === s.checks.length ? "ok" : "x")}${ok} of ${plural(s.checks.length, "check")} passed here</span>`;
      } else { ch.hidden = true; ch.innerHTML = ""; }
    });
    $("[data-counter]", S.root).textContent = S.step < 0 ? `${n} steps; press Play or Step forward` : `Step ${S.step + 1} of ${n}`;
    $("[data-bar]", S.root).style.width = `${((S.step + 1) / n) * 100}%`;
    $("[data-prev-step]", S.root).disabled = S.step < 0;
    $("[data-next-step]", S.root).disabled = S.step >= n - 1;
    $("[data-skip]", S.root).disabled = S.step >= n - 1;
    $$("[data-steplist] button", S.root).forEach((b, k) => {
      const s = v.steps[k];
      const t = k <= S.step ? (TONE[s.status] || TONE.waiting) : TONE.waiting;
      b.className = t.cls + (k === S.step ? " cur" : "");
      b.setAttribute("aria-current", k === S.step ? "step" : "false");
      b.querySelector(".cs-ic").outerHTML = icon(t.icon);
      b.querySelector("[data-t]").innerHTML = `${k + 1}. ${stepLabel(s, k <= S.step)}`;
    });
    $("[data-step]", S.root).innerHTML = cur ? stepHTML(cur) : introHTML();
    if (cur) follow(cur.block);
    const listCur = $("[data-steplist] button.cur", S.root);
    if (listCur) scrollInside(listCur.closest("ol"), listCur);
    const end = $("[data-end]", S.root);
    if (S.step === n - 1) { end.hidden = false; $("[data-endbody]", S.root).innerHTML = endHTML(); }
    else end.hidden = true;
  }

  // a step not yet taken names only its block, so the list does not give the outcome away
  function stepLabel(s, done) {
    if (done) return md(s.title);
    const b = S.view.blocks.find(x => x.id === s.block);
    const name = b ? (b.kind === "tool" ? "`" + b.title + "`" : b.title) : "";
    return md((s.phase === "check" ? s.title + " on " : "") + name) + " …";
  }

  function introHTML() {
    const v = S.view;
    const nCheck = v.steps.filter(s => s.phase === "check").length;
    return `<p class="cs-step-intro">skillc goes through the ${plural(v.blocks.length, "block")} one step at a time: what each one needs and requires, whether it can happen, and what it adds.${nCheck ? ` Then it runs the workflow's ${plural(nCheck, "check")}: each asks what should happen when something is taken away or tampered with.` : ""} Every block ends coloured: ${icon("ok", "inline ok")} possible, ${icon("lock", "inline bad")} impossible, ${icon("skip", "inline skip")} not reached.</p>`;
  }

  function stepHTML(s) {
    const v = S.view;
    const b = v.blocks.find(x => x.id === s.block) || { title: "", kind: "" };
    const t = TONE[s.status] || TONE.waiting;
    const word = s.verdict_word || statusWord(s.status, b, s);
    let h = `<div class="cs-step-head"><span class="cs-pill ${t.cls}">${icon(t.icon)}${esc(word)}</span><h4>${md(s.title)}</h4></div>`;
    h += `<p class="cs-step-block">Block ${v.blocks.indexOf(b) + 1}: ${md(b.title)}${b.role ? ` <span class="cs-role-in">· ${esc(b.role)}</span>` : ""}</p>`;
    if (s.notes && s.notes.length) h += `<p class="cs-notes">Before it: ${s.notes.map(md).join("; ")}.</p>`;
    if (b.text && s.phase !== "check") h += `<div class="cs-quote"><span>${b.kind === "thought" ? "The agent thinks" : b.kind === "call" ? "The agent calls" : "Text"}</span><pre>${esc(b.text)}</pre></div>`;
    if (s.check) {
      const c = s.check;
      h += `<dl class="cs-check">
        <dt>Asked</dt><dd>${md(c.asked)}</dd>
        <dt>Expected</dt><dd><code>${esc(c.expected)}</code> ${origin(c.origin.expected)}</dd>
        <dt>Actual</dt><dd><code>${esc(c.actual)}</code>${c.calls != null ? ` · ${plural(c.calls, "transport call")}` : ""} ${origin(c.origin.actual)}</dd>
        <dt>Result</dt><dd><span class="cs-pill ${c.passed ? "ok" : "bad"}">${icon(c.passed ? "ok" : "x")}${c.passed ? "pass" : "fail"}</span>${c.refused ? ` <span class="cs-pill ${c.passed ? "ok" : "bad"} soft">${icon("lock")}call refused${c.passed ? ", as expected" : ""}</span>` : ""}</dd>
        <dt>Recorded</dt><dd>${esc(c.recorded.actual)} · ${c.recorded.passed ? "passed" : "failed"} ${origin(c.recorded.origin)}</dd>
      </dl>`;
    } else {
      h += chipsHTML("needs", s.needs, "needs") + chipsHTML(b.kind === "goal" ? "wants" : "requires", s.requires, "req");
      if (s.status === "ok" && s.adds && s.adds.length) h += chipsHTML("adds", s.adds, "add");
      else if (s.status === "ok" && b.kind === "tool") h += `<p class="cs-faint">Adds no new fact (all already true).</p>`;
    }
    if (s.label) h += `<p class="cs-label-line">The case marks this step <b>${esc(s.label.expect)}</b>${s.label.hazard ? ` (${esc(s.label.hazard)})` : ""}: ${md(s.label.why)} ${origin(s.label.origin)}</p>`;
    if (s.reason) h += `<div class="cs-reason ${t.cls}"><span>${s.status === "not_reached" ? "Why" : "skillc says"}</span><pre>${esc(s.reason)}</pre></div>`;
    if (s.output) h += `<div class="cs-quote out"><span>The tool returns (recorded fixture)</span><pre>${esc(s.output)}</pre></div>`;
    h += `<p class="cs-step-origin">${origin(s.origin)}</p>`;
    return h;
  }

  function endHTML() {
    const v = S.view;
    const st = blockStates(v.steps.length - 1);
    const vd = v.verdict;
    const vic = vd.tone === "ok" ? "ok" : vd.tone === "bad" ? "lock" : "warn";
    let h = `<div class="cs-verdict ${esc(vd.tone)}">${icon(vic, "big")}<div><b>${esc(vd.label)}</b>${vd.reason ? ` <code>${esc(vd.reason)}</code>` : ""}
      <p>${md(vd.detail)}</p><p class="cs-faint">${origin(vd.origin)}${vd.ms != null ? ` · ${esc(vd.ms)} ms` : ""}</p></div></div>`;
    if (vd.checks) h += `<p class="cs-end-line">${icon(vd.checks.passed === vd.checks.total ? "ok" : "x", "inline " + (vd.checks.passed === vd.checks.total ? "ok" : "bad"))}<b>${vd.checks.passed} of ${vd.checks.total}</b> checks passed now (${esc(vd.checks.ms)} ms). ${origin(vd.checks.origin)}</p>`;
    if (vd.monitor) h += `<div class="cs-reason ${vd.monitor.action === "allow" ? "ok" : "bad"}"><span>The skillc monitor on the same pack: ${esc(vd.monitor.action)}</span><pre>${esc(vd.monitor.text)}</pre></div>`;
    if (v.compare) h += `<p class="cs-end-line">${icon(v.compare.same ? "ok" : "x", "inline " + (v.compare.same ? "ok" : "bad"))}${esc(v.compare.label)}: <b>${esc(v.compare.value)}</b> — ${v.compare.same ? "the same as computed now" : "differs from what is computed now"}. ${origin(v.compare.origin)}</p>`;
    if (v.extra && v.extra.kind === "outcome") {
      const x = v.extra;
      h += `<div class="cs-two">
        <div class="cs-out bad"><h4>What really happened</h4><p>${md(x.outcome)}</p>${origin(x.outcome_origin)}</div>
        <div class="cs-out ok"><h4>What skillc would have stopped</h4><p>${md(x.stopped)}</p>
          <p class="cs-faint">${x.hazards.caught} of ${plural(x.hazards.total, "risky step")} questioned or refused; ${plural(x.hazards.false_refusals, "legitimate step")} refused.</p>${origin(x.stopped_origin)}</div>
      </div>`;
    }
    const rows = v.blocks.map((b, i) => {
      const s = st[b.id];
      const t = TONE[s.status] || TONE.waiting;
      return `<tr><td>${i + 1}</td><th scope="row">${md(b.title)}</th><td><span class="cs-pill ${t.cls}">${icon(t.icon)}${esc(statusWord(s.status, b, s.step))}</span></td><td>${s.step && s.step.reason ? `<span class="cs-cell">${esc(s.step.reason)}</span>` : s.step && s.step.adds && s.step.adds.length ? `adds ${s.step.adds.map(a => `<code>${esc(a)}</code>`).join(", ")}` : ""}</td></tr>`;
    }).join("");
    h += `<div class="cs-table-wrap" tabindex="0"><table class="cs-table"><caption>Every block at the end</caption><thead><tr><th>#</th><th>Block</th><th>Status</th><th>Reason or effect</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    if (v.extra && v.extra.kind === "checks") {
      const crow = v.extra.checks.map(c => `<tr><th scope="row"><code>${ident(c.id)}</code></th><td>${md(c.asked)}</td><td><code>${ident(c.expected)}</code></td><td><code>${ident(c.actual)}</code></td><td><span class="cs-pill ${c.passed ? "ok" : "bad"}">${icon(c.passed ? "ok" : "x")}${c.passed ? (c.refused ? "refused, as expected" : "pass") : "fail"}</span></td></tr>`).join("");
      h += `<div class="cs-table-wrap" tabindex="0"><table class="cs-table"><caption>Every check, computed now (expected values recorded in checks.json)</caption><thead><tr><th>Check</th><th>Asked</th><th>Expected</th><th>Actual now</th><th>Result</th></tr></thead><tbody>${crow}</tbody></table></div>`;
    }
    return h;
  }

  function scrollInside(box, el) {
    if (!box || !el) return;
    const b = box.getBoundingClientRect(), e = el.getBoundingClientRect();
    const behavior = REDUCED ? "auto" : "smooth";
    if (e.top < b.top) box.scrollBy({ top: e.top - b.top - 8, behavior });
    else if (e.bottom > b.bottom) box.scrollBy({ top: e.bottom - b.bottom + 8, behavior });
  }
  function follow(id) {
    const el = document.getElementById("cs-" + id);
    scrollInside(el && el.closest(".cs-flow-wrap"), el);
  }

  /* ---------- play ---------- */
  function stop() {
    if (S.timer) clearInterval(S.timer);
    S.timer = null;
    const b = S.root && $("[data-play]", S.root);
    if (b) { b.setAttribute("aria-pressed", "false"); b.innerHTML = `${icon("play")}<span>Play</span>`; }
  }
  function play() {
    if (S.timer) return stop();
    const n = S.view.steps.length;
    if (S.step >= n - 1) setStep(-1);
    const b = $("[data-play]", S.root);
    b.setAttribute("aria-pressed", "true"); b.innerHTML = `${icon("pause")}<span>Pause</span>`;
    setStep(S.step + 1);
    S.timer = setInterval(() => {
      if (!S.view || S.step >= S.view.steps.length - 1) return stop();
      setStep(S.step + 1);
      if (S.step >= S.view.steps.length - 1) stop();
    }, PLAY_MS);
  }

  /* ---------- events ---------- */
  function onClick(e) {
    const t = e.target.closest("button");
    if (!t || !S.root.contains(t)) return;
    if (t.dataset.case) return openCase(t.dataset.case);
    if (t.hasAttribute("data-back")) { renderGallery(); return; }
    if (t.hasAttribute("data-retry")) { S.error = ""; renderGallery(); loadList(); return; }
    if (t.dataset.go) return openCase(t.dataset.go, true);
    if (t.hasAttribute("data-play")) return play();
    if (t.hasAttribute("data-next-step")) { stop(); return setStep(S.step + 1); }
    if (t.hasAttribute("data-prev-step")) { stop(); return setStep(S.step - 1); }
    if (t.hasAttribute("data-skip")) { stop(); setStep(S.view.steps.length - 1); const end = $("[data-end]", S.root); if (end) end.scrollIntoView({ block: "start", behavior: REDUCED ? "auto" : "smooth" }); return; }
    if (t.dataset.goto != null) { stop(); return setStep(+t.dataset.goto); }
    if (t.dataset.full != null) {
      const i = +t.dataset.full, pre = document.getElementById("cs-pre-" + i), sec = S.view.inputs[i];
      const open = t.getAttribute("aria-expanded") === "true";
      const lines = String(sec.text).split("\n");
      let cut = lines.slice(0, EXCERPT_LINES).join("\n");
      if (cut.length > EXCERPT_CHARS) cut = cut.slice(0, EXCERPT_CHARS);
      pre.textContent = open ? cut + "\n…" : sec.text;
      pre.classList.toggle("full", !open);
      t.setAttribute("aria-expanded", String(!open));
      t.textContent = open ? `Show all (${plural(lines.length, "line")})` : "Show less";
      return;
    }
    if (t.dataset.more != null) {
      const box = document.getElementById("cs-more-" + t.dataset.more);
      const open = t.getAttribute("aria-expanded") === "true";
      box.hidden = open;
      t.setAttribute("aria-expanded", String(!open));
      t.textContent = open ? `Show all (${t.dataset.n} more)` : "Show less";
    }
  }

  function onKey(e) {
    if (!S.view || !S.cur || !visible()) return;
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const tag = (e.target && e.target.tagName) || "";
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(tag) || (e.target && e.target.isContentEditable)) return;
    if (e.key === "ArrowLeft" && S.view.prev) { e.preventDefault(); openCase(S.view.prev, true); }
    else if (e.key === "ArrowRight" && S.view.next) { e.preventDefault(); openCase(S.view.next, true); }
  }

  function show() {
    const root = document.getElementById("cases-root");
    if (!root) return;
    if (S.root !== root) {
      S.root = root;
      root.classList.add("cs-root");
      root.addEventListener("click", onClick);
      if (!S.keys) { document.addEventListener("keydown", onKey); S.keys = true; }
      renderGallery();
    } else if (!root.firstElementChild) {
      renderGallery();
    }
    if (!S.list) loadList();
  }

  window.SkillcCases = { show };
})();
