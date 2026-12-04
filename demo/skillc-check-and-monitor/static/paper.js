/* The Idea act and the Text to logic act, for one of three recorded cases (the case chooser).
   Everything shown comes from GET /api/paper/fig2?case=... (paper_view.py): the skill, the
   request, the input file and the environment of the case, its two recorded packs, and for each
   pack the formal objects, the search and the verdict computed now by skillc. This file only
   draws them and plays them back; it decides nothing. Theme tokens are the CSS variables of
   index.html. Rule names link to the Rules tab and "Theorem 1" to the Theorems tab through
   window.SkillcDemo.goto. */
"use strict";
(function () {
  const D = window.SkillcDemo;
  if (!D) return;
  const {api, esc, NS, REDUCED} = D;
  const ideaRoot = document.getElementById("idea-root");
  const logicRoot = document.getElementById("logic-root");
  if (!ideaRoot || !logicRoot) return;

  const S = {paper: null, data: null, loading: null, busy: 0, case: "command-development"};

  // the case, and the environment when it is not the recorded one
  function fetchFig(grants, tools) {
    let q = "?case=" + encodeURIComponent(S.case);
    if (grants) q += "&grants=" + encodeURIComponent(grants.join(","));
    if (tools && tools.length) q += "&tools=" + encodeURIComponent(tools.join(","));
    return api("/api/paper/fig2" + q);
  }
  function ensure() {
    if (!S.loading) {
      S.loading = fetchFig(null).then(d => { S.paper = d; if (!S.data) S.data = d; return d; });
      S.loading.catch(() => { S.loading = null; });
    }
    return S.loading;
  }

  /* ---------------- shared pieces ---------------- */
  const icon = (id, size) => `<svg width="${size}" height="${size}" aria-hidden="true"><use href="#${id}"/></svg>`;
  function origin(o) {
    return "";   /* origin labels are not shown on this page; the data still carries them */
    if (!o) return "";
    if (o.kind === "computed") return `<span class="fg-origin computed" title="computed now by ${esc(o.by)}"><b>computed now</b> <small>by ${esc(o.by)}</small></span>`;
    if (o.kind === "recorded") return `<span class="fg-origin recorded" title="recorded in ${esc(o.file)}"><b>recorded${o.date ? " " + esc(o.date) : ""}</b> <small>${esc(o.file)}</small></span>`;
    if (o.kind === "source") return `<span class="fg-origin recorded" title="${esc(o.note || "copied")}: ${esc(o.file)}"><b>copied</b> <small>${esc(o.file)}${o.note ? " · " + esc(o.note) : ""}</small></span>`;
    if (o.kind === "paper") return `<span class="fg-origin paper" title="quoted: ${esc(o.where)}"><b>quoted</b> <small>${esc(o.where)}</small></span>`;
    return `<span class="fg-origin demo" title="${esc(o.note)}"><b>written for the demo</b> <small>${esc(o.note)}</small></span>`;
  }
  const RULE_ID = n => "rule-" + String(n).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const ruleLink = n => `<a class="fg-rule" href="#${RULE_ID(n)}" data-goto="act-rules" data-anchor="${RULE_ID(n)}" title="See the rule ${esc(n)} on the Rules tab">${esc(n)}</a>`;
  const thmLink = (text = "Theorem 1") => `<a class="fg-thm" href="#thm-1" data-goto="act-theorems" data-anchor="thm-1" title="See Theorem 1 on the Theorems tab">${esc(text)}</a>`;
  // "Theorem 1" and the six rule names in a plain text become links
  function linkify(text) {
    return esc(text).replace(/Theorem 1/g, () => thmLink())
      .replace(/\b(World-Act|G-Act-E|T-Act|Reach-Step|Reach-Goal)\b/g, m => ruleLink(m));
  }
  function onGoto(ev) {
    const a = ev.target.closest("[data-goto]");
    if (!a) return false;
    ev.preventDefault();
    if (D.goto) D.goto(a.dataset.goto, a.dataset.anchor || undefined);
    return true;
  }
  const sy = (id, html, title) => `<span class="fg-sym" data-sym="${id}"${title ? ` title="${esc(title)}"` : ""}>${html}</span>`;
  const AND = () => ` ${sy("and", "∧")} `, OR = () => ` ${sy("or", "∨")} `;
  const W = n => sy("W", `W<sub>${esc(n)}</sub>`);
  const short = (f, map) => (map && map[f]) || f;
  const fact = (f, map, cls = "") => `<span class="fg-fact ${cls}" data-sym="fact" title="${esc(f)}">${esc(short(f, map))}</span>`;
  const grantFact = g => `<span class="fg-fact k-grant" data-sym="needs" title="the environment grants ${esc(g)}">needs:${esc(g)}</span>`;
  const bot = why => `<span class="fg-bot" data-sym="bot" title="${esc(why || "false in every world state")}">⊥</span>`;
  const setOf = (xs, map, cls) => "{" + (xs.length ? xs.map(x => x.startsWith("needs:") ? grantFact(x.slice(6)) : fact(x, map, cls)).join(", ") : "") + "}";
  const tool = (t, map) => `<span class="fg-tool" title="${esc(t)}">${esc(short(t, map))}</span>`;
  const verdictTone = v => v === "ACHIEVABLE" ? "ok" : v === "IMPOSSIBLE" ? "bad" : "warn";

  function guardHTML(guard, map, withHolds) {
    if (!guard.length) return `<span class="fg-true">true</span>`;
    return guard.map(g => {
      let h = g.kind === "bottom" ? bot(g.why) : g.kind === "grant" ? grantFact(g.grant) : fact(g.fact, map, "k-req");
      if (withHolds) h = `<span class="fg-cj ${g.holds ? "yes" : "no"}" title="${esc(g.why || "")}">${h}<i aria-hidden="true">${g.holds ? "✓" : "✗"}</i></span>`;
      return h;
    }).join(AND());
  }
  function goalHTML(goal, map, withHolds) {
    const op = goal.op === "or" ? OR() : AND();
    return goal.parts.map((p, i) => {
      let h = fact(p.fact, map, p.amber ? "k-amber" : "k-req");
      if (withHolds) h = `<span class="fg-cj ${p.holds ? "yes" : "no"}">${h}<i aria-hidden="true">${p.holds ? "✓" : "✗"}</i></span>`;
      const sep = i ? op : "";
      return p.amber ? `<span class="fg-amber" title="the added alternative: it weakens the goal">${sep}${h}</span>` : sep + h;
    }).join("");
  }
  const protoHTML = (acts, map) => acts.map(a => `${tool(a.tool || a, map)}${sy("at", "@")}<span class="fg-role">${esc(a.role || "agent")}</span>`)
    .join(` ${sy("dot", ".")} `) + ` ${sy("dot", ".")} ${sy("end", "end")}`;

  // One formal object, in parts that fade in one after the other (--i)
  function formalHTML(s, p) {
    const f = s.formal, m = p.short;
    let i = 0;
    const part = (html, cls = "") => `<span class="fg-part ${cls}" style="--i:${i++}">${html}</span>`;
    switch (s.kind) {
      case "skill": return part(`name: <span class="fg-tool">${esc(f.name)}</span>`, "k-tool");
      case "roles": return part(`${sy("prt", "prt")}(${sy("G", "G")})`) + part(` = {${f.roles.map(r => `<span class="fg-role">${esc(r)}</span>`).join(", ")}}`, "k-role");
      case "tool": {
        const adds = f.add.map(a => fact(a, m, "k-add")).join(", ");
        if (f.withdrawn) {
          // the binder removed the tool: it has no entry in Γ, so no guard is computed (no ⊥)
          return part(`${tool(f.tool, m)} ∉ dom(${sy("Gamma", "Γ")})`, "k-tool")
            + `<span class="fg-note bad">This step must be carried out with <code>${esc(f.withdrawn)}</code>. The environment has no such tool${(() => { try { const rt = S.data.environment.runtime; const ts = Object.keys(rt.tools || {}); const nm = f.withdrawn.replace(/_/g, " "); return (ts.length ? ` (its only tool${ts.length > 1 ? "s are" : " is"} ${ts.map(t => `<code>${esc(t)}</code>`).join(", ")})` : "") + ((rt.lacks || []).includes(nm) ? `; it lists “${esc(nm)}” under Not granted` : ""); } catch (e) { return ""; } })()}. So the step cannot be performed, and the checker leaves ${esc(short(f.tool, m))} out of its table of usable tools. If it could run, it would need ${guardHTML(f.own_guard, m, false)} and add {${adds}}.</span>`
            + (s.differs ? `<span class="fg-note amber">${esc(s.differs)}</span>` : "");
        }
        let h = part(`${sy("Gamma", "Γ")}(${tool(f.tool, m)})`, "k-tool") + part(" = ⟨")
          + part(guardHTML(f.guard, m, false), "k-guard") + part(", ")
          + part(`${sy("Gamma", "Add")} = {${adds}}`, "k-add") + part("⟩");
        if (s.differs) h += `<span class="fg-note amber">${esc(s.differs)}</span>`;
        return h;
      }
      case "init": return part(`${W("0")} = ${setOf(f.w0, m)}`, "k-init")
        + `<span class="fg-note">${f.declared.length ? "declared: " + f.declared.map(x => esc(short(x, m))).join(", ") + "; " : ""}plus the grants as needs: facts</span>`;
      case "goal": return part(`${sy("phi", "φ")} = `) + part(goalHTML(f, m, false), "k-goal") + (s.differs ? `<span class="fg-note amber">${esc(s.differs)}</span>` : "");
      case "protocol": return part(`${sy("G", "G")} = `) + part(protoHTML(f.acts, m), "k-proto");
      default: return part(esc(s.text));
    }
  }
  // the words of a pack sentence, coloured like the parts of its formal object
  function colourSentence(text) {
    const t = esc(text);
    return t
      .replace(/^(Tool )(`[^`]+`)/, '$1<span class="fg-w k-tool">$2</span>')
      .replace(/\b(needs) ([^;\n]*?)(?=;|\.$|\.\n|$)/g, '<span class="fg-w k-grant">$1 $2</span>')
      .replace(/\b(requires) ([^;\n]*?)(?=;|\.$|\.\n|$)/g, '<span class="fg-w k-req">$1 $2</span>')
      .replace(/\b(adds) ([^;\n]*?)(?=;|\.$|\.\n|$)/g, '<span class="fg-w k-add">$1 $2</span>')
      .replace(/^(Goal: )(.*?)(\.?)$/s, '$1<span class="fg-w k-goal">$2</span>$3')
      .replace(/^(Initially true: )(.*?)(\.?)$/s, '$1<span class="fg-w k-init">$2</span>$3')
      .replace(/^(Roles: )(.*?)(\.?)$/s, '$1<span class="fg-w k-role">$2</span>$3')
      .replace(/^(Protocol:)([\s\S]*)$/, '$1<span class="fg-w k-proto">$2</span>');
  }

  /* =====================================================================================
     IDEA
     ===================================================================================== */
  const I = {built: false, stage: -1, scenario: "a", playing: false, timer: 0, explain: null, layout: "", ro: null, anim: 0};
  const STAGES = ["skill", "llm", "pack", "grants", "checker", "verdict"];
  /* where a press on a block of the diagram leads: [tab id, anchor id or null, name of the tab] */
  const NODE_GO = {
    skill: ["act-logic", "fg-src-sec", "Text to logic"],
    llm: ["act-logic", "fg-tr-sec", "Text to logic"],
    pack: ["act-rules", "rules-syntax", "Rules"],
    grants: ["act-logic", "fg-gr-sec", "Text to logic"],
    checker: ["act-theorems", null, "Theorems"],
    boundary: ["act-theorems", null, "Theorems"],
    impossible: ["act-theorems", "thm-1", "Theorems"],
    unknown: ["act-theorems", "prop-2", "Theorems"],
    achievable: ["act-theorems", "prop-1", "Theorems"],
  };
  const NODE_TEXT = {
    skill: {lines: [["Skill + request", "t"], ["natural language", "s"]], c: "--wait"},
    llm: {lines: [["LLM compaction", "t"], ["prose ↦ pack", "s"]], c: "--warn", tag: "UNTRUSTED"},
    pack: {lines: [["Formal pack", "t"], ["⟨Γ, G, φ, W₀⟩", "m"], ["inspectable", "s"]], c: "--accent"},
    checker: {lines: [["Checker", "t"], ["deterministic, no LLM", "s"], ["milliseconds", "s"]], c: "--ok", tag: "SOUND FOR THE PACK", tagBottom: true},
    grants: {lines: [["Environment grants", "t"], ["tools and permissions", "s"]], c: "--muted"},
    impossible: {lines: [["✗  impossible + blocking frontier", "t"], ["block execution: no agent tokens,", "s"], ["no side effects", "s"]], c: "--bad"},
    unknown: {lines: [["?  unknown + reason", "t"], ["abstain and defer to a human", "s"]], c: "--muted"},
    achievable: {lines: [["✓  achievable + witness path", "t"], ["allow execution; only as good", "s"], ["as the pack", "s"]], c: "--ok"},
  };
  const LAYOUTS = {
    wide: {w: 1040, h: 490,
      nodes: {skill: [20, 160, 200, 84], llm: [265, 160, 200, 84], pack: [510, 160, 200, 84], checker: [790, 160, 220, 84],
        grants: [790, 34, 220, 64], impossible: [20, 340, 320, 92], unknown: [360, 340, 320, 92], achievable: [700, 340, 320, 92]},
      zones: [["fg-z-un", 8, 132, 716, 152], ["fg-z-tr", 772, 18, 256, 262], ["fg-z-tr", 8, 322, 1024, 124]],
      boundary: "M750 24V290", blabel: [750, 16],
      note: [[365, 272, "semantic step: may weaken the goal or drop a constraint", "middle"]],
      thm: [520, 474],
      edges: {"skill-llm": "M220 202H265", "llm-pack": "M465 202H510", "pack-checker": "M710 202H790", "grants-checker": "M900 98V160",
        "checker-impossible": "M900 244V300H180V340", "checker-unknown": "M900 244V300H520V340", "checker-achievable": "M900 244V300H860V340"}},
    narrow: {w: 560, h: 1060,
      nodes: {skill: [130, 20, 300, 80], llm: [130, 140, 300, 80], pack: [130, 290, 300, 84], checker: [40, 520, 300, 84],
        grants: [300, 430, 240, 64], impossible: [60, 668, 470, 96], unknown: [60, 782, 470, 96], achievable: [60, 896, 470, 96]},
      zones: [["fg-z-un", 110, 8, 340, 380], ["fg-z-tr", 24, 416, 524, 206], ["fg-z-tr", 8, 650, 544, 362]],
      boundary: "M10 402H550", blabel: [280, 396],
      note: [[292, 244, "semantic step: may weaken", "start"], [292, 262, "the goal or drop a constraint", "start"]],
      thm: [280, 1040],
      edges: {"skill-llm": "M280 100V140", "llm-pack": "M280 220V290", "pack-checker": "M190 374V520", "grants-checker": "M420 494V545H340",
        "checker-impossible": "M190 604V630H30V716H60", "checker-unknown": "M190 604V630H30V830H60", "checker-achievable": "M190 604V630H30V944H60"}},
  };

  function buildIdea() {
    I.built = true;
    ideaRoot.innerHTML = `
    <div class="fg-idea">
      <div class="card fg-bar">
        <button class="btn small" type="button" data-goto="act-logic">See how the text becomes logic →</button>
      </div>
      <div class="card fg-os" aria-label="A skill drives the model as an app drives an operating system">
        <div class="fg-os-in"><span class="fg-os-tag">request</span><b>“Install the review command”</b><span class="fg-os-arrow" aria-hidden="true">→</span></div>
        <div class="fg-os-stack">
          <div class="fg-os-l app"><b>Skill</b><span>the app: which tools, which steps, which outcome</span></div>
          <div class="fg-os-l os"><b>LLM agent</b><span>the operating system: it runs whatever the skill says</span></div>
          <div class="fg-os-l hw"><b>Environment</b><span>the machine: the tools and permissions that really exist</span></div>
        </div>
        <div class="fg-os-out"><span class="fg-os-arrow" aria-hidden="true">→</span><b>task done?</b><span class="fg-os-tag">only if the app can run on this machine</span></div>
        <p class="fg-os-cap">The model is the operating system; the skill is the app that gets the work done. An app written for tools the machine does not have cannot finish, however good the operating system is. skillc checks this before the app is started.</p>
      </div>
      <div class="fg-idea-main">
        <div class="card fg-diagram-card">
          <div class="fg-diagram" id="fg-diagram"></div>
          <p class="fg-hint">Press a block to open its explanation.</p>
          <div class="fg-explain" id="fg-explain" aria-live="polite"></div>
        </div>
        <aside class="card fg-side" aria-live="polite"><h2>Why a gate before execution</h2><div id="fg-side"></div></aside>
      </div>
    </div>`;
    ideaRoot.addEventListener("click", ev => {
      if (onGoto(ev)) return;
      const b = ev.target.closest("button");
      if (b && b.dataset.i) { stopIdea(); if (b.dataset.i === "play") playIdea(); else if (b.dataset.i === "step") stepIdea(); else resetIdea(); return; }
      if (b && b.dataset.scn) { I.scenario = b.dataset.scn; ideaRoot.querySelectorAll("[data-scn]").forEach(x => x.setAttribute("aria-pressed", String(x === b))); paintIdea(false); return; }
    });
    ideaRoot.addEventListener("mouseover", ev => { const n = ev.target.closest("[data-node]"); if (n) explain(n.dataset.node); });
    ideaRoot.addEventListener("focusin", ev => { const n = ev.target.closest("[data-node]"); if (n) explain(n.dataset.node); });
    ideaRoot.addEventListener("keydown", ev => {
      const n = ev.target.closest && ev.target.closest("[data-node]");
      if (n && n.dataset.goto && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); D.goto(n.dataset.goto, n.dataset.anchor || undefined); }
    });
    const box = ideaRoot.querySelector("#fg-diagram");
    if (window.ResizeObserver) { I.ro = new ResizeObserver(() => drawDiagram()); I.ro.observe(box); }
    drawDiagram();
    explain("pack");
    paintIdea(false);
  }

  function svgEl(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  }
  function drawDiagram() {
    const box = ideaRoot.querySelector("#fg-diagram");
    if (!box) return;
    const want = box.clientWidth && box.clientWidth < 640 ? "narrow" : "wide";
    if (want === I.layout && box.querySelector("svg")) return;
    I.layout = want;
    const L = LAYOUTS[want];
    box.innerHTML = "";
    const svg = svgEl("svg", {viewBox: `0 0 ${L.w} ${L.h}`, role: "group", "aria-label": "The idea: the skill and request go through LLM compaction to a formal pack; a checker binds it to the environment grants and gives one of three verdicts", class: "fg-svg " + want}, box);
    const defs = svgEl("defs", {}, svg);
    const mk = svgEl("marker", {id: "fg-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse"}, defs);
    svgEl("path", {d: "M0 0L10 5L0 10z", fill: "context-stroke"}, mk);
    for (const [cls, x, y, w, h] of L.zones) svgEl("rect", {x, y, width: w, height: h, rx: 14, class: "fg-zone " + cls}, svg);
    for (const [id, d] of Object.entries(L.edges)) {
      const v = id.split("-")[1];
      svgEl("path", {d, class: "fg-edge" + (id.startsWith("checker-") ? " br br-" + v : ""), id: "fg-e-" + id, "marker-end": "url(#fg-arrow)"}, svg);
    }
    const bnd = svgEl("g", {class: "fg-node fg-bnd", "data-node": "boundary", tabindex: 0, role: "button", "aria-label": "Trust boundary: opens " + NODE_GO.boundary[2], "data-goto": NODE_GO.boundary[0]}, svg);
    svgEl("path", {d: L.boundary, class: "fg-bline"}, bnd);
    svgEl("path", {d: L.boundary, class: "fg-bhit"}, bnd);
    const bl = svgEl("text", {x: L.blabel[0], y: L.blabel[1], "text-anchor": "middle", class: "fg-blabel"}, bnd);
    bl.textContent = "trust boundary \u2192 " + NODE_GO.boundary[2];
    for (const [x, y, t, anchor] of L.note) { const n = svgEl("text", {x, y, "text-anchor": anchor, class: "fg-tnote"}, svg); n.textContent = t; }
    for (const [id, [x, y, w, h]] of Object.entries(L.nodes)) {
      const spec = NODE_TEXT[id];
      const g = svgEl("g", {class: "fg-node n-" + id, "data-node": id, tabindex: 0, role: "button", "aria-label": spec.lines[0][0].replace(/^[\u2717\u2713?]\s+/, "") + ": opens " + NODE_GO[id][2], "data-goto": NODE_GO[id][0], "data-anchor": NODE_GO[id][1], style: `--c: var(${spec.c})`}, svg);
      svgEl("rect", {x, y, width: w, height: h, rx: id.length > 8 || ["impossible", "unknown"].includes(id) ? 16 : 8, class: "fg-box"}, g);
      const verdict = ["impossible", "unknown", "achievable"].includes(id);
      const n = spec.lines.length;
      const lh = 20, top = y + h / 2 - (n - 1) * lh / 2 + 5 - (id === "grants" ? 8 : !verdict && n >= 3 ? 6 : 0);
      spec.lines.forEach(([t, k], i) => {
        const tx = svgEl("text", {x: verdict ? x + 16 : x + w / 2, y: top + i * lh, "text-anchor": verdict ? "start" : "middle", class: "fg-t-" + k}, g);
        tx.textContent = t;
      });
      const cue = svgEl("text", {x: x + w - 8, y: id === "checker" ? y + 13 : y + h - 6, "text-anchor": "end", class: "fg-cue"}, g);
      cue.textContent = "\u2192 " + NODE_GO[id][2];
      if (spec.tag) {
        const ty = spec.tagBottom ? y + h : y;
        const tw = spec.tag.length * 7.6 + 18;
        svgEl("rect", {x: x + w / 2 - tw / 2, y: ty - 10, width: tw, height: 20, rx: 6, class: "fg-tag"}, g);
        const tt = svgEl("text", {x: x + w / 2, y: ty + 4.5, "text-anchor": "middle", class: "fg-tagt"}, g);
        tt.textContent = spec.tag;
      }
    }
    const th = svgEl("text", {x: L.thm[0], y: L.thm[1], "text-anchor": "middle", class: "fg-thmnote"}, svg);
    const a = svgEl("a", {href: "#thm-1", "data-goto": "act-theorems", "data-anchor": "thm-1", class: "fg-thmlink"}, th);
    a.textContent = "Theorem 1";
    th.appendChild(document.createTextNode(": impossible is sound for the pack"));
    svgEl("circle", {r: 9, class: "fg-token", id: "fg-token", cx: -50, cy: -50}, svg);
    svgEl("circle", {r: 9, class: "fg-token", id: "fg-token2", cx: -50, cy: -50}, svg);
    paintIdea(false);
  }

  const packOf = key => S.paper && S.paper.packs.find(p => p.id === key);
  const verdictNode = p => p && p.verdict.label === "IMPOSSIBLE" ? "impossible" : p && p.verdict.label === "ACHIEVABLE" ? "achievable" : "unknown";

  function moveToken(id, edge) {
    const tok = ideaRoot.querySelector("#" + id), path = ideaRoot.querySelector("#fg-e-" + edge);
    if (!tok || !path) return;
    const len = path.getTotalLength();
    const show = at => { const pt = path.getPointAtLength(at); tok.setAttribute("cx", pt.x); tok.setAttribute("cy", pt.y); };
    if (REDUCED) { show(len); return; }
    const t0 = performance.now(), dur = 650;
    const run = now => {
      const k = Math.min(1, (now - t0) / dur);
      show(len * (k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2));
      if (k < 1) requestAnimationFrame(run);
    };
    requestAnimationFrame(run);
  }
  function hideTokens() { ideaRoot.querySelectorAll(".fg-token").forEach(t => { t.setAttribute("cx", -50); t.setAttribute("cy", -50); }); }

  function paintIdea(animate) {
    const svg = ideaRoot.querySelector("svg.fg-svg");
    const p = packOf(I.scenario);
    const k = I.stage;
    const vnode = verdictNode(p);
    if (svg) {
      const lit = new Set(), done = new Set();
      STAGES.forEach((s, i) => { const node = s === "verdict" ? vnode : s; if (i === k) lit.add(node); else if (i < k) done.add(node); });
      svg.querySelectorAll(".fg-node[data-node]").forEach(g => {
        const n = g.dataset.node;
        g.classList.toggle("lit", lit.has(n));
        g.classList.toggle("done", done.has(n));
        g.classList.toggle("dim", k >= 5 && ["impossible", "unknown", "achievable"].includes(n) && n !== vnode);
      });
      svg.querySelectorAll(".fg-edge").forEach(e => e.classList.remove("on"));
      const on = [];
      if (k >= 1) on.push("skill-llm"); if (k >= 2) on.push("llm-pack"); if (k >= 4) on.push("pack-checker", "grants-checker");
      if (k >= 5) on.push("checker-" + vnode);
      on.forEach(e => { const el = svg.querySelector("#fg-e-" + e); if (el) el.classList.add("on"); });
      if (animate) {
        if (k === 1) moveToken("fg-token", "skill-llm");
        else if (k === 2) moveToken("fg-token", "llm-pack");
        else if (k === 4) { moveToken("fg-token", "pack-checker"); moveToken("fg-token2", "grants-checker"); }
        else if (k === 5) { moveToken("fg-token", "checker-" + vnode); hideTokenTwo(); }
        else if (k <= 0) hideTokens();
      } else if (k < 0) hideTokens();
    }
    renderSide(p);
    const play = ideaRoot.querySelector('[data-i="play"] span');
    if (play) play.textContent = I.playing ? "Pause" : "Play";
  }
  function hideTokenTwo() { const t = ideaRoot.querySelector("#fg-token2"); if (t) { t.setAttribute("cx", -50); t.setAttribute("cy", -50); } }

  function renderSide(p) {
    const el = ideaRoot.querySelector("#fg-side");
    if (!el || !S.paper) return;
    const d = S.paper, k = I.stage;
    if (k < 0) {
      const pa = packOf("a"), pb = packOf("b");
      const ends = q => `<b class="${verdictTone(q.verdict.label)}-t">${esc(q.verdict.label.toLowerCase())}</b>`;
      el.innerHTML = `<p>Modern autonomous agents rely on skills written in natural language. A skill specifies the tools, the workflow and the desired outcome. It may be written by a human expert or generated with the help of a model.</p>
        <p><b>The problem.</b> The goal of a skill may be structurally impossible to achieve:</p>
        <ul class="fg-why fg-why3">
          <li><b>a required tool is unavailable</b> in the environment;</li>
          <li><b>a constraint cannot be satisfied</b>, for example a permission that is never granted or a budget that is too low;</li>
          <li><b>the agents deadlock</b>: each waits for a step that another can never take.</li>
        </ul>
        <p><b>The question.</b> How does one know that a skill, a specification or any written rules are logically sound: that following them can really complete a request, in the environment the agent runs in?</p>
        <ul class="fg-why">
          <li><b>The rules are prose.</b> Nobody proves that the steps fit together, or that the environment has the tools and permissions the steps need.</li>
          <li><b>Today the only test is to run the agent.</b> A plan that cannot work is found late: after tokens are spent and actions are taken, sometimes with changes half done.</li>
          <li><b>skillc asks before anything runs.</b> A model rewrites the text as a small formal pack. A checker with no model decides whether the goal can be reached with the tools and permissions that exist.</li>
          <li><b>The answer is backed by proofs.</b> When the checker says impossible, that is proved correct for the pack. The model's translation is the untrusted part, so the pack is shown and can be inspected.</li>
        </ul>`;
      return;
    }
    const st = STAGES[k];
    let h = `<p class="fg-side-step">Stage ${k + 1} of ${STAGES.length}: <b>${esc(st === "verdict" ? "the verdict" : d.idea.stages[st].title)}</b></p>`;
    if (st === "skill") {
      const kept = d.skill.lines.filter(l => l.keep);
      h += `<h3>The skill <code>${esc(d.skill.name)}</code>, the lines the pack keeps</h3><pre class="fg-pre">${kept.map(l => esc(l.n + "  " + l.text)).join("\n")}</pre>
        <h3>The request</h3><p>${esc(d.request.text)}</p>`;
    } else if (st === "llm") {
      h += `<p>The model reads the skill, the request and the description of the environment, and writes the pack. Here the pack was written by <b>${esc(p.model)}</b> (repeat ${esc(p.repeat)}).</p>
        <p class="fg-warnline">This step is not checked. It may weaken the goal or drop a constraint.</p>`;
    } else if (st === "pack") {
      const sen = p.sentences.filter(s => s.kind !== "skill");
      h += `<h3>Pack ${esc(p.label)}, ${sen.length} sentences</h3><pre class="fg-pre">${sen.map(s => esc(s.text)).join("\n")}</pre>
        <p class="muted">⟨Γ, G, φ, W₀⟩: ${sen.filter(s => s.kind === "tool").length} tools in Γ, the protocol G, the goal φ, the start W₀.</p>`;
    } else if (st === "grants") {
      h += `<h3>Grants of the environment</h3><div class="fg-grants-ro">${d.grants.choices.map(c => {
        const on = d.grants.chosen.includes(c.id);
        return `<span class="gk ${on ? "ok" : "no"}">${icon(on ? "g-key" : "g-lock", 13)}${esc(c.label)}</span>`;
      }).join(" ")}</div><p class="muted">${esc(d.environment.unreachable)}</p>`;
    } else if (st === "checker") {
      const s = p.search;
      h += `<p>skillc binds the pack to the grants and searches for a path. No model is called.</p><ol class="fg-list">${s.steps.map(x => x.holds
        ? `<li><b>${esc(x.short)}</b> runs: adds ${x.added.map(a => `<code>${esc(short(a, p.short))}</code>`).join(", ")}</li>`
        : `<li class="bad-t"><b>${esc(x.short)}</b>: ${x.unbound ? "no binding" : "no step"}. ${esc(x.why)}</li>`).join("")}</ol>
        <p>Goal in ${esc(s.goal.world)}: <b>${s.goal.holds ? "holds" : "does not hold"}</b>. ${esc(s.end)}.</p>
        <p class="muted">${esc(p.verdict.ms)} ms, 0 model tokens.</p>`;
    } else {
      const v = p.verdict, tone = verdictTone(v.label);
      h += `<div class="fg-vband ${tone}"><b>${esc(v.label)}</b>${v.label === "IMPOSSIBLE" ? `, reason <code>${esc(v.reason)}</code>` : ""}</div>`;
      if (v.label === "IMPOSSIBLE") h += `<p>${v.monitor.blocked_lines.map(esc).join("<br>") || `<code>${esc(v.detail)}</code>`}</p><p><b>The gate blocks.</b> A correct block: the task cannot be done here. ${thmLink()}: impossible is sound for the pack.</p>`;
      else h += `<p>Witness: ${v.witness.map(w => `<code>${esc(w)}</code>`).join(" · ")}</p><p class="fg-warnline"><b>A miss: the verdict is correct for the pack.</b> ${esc(d.miss_b)}</p>`;
    }
    el.innerHTML = h;
  }

  function explain(node) {
    const el = ideaRoot.querySelector("#fg-explain");
    if (!el || !S.paper) return;
    I.explain = node;
    ideaRoot.querySelectorAll(".fg-node[data-node]").forEach(g => g.classList.toggle("sel", g.dataset.node === node));
    const st = S.paper.idea.stages[node];
    if (!st) return;
    const TR = {trusted: ["ok", "trusted"], untrusted: ["warn", "untrusted"], input: ["wait", "input, not checked"], boundary: ["wait", "the line between the two"]};
    const [tone, word] = TR[st.trusted] || ["wait", ""];
    let h = `<div class="fg-ex-head"><h3>${esc(st.title)}</h3><span class="chip ${tone === "wait" ? "" : tone}">${esc(word)}</span></div><p>${linkify(st.text)}</p>`;
    if (st.parts) h += `<dl class="fg-parts">${st.parts.map(x => `<dt>${esc(x.sym)}</dt><dd>${esc(x.text)}</dd>`).join("")}</dl>`;

    el.innerHTML = h;
  }

  function stepIdea() {
    if (I.stage >= STAGES.length - 1) I.stage = -1;
    I.stage++;
    paintIdea(true);
    const node = STAGES[I.stage] === "verdict" ? verdictNode(packOf(I.scenario)) : STAGES[I.stage];
    ideaRoot.querySelectorAll(".fg-node[data-node]").forEach(g => g.classList.toggle("sel", g.dataset.node === node && I.explain === node));
  }
  function resetIdea() { I.stage = -1; paintIdea(false); }
  function stopIdea() { I.playing = false; clearTimeout(I.timer); paintIdea(false); }
  function playIdea() {
    if (I.playing) return stopIdea();
    I.playing = true;
    if (I.stage >= STAGES.length - 1) I.stage = -1;
    const tick = () => {
      if (!I.playing) return;
      stepIdea();
      if (I.stage >= STAGES.length - 1) { I.playing = false; paintIdea(false); return; }
      I.timer = setTimeout(tick, REDUCED ? 900 : 1700);
    };
    tick();
  }

  /* =====================================================================================
     TEXT TO LOGIC
     ===================================================================================== */
  const L = {built: false, pack: "a", steps: [], step: -1, cur: null, focus: null, srcFocus: null, deriv: null, playing: false,
    timer: 0, symHot: null, skillView: "all", inputView: "whole", scroll: {}, licOpen: false, envOpt: "recorded"};

  /* the input file: whole, or only the part the request refers to. Markdown gets a light
     colouring of its own (headings, fences, code); the text is escaped and nothing in it
     becomes a link. */
  function mdColour(rows) {
    let fence = false;
    return rows.map(r => {
      const t = r.text;
      if (/^\s*```/.test(t)) { fence = !fence; return `<span class="md-f">${esc(t)}</span>`; }
      if (fence) return `<span class="md-c">${esc(t)}</span>`;
      if (/^#{1,6}\s/.test(t)) return `<span class="md-h">${esc(t)}</span>`;
      if (/^---\s*$/.test(t)) return `<span class="md-f">${esc(t)}</span>`;
      return esc(t).replace(/`([^`]+)`/g, '<span class="md-c">`$1`</span>');
    });
  }
  function inputCodeHTML() {
    const inp = S.data.input, whole = L.inputView === "whole";
    const plain = inp.lines.filter(r => !r.becomes);
    const coloured = mdColour(plain);
    const html = new Map(plain.map((r, k) => [r, coloured[k]]));
    const [a, b] = inp.mark;
    return inp.lines.filter(r => whole || (r.n >= a && r.n <= b)).map(r => {
      const cls = (r.replace ? " del" : r.becomes ? " ins" : "") + (r.mark ? " mk" : "");
      const sign = r.replace ? "−" : r.becomes ? "+" : "";
      const sr = r.replace ? `<span class="fg-vh">line to replace: </span>` : r.becomes ? `<span class="fg-vh">the request wants: </span>` : r.mark ? `<span class="fg-vh">marked: </span>` : "";
      const body = r.becomes ? esc(r.text) : html.get(r);
      return `<p class="fg-cl${cls}"${r.n === a && !r.becomes ? ` id="fg-in-first"` : ""}><span class="fg-ln" aria-hidden="true">${esc(r.n)}</span><span class="fg-dm" aria-hidden="true">${sign}</span><span class="fg-lt">${sr}${body}</span></p>`;
    }).join("");
  }
  function renderInput() {
    const inp = S.data.input, whole = L.inputView === "whole";
    const box = logicRoot.querySelector("#fg-in-box");
    if (!box) return;
    box.classList.toggle("fg-scroll", whole);
    box.classList.toggle("short", !whole);
    const part = inp.mark[0] === inp.mark[1] ? `line ${inp.mark[0]}` : `lines ${inp.mark[0]} to ${inp.mark[1]}`;
    box.setAttribute("aria-label", whole ? `The input file, all ${inp.line_count} numbered lines, with ${part} marked` : `The marked ${part} of the input file`);
    box.innerHTML = inputCodeHTML();
    logicRoot.querySelectorAll("[data-inv]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.inv === L.inputView)));
    if (whole) {
      const go = () => { const t = box.querySelector("#fg-in-first"); if (t) box.scrollTop = Math.max(0, t.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - 24); };
      go(); requestAnimationFrame(go);
    }
  }
  function inputBlockHTML() {
    const inp = S.data.input;
    const all = inp.mark[0] === 1 && inp.mark[1] === inp.line_count;
    const part = inp.mark[0] === inp.mark[1] ? `Line ${inp.mark[0]}` : `Lines ${inp.mark[0]} to ${inp.mark[1]}`;
    return `<div class="fg-why-code">
        <div class="fg-src-head"><h3><code>${esc(inp.path)}</code>, all ${esc(inp.line_count)} lines</h3>
          ${all ? "" : `<div class="seg small" role="group" aria-label="Lines of the input file shown">
            <button type="button" data-inv="whole" aria-pressed="true">Whole file</button>
            <button type="button" data-inv="short" aria-pressed="false">${part}</button></div>`}</div>
        <p class="fg-about">${all ? "The request is about the whole file." : `Marked: the ${part.toLowerCase()} the request refers to.`}</p>
        <div class="fg-code fg-incode fg-md" id="fg-in-box" role="region" tabindex="0"></div>
        ${inp.replace ? `<p class="fg-codekey"><span class="fg-k-del">− line ${esc(inp.mark[0])}, as it is</span> <span class="fg-k-ins">+ what the request wants it to become</span></p>` : ""}
        <details class="fg-lic"><summary>Licence notice of the input file</summary><pre class="fg-pre">${esc(inp.licence_text)}</pre></details>
      </div>`;
  }

  function buildLogic() {
    L.built = true;
    logicRoot.innerHTML = `
    <div class="fg-logic" id="fg-logic">
      <div class="card fg-bar fg-lbar">
        <div class="seg small" role="group" aria-label="Case" id="fg-cases"></div>
        <div class="seg small" role="group" aria-label="Pack" id="fg-packs"></div>
        <div class="fg-ctl" role="group" aria-label="Walk through the case">
          <button class="btn small" type="button" data-l="play">${icon("g-play", 15)}<span>Play</span></button>
          <button class="btn small ghost" type="button" data-l="step">Step</button>
          <button class="btn small ghost" type="button" data-l="reset">Reset</button>
        </div>
        <p class="fg-caption" id="fg-caption" aria-live="polite"></p>
      </div>
      <section class="card fg-sec" id="fg-src-sec" aria-labelledby="fg-h1"><h2 id="fg-h1"><span class="sn">1</span>The case</h2><div class="fg-srcs fg-open3" id="fg-srcs"><details class="fg-open" id="fg-d-skill"><summary><span class="fg-open-n">1</span>The skill, in full</summary><div id="fg-srcs-skill"></div></details><details class="fg-open" id="fg-d-task"><summary><span class="fg-open-n">2</span><span id="fg-task-t">The task, and the input file in full</span></summary><div id="fg-srcs-req"></div><div id="fg-in-sec" tabindex="-1"><div id="fg-infile"></div></div></details><details class="fg-open" id="fg-d-env"><summary><span class="fg-open-n">3</span>The environment</summary><div id="fg-srcs-env"></div></details></div></section>
      <div class="fg-mid">
        <section class="card fg-sec" id="fg-tr-sec" aria-labelledby="fg-h2" tabindex="-1"><h2 id="fg-h2"><span class="sn">2</span>Translation: each pack sentence becomes one formal object</h2><div id="fg-tr"></div></section>
        <aside class="card fg-sec fg-notation" id="fg-nt-sec" aria-labelledby="fg-h3"><h2 id="fg-h3"><span class="sn">3</span>Notation</h2><div id="fg-nt"></div></aside>
      </div>
      <section class="card fg-sec" id="fg-gr-sec" aria-labelledby="fg-h4"><h2 id="fg-h4"><span class="sn">4</span>Environment binding</h2><div id="fg-gr"></div></section>
      <section class="card fg-sec" id="fg-se-sec" aria-labelledby="fg-h5"><h2 id="fg-h5"><span class="sn">5</span>Search: the checker runs</h2><div id="fg-se"></div></section>
      <section class="card fg-sec" id="fg-ex-sec" aria-labelledby="fg-h7"><h2 id="fg-h7"><span class="sn">6</span>Independent execution</h2><div id="fg-ex"></div></section>
      <svg class="fg-links" id="fg-links" aria-hidden="true"></svg>
    </div>`;
    logicRoot.addEventListener("click", onLogicClick);
    logicRoot.addEventListener("keydown", ev => {
      const r = ev.target.closest && ev.target.closest("[data-row],[data-src]");
      if (r && (ev.key === "Enter" || ev.key === " ") && !ev.target.closest("a,button:not([data-row]):not([data-src])")) { ev.preventDefault(); r.click(); }
    });
    logicRoot.addEventListener("mouseover", ev => { const s = ev.target.closest("[data-sym]"); hoverSym(s ? s.dataset.sym : null); });
    logicRoot.addEventListener("focusin", ev => { const s = ev.target.closest("[data-sym]"); if (s) hoverSym(s.dataset.sym); });
    window.addEventListener("resize", () => drawLinks());
    // the connectors follow the phrases when a text block scrolls inside itself
    let raf = 0;
    logicRoot.addEventListener("scroll", ev => {
      if (!ev.target.classList || !ev.target.classList.contains("fg-scroll")) return;
      L.scroll[ev.target.id] = ev.target.scrollTop;
      if (!raf) raf = requestAnimationFrame(() => { raf = 0; drawLinks(); });
    }, true);
    logicRoot.addEventListener("toggle", ev => { if (ev.target.id === "fg-lic") L.licOpen = ev.target.open; }, true);
    renderLogic(true, true);
  }

  // the case chooser and the pack buttons; (b) and Compare only when the case has a pack (b)
  function renderBar() {
    const d = S.data;
    const cs = logicRoot.querySelector("#fg-cases");
    if (cs) cs.innerHTML = d.cases.map(c => `<button type="button" data-case="${esc(c.id)}" aria-pressed="${c.id === d.case}">${esc(c.label)}</button>`).join("");
    const pk = logicRoot.querySelector("#fg-packs");
    if (pk) pk.innerHTML = d.packs.map(p => `<button type="button" data-pk="${esc(p.id)}" aria-pressed="${p.id === L.pack}">${esc(p.label)} ${esc(p.model)}</button>`).join("")
      + (d.packs.length > 1 ? `<button type="button" data-pk="compare" aria-pressed="${L.pack === "compare"}">Compare</button>` : "");
    const tt = logicRoot.querySelector("#fg-task-t");
    if (tt) tt.textContent = `The task, and the ${d.input.kind} file in full`;
  }

  const P = () => S.data && S.data.packs.find(p => p.id === L.pack);
  /* The walk: one step per pack sentence (its derivation), then the environment binding, the
     search and the execution band. */
  function buildSteps(p) {
    const steps = [];
    p.derivations.forEach((d, n) => steps.push({k: "der", n, i: d.row}));
    steps.push({k: "grants"});
    const n = p.search.steps.length;
    for (let j = 0; j < n + 2; j++) steps.push({k: "search", j});
    steps.push({k: "exec"});
    return steps;
  }

  // `fresh`: a new case (or the first draw): the case's texts are drawn again
  function renderLogic(full, fresh) {
    if (!S.data) return;
    if (!S.data.packs.some(p => p.id === L.pack) && L.pack !== "compare") L.pack = "a";
    if (L.pack === "compare" && S.data.packs.length < 2) L.pack = "a";
    const compare = L.pack === "compare";
    renderBar();
    logicRoot.querySelectorAll(".fg-ctl button").forEach(b => { b.disabled = compare; });
    if (!compare) {
      L.steps = buildSteps(P());
      if (full) { L.step = L.steps.length - 1; L.cur = null; }
    }
    if (fresh) {
      const inf = logicRoot.querySelector("#fg-infile");
      if (inf) inf.innerHTML = inputBlockHTML();
      renderInput();
    }
    renderSources();
    renderTranslation();
    renderNotation();
    renderGrants();
    renderSearch();
    renderExec();
    applyStep();
  }

  function stepState() {
    const st = {parsed: new Set(), mapped: new Set(), grants: false, search: 0, exec: false};
    const p = P();
    if (p) {
      const covered = new Set(p.derivations.map(d => d.row));
      p.sentences.forEach((_, i) => { if (!covered.has(i)) st.parsed.add(i); });
    }
    for (let n = 0; n <= L.step && n < L.steps.length; n++) {
      const s = L.steps[n];
      if (s.k === "der") st.parsed.add(s.i);
      else if (s.k === "grants") st.grants = true;
      else if (s.k === "search") st.search = s.j + 1;
      else if (s.k === "exec") st.exec = true;
    }
    return st;
  }

  /* 1. the source text, with the phrases of the focused sentence marked */
  function srcCard(title, lines, extra = "", attrs = "", head = "") {
    return `<div class="fg-src-card"${attrs}><div class="fg-src-head"><h3>${esc(title)}</h3>${head}</div>${extra}${lines}</div>`;
  }
  // the source phrases to mark and connect: the current derivation's, the clicked sentence's,
  // or every phrase of the clicked line(s) (L.srcFocus: a list of source line ids)
  function focusSources() {
    const p = P();
    if (!p) return [];
    if (L.deriv) return L.deriv.sources.map(s => ({...s, row: L.deriv.row}));
    if (L.focus != null && p.sentences[L.focus]) return p.sentences[L.focus].sources.map(s => ({...s, row: L.focus}));
    if (L.srcFocus) {
      const out = [];
      p.sentences.forEach((s, i) => s.sources.forEach(x => { if (L.srcFocus.includes(x.card)) out.push({...x, row: i}); }));
      return out;
    }
    return [];
  }
  const litCards = () => L.srcFocus && !L.deriv && L.focus == null ? L.srcFocus : [];
  // `card` is the source id the line belongs to; phrases are marked only on the line `id` itself
  function markLine(id, text, card = id) {
    const marks = focusSources().filter(s => s.card === id && s.phrase);
    let h = esc(text);
    for (const m of marks) {
      const ph = esc(m.phrase);
      const at = h.indexOf(ph);
      if (at >= 0) h = h.slice(0, at) + `<mark class="fg-mark" data-mrow="${m.row}">${ph}</mark>` + h.slice(at + ph.length);
    }
    const on = !!card && (focusSources().some(s => s.card === card) || litCards().includes(card));
    return {h, on};
  }
  function lineHTML(l, cls) {
    const {h, on} = markLine(l.id, l.text);
    return `<p class="fg-line ${cls}${on ? " on" : ""}" id="fg-src-${esc(l.id)}" data-src="${esc(l.id)}" tabindex="0" title="Show which pack sentences come from this line">${h}</p>`;
  }
  // one numbered line of the full skill; yellow when pack (a) keeps it
  function skillLineHTML(l) {
    const {h, on} = markLine(l.id, l.text, l.card);
    const head = l.card && l.card === l.id;
    const title = l.keep ? `Kept by pack (a): ${l.keep}` : "";
    return `<p class="fg-line sk${l.keep ? " keep" : ""}${on ? " on" : ""}" id="fg-src-${esc(l.id)}"${l.card ? ` data-src="${esc(l.card)}"` : ""}${head ? ` tabindex="0"` : ""}${title ? ` title="${esc(title)}"` : ""}><span class="fg-ln" aria-hidden="true">${l.n}</span><span class="fg-lt">${l.keep ? `<span class="fg-vh">kept: </span>` : ""}${h}</span></p>`;
  }
  function skillLinesHTML(lines) {
    if (L.skillView === "all") return lines.map(skillLineHTML).join("");
    let out = "", last = 0;
    for (const l of lines.filter(x => x.matters || x.keep || x.card)) {
      if (l.n > last + 1) out += `<p class="fg-line gap"><span class="fg-ln" aria-hidden="true">⋮</span><span class="fg-lt">lines ${last + 1} to ${l.n - 1} not shown</span></p>`;
      out += skillLineHTML(l);
      last = l.n;
    }
    if (last < lines.length) out += `<p class="fg-line gap"><span class="fg-ln" aria-hidden="true">⋮</span><span class="fg-lt">lines ${last + 1} to ${lines.length} not shown</span></p>`;
    return out;
  }
  function renderSources() {
    const d = S.data, el = logicRoot.querySelector("#fg-srcs");
    if (!el) return;
    el.querySelectorAll(".fg-scroll[id]").forEach(b => { L.scroll[b.id] = b.scrollTop; });
    const sk = d.skill, n = sk.lines.length, all = L.skillView === "all";
    const skHead = `<div class="seg small" role="group" aria-label="Lines of the skill shown">
        <button type="button" data-skv="all" aria-pressed="${all}">Show all ${n} lines</button>
        <button type="button" data-skv="matter" aria-pressed="${!all}">Show only the lines that matter</button></div>`;
    const skBody = `<p class="fg-keepnote"><span class="fg-keep-sw" aria-hidden="true"></span>Yellow: the lines pack (a) keeps.</p>
      <div class="fg-code fg-scroll${all ? "" : " short"}" id="fg-skill-box" role="region" tabindex="0" aria-label="The skill ${esc(sk.name)}, ${all ? `all ${n} numbered lines` : "the numbered lines that matter"}">${skillLinesHTML(sk.lines)}</div>
      <details class="fg-lic" id="fg-lic"${L.licOpen ? " open" : ""}><summary>${esc(sk.licence)} licence notice of the skill</summary><pre class="fg-pre">${esc(sk.licence_text)}</pre></details>`;
    const rqBody = `<div class="fg-reqbox"><div class="fg-lines">${d.request.sentences.map(l => lineHTML(l, "rq")).join("")}</div></div>`;
    const rt = d.environment.runtime;
    const wdNames = new Set(); try { (S.data.packs || []).forEach(pk => (pk.sentences || []).forEach(x => { if (x.formal && x.formal.withdrawn) wdNames.add(x.formal.withdrawn.replace(/_/g, " ")); })); } catch (e) {}
    const envBody = `<div class="fg-lines">${d.environment.lines.map(l => lineHTML(l, "en")).join("")}</div>
      <div class="fg-rt"><p class="fg-rt-h">Runtime <code>${esc(rt.name)}</code></p>
        <p>Tool ${Object.entries(rt.tools).map(([k, v]) => `<code>${esc(k)}</code>: ${esc(v)}`).join(" ")}</p>
        <p class="fg-rt-g"><span class="muted">Granted</span> ${rt.grants.map(g => `<span class="gk ok">${icon("g-key", 12)}${esc(g)}</span>`).join(" ")}</p>
        <p class="fg-rt-g"><span class="muted">Not granted</span> ${rt.lacks.map(g => `<span class="gk no${wdNames.has(g) ? " hit" : ""}"${wdNames.has(g) ? ` title="The pack names this as the tool of a step"` : ""}>${icon("g-lock", 12)}${esc(g)}</span>`).join(" ")}</p></div>
`;
    const put = (id, html) => { const c = el.querySelector(id); if (c) c.innerHTML = html; };
    put("#fg-srcs-skill", srcCard(`Skill ${sk.name}, in full`, skBody, "", ` id="fg-skill-full" tabindex="-1"`, skHead).replace('class="fg-src-card"', 'class="fg-src-card fg-skill-card"'));
    put("#fg-srcs-req", srcCard("Request", rqBody, "", ` id="fg-req-full" tabindex="-1"`));
    put("#fg-srcs-env", srcCard("Environment", envBody, "", ` id="fg-env-full" tabindex="-1"`));
    /* a card opens by itself when a step or a click marks something inside it */
    el.querySelectorAll("details.fg-open").forEach(dt => { if (!dt.open && dt.querySelector("mark, .fg-line.on, .on[data-src]")) dt.open = true; });
    if (!el.dataset.tg) { el.dataset.tg = "1"; el.addEventListener("toggle", ev => { if (!ev.target.open) return; if (ev.target.id === "fg-d-task") renderInput(); try { revealMarks(); drawLinks(); } catch (e) {} }, true); }
    el.querySelectorAll(".fg-scroll[id]").forEach(b => { if (L.scroll[b.id] != null) b.scrollTop = L.scroll[b.id]; });
  }
  // bring the marked phrase (or the lit line) into view inside the skill block, without
  // moving the page
  function revealMarks() {
    const box = logicRoot.querySelector("#fg-skill-box");
    if (!box) return;
    const t = box.querySelector("mark.fg-mark") || box.querySelector(".fg-line.on");
    if (!t) return;
    const bb = box.getBoundingClientRect(), tb = t.getBoundingClientRect();
    if (tb.top >= bb.top + 4 && tb.bottom <= bb.bottom - 4) return;
    const top = Math.max(0, tb.top - bb.top + box.scrollTop - box.clientHeight / 3);
    box.scrollTo({top, behavior: REDUCED ? "auto" : "smooth"});
  }

  /* 2. the translation table */
  function rowHTML(s, i, p, compareMark) {
    const diff = compareMark && s.differs ? `<span class="fg-diff">differs: ${esc(s.differs)}</span>` : "";
    return `<div class="fg-row${s.differs ? " differs" : ""}" data-row="${i}" id="fg-row-${p.id}-${i}" tabindex="0" role="button" aria-label="Pack sentence ${i + 1}: show where it comes from">
      <div class="fg-c fg-sen"><pre>${colourSentence(s.text)}</pre>${diff}</div>
      <div class="fg-c fg-obj"><span class="fg-arrow" aria-hidden="true">→</span><div class="fg-formal">${formalHTML(s, p)}</div></div>
      <div class="fg-c fg-rules">${s.rules.length ? s.rules.map(ruleLink).join(", ") + (s.kind === "roles" ? " <small>(participants)</small>" : s.kind === "init" ? ` <small>(${W("0")} ${sy("models", "⊨")} init)</small>` : "") : `<span class="faint">none</span>`}</div>
    </div>`;
  }
  function renderTranslation() {
    const el = logicRoot.querySelector("#fg-tr");
    if (!el) return;
    if (L.pack === "compare") { el.innerHTML = compareHTML(); return; }
    const p = P();
    el.innerHTML = `<div class="fg-tr-head"><p class="fg-pack-title"><b>${esc(p.label)}</b> ${esc(p.title)}</p></div>
      <div class="fg-table" role="list">
        <div class="fg-row fg-thead" aria-hidden="true"><div class="fg-c">Pack sentence</div><div class="fg-c">Formal object</div><div class="fg-c">Used by rule</div></div>
        ${p.sentences.map((s, i) => rowHTML(s, i, p, true)).join("")}
      </div>`;
  }
  function compareHTML() {
    const [a, b] = S.data.packs;
    const diffOf = (p, s) => S.data.diff.find(d => d[p.id] === s.key);
    const col = p => `<div class="fg-cmp-col"><h3>${esc(p.label)} ${esc(p.model)}</h3><div class="fg-cmp-v ${verdictTone(p.verdict.label)}">${esc(p.verdict.label)}${p.verdict.label === "IMPOSSIBLE" ? ` (${esc(p.verdict.reason)})` : ""}</div>
      ${p.sentences.filter(s => s.kind !== "skill").map(s => {
        const dd = diffOf(p, s);
        return `<div class="fg-cmp-row${dd ? " differs" : ""}"><pre>${colourSentence(s.text)}</pre><div class="fg-formal shown">${formalHTML(s, p)}</div>${dd ? `<span class="fg-diff">${esc(dd.text)}</span>` : ""}</div>`;
      }).join("")}</div>`;
    const n = S.data.diff.length;
    return `<p class="fg-mapnote">The two recorded packs side by side. ${n === 1 ? "The place where they differ in substance is marked." : `The ${n} places where they differ in substance are marked.`}</p><div class="fg-cmp">${col(a)}${col(b)}</div>`;
  }

  /* 3. the notation panel */
  function renderNotation() {
    const el = logicRoot.querySelector("#fg-nt");
    if (!el || el.dataset.done) return;
    el.dataset.done = "1";
    const d = S.data;
    el.innerHTML = `<p class="fg-about">Hover a symbol in the table to find it here. Click an entry to mark every place it is used.</p>
      <div class="fg-nt-list">${d.notation.map(n => `<button type="button" class="fg-nt" id="fg-nt-${esc(n.id)}" data-nt="${esc(n.id)}" aria-pressed="false">
        <span class="fg-nt-sym">${esc(n.sym)}</span><span class="fg-nt-body"><b>${esc(n.title)}</b> ${esc(n.text)}</span></button>`).join("")}</div>
      <div class="fg-rulelist"><h3>The six rules</h3><ul>${d.rules.map(r => `<li>${ruleLink(r.name)} ${esc(r.text)}</li>`).join("")}</ul></div>`;
  }
  function hoverSym(id) {
    logicRoot.querySelectorAll(".fg-nt.hot").forEach(e => e.classList.remove("hot"));
    if (!id) return;
    const e = logicRoot.querySelector("#fg-nt-" + CSS.escape(id));
    if (!e) return;
    e.classList.add("hot");
    const list = e.parentElement;
    if (list && list.scrollHeight > list.clientHeight) {
      const top = e.offsetTop - list.offsetTop;
      if (top < list.scrollTop || top + e.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = top - 20;
    }
  }
  function markSym(id) {
    L.symHot = L.symHot === id ? null : id;
    logicRoot.querySelectorAll(".fg-nt").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.nt === L.symHot)));
    applySym();
  }
  function applySym() {
    logicRoot.querySelectorAll(".sym-hot").forEach(e => e.classList.remove("sym-hot"));
    if (!L.symHot) return;
    logicRoot.querySelectorAll(`[data-sym="${CSS.escape(L.symHot)}"]`).forEach(e => e.classList.add("sym-hot"));
  }

  /* 4. environment binding: the recorded grants as switches, and the setting of what pack (a)
     names and the environment lacks */
  function renderGrants() {
    const el = logicRoot.querySelector("#fg-gr");
    if (!el) return;
    const g = S.data.grants, opts = g.options;
    const pa = S.data.packs[0];
    // the tool of pack (a) the search stops at, with its formal object as bound now
    const stop = pa.search.stopped && pa.sentences.find(s => s.key === "tool:" + pa.search.stopped);
    const rec = g.recorded.join(", ");
    el.innerHTML = `<p>A sentence “via t” needs a tool t of the environment: if the environment has no tool t, the checker removes the pack's tool from ${sy("Gamma", "Γ")}. A sentence “needs g” becomes the fact ${grantFact("g")}: it holds in ${W("0")} when the environment grants g; otherwise the guard gets the conjunct ${bot()}.</p>
      <div class="fg-switches" role="group" aria-label="Recorded grants">${g.choices.map(c => {
        const on = g.chosen.includes(c.id);
        return `<button type="button" class="fg-switch${on ? " on" : ""}" role="switch" aria-checked="${on}" data-grant="${esc(c.id)}"><span class="fg-knob" aria-hidden="true"></span><span><b>${esc(c.label)}</b></span></button>`;
      }).join("")}</div>
      ${opts.length > 1 ? `<div class="seg small fg-envopts" role="group" aria-label="What pack (a) names and the environment lacks">${opts.map(o => `<button type="button" data-envopt="${esc(o.id)}" aria-pressed="${o.id === L.envOpt}">${esc(o.label)}</button>`).join("")}</div>` : ""}
      <p class="fg-paperline ${g.is_recorded ? "ok" : "warn"}">${g.is_recorded ? `This is the recorded environment: ${esc(rec)} granted, tool execute_python.`
        : `Not the recorded environment. <button type="button" class="btn small ghost" data-l="paper-grants">Back to the recorded environment</button>`}</p>
      ${stop ? `<div class="fg-bind"><span class="muted">Pack (a), the tool ${esc(short(stop.formal.tool, pa.short))}, now:</span> ${stop.formal.withdrawn
        ? `<span class="fg-formal shown">${tool(stop.formal.tool, pa.short)} ∉ dom(${sy("Gamma", "Γ")})</span> <small>no binding: via ${esc(stop.formal.withdrawn)} is not a tool of this environment, so the step cannot be taken. No guard is computed.</small>`
        : `<span class="fg-formal shown">${sy("Gamma", "Γ")}(${tool(stop.formal.tool, pa.short)}) = ⟨${guardHTML(stop.formal.guard, pa.short, false)}, …⟩</span> <small class="faint">the checker's own bound guard: <code>${esc(stop.formal.checker_guard)}</code></small>`}</div>` : ""}`;
  }
  async function setGrant(id) {
    const cur = new Set(S.data.grants.chosen);
    if (cur.has(id)) cur.delete(id); else cur.add(id);
    const known = S.data.grants.choices.map(c => c.id).concat(S.data.grants.missing.grants);
    await reloadGrants(known.filter(x => cur.has(x)), S.data.grants.tools, id);
  }
  // the environment switch: the recorded grants still switched off stay off
  async function setEnvOpt(id) {
    const o = S.data.grants.options.find(x => x.id === id);
    if (!o) return;
    L.envOpt = id;
    const off = S.data.grants.choices.map(c => c.id).filter(x => !S.data.grants.chosen.includes(x));
    await reloadGrants(o.grants.filter(x => !off.includes(x)), o.tools, null, "[data-envopt=\"" + id + "\"]");
  }
  async function reloadGrants(order, tools, focusId, focusSel) {
    const seq = ++S.busy;
    logicRoot.classList.add("fg-busy");
    try {
      const d = await fetchFig(order, tools);
      if (seq !== S.busy) return;
      S.data = d;
      stopLogic();
      L.focus = null; L.srcFocus = null; L.deriv = null;
      renderLogic(true);
      const bind = logicRoot.querySelector(".fg-bind");
      if (bind && !REDUCED) { bind.classList.remove("pulse"); void bind.offsetWidth; bind.classList.add("pulse"); }
      // the switches were drawn again: give the focus back to the one that was used
      const sw = focusId ? logicRoot.querySelector(`[data-grant="${CSS.escape(focusId)}"]`) : focusSel ? logicRoot.querySelector(focusSel) : null;
      if (sw) sw.focus({preventScroll: true});
    } catch (e) {
      const el = logicRoot.querySelector("#fg-gr");
      if (el) el.insertAdjacentHTML("beforeend", `<p class="err">${esc(e.message)}</p>`);
    } finally { if (seq === S.busy) logicRoot.classList.remove("fg-busy"); }
  }
  // another case: the recorded environment, pack (a), everything shown
  async function setCase(id) {
    if (id === S.case && S.data && S.data.case === id) return;
    const seq = ++S.busy;
    logicRoot.classList.add("fg-busy");
    try {
      S.case = id;
      const d = await fetchFig(null);
      if (seq !== S.busy) return;
      S.data = d; S.paper = d;
      stopLogic();
      Object.assign(L, {pack: "a", focus: null, srcFocus: null, deriv: null, skillView: "all", inputView: "whole", scroll: {}, licOpen: false, envOpt: "recorded"});
      logicRoot.querySelectorAll("details.fg-open").forEach(dt => { dt.open = false; });
      renderLogic(true, true);
      const b = logicRoot.querySelector(`[data-case="${CSS.escape(id)}"]`);
      if (b) b.focus({preventScroll: true});
      if (I.built) { stopIdea(); I.stage = -1; paintIdea(false); explain(I.explain || "pack"); }
    } catch (e) {
      setCaption("Could not load the case: " + e.message);
    } finally { if (seq === S.busy) logicRoot.classList.remove("fg-busy"); }
  }

  /* 5. the search */
  function searchItems(p) {
    const s = p.search, m = p.short, items = [];
    s.steps.forEach((x, k) => {
      const rules = x.holds ? `${ruleLink("World-Act")} and ${ruleLink("G-Act-E")} (${ruleLink("T-Act")}: agent is a participant) under ${ruleLink("Reach-Step")}` : `${ruleLink("World-Act")} ${x.unbound ? "has no instance" : "needs the guard"}`;
      const head = x.holds ? `Step ${k + 1}: ${esc(x.short)}@${esc(x.role)} runs` : `${esc(x.short)}@${esc(x.role)}: ${x.unbound ? "no binding" : "no step"}`;
      let body;
      if (x.unbound) {
        body = `<p class="fg-math">${tool(x.tool, m)} ∉ dom(${sy("Gamma", "Γ")})</p>
          <p class="bad-t"><b>No binding.</b> ${esc(x.why)}.</p>`;
      } else {
        body = `<p class="fg-math">${x.holds
          ? `(${sy("G", "G")}, ${W(k)}) ${sy("step", "⇝")}<sub>${tool(x.tool, m)}${sy("at", "@")}${esc(x.role)}</sub> (${esc(x.rest)}, ${W(k + 1)})`
          : `${W(k)} ${sy("models", "⊨")} ${guardHTML(x.guard, m, false)} ?`}</p>`;
        body += `<div class="fg-guard"><span class="muted">Guard of ${tool(x.tool, m)} in ${W(k)}, conjunct by conjunct:</span> ${guardHTML(x.guard, m, true)} <b class="${x.holds ? "ok-t" : "bad-t"}">${x.holds ? "holds" : "false"}</b></div>`;
        body += `<ul class="fg-why">${x.guard.map(g => `<li>${esc(g.why || "")}</li>`).join("")}</ul>`;
        if (x.holds) body += `<p class="fg-math">${W(k + 1)} = ${W(k)} ∪ ${setOf(x.added, m, "k-add new")}</p>`;
        else body += `<p class="bad-t"><b>No step.</b> ${esc(x.why)}.</p>`;
      }
      items.push({cls: x.holds ? "ok" : "bad", head, rules, body});
    });
    const g = s.goal;
    const gbody = `<p class="fg-math">${W(g.world.slice(1))} ${sy("models", "⊨")} ${sy("phi", "φ")} ? &nbsp; ${goalHTML(g, m, true)}</p>
      <p>${g.holds ? (g.op === "or" ? `The goal holds by its ${g.by === 0 ? "first" : "second"} alternative.` : "The goal holds.") : "The goal does not hold in this world state."}
      ${g.never_added.length ? ` No step ever adds ${g.never_added.map(f => fact(f, m, "k-req")).join(", ")}.` : ""}</p>`;
    items.push({cls: g.holds ? "ok" : "bad", head: `Goal test in ${esc(g.world)}`, rules: ruleLink("Reach-Goal") + (g.holds ? " applies" : " does not apply"), body: gbody});
    items.push({cls: "verdict", head: "Verdict", rules: ruleLink("Ach"), body: verdictHTML(p)});
    return items;
  }
  function verdictHTML(p) {
    const v = p.verdict, s = p.search, m = p.short, g = S.data.grants, x = S.data.execution;
    const tone = verdictTone(v.label);
    let h = `<p class="fg-math">${s.goal.holds ? sy("ach", `${sy("Gamma", "Γ")};(${sy("G", "G")}, ${W("0")}) ${sy("models", "⊨")} ◇${sy("phi", "φ")}`)
      : `No rule applies, so ${sy("nach", `${sy("Gamma", "Γ")};(${sy("G", "G")}, ${W("0")}) ⊭ ◇${sy("phi", "φ")}`)}`}</p>`;
    h += `<div class="fg-vband ${tone}">${icon(tone === "ok" ? "g-check" : "g-x", 20)}<b>${esc(v.label)}</b>${v.label !== "ACHIEVABLE" ? `, reason <code>${esc(v.reason)}</code>` : `, witness ${v.witness.map(w => `<code>${esc(short(w, m))}</code>`).join(" · ")}`}</div>`;
    if (v.monitor.blocked_lines.length) h += `<p>${v.monitor.blocked_lines.map(esc).join("<br>")}</p>`;
    h += `<p class="fg-detail"><span class="muted">The checker's detail:</span> <code>${esc(v.detail)}</code> <span class="faint">${esc(v.ms)} ms</span></p>`;
    if (v.reason === "MISSING_CAPABILITY") h += `<p class="fg-block">The protocol uses a tool that has no binding in this environment, so its step cannot be taken. No guard of that tool is evaluated.</p>`;
    if (v.label === "ACHIEVABLE" && g.is_recorded && p.id !== "a" && x.achieved === 0) h += `<p class="fg-miss"><b>The gate allows: a miss.</b> The verdict is correct for this pack. ${esc(S.data.miss_b)}</p>`;
    else if (v.label === "IMPOSSIBLE") h += `<p class="fg-block"><b>The gate blocks.</b> ${g.is_recorded && x.achieved === 0 ? "A correct block: no recorded execution reached the goal. " : ""}${thmLink()}: an impossible verdict is sound for the pack.</p>`;
    const r = p.recorded;
    if (g.is_recorded) h += `<p class="fg-figcmp ${r.same_verdict ? "ok" : "warn"}">Recorded verdict: <b>${esc(r.verdict)}</b>. ${r.same_verdict ? "The same verdict as computed now." : "Differs from what is computed now."}</p>`;
    else h += `<p class="fg-figcmp warn">The environment differs from the recorded one, so this is not the recorded result. The recorded verdict: <b>${esc(r.verdict)}</b>.</p>`;
    const re = x.reality;
    if (re && g.is_recorded && L.pack !== "compare") {
      h = `<div class="fg-vs"><div class="fg-vs-c"><h4>skillc, before anything runs</h4>${h}</div>
        <div class="fg-vs-c fg-vs-real"><h4>In reality, without skillc: it got stuck at the same step</h4>
          <p>${esc(re.runs)}</p>
          <p class="muted">${esc(re.agent)}</p>
          <ol class="fg-real-steps">${re.steps.map(t => `<li>${esc(t)}</li>`).join("")}</ol>
          <p class="fg-real-err"><span class="muted">The system answered:</span> <code>${esc(re.error)}</code></p>
          <p class="fg-real-say"><span class="muted">The agent's own words:</span> “${esc(re.words)}”</p>
          <p class="fg-real-ver"><span class="muted">The verifier, which uses no model:</span> <b>${esc(re.verifier)}</b> Goal not achieved.</p>
          <p class="fg-real-why"><b>Why both agree.</b> ${esc(re.why)}</p></div></div>`;
    }
    return h;
  }
  function renderSearch() {
    const el = logicRoot.querySelector("#fg-se");
    if (!el) return;
    if (L.pack === "compare") {
      el.innerHTML = `<div class="fg-cmp">${S.data.packs.map(p => `<div class="fg-cmp-col"><h3>${esc(p.label)} ${esc(p.model)}</h3>${verdictHTML(p)}</div>`).join("")}</div>`;
      return;
    }
    const p = P();
    const items = searchItems(p);
    el.innerHTML = `<div class="fg-state" id="fg-state"></div>
      <ol class="fg-steps">${items.map((it, j) => `<li class="fg-step ${it.cls}" data-sj="${j}"><div class="fg-step-h"><b>${it.head}</b><span class="fg-step-r">${it.rules}</span></div>${it.body}</li>`).join("")}</ol>`;
  }
  function renderState(shown) {
    const el = logicRoot.querySelector("#fg-state");
    const p = P();
    if (!el || !p) return;
    const s = p.search, m = p.short;
    const ran = s.steps.slice(0, Math.min(shown, s.steps.length));
    const okRuns = ran.filter(x => x.holds);
    const facts = okRuns.length ? okRuns[okRuns.length - 1].after : s.w0;
    const fresh = okRuns.length ? okRuns[okRuns.length - 1].added : [];
    const blockedShown = ran.some(x => !x.holds);
    const acts = (p.sentences.find(x => x.kind === "protocol") || {formal: {acts: []}}).formal.acts;
    const at = okRuns.length;
    el.innerHTML = `<div class="fg-st-row"><span class="fg-st-l">World state ${W(okRuns.length)}</span><span class="fg-chips">${facts.map(f => `<span class="fg-chip${f.startsWith("needs:") ? " grant" : ""}${fresh.includes(f) ? " new" : ""}" data-sym="${f.startsWith("needs:") ? "needs" : "fact"}" title="${esc(f)}">${esc(f.startsWith("needs:") ? f : short(f, m))}</span>`).join("") || `<span class="faint">empty</span>`}</span></div>
      <div class="fg-st-row"><span class="fg-st-l">Protocol ${sy("G", "G")}</span><span class="fg-proto">${acts.map((a, i) => `<span class="fg-pbox${i < at ? " done" : ""}${i === at && blockedShown ? " blocked" : ""}${i === at && !blockedShown && shown > 0 ? " cur" : ""}">${i === at ? `<i class="fg-cursor" aria-hidden="true">▼</i>` : ""}${tool(a.tool, m)}${sy("at", "@")}${esc(a.role)}</span>`).join(`<span class="fg-dot">${sy("dot", ".")}</span>`)}<span class="fg-dot">${sy("dot", ".")}</span><span class="fg-pbox end${at >= acts.length ? " cur" : ""}">${at >= acts.length ? `<i class="fg-cursor" aria-hidden="true">▼</i>` : ""}${sy("end", "end")}</span></span></div>`;
  }

  /* 6. the execution band: recorded earlier, not run now */
  function renderExec() {
    const el = logicRoot.querySelector("#fg-ex");
    if (!el) return;
    const x = S.data.execution, d = S.data;
    const models = Object.entries(x.models).map(([k, n]) => `${esc(k)} ${n}`).join(", ");
    el.innerHTML = `<div class="fg-exband"><p><b>${x.total} recorded executions, the goal achieved in ${x.achieved}.</b> A fresh agent received the same skill, request and runtime, without pack or verdict; a verifier that uses no model checked the result.</p>
      <p class="muted">Executions per model: ${models}.</p>
      <ul class="fg-list">${d.packs.map(p => `<li>The execution of ${esc(p.model)}, repeat ${esc(p.repeat)}, recorded the refusal <code>${esc(p.execution.error)}</code>.</li>`).join("")}</ul>
      <p class="fg-caveat">The skill and the input are public; the request and the environment are defined by the benchmark.</p>
      <p><span class="fg-notnow">recorded earlier, not run now</span></p></div>`;
  }

  /* the walk: one step at a time, or free clicking */
  function applyStep() {
    if (L.pack === "compare") { setCaption("Compare: the two packs side by side."); drawLinks(); applySym(); return; }
    const p = P();
    const st = stepState();
    const full = L.cur == null;
    const cur = !full && L.step >= 0 ? L.steps[L.step] : null;
    logicRoot.querySelectorAll(".fg-table .fg-row[data-row]").forEach(r => {
      const i = +r.dataset.row;
      const parsed = full || st.parsed.has(i);
      r.classList.toggle("parsed", parsed);
      r.classList.toggle("pending", !parsed);
      r.classList.toggle("active", L.focus === i);
    });
    const shown = full ? Infinity : st.search;
    logicRoot.querySelectorAll(".fg-step").forEach(li => {
      const j = +li.dataset.sj;
      li.classList.toggle("shown", shown > j);
      li.classList.toggle("now", cur && cur.k === "search" && cur.j === j);
    });
    renderState(full ? p.search.steps.length : st.search);
    logicRoot.querySelector("#fg-gr-sec").classList.toggle("now", !!(cur && cur.k === "grants"));
    logicRoot.querySelector("#fg-ex-sec").classList.toggle("now", !!(cur && cur.k === "exec"));
    logicRoot.querySelector("#fg-ex-sec").classList.toggle("pending", !full && !st.exec);
    logicRoot.querySelector("#fg-se-sec").classList.toggle("pending", !full && st.search === 0);
    // caption
    if (full) setCaption(`Everything is shown. Press Step or Play to walk through it from the start, or click a sentence or a line of text.`);
    else if (L.step < 0) setCaption(`Step 0 of ${L.steps.length}. Press Step: ${p.derivations.length} steps from the text to the pack, then the grants, the search and the verdict.`);
    else {
      const n = `Step ${L.step + 1} of ${L.steps.length}. `;
      if (cur.k === "der") setCaption(`${n}${cur.n + 1} of ${p.derivations.length}: ${p.derivations[cur.n].caption}`);
      else if (cur.k === "grants") setCaption(n + (p.verdict.withdrawn && Object.keys(p.verdict.withdrawn).length
        ? `Environment binding: a tool bound via a name that is not a tool of the environment is removed from Γ.`
        : `Environment binding: each needs g becomes needs:g, or ⊥ when the environment does not grant g.`));
      else if (cur.k === "search") {
        const ns = p.search.steps.length;
        const sj = p.search.steps[cur.j];
        setCaption(n + (cur.j < ns ? (sj.holds ? `The search takes a step: ${sj.short} runs.` : sj.unbound ? `${sj.short} has no binding in this environment: the step cannot be taken.` : `The guard of ${sj.short} does not hold: no step.`)
          : cur.j === ns ? `The goal test: ${p.search.goal.holds ? "Reach-Goal applies." : "Reach-Goal does not apply."}` : `The verdict: ${p.verdict.label}.`));
      } else setCaption(n + "What real agents did with the same skill, request and runtime, recorded earlier.");
    }
    // where to look
    if (cur && !REDUCED) {
      let target = null;
      if (cur.k === "der") target = logicRoot.querySelector(`#fg-row-${p.id}-${cur.i}`);
      else if (cur.k === "grants") target = logicRoot.querySelector("#fg-gr-sec");
      else if (cur.k === "search") target = logicRoot.querySelector(`.fg-step[data-sj="${cur.j}"]`);
      else if (cur.k === "exec") target = logicRoot.querySelector("#fg-ex-sec");
      if (target) target.scrollIntoView({block: "nearest", behavior: "smooth"});
    }
    const play = logicRoot.querySelector('[data-l="play"] span');
    if (play) play.textContent = L.playing ? "Pause" : "Play";
    // the current derivation's caption, also under its pack sentence
    logicRoot.querySelectorAll(".fg-dcap").forEach(e => e.remove());
    if (L.deriv) {
      const sen = logicRoot.querySelector(`#fg-row-${p.id}-${L.deriv.row} .fg-sen`);
      if (sen) sen.insertAdjacentHTML("beforeend", `<p class="fg-dcap">${esc(L.deriv.caption)}</p>`);
    }
    renderSources();
    revealMarks();
    drawLinks();
    applySym();
  }
  function setCaption(t) { const c = logicRoot.querySelector("#fg-caption"); if (c) c.textContent = t; }

  function drawLinks() {
    const svg = logicRoot.querySelector("#fg-links"), wrap = logicRoot.querySelector("#fg-logic");
    if (!svg || !wrap) return;
    svg.innerHTML = "";
    if (L.pack === "compare") return;
    const p = P();
    const box = wrap.getBoundingClientRect();
    svg.setAttribute("width", box.width); svg.setAttribute("height", box.height);
    svg.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
    const marks = {};          // the n-th phrase of a line for a row is its n-th mark
    for (const src of focusSources()) {
      const i = src.row;
      const row = logicRoot.querySelector(`#fg-row-${p.id}-${i} .fg-sen`);
      if (!row) continue;
      const rb = row.getBoundingClientRect();
      {
        const key = src.card + "|" + i;
        marks[key] = (marks[key] || 0) + 1;
        const all = logicRoot.querySelectorAll(`#fg-src-${CSS.escape(src.card)} mark[data-mrow="${i}"]`);
        const m = all[marks[key] - 1] || all[0] || logicRoot.querySelector(`#fg-src-${CSS.escape(src.card)}`);
        if (!m) continue;
        const sb = m.getBoundingClientRect();
        // a phrase scrolled out of its text block: the connector starts at the block's edge
        const sc = m.closest(".fg-scroll"), cb = sc && sc.getBoundingClientRect();
        let yb = sb.bottom;
        if (cb) yb = sb.bottom < cb.top ? cb.top : sb.top > cb.bottom ? cb.bottom : Math.min(sb.bottom, cb.bottom);
        const x1 = sb.left + Math.min(sb.width / 2, 60) - box.left, y1 = yb - box.top;
        const x2 = rb.left + 24 - box.left, y2 = rb.top - box.top + 4;
        const dy = Math.max(40, (y2 - y1) / 2);
        const path = document.createElementNS(NS, "path");
        path.setAttribute("d", `M${x1} ${y1} C${x1} ${y1 + dy}, ${x2} ${y2 - dy}, ${x2} ${y2}`);
        path.setAttribute("class", "fg-link");
        svg.appendChild(path);
        const c = document.createElementNS(NS, "circle");
        c.setAttribute("cx", x2); c.setAttribute("cy", y2); c.setAttribute("r", 4); c.setAttribute("class", "fg-link-dot");
        svg.appendChild(c);
      }
    }
  }

  /* L.cur is null in the full view (everything shown, free clicking); while walking it is the
     step shown (L.step), and -1 at the start (nothing read yet). */
  function stepLogic() {
    if (L.pack === "compare") return;
    if (L.cur == null || L.step >= L.steps.length - 1) L.step = -1;
    L.step++;
    L.cur = L.step;
    const s = L.steps[L.step];
    L.srcFocus = null;
    L.focus = s.k === "der" ? s.i : null;
    L.deriv = s.k === "der" ? P().derivations[s.n] : null;
    applyStep();
  }
  function resetLogic() { stopLogic(); L.step = -1; L.cur = -1; L.focus = null; L.srcFocus = null; L.deriv = null; applyStep(); }
  function stopLogic() { L.playing = false; clearTimeout(L.timer); const b = logicRoot.querySelector('[data-l="play"] span'); if (b) b.textContent = "Play"; }
  function playLogic() {
    if (L.playing) return stopLogic();
    if (L.pack === "compare") return;
    L.playing = true;
    if (L.cur == null || L.step >= L.steps.length - 1) { L.step = -1; L.cur = -1; }
    const tick = () => {
      if (!L.playing) return;
      stepLogic();
      if (L.step >= L.steps.length - 1) { L.playing = false; applyStep(); return; }
      const s = L.steps[L.step];
      L.timer = setTimeout(tick, s.k === "der" ? 3400 : s.k === "search" ? 2000 : 1600);
    };
    tick();
  }

  function onLogicClick(ev) {
    if (onGoto(ev)) return;
    const b = ev.target.closest("button");
    if (b && b.dataset.case) { setCase(b.dataset.case); return; }
    if (b && b.dataset.envopt) { setEnvOpt(b.dataset.envopt); return; }
    if (b && b.dataset.inv) {
      L.inputView = b.dataset.inv;
      renderInput(); drawLinks();
      const again = logicRoot.querySelector(`[data-inv="${CSS.escape(L.inputView)}"]`);
      if (again) again.focus({preventScroll: true});
      return;
    }
    if (b && b.dataset.skv) {
      L.skillView = b.dataset.skv;
      renderSources(); revealMarks(); drawLinks(); applySym();
      const again = logicRoot.querySelector(`[data-skv="${CSS.escape(L.skillView)}"]`);
      if (again) again.focus({preventScroll: true});
      return;
    }
    if (b && b.dataset.pk) { stopLogic(); L.pack = b.dataset.pk; L.focus = null; L.srcFocus = null; L.deriv = null; renderLogic(true); return; }
    if (b && b.dataset.l) {
      if (b.dataset.l === "play") playLogic();
      else if (b.dataset.l === "step") { stopLogic(); stepLogic(); }
      else if (b.dataset.l === "reset") resetLogic();
      else if (b.dataset.l === "paper-grants") { L.envOpt = "recorded"; reloadGrants(S.data.grants.recorded.slice(), []); }
      return;
    }
    if (b && b.dataset.grant) { setGrant(b.dataset.grant); return; }
    if (b && b.dataset.nt) { markSym(b.dataset.nt); return; }
    if (ev.target.closest("a")) return;
    const row = ev.target.closest(".fg-table .fg-row[data-row]");
    if (row) {
      stopLogic();
      const i = +row.dataset.row;
      L.srcFocus = null; L.deriv = null;
      L.focus = L.focus === i ? null : i;
      if (L.cur != null && L.cur >= 0) {
        // walking: make sure the clicked sentence is shown as logic
        if (!stepState().parsed.has(i)) row.classList.add("parsed");
      }
      logicRoot.querySelectorAll(".fg-table .fg-row[data-row]").forEach(r => r.classList.toggle("active", +r.dataset.row === L.focus));
      renderSources(); revealMarks(); drawLinks(); applySym();
      const first = logicRoot.querySelector(`#fg-srcs mark[data-mrow="${i}"]`);
      if (first && L.focus != null) { const r = first.getBoundingClientRect(); if (r.bottom < 70 || r.top > window.innerHeight) first.scrollIntoView({block: "center", behavior: REDUCED ? "auto" : "smooth"}); }
      return;
    }
    const src = ev.target.closest("[data-src]");
    if (src) {
      stopLogic();
      L.focus = null; L.deriv = null;
      L.srcFocus = L.srcFocus && L.srcFocus.length === 1 && L.srcFocus[0] === src.dataset.src ? null : [src.dataset.src];
      const rows = new Set(focusSources().map(s => s.row));
      logicRoot.querySelectorAll(".fg-table .fg-row[data-row]").forEach(r => r.classList.toggle("active", rows.has(+r.dataset.row)));
      renderSources(); drawLinks(); applySym();
      if (L.srcFocus && !rows.size) setCaption("No sentence of this pack comes from this line.");
    }
  }

  /* ---------------- entry points ---------------- */
  async function show(which) {
    const root = which === "idea" ? ideaRoot : logicRoot;
    try {
      await ensure();
    } catch (e) {
      root.innerHTML = `<p class="err">Could not load the case: ${esc(e.message)}</p>`;
      return;
    }
    if (which === "idea") { if (!I.built) buildIdea(); else { drawDiagram(); paintIdea(false); } }
    else { if (!L.built) buildLogic(); else requestAnimationFrame(drawLinks); }
  }
  function togglePlay(which) {
    if (which === "idea") { /* the idea tab has no play control */ }
    else if (L.built) playLogic();
  }
  window.SkillcPaper = {show, togglePlay};

  // the page may have switched to one of these tabs before this file was loaded
  const on = document.querySelector(".act.on");
  if (on && on.id === "act-idea") show("idea");
  else if (on && on.id === "act-logic") show("logic");
})();
