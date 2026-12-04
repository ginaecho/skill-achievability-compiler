/* The "Rules" and "Theorems" acts (static/formal.js, styles in static/formal.css).

   window.SkillcFormal.show("rules")    renders into #rules-root    (inside section#act-rules)
   window.SkillcFormal.show("theorems") renders into #theorems-root (inside section#act-theorems)

   Rendering is done once per root; a second call keeps what is there. A missing root is ignored.
   All content is static data in this file, copied from Appendices A to D of
   paper/skillachievability.tex. Nothing is fetched. The DOM is built node by node with
   createElement / createElementNS; the only markup ever parsed is two empty tags, read once to
   learn the MathML and SVG namespaces. Mathematics is native MathML. */
(function () {
  "use strict";
  const R = String.raw;
  const doc = document;
  const NSDOC = new DOMParser().parseFromString("<math></math><svg></svg>", "text/html");
  const MML = NSDOC.querySelector("math").namespaceURI;
  const SVGNS = NSDOC.querySelector("svg").namespaceURI;
  const REDUCED = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  /* ================================================================================== DOM */
  function setAttrs(n, attrs) {
    if (!attrs) return;
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "text") n.textContent = String(v);
      else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : String(v));
    }
  }
  function add(n, kids) {
    for (const k of kids.flat(Infinity)) {
      if (k == null || k === false) continue;
      n.appendChild(typeof k === "string" || typeof k === "number" ? doc.createTextNode(String(k)) : k);
    }
    return n;
  }
  function el(tag, attrs, ...kids) { const n = doc.createElement(tag); setAttrs(n, attrs); return add(n, kids); }
  function sv(tag, attrs, ...kids) { const n = doc.createElementNS(SVGNS, tag); setAttrs(n, attrs); return add(n, kids); }
  let uid = 0;
  const nextId = p => `fm-${p}-${++uid}`;

  /* ===================================================================== MathML from text
     A small TeX-like notation, used only for the formulas written in this file:
       letters -> <mi> (a metavariable, highlighted on hover when it has a meaning below)
       digits -> <mn>; any other character -> <mo>; {..} groups; x_y, x^y, x' (prime)
       \c{name} a concrete name (sans-serif)    \k{name} a keyword with a meaning (End, prt, ...)
       \r{p}    a role (sans-serif)             \it{pre} an italic name   \rm{apply} upright name
       \text{..} \sc{..} \op{..} \hat{x} \xto{label} \gphi \ach \achinit \bf{0} \{ \} \, \; \quad */
  const UPRIGHT = new Set(["Γ", "Λ", "Δ", "Φ", "Ψ", "Σ", "Ω", "Θ", "Π", "ℤ", "𝔹", "𝕄", "ℒ", "𝒞", "𝒜"]);
  const SYMBOL_MV = new Set(["⊨", "⊢", "↝", "‖"]);
  const TIGHT = new Set(["@", ".", "!", "?", "′", "^", "ˆ"]);
  const FENCES = new Set(["(", ")", "[", "]", "{", "}", "⟨", "⟩", "⟦", "⟧", "|", "‖"]);

  function parseMath(src) {
    const s = Array.from(src);
    let i = 0;
    const ws = () => { while (i < s.length && /\s/.test(s[i])) i++; };
    function raw() {
      ws();
      if (s[i] !== "{") throw new Error("formal.js: expected { in " + src);
      i++;
      let d = 1, out = "";
      while (i < s.length) {
        const c = s[i++];
        if (c === "{") d++;
        else if (c === "}" && --d === 0) return out;
        out += c;
      }
      throw new Error("formal.js: unbalanced braces in " + src);
    }
    function group() {
      ws();
      if (s[i] === "{") { i++; return {t: "mrow", kids: seq("}")}; }
      return atom();
    }
    function strip(n) { delete n.mv; (n.kids || []).forEach(strip); }
    function headOf(a) {
      if (a.mv) return a;
      if (/^m(sub|sup|subsup)$/.test(a.t) && a.kids[0].mv) return a.kids[0];
      return null;
    }
    function prime(a) {
      const h = headOf(a);
      const key = h ? h.mv + "′" : null;
      if (h) delete h.mv;
      const p = {t: "mo", text: "′"};
      const out = {t: "mrow", kids: [a, p]};
      if (key) out.mv = key;
      return out;
    }
    function postfix(a) {
      for (;;) {
        const c = s[i];
        if (c === "'") { i++; a = prime(a); continue; }
        if (c === "_" || c === "^") {
          i++;
          let sub = null, sup = null;
          if (c === "_") sub = group(); else sup = group();
          if (s[i] === "^" && !sup) { i++; sup = group(); }
          else if (s[i] === "_" && !sub) { i++; sub = group(); }
          a = sub && sup ? {t: "msubsup", kids: [a, sub, sup]} : sub ? {t: "msub", kids: [a, sub]} : {t: "msup", kids: [a, sup]};
          continue;
        }
        return a;
      }
    }
    function atom() {
      const c = s[i];
      if (c === "{") { i++; return {t: "mrow", kids: seq("}")}; }
      if (c === "\\") {
        i++;
        let name = "";
        if (/[A-Za-z]/.test(s[i] || "")) { while (i < s.length && /[A-Za-z]/.test(s[i])) name += s[i++]; }
        else name = s[i++];
        let r;
        switch (name) {
          case "c": return {t: "mi", text: raw(), cls: "fm-sf", normal: true};
          case "k": r = raw(); return {t: "mi", text: r, cls: "fm-sf", normal: true, mv: r};
          case "r": r = raw(); return {t: "mi", text: r, cls: "fm-sf fm-role", normal: true, mv: "role:" + r};
          case "it": r = raw(); return {t: "mi", text: r, cls: "fm-it", mv: r};
          case "rm": r = raw(); return {t: "mi", text: r, cls: "fm-rm", normal: true, mv: r};
          case "bf": r = raw(); return {t: "mn", text: r, cls: "fm-bf", mv: r};
          case "op": return {t: "mo", text: raw()};
          case "text": return {t: "mtext", text: raw()};
          case "sc": return {t: "mtext", text: raw(), cls: "fm-sc"};
          case "hat": return {t: "mover", accent: true, kids: [group(), {t: "mo", text: "ˆ"}]};
          case "xto": return {t: "mover", kids: [{t: "mo", text: "⟶", stretchy: false}, {t: "mrow", kids: [group()]}]};
          case "m": { const key = raw(); const g = group(); strip(g); g.mv = key; return g; }
          case "gphi": return {t: "msub", mv: "φgoal", kids: [{t: "mi", text: "φ"}, {t: "mi", text: "goal", cls: "fm-it"}]};
          case "ach": return {t: "mo", text: "⊨◇", mv: "⊨◇"};
          case "achinit": return {t: "msub", mv: "⊨◇init", kids: [{t: "mo", text: "⊨◇"}, {t: "mi", text: "init", cls: "fm-it"}]};
          case ",": return {t: "mspace", width: "0.17em"};
          case ";": return {t: "mspace", width: "0.28em"};
          case " ": return {t: "mspace", width: "0.33em"};
          case "quad": return {t: "mspace", width: "1em"};
          case "qquad": return {t: "mspace", width: "2em"};
          case "{": case "}": return {t: "mo", text: name};
          default: throw new Error("formal.js: unknown command \\" + name + " in " + src);
        }
      }
      i++;
      if (/[0-9]/.test(c)) { let t = c; while (i < s.length && /[0-9]/.test(s[i])) t += s[i++]; return {t: "mn", text: t}; }
      if (c === "~") return {t: "mspace", width: "0.5em"};
      if (/\p{L}/u.test(c)) return {t: "mi", text: c, mv: c, normal: UPRIGHT.has(c)};
      return {t: "mo", text: c, mv: SYMBOL_MV.has(c) ? c : undefined};
    }
    function seq(stop) {
      const out = [];
      for (;;) {
        ws();
        if (i >= s.length) { if (stop) throw new Error("formal.js: unclosed group in " + src); return out; }
        if (s[i] === stop) { i++; return out; }
        out.push(postfix(atom()));
      }
    }
    return seq(null);
  }

  function buildM(n) {
    const e = doc.createElementNS(MML, n.t);
    if (n.text != null) e.textContent = n.text;
    if (n.cls) e.setAttribute("class", n.cls);
    if (n.normal) e.setAttribute("mathvariant", "normal");
    if (n.width) e.setAttribute("width", n.width);
    if (n.accent) e.setAttribute("accent", "true");
    if (n.stretchy === false || (n.t === "mo" && FENCES.has(n.text))) e.setAttribute("stretchy", "false");
    if (n.t === "mo" && TIGHT.has(n.text)) { e.setAttribute("lspace", "0"); e.setAttribute("rspace", "0"); }
    if (n.mv && meaning(n.mv)) e.setAttribute("data-mv", n.mv);
    if (n.cls === "fm-sf" && n.text && Object.prototype.hasOwnProperty.call(TOOL_FULL, n.text)) e.setAttribute("title", "Tool " + TOOL_FULL[n.text] + " in the pack");
    for (const k of n.kids || []) e.appendChild(buildM(k));
    return e;
  }
  function math(src, display) {
    const m = doc.createElementNS(MML, "math");
    if (display) m.setAttribute("display", "block");
    const row = doc.createElementNS(MML, "mrow");
    parseMath(src).forEach(k => row.appendChild(buildM(k)));
    m.appendChild(row);
    return m;
  }
  /* Rich text: $math$, **bold**, *emphasis*, {{code}}. */
  function rich(str) {
    const out = [];
    const re = /\$([^$]+)\$|\*\*([^*]+)\*\*|\*([^*]+)\*|\{\{([^}]+)\}\}/g;
    let last = 0, m;
    while ((m = re.exec(str))) {
      if (m.index > last) out.push(str.slice(last, m.index));
      if (m[1] != null) out.push(math(m[1]));
      else if (m[2] != null) out.push(el("strong", {text: m[2]}));
      else if (m[3] != null) out.push(el("em", {text: m[3]}));
      else out.push(el("code", {text: m[4]}));
      last = re.lastIndex;
    }
    if (last < str.length) out.push(str.slice(last));
    return out;
  }
  const P = (str, cls) => el("p", {class: cls || null}, rich(str));

  /* ========================================================== what each symbol means */
  const MV = {
    "W": "A world state: which facts are true (B) and the value of each numeric variable (N).",
    "W′": "The world state after the step.",
    "B": "The facts that are true in the world state (also read as the set of true facts).",
    "B′": "The facts after the tool has run.",
    "N": "The value of each numeric variable in the world state.",
    "N′": "The values of the numeric variables after the tool has run.",
    "Γ": "The capability context: each tool the agent has, with its guard and its effect.",
    "Γ′": "A larger capability context: every tool of Γ, with the same guard and effect, and possibly more.",
    "a": "A tool (capability name). The worked example writes t.",
    "pre": "The guard of a tool: the formula that must hold before the tool can run.",
    "eff": "The effect of a tool: the add-list, the delete-list and the numeric updates ⟨Add, Del, Asg, Nd⟩.",
    "Add": "The add-list: the facts that become true when the tool runs.",
    "Del": "The delete-list: the facts that become false when the tool runs.",
    "Asg": "The deterministic numeric updates x := e of a tool.",
    "Nd": "The nondeterministic numeric updates of a tool: the new value is only constrained by a formula.",
    "apply": "Applies an effect to a world state. With a nondeterministic update it gives several possible world states.",
    "dom": "The domain: the tools (or the variables) for which a map is defined.",
    "sp": "The strongest postcondition: the most exact formula that is true after the effect, given the formula before.",
    "G": "A global type: the protocol of the whole session, seen from above.",
    "G′": "What remains of the protocol after the step.",
    "role:p": "A role (participant), here p.",
    "role:q": "A role (participant), here q.",
    "role:r": "A role (participant), here r.",
    "ℓ": "A message label: the name of the kind of message.",
    "I": "The set of branch indices that the protocol (and the sender) offers.",
    "J": "The set of labels that the receiver accepts; it may be larger than I.",
    "k": "The branch that is chosen.",
    "i": "A branch index.",
    "j": "A branch index of the receiver.",
    "φ": "A formula of the state logic.",
    "ψ": "A formula: a guard, or the checker's accumulated constraint on the numbers.",
    "φgoal": "The goal of the pack: the formula that must hold when the protocol is finished.",
    "Λ": "The label of a step: a message p ℓ q, or a tool use a@p.",
    "𝕄": "A session: named processes that run side by side.",
    "𝕄′": "The session after the step.",
    "P": "A process: the behaviour of one role.",
    "Q": "A process (here of the receiver).",
    "S": "The declared skill of a role: the process that the pack gives that role.",
    "init": "The formula that the initial world states satisfy.",
    "x": "A numeric variable, such as budget or fare.",
    "e": "A numeric expression.",
    "n": "A fixed integer written in the pack, such as 500.",
    "c": "A fixed integer, used only as a multiplier.",
    "p": "A fact (boolean predicate), such as booked.",
    "v": "A possible new value of a variable.",
    "End": "The finished protocol: nothing more happens.",
    "0": "The finished process: the role has nothing more to do.",
    "prt": "The participants: the roles of a protocol, of a step label, or of a session (the roles with something left to do).",
    "cap": "The steps (moves) that a protocol can make: all steps written somewhere in it.",
    "caps": "The tool names that a protocol uses.",
    "goal": "Goal-satisfying: control is at a goal marker or at the end, and the world state entails the goal.",
    "Pred": "The names of all facts; the same in every world state.",
    "Var": "The names of all numeric variables.",
    "ℒ": "The state logic: all formulas that its grammar allows.",
    "ℤ": "The integers.",
    "𝔹": "The two truth values, true and false.",
    "⊨": "Holds in: W ⊨ φ says that φ is true in W. Between two formulas it reads: the first entails the second.",
    "⊢": "Types / follows: the left side checks what is on the right.",
    "↝": "One step of a protocol together with its world state.",
    "‖": "Puts the roles of a session side by side.",
    "⊨◇": "Achievable: some run reaches a world state where the goal holds (◇ reads: possibly).",
    "⊨◇init": "Achievable from some initial world state that satisfies init.",
  };
  function baseKey(k) { return String(k).replace(/′+$/, ""); }
  function meaning(k) { return MV[k] || MV[baseKey(k)] || null; }

  /* ==================================================================== navigation */
  function revealTarget(target) {
    if (!target) return;
    const card = target.closest(".fm-card");
    if (card && card.fmSetOpen) card.fmSetOpen(true);
    if (target.hidden || (target.closest("[hidden]"))) {
      const root = target.closest(".fm");
      if (root && root.fmClearFilters) root.fmClearFilters();
    }
    let d = target.parentElement && target.parentElement.closest("details");
    while (d) { d.open = true; d = d.parentElement && d.parentElement.closest("details"); }
    if (target.tagName === "DETAILS") target.open = true;
  }
  function jump(tab, anchor) {
    if (tab === "act-rules") show("rules");
    if (tab === "act-theorems") show("theorems");
    const target = anchor ? doc.getElementById(anchor) : null;
    revealTarget(target);
    const D = window.SkillcDemo;
    if (D && typeof D.goto === "function") {
      try { D.goto(tab, anchor || undefined); } catch (e) { console.error(e); }
    } else if (target) {
      target.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"});
    } else {
      return false;
    }
    if (target) {
      if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
      setTimeout(() => { try { target.focus({preventScroll: true}); } catch (e) { /* old browser */ } }, REDUCED ? 0 : 350);
    }
    return true;
  }
  function linkBtn(label, tab, anchor, cls) {
    return el("button", {type: "button", class: "fm-link" + (cls ? " " + cls : ""), onclick: ev => {
      const ok = jump(tab, anchor);
      if (!ok) {
        const b = ev.currentTarget;
        b.title = "That act is not on this page.";
        b.classList.add("fm-dead");
      }
    }}, label);
  }
  const fig2Btn = () => linkBtn("See it used in the worked example →", "act-logic", null, "fm-fig2");

  /* ============================================================= the worked example
     Case command-development: install Example 1 of an input Markdown file as a personal slash
     command in the account's home directory. Recorded pack: claude-opus-5.5, repeat r1, final
     reply (compaction/reply-2.txt). Every value below was computed by parsing that pack with
     skillc.frontend.ce.parse_ce_detailed, binding it with skillc.frontend.runtime.bind_runtime to
     the frozen runtime python-readonly-home-container (tool execute_python; grants python,
     file_read, work_write), and running skillc.checker.check:
       verdict IMPOSSIBLE, reason MISSING_CAPABILITY,
       detail "protocol invokes undeclared capabilities: ['write_personal_command']";
       withdrawn: write_personal_command (via writable_home_directory, not a runtime tool);
       W0 = {needs:file_read}; read_example and resolve_home_directory have guard needs:file_read.
     What-if runs of the same pack (same functions, runtime changed by hand, not recorded):
       + tool writable_home_directory          -> IMPOSSIBLE, BLOCKED_GUARD (grant missing)
       + that tool and grant writable_home_directory -> ACHIEVABLE, witness read, resolve, write. */
  const TOOL_FULL = {read: "read_example", resolve: "resolve_home_directory", write: "write_personal_command"};
  const FIG2 = R`G = \c{read}@\c{agent}.\ \c{resolve}@\c{agent}.\ \c{write}@\c{agent}.\ \k{End}`;
  const G1 = R`\c{resolve}@\c{agent}.\ \c{write}@\c{agent}.\ \k{End}`;
  const G2 = R`\c{write}@\c{agent}.\ \k{End}`;
  const GOALF = R`\c{review_command_installed}`;
  const W0SET = R`\{\c{needs:file_read}\}`;
  const W1SET = R`W_0 ∪ \{\c{example_read}\}`;
  const W2SET = R`\{\c{needs:file_read},\c{example_read},\c{home_resolved}\}`;
  const CHECKER_DETAIL = "protocol invokes undeclared capabilities: ['write_personal_command']";

  /* ================================================================ the rules, as data
     prem: [{f: formula, say: what it demands}], concl: formula, plain: plain reading.
     inst: Figure 2 instances [{label, ok, prem: [{f, ok, why}], concl, note}].
     thms: ids of the results that use the rule. */
  const RULES = {
    worldAct: {
      id: "rule-world-act", name: "World-Act", kind: "world transition", fig: true,
      prem: [
        {f: R`W ⊨ \it{pre}_a`, say: R`The guard of the tool $a$ holds in the current world state $W$. The guard is looked up in $Γ$, so this presupposes $a ∈ \rm{dom}(Γ)$: a tool the agent does not have can never fire.`},
        {f: R`W' ∈ \rm{apply}(\it{eff}_a,W)`, say: R`$W'$ is one world state that the effect of $a$ can leave: add the add-list, remove the delete-list, update the numbers. With a nondeterministic update there are several such $W'$; this is why the rule says $∈$ and not $=$.`},
      ],
      concl: R`⟨W⟩\;a\;⟨W'⟩`,
      plain: R`A tool can run only when its guard holds in the current world state; afterwards the add-list is added (and the delete-list removed, and the numbers updated). $⟨W⟩\,a\,⟨W'⟩$ reads: from $W$ the tool $a$ can run, and it leaves $W'$.`,
      where: [
        {m: R`\rm{apply}(\it{eff}_a,⟨B,N⟩) = ⟨B',N'⟩,\qquad B' = (B ∪ \it{Add}_a) ∖ \it{Del}_a`},
        {cases: R`N'(x) =`, rows: [
          [R`⟦\it{Asg}_a(x)⟧_N`, R`\text{if}\ x ∈ \rm{dom}(\it{Asg}_a)`],
          [R`v\ \text{with}\ ⟨B,N[x↦v]⟩ ⊨ \it{Nd}_a(x)`, R`\text{if}\ x ∈ \rm{dom}(\it{Nd}_a)`],
          [R`N(x)`, R`\text{otherwise (frame)}`],
        ]},
        R`$⟦e⟧_N$ is the integer value of $e$ with each variable read from $N$, the numbers *before* the tool runs. With several variables in $\rm{dom}(\it{Nd}_a)$, each constraint is checked with only its own variable updated.`,
      ],
      inst: [
        {label: "read in W₀: the tool runs", ok: true,
          prem: [
            {f: R`W_0 ⊨ \c{needs:file_read}`, ok: true, why: R`The pack binds read (full name read_example) via execute_python, which the environment has, and says it *needs file_read*. The guard is $\c{needs:file_read}$, and $W_0 = ${W0SET}$ because the environment grants file_read.`},
            {f: R`W_1 = ${W1SET} ∈ \rm{apply}(\it{eff}_{\c{read}},W_0)`, ok: true, why: R`The add-list of read is $\{\c{example_read}\}$; the delete-list and the numeric updates are empty.`},
          ],
          concl: R`⟨W_0⟩\;\c{read}\;⟨W_1⟩`,
          note: R`resolve (resolve_home_directory) runs the same way in $W_1$: same guard, add-list $\{\c{home_resolved}\}$, so $W_2 = ${W2SET}$.`},
        {label: "write in W₂: no instance, the tool is not in Γ", ok: false,
          prem: [
            {f: R`W_2 ⊨ \it{pre}_{\c{write}}`, ok: false, why: R`There is nothing to evaluate: the rule looks the guard up in $Γ$, and $\c{write} ∉ \rm{dom}(Γ)$. The pack binds write (write_personal_command) *via writable_home_directory*, but the only tool of this environment is execute_python, so the checker removes write from $Γ$. Its guard in the pack, $\c{example_read} ∧ \c{home_resolved}$, would hold in $W_2$: the guard is not what fails, and no $⊥$ is written.`},
          ],
          concl: R`⟨W_2⟩\;\c{write}\;⟨W'⟩`, note: R`No $W'$ exists: in this environment the tool does not exist, so World-Act has no instance for it (rule T-Miss: missing capability).`},
      ],
      thms: ["lem-3", "thm-3"],
    },
    sComm: {
      id: "rule-s-comm", name: "S-Comm", kind: "session step",
      prem: [{f: R`k ∈ I ⊆ J`, say: R`The sender $\r{p}$ picks the label $ℓ_k$ from the labels it may send ($I$), and the receiver $\r{q}$ can receive every label that $\r{p}$ may send ($I ⊆ J$).`}],
      concl: R`(\r{p}[\r{q}!\{ℓ_i.P_i\}_{i∈I}] ‖ \r{q}[\r{p}?\{ℓ_j.Q_j\}_{j∈J}] ‖ 𝕄;W)\ \xto{\r{p}\,ℓ_k\,\r{q}}\ (\r{p}[P_k] ‖ \r{q}[Q_k] ‖ 𝕄;W)`,
      plain: R`One message, sent and received in one step. $\r{p}$ continues as $P_k$ and $\r{q}$ as $Q_k$; the label of the step is $\r{p}\,ℓ_k\,\r{q}$. The world state stays $W$: a message changes no fact.`,
      where: [R`Here $‖$ is commutative and associative, and $\r{p}[\bf{0}] ‖ 𝕄 ≡ 𝕄$. A configuration that has not terminated and has no successor is *stuck*.`],
      thms: ["thm-4", "thm-5"],
    },
    sAct: {
      id: "rule-s-act", name: "S-Act", kind: "session step",
      prem: [{f: R`⟨W⟩\;a\;⟨W'⟩`, say: R`The tool $a$ can run in $W$ and leaves $W'$ (rule World-Act).`}],
      concl: R`(\r{p}[a.\,P] ‖ 𝕄;W)\ \xto{a@\r{p}}\ (\r{p}[P] ‖ 𝕄;W')`,
      plain: R`One tool use in the running session. Role $\r{p}$ has the process $a.P$: it uses the tool and continues as $P$, and the world state becomes $W'$. The label of the step is $a@\r{p}$.`,
      thms: ["thm-4", "thm-5"],
    },
    gCommE: {
      id: "rule-g-comm-e", name: "G-Comm-E", kind: "global type, head rule",
      prem: [{f: R`k ∈ I`, say: R`One of the branches that the protocol offers is picked.`}],
      concl: R`(\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I},\,W)\ ↝_{\r{p}\,ℓ_k\,\r{q}}\ (G_k,\,W)`,
      plain: R`The protocol starts with a message from $\r{p}$ to $\r{q}$. It continues as the chosen branch $G_k$, and the world state does not change.`,
      thms: ["thm-5", "thm-6"],
    },
    gActE: {
      id: "rule-g-act-e", name: "G-Act-E", kind: "global type, head rule", fig: true,
      prem: [{f: R`⟨W⟩\,a\,⟨W'⟩`, say: R`The tool $a$ can run in $W$ and leaves $W'$ (rule World-Act): its guard holds in $W$.`}],
      concl: R`(a@\r{p}.\,G,\,W)\ ↝_{a@\r{p}}\ (G,\,W')`,
      plain: R`Moves the protocol past one tool use. The protocol starts with $a@\r{p}$; if the tool can run, the protocol continues as $G$ in the world state $W'$. If the guard of $a$ does not hold in $W$, the rule does not apply and the protocol cannot move past the tool use: this is how a blocked guard stops the search.`,
      inst: [
        {label: "read: the protocol moves on", ok: true,
          prem: [{f: R`⟨W_0⟩\,\c{read}\,⟨W_1⟩`, ok: true, why: R`By World-Act, as in its first instance.`}],
          concl: R`(\c{read}@\c{agent}.\,G_1,\,W_0)\ ↝_{\c{read}@\c{agent}}\ (G_1,\,W_1)`,
          note: R`Here $G_1 = ${G1}$, the rest of the protocol. The same rule on resolve takes $(G_1,W_1)$ to $(G_2,W_2)$.`},
        {label: "write: the protocol cannot move", ok: false,
          prem: [{f: R`⟨W_2⟩\,\c{write}\,⟨W'⟩`, ok: false, why: R`No such $W'$: write has no entry in $Γ$ for this environment, so World-Act has no instance.`}],
          concl: R`(\c{write}@\c{agent}.\,\k{End},\,W_2)\ ↝_{\c{write}@\c{agent}}\ (\k{End},\,W')`,
          note: R`Here $G_2 = ${G2}$. The protocol's last step cannot be taken, so the protocol never reaches $\k{End}$.`},
      ],
      thms: ["thm-4", "thm-6"],
    },
    gGoalE: {
      id: "rule-g-goal-e", name: "G-Goal-E", kind: "global type, head rule",
      prem: [{f: R`W ⊨ φ`, say: R`The formula $φ$ of the goal marker holds in the current world state.`}],
      concl: R`(✓φ.\,G,\,W)\ ↝_{✓φ}\ (G,\,W)`,
      plain: R`Removes a goal marker when its formula holds; the world state does not change. If the formula does not hold, the protocol cannot move past the marker: in the achievability search an unsatisfied goal marker blocks that path.`,
      thms: ["thm-6"],
    },
    gCommI: {
      id: "rule-g-comm-i", name: "G-Comm-I", kind: "global type, interleaving rule",
      prem: [
        {f: R`∀i∈I.\ ((G_i,W) ↝_Λ (G_i',W')\ ∧\ Λ ∈ \k{cap}(G_i))`, say: R`Every branch $G_i$ can make the same step $Λ$, reaching the same world state $W'$, and $Λ$ is a step that the branch really offers. This is needed because the roles of $Λ$ do not know which branch $\r{p}$ will choose.`},
        {f: R`\k{prt}(Λ) ∩ \{\r{p},\r{q}\} = ∅`, say: R`The roles of $Λ$ are neither $\r{p}$ nor $\r{q}$: they take no part in the message.`},
      ],
      concl: R`(\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I},\,W)\ ↝_Λ\ (\r{p}→\r{q}:\{ℓ_i.G_i'\}_{i∈I},\,W')`,
      plain: R`A step that is written later in the protocol, by other roles, happens before the message from $\r{p}$ to $\r{q}$. The message stays the first construct, and the step is removed from every branch. For communication $W' = W$, which is the only case needed.`,
      thms: ["lem-4", "thm-4", "thm-5"],
    },
    gActI: {
      id: "rule-g-act-i", name: "G-Act-I", kind: "global type, interleaving rule",
      prem: [
        {f: R`(G,W) ↝_Λ (G',W')`, say: R`The rest $G$ of the protocol can make the step $Λ$.`},
        {f: R`Λ ∈ \k{cap}(G)`, say: R`$Λ$ is a step that $G$ really offers.`},
        {f: R`\k{prt}(Λ) ∩ \{\r{p}\} = ∅`, say: R`The role $\r{p}$ of the head takes no part in $Λ$.`},
      ],
      concl: R`(a@\r{p}.\,G,\,W)\ ↝_Λ\ (a@\r{p}.\,G',\,W')`,
      plain: R`A step of the rest $G$, made by roles other than $\r{p}$, can happen before $\r{p}$ uses the tool; the tool use stays first. One role always does its own steps in the written order.`,
      thms: ["lem-4", "thm-4", "thm-5"],
    },
    gGoalF: {
      id: "rule-g-goal-f", name: "G-Goal-F", kind: "global type, fused goal rule",
      prem: [
        {f: R`W ⊨ φ`, say: R`The goal formula holds now, in the world state where the next step occurs.`},
        {f: R`(G,W) ↝_Λ (G',W')`, say: R`The rest $G$ can make the step $Λ$.`},
      ],
      concl: R`(✓φ.\,G,\,W)\ ↝_Λ\ (G',\,W')`,
      plain: R`Removes the marker and makes the next step in one single transition, so a marker never appears as a step of its own when a protocol is compared with a running session. No goal-stability assumption is needed.`,
      thms: ["thm-4", "thm-5"],
    },
    tEff: {
      id: "rule-t-eff", name: "T-Eff", kind: "capability typing",
      prem: [
        {f: R`Γ(a) = ⟨\it{pre},\it{eff}⟩`, say: R`The tool $a$ is in the capability context, with the guard $\it{pre}$ and the effect $\it{eff}$.`},
        {f: R`φ ⊨ \it{pre}`, say: R`The formula $φ$ entails the guard: every world state that satisfies $φ$ satisfies the guard.`},
      ],
      concl: R`Γ ⊢ \{φ\}\,a\,\{\rm{sp}(φ,\it{eff})\}`,
      plain: R`If $φ$ guarantees the guard of $a$, then after $a$ the strongest postcondition $\rm{sp}(φ,\it{eff})$ of its STRIPS effect holds.`,
      thms: [],
    },
    tMiss: {
      id: "rule-t-miss", name: "T-Miss", kind: "capability typing",
      prem: [{f: R`a ∉ \rm{dom}(Γ)`, say: R`The tool $a$ is not in the capability context: the agent does not have it.`}],
      concl: R`Γ ⊢ a\ ▷\ ✗\ (\sc{Missing_Capability})`,
      plain: R`Fires on hallucinated planning: the plan names a tool that the context does not grant, and achievability is refuted without any search.`,
      where: [R`The proofs add that the checker answers Impossible with this reason only when every path to the goal needs a missing tool, or no protocol over $Γ$ can reach the goal, or the search, which treats a step with a missing tool as a dead end, finds no goal state.`],
      thms: [],
    },
    tEnd: {
      id: "rule-t-end", name: "T-End", kind: "direct conformance",
      prem: [],
      concl: R`\k{End} ⊢ (\r{p}[\bf{0}];W)`,
      plain: R`The finished protocol types a single idle role, and, through $\r{p}[\bf{0}] ‖ 𝕄 ≡ 𝕄$, any session all of whose roles have finished. It is the base case of the participant invariant.`,
      thms: ["lem-5", "thm-4", "thm-5"],
    },
    tAct: {
      id: "rule-t-act", name: "T-Act", kind: "direct conformance", fig: true,
      prem: [
        {f: R`∃W'.\ ⟨W⟩\,a\,⟨W'⟩`, say: R`There is at least one world state $W'$ that the tool $a$ can leave from $W$. In short, the tool can run now: it is available and its guard holds in $W$.`},
        {f: R`∀W'.\ ⟨W⟩\,a\,⟨W'⟩ ⟹ G ⊢ (\r{p}[P] ‖ 𝕄;W')`, say: R`For every world state $W'$ that the tool can leave, the rest of the session ($\r{p}$ continues as $P$, the others as $𝕄$) follows the rest of the protocol $G$ from $W'$. In short: whatever the tool produces, what remains is still correct.`},
        {f: R`\k{prt}(G) ∪ \{\r{p}\} = \k{prt}(𝕄) ∪ \{\r{p}\}`, say: R`The roles that the rest of the protocol still mentions are the roles that are still running. $\r{p}$ is added on both sides, because $\r{p}$ may or may not have more to do.`},
      ],
      concl: R`a@\r{p}.\,G ⊢ (\r{p}[a.\,P] ‖ 𝕄;W)`,
      plain: R`The protocol starts with the tool use $a@\r{p}$ (role $\r{p}$ uses the tool $a$), and the process of $\r{p}$ starts with the same tool use. The type $a@\r{p}.G$ is checked before the action, in $W$; the rest $G$ is checked after it, in $W'$. It also checks that the role that uses the tool is a participant. Without the first premise, a tool that can never run would pass, because a statement about every member of an empty collection is true.`,
      inst: [
        {label: "read in W₀", ok: false,
          prem: [
            {f: R`∃W'.\ ⟨W_0⟩\,\c{read}\,⟨W'⟩`, ok: true, why: R`Yes: $W' = W_1$.`},
            {f: R`∀W'.\ ⟨W_0⟩\,\c{read}\,⟨W'⟩ ⟹ G_1 ⊢ (\c{agent}[P_1];W')`, ok: false, why: R`The only $W'$ is $W_1$, so the rest must type at $W_1$. It does not: resolve types at $W_1$ only if write types at $W_2$, and the next instance fails there.`},
            {f: R`\k{prt}(G_1) ∪ \{\c{agent}\} = \{\c{agent}\} = \k{prt}(𝕄) ∪ \{\c{agent}\}`, ok: true, why: R`The participants premise: $\k{prt}(G) = \{\c{agent}\}$. The pack also declares the role user, but no step of the protocol uses it, so it is not a participant; there are no other running roles ($𝕄$ is empty).`},
          ],
          concl: R`\c{read}@\c{agent}.\,G_1 ⊢ (\c{agent}[\c{read}.\,P_1];W_0)`,
          note: R`$P_1$ stands for the rest of the agent's process. The example does not show the process; any process that starts with read gives the same result.`},
        {label: "write in W₂: the first premise fails", ok: false,
          prem: [{f: R`∃W'.\ ⟨W_2⟩\,\c{write}\,⟨W'⟩`, ok: false, why: R`No: write has no entry in $Γ$ for this environment (it is bound via writable_home_directory, which is not one of its tools), so there is no World-Act instance for it at all.`}],
          concl: R`\c{write}@\c{agent}.\,\k{End} ⊢ (\c{agent}[\c{write}.\,P_3];W_2)`,
          note: R`So conformance fails too, in the same place as the search. This first premise is what stops a tool that can never run from passing.`},
      ],
      thms: ["lem-5", "thm-4", "thm-5"],
    },
    tGoal: {
      id: "rule-t-goal", name: "T-Goal", kind: "direct conformance",
      prem: [
        {f: R`G ⊢ (𝕄;W)`, say: R`The session follows the rest of the protocol from $W$.`},
        {f: R`W ⊨ φ`, say: R`The goal formula holds in $W$, at this point of the protocol.`},
        {f: R`\k{prt}(G) = \k{prt}(𝕄)`, say: R`The protocol and the session have exactly the same roles.`},
      ],
      concl: R`✓φ.\,G ⊢ (𝕄;W)`,
      plain: R`Goal markers are consumed at typing time: the checker removes a marker when it meets it, and the running agents never see it.`,
      thms: ["lem-5", "thm-4", "thm-5"],
    },
    tComm: {
      id: "rule-t-comm", name: "T-Comm", kind: "direct conformance",
      prem: [
        {f: R`G_i ⊢ (\r{p}[P_i] ‖ \r{q}[Q_i] ‖ 𝕄;W)`, say: R`Branch $G_i$ types the session in which $\r{p}$ continues as $P_i$ and $\r{q}$ as $Q_i$, with the *same* other roles $𝕄$.`},
        {f: R`∀i ∈ I ⊆ J`, say: R`The previous premise holds for every branch $i$ that the protocol declares; the receiver may accept more labels than the protocol uses ($I ⊆ J$).`},
        {f: R`\k{prt}(\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I}) = \k{prt}(𝕄) ∪ \{\r{p},\r{q}\}`, say: R`The roles of the protocol are the other roles plus $\r{p}$ and $\r{q}$.`},
      ],
      concl: R`\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I} ⊢ (\r{p}[\r{q}!\{ℓ_i.P_i\}_{i∈I}] ‖ \r{q}[\r{p}?\{ℓ_j.Q_j\}_{j∈J}] ‖ 𝕄;W)`,
      plain: R`Types a message with a choice. The sender offers exactly the protocol's branches; the receiver may accept more (the one subtyping direction that is kept). Checking every branch against the same bystanders $𝕄$ means that a role that cannot see the choice must behave the same in all branches; otherwise no derivation exists, so the rule fails closed.`,
      thms: ["lem-5", "thm-4", "thm-5"],
    },
    ach: {
      id: "rule-ach", name: "Ach", kind: "achievability judgment", fig: true,
      prem: [
        {f: R`\k{caps}(G) ⊆ \rm{dom}(Γ)`, say: R`Every tool that the protocol names is in $Γ$: no hallucinated tools.`},
        {f: R`∃W_0 ⊨ \it{init}.\ \ G ⊢ (\r{p}_1[S_{\r{p}_1}] ‖ ⋯ ‖ \r{p}_n[S_{\r{p}_n}];W_0)\ ∧\ Γ;(G,W_0) \ach \gphi`, say: R`There is an initial world state $W_0$ that satisfies $\it{init}$, from which the declared skills of all roles follow the protocol (deadlock-free, every tool call guarded), *and* from which the same world reaches the goal.`},
      ],
      concl: R`Γ ⊢ \{S_{\r{p}}\}_{\r{p}}\ :\ G\ ▷\ ◇\gphi`,
      plain: R`The top rule that combines these checks. Here $\{\r{p}_1,…,\r{p}_n\} = \k{prt}(G)$: one declared skill per role. The reachability half is decided on $Γ$ and $G$ alone, before any skill is known, so the checker can run on the pack the moment it exists; conformance is checked separately once the skills are declared.`,
      inst: [
        {label: "the whole pack of the worked example", ok: false,
          prem: [
            {f: R`\k{caps}(G) = \{\c{read},\c{resolve},\c{write}\} ⊆ \rm{dom}(Γ) = \{\c{read},\c{resolve}\}`, ok: false, why: R`The pack declares all three tools, but $Γ$ is the capability context of *this environment*: write is bound via writable_home_directory, which is not a tool here (the only one is execute_python), so it is not in $\rm{dom}(Γ)$. This premise already fails.`},
            {f: R`∃W_0 ⊨ \it{init}.\ \ …\ ∧\ Γ;(G,W_0) \ach \gphi`, ok: false, why: R`With $W_0 = ${W0SET}$ the search reaches $W_2$ after read and resolve and stops at write, so $Γ;(G,W_0) \ach \gphi$ fails (see Reach-Step). Conformance fails there too (see T-Act).`},
          ],
          concl: R`Γ ⊢ \{S_{\r{p}}\}_{\r{p}}\ :\ G\ ▷\ ◇\gphi`,
          note: R`The checker returns **Impossible**, reason {{MISSING_CAPABILITY}}, detail {{${CHECKER_DETAIL}}}. It is not a blocked guard: no $⊥$ is involved. The recorded environment also does not grant writable_home_directory, so even a tool of that name would leave the guard blocked.`},
      ],
      thms: ["thm-3", "prop-1"],
    },
    reachGoal: {
      id: "rule-reach-goal", name: "Reach-Goal", kind: "reachability", fig: true,
      prem: [
        {f: R`W ⊨ \gphi`, say: R`The goal holds in the current world state.`},
        {f: R`G = \k{End}\ ∨\ ∃G'.\,G = ✓\gphi.G'`, say: R`The protocol is finished, or it is at a goal marker for $\gphi$.`},
      ],
      concl: R`Γ;(G,W) \ach \gphi`,
      plain: R`Ends the search with success when the goal holds, at the end of the protocol or at a goal marker.`,
      inst: [
        {label: "at (G₂, W₂)", ok: false,
          prem: [
            {f: R`W_2 ⊨ ${GOALF}`, ok: false, why: R`The goal fact is not in $W_2 = ${W2SET}$. Only write adds it.`},
            {f: R`G_2 = \k{End}\ ∨\ ∃G'.\,G_2 = ✓\gphi.G'`, ok: false, why: R`$G_2$ still starts with write.`},
          ],
          concl: R`Γ;(G_2,W_2) \ach \gphi`},
      ],
      thms: ["thm-1", "thm-6", "prop-1"],
    },
    reachStep: {
      id: "rule-reach-step", name: "Reach-Step", kind: "reachability", fig: true,
      prem: [
        {f: R`(G,W) ↝ (G',W')`, say: R`The protocol can take one step. This $↝$ has no label: it is a step by one of the three head rules G-Comm-E, G-Act-E or G-Goal-E.`},
        {f: R`Γ;(G',W') \ach \gphi`, say: R`The goal is achievable from the state where that step lands.`},
      ],
      concl: R`Γ;(G,W) \ach \gphi`,
      plain: R`Joins one step to the rest of the search. One witnessing run is enough: the diamond is existential, which is the formal source of detour tolerance. The checker realizes these rules as a finite forward search.`,
      inst: [
        {label: "at (G, W₀)", ok: false,
          prem: [
            {f: R`(G,W_0) ↝ (G_1,W_1)`, ok: true, why: R`By G-Act-E on read.`},
            {f: R`Γ;(G_1,W_1) \ach \gphi`, ok: false, why: R`From $(G_1,W_1)$ resolve takes one more step to $(G_2,W_2)$, and there no rule applies (next instance).`},
          ],
          concl: R`Γ;(G,W_0) \ach \gphi`,
          note: R`The step $(G_1,W_1) ↝ (G_2,W_2)$ by resolve is taken the same way; it does not help, because the search is stuck one step later.`},
        {label: "at (G₂, W₂)", ok: false,
          prem: [{f: R`(G_2,W_2) ↝ (\k{End},W')`, ok: false, why: R`write cannot run: it has no entry in $Γ$ for this environment, so G-Act-E has no instance.`}],
          concl: R`Γ;(G_2,W_2) \ach \gphi`,
          note: R`No rule applies, so $Γ;(G,W_0) \not\ach \gphi$: the goal is not achievable.`},
      ],
      thms: ["thm-1", "thm-6", "prop-1"],
    },
    reachOr: {
      id: "rule-reach-or", name: "Reach-Or", kind: "reachability",
      prem: [{f: R`∃k ∈ I.\ Γ;(G_k,W) \ach \gphi`, say: R`Some branch $k$ of the message reaches the goal.`}],
      concl: R`Γ;(\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I},W) \ach \gphi`,
      plain: R`Derivable from Reach-Step with G-Comm-E; it is kept because the search implements branching this way.`,
      thms: ["thm-6"],
    },
  };
  /* "\not\ach" is not in the notation: write the negated diamond by hand. */
  for (const r of Object.values(RULES)) for (const ins of r.inst || []) if (ins.note) ins.note = ins.note.replace(R`\not\ach`, "⊭◇");

  const DEFS = {
    apply: null, // shown under World-Act
    goal: {
      id: "def-goal", name: "Goal-satisfying and achievable (definitions)", kind: "definition",
      lines: [
        R`\rm{goal}_{\gphi}(✓\gphi.G,W) ⟺ W ⊨ \gphi,\qquad \rm{goal}_{\gphi}(\k{End},W) ⟺ W ⊨ \gphi`,
        R`Γ;G \achinit \gphi ⟺ ∃W_0 ⊨ \it{init}.\ ∃(G',W').\ (G,W_0) ↝^* (G',W')\ ∧\ \rm{goal}_{\gphi}(G',W')`,
      ],
      plain: R`A configuration is *goal-satisfying* when control is at a goal marker for the declared goal, or at the end, and the world state entails the goal. The goal is *achievable* when some run from some initial world state reaches such a configuration. The extraction (head) rules G-Comm-E, G-Act-E, G-Goal-E give the unlabelled step $↝$ used here.`,
    },
    parts: {
      id: "def-prt-cap", name: "Participants and capabilities (auxiliary maps)", kind: "definition",
      lines: [
        R`\k{prt}(\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I}) = \{\r{p},\r{q}\} ∪ ⋃_{i∈I}\k{prt}(G_i)\qquad \k{prt}(a@\r{p}.G) = \{\r{p}\} ∪ \k{prt}(G)`,
        R`\k{prt}(✓φ.G) = \k{prt}(G)\qquad \k{prt}(\k{End}) = ∅`,
        R`\k{prt}(\r{p}\,ℓ\,\r{q}) = \{\r{p},\r{q}\},\quad \k{prt}(a@\r{p}) = \{\r{p}\},\quad \k{prt}(✓φ) = ∅,\quad \k{prt}(𝕄) = \{\r{p} ∣ 𝕄 ≡ \r{p}[P]\ &\ P ≠ \bf{0}\}`,
        R`\k{cap}(\r{p}→\r{q}:\{ℓ_i.G_i\}_{i∈I}) = \{\r{p}\,ℓ_i\,\r{q} ∣ i∈I\} ∪ ⋃_{i∈I}\k{cap}(G_i)`,
        R`\k{cap}(a@\r{p}.G) = \{a@\r{p}\} ∪ \k{cap}(G)\qquad \k{cap}(✓φ.G) = \{✓φ\} ∪ \k{cap}(G)\qquad \k{cap}(\k{End}) = ∅`,
        R`\k{caps}(G) = \{a ∣ ∃\r{p}.\ a@\r{p} ∈ \k{cap}(G)\}`,
      ],
      plain: R`$\k{prt}$ gives the roles of a protocol, a step label or a session (for a session: the roles with something left to do). $\k{cap}(G)$ is the set of all steps written somewhere in $G$, and $\k{caps}(G)$ the tool names it uses (the first premise of Ach).`,
    },
  };

  /* ================================================================ the grammars, as data */
  const SYNTAX = [
    {
      id: "syn-state-logic", name: "State logic", kind: "grammar",
      intro: R`The formulas in which guards and goals are written: quantifier-free linear integer arithmetic with facts. Satisfiability and entailment $⊨$ are decidable and are answered by an SMT solver (Z3).`,
      rows: [
        {lhs: "e", side: R`c,n ∈ ℤ`, prods: [
          [R`x`, R`a numeric variable, such as budget or fare; its value can change when a tool runs`],
          [R`n`, R`a fixed integer written in the pack, such as 500`],
          [R`e+e`, R`the sum of two expressions`],
          [R`e−e`, R`the difference of two expressions`],
          [R`c·e`, R`an expression multiplied by a fixed integer, such as $2·\it{fare}$; never by another expression (this is what *linear* means)`],
        ]},
        {lhs: "φ", side: R`⋈ ∈ \{<,≤,=,≥,>,≠\}`, prods: [
          [R`p`, R`a fact (boolean predicate), such as $\c{booked}$`],
          [R`⊤`, R`true`],
          [R`⊥`, R`false`],
          [R`¬φ`, R`not`],
          [R`φ∧φ`, R`and`],
          [R`φ∨φ`, R`or`],
          [R`e⋈e`, R`a comparison of two expressions; $⋈$ is one of $<,≤,=,≥,>,≠$`],
        ]},
      ],
      notes: [R`Example: $\c{held} ∧ \it{fare} ≤ \it{budget}$ is a formula. $\it{fare} ≥ 800 ∧ \it{fare} ≤ 500$ is not satisfiable; $\it{fare} ≤ 400$ entails $\it{fare} ≤ 500$.`],
    },
    {
      id: "syn-worlds", name: "Worlds and capabilities", kind: "definitions",
      intro: R`What a world state is and what a tool does to it.`,
      defs: [
        [R`W = ⟨B,N⟩,\quad B: \k{Pred} → 𝔹,\quad N: \k{Var} → ℤ`, R`A world state. $B$ gives each fact name a truth value (also read as the set of true facts); $N$ gives each numeric variable an integer.`],
        [R`Γ(a) = ⟨\it{pre}_a,\it{eff}_a⟩,\qquad \it{pre}_a ∈ ℒ`, R`The capability context $Γ$ maps each available tool $a$ to its guard (a formula of the state logic) and its effect.`],
        [R`\it{eff}_a = ⟨\it{Add}_a ⊆ \k{Pred},\ \it{Del}_a ⊆ \k{Pred},\ \it{Asg}_a: \k{Var} ⇀ e,\ \it{Nd}_a: \k{Var} ⇀ ℒ⟩`, R`The add-list and the delete-list (STRIPS); $\it{Asg}_a$ gives deterministic updates $x \op{:=} e$, such as $\it{budget} − \it{fare}$; $\it{Nd}_a$ gives a constraint on the new value, such as $\it{fare} ≥ 300$. The half arrow $⇀$ is a partial map: other variables keep their values.`],
        [R`a ∉ \rm{dom}(Γ)\quad ⟺\quad \text{the agent does not possess tool}\ a`, R`No hallucinated tools.`],
        [R`\it{Add}_a ∩ \it{Del}_a = ∅`, R`Well-formedness, so the order of union and difference in $\rm{apply}$ does not matter.`],
      ],
    },
    {
      id: "syn-global-types", name: "Global types", kind: "grammar",
      intro: R`A global type $G$ is the protocol of the whole session, seen from above. It is the *only* type: there is no local type, no projection and no separate subtyping relation. The sign $\op{::=}^{\it{coind}}$ says that $G$ may be an infinite *regular* tree, so a protocol may contain a loop.`,
      rows: [
        {lhs: "G", op: R`\op{::=}^{\it{coind}}`, side: R`\r{p} ≠ \r{q}`, prods: [
          [R`\r{p}→\r{q}:\{ℓ_i.\,G_i\}_{i∈I}`, R`a message with a choice: $\r{p}$ sends one of the labels $ℓ_i$ to $\r{q}$ and chooses which; after $ℓ_i$ the protocol continues as $G_i$`],
          [R`a@\r{p}.\,G`, R`a tool use: the role $\r{p}$ uses the tool $a$, then $G$. The only form that changes the world state. The worked example writes it $t@\r{r}$`],
          [R`✓φ.\,G`, R`a goal marker: at this point the goal $φ$ is expected to hold; it is not an action, it tells the checker where to test the goal`],
          [R`\k{End}`, R`the finished protocol`],
        ]},
      ],
      notes: [
        R`$I$ is finite and non-empty, the labels $ℓ_i$ are pairwise distinct, and a protocol has finitely many distinct parts. The dot reads *and then*.`,
        R`The worked example: $${FIG2}$, the agent reads the example, then resolves the home directory, then writes the command file, then stops.`,
      ],
      fig: true,
    },
    {
      id: "syn-processes", name: "Processes and sessions", kind: "grammar", collapsed: true,
      intro: R`Skills *execute* as processes; a multi-agent run is a session of named processes. Communication is synchronous: a message is sent and received in one step.`,
      rows: [
        {lhs: "P", op: R`\op{::=}^{\it{coind}}`, prods: [
          [R`\bf{0}`, R`the finished process`],
          [R`\r{p}!\{ℓ_i.\,P_i\}_{i∈I}`, R`output: choose a label internally and send it to $\r{p}$`],
          [R`\r{p}?\{ℓ_i.\,P_i\}_{i∈I}`, R`input: offer an external choice of labels from $\r{p}$`],
          [R`a.\,P`, R`use the tool $a$, then continue as $P$; the only construct that changes the world`],
        ]},
        {lhs: "𝕄", op: "=", prods: [
          [R`\r{p}_1[P_1] ‖ ⋯ ‖ \r{p}_n[P_n]`, R`a session: the roles, each with its process, side by side; role names pairwise distinct`],
        ]},
      ],
      notes: [
        R`A label is the goal-relevant name of a message, $ℓ = α(m)$; the *tolerance dial* $α$ sets how much detail the check keeps.`,
        R`$S_{\r{p}}$ is the name of the process that the pack declares for the role $\r{p}$, its *skill*. Rule Ach checks $\r{p}_1[S_{\r{p}_1}] ‖ ⋯ ‖ \r{p}_n[S_{\r{p}_n}]$ against $G$.`,
      ],
    },
  ];

  /* ====================================================================== the results */
  const TAGS = [["checker", "checker"], ["abstraction", "abstraction"], ["tools", "tools"], ["protocol", "protocol and sessions"], ["limits", "limits"]];
  const RESULTS = [
    {
      id: "res-setup", short: "Setup", kind: "Setup", name: "two systems and two requirements", tag: "abstraction",
      claim: "The checker's simplified copy can follow every real step and notices every real goal.",
      bullets: [
        "The real system is the agent as it runs, with exact values such as fare = 420.",
        "The checker's system is a simplified copy: it keeps the facts, but it only knows conditions on numbers, such as fare ≥ 300. One checker state therefore stands for many real states.",
        "Step-sim: whatever step the real agent takes, the checker has a matching step.",
        "Goal-sim: if the goal holds in a real state, the checker also counts the matching state as a goal state.",
        "Together: the checker never misses anything the real agent can do.",
      ],
      visual: "setupLink",
      formal: [
        R`Let $𝒞$ be the concrete configurations (protocol state and exact world), $𝒜$ the abstract configurations the checker explores, and $\it{abs} ⊆ 𝒞 × 𝒜$ the abstraction *relation* ($\it{abs}(C,A)$: $A$ represents $C$). The results below require:`,
        {label: "step-sim", m: R`C ↝ C'\ ∧\ \it{abs}(C,A)\ ⟹\ ∃A'.\ A\,\hat{↝}\,A'\ ∧\ \it{abs}(C',A')`},
        {label: "goal-sim", m: R`\rm{goal}_{\gphi}(C)\ ∧\ \it{abs}(C,A)\ ⟹\ \hat{\rm{goal}}(A)`},
        {note: R`A concrete configuration may be represented by several abstract ones, because the accumulated constraint depends on the path the search took. When $\it{abs}$ is a function the conditions reduce to the functional form, mechanized as the special case {{refutation_sound_fun_is_rel}}.`},
      ],
      label: "Soundness of the abstraction",
    },
    {
      id: "lem-1", short: "Lemma 1", kind: "Lemma 1", name: "Transport", tag: "abstraction", tex: "lem:transport",
      claim: "The checker can follow a real run of any length.",
      bullets: [
        "Step-sim covers one step; this lemma extends it to a whole run of any length.",
        "Example: the real run is search, hold, pay with fare 420. The checker has a path with the same three steps, through states that say fare ≥ 300.",
      ],
      visual: "lem1",
      formal: [
        R`If $C_0 ↝^* C$ and $\it{abs}(C_0,A_0)$, then there is an $A$ with $A_0\,\hat{↝}^*\,A$ and $\it{abs}(C,A)$.`,
        {note: R`Proof by induction on the run; each step uses step-sim. Mechanized in Coq as {{reach_abs_rel}}, parameterized by step-sim ({{reach_abs}} is the functional special case).`},
      ],
    },
    {
      id: "lem-2", short: "Lemma 2", kind: "Lemma 2", name: "Reachability monotonicity", tag: "abstraction", tex: "lem:mono",
      claim: "A system that can make more steps can reach more states.",
      bullets: [
        "If system 2 can make every step that system 1 can make, then system 2 can reach every state that system 1 can reach.",
        "It is a helper, used in Theorems 2 and 3.",
      ],
      visual: "lem2",
      formal: [
        R`Let system 2 extend system 1, that is, $x ↝_1 y$ implies $x ↝_2 y$ for all states $x$ and $y$. Then every state that system 1 can reach from a state $s$, system 2 can also reach from $s$: $s ↝^*_1 w$ implies $s ↝^*_2 w$.`,
        {note: R`Mechanized in Coq as {{reach_mono}}.`},
      ],
    },
    {
      id: "thm-1", short: "Theorem 1", kind: "Theorem 1", name: "Refutation soundness", sub: "the main result", tag: "checker", tex: "thm:ref",
      claim: "If the checker finds no goal state, no real run of the pack reaches the goal.",
      bullets: [
        "If the checker searches everything and finds no goal state, then no real run of the pack reaches the goal.",
        "Reason: if a real run reached the goal, the checker could follow it (Lemma 1) and would see the goal (goal-sim).",
        "Example: the environment has no email tool. The checker finds no state where the confirmation is sent, so no real run sends it.",
        "Limit: this is about the pack. It does not say the pack describes the skill correctly.",
      ],
      visual: "thm1",
      formal: [
        R`If the abstract system has no reachable goal state from an abstract configuration $A_0$ with $\it{abs}((G,W_0),A_0)$, then no declared run of that pack configuration reaches $\gphi$. Hence an *impossible* verdict is never wrong relative to the pack, provided step-sim and goal-sim hold.`,
        {code: "Theorem refutation_sound : forall s0,\n  (~ exists a, reach astep (abs s0) a /\\ agoal a) ->\n  (~ exists w, reach cstep s0 w /\\ cgoal w).\n(* Print Assumptions refutation_sound. => Closed under the global context *)"},
      ],
      mech: R`**Mechanized in Coq**, without axioms (re-checked with Coq 8.18: *Closed under the global context*). The relational form is {{refutation_sound_rel}}, the functional form its special case {{refutation_sound_fun_is_rel}}; composed with Lemma 3 it is {{SymbolicInstance.symbolic_refutation_sound}}. A concrete instance, {{FlightInstance}} ({{flight_refuted}}, {{booking_reachable}}), shows the theorem is not vacuous.`,
    },
    {
      id: "lem-3", short: "Lemma 3", kind: "Lemma 3", name: "Symbolic abstraction", tag: "checker", tex: "lem:inst",
      paperName: "The symbolic abstraction satisfies the hypotheses",
      claim: "skillc's own checker meets the two requirements, also when it forgets numbers in a loop.",
      bullets: [
        "Theorem 1 holds for any checker that meets the two requirements. This lemma proves that skillc's checker meets them.",
        "The checker keeps one formula about the numbers and updates it after each tool, for example \"fare ≥ 300 and budget = 500\".",
        "In a loop it forgets the formula (\"any value is possible\") so that the search ends. This is called widening.",
        "Forgetting is safe: it makes the checker consider more real states, never fewer.",
      ],
      visual: "lem3",
      formal: [
        R`Let $\it{abs}$ relate $(G,⟨B,N⟩)$ to $(G,⟨B,ψ⟩)$ for every accumulated constraint $ψ ∈ ℒ$ with $N ⊨ ψ$. Let an abstract step apply the same $\it{Add}/\it{Del}$ update to $B$ and replace $ψ$ by the strongest postcondition of the numeric effect, and let $\hat{\rm{goal}}(G,⟨B,ψ⟩)$ hold when $\rm{goal}$ holds at control $G$ and $ψ ∧ \gphi$ is satisfiable under $B$. Then step-sim and goal-sim hold, and the widening $ψ ↦ ⊤$ preserves both.`,
        {note: R`Mechanized as {{SymbolicInstance.symbolic_refutation_sound}} (with {{SymbolicInstance.step_sim}} and {{goal_sim}}, for every widening policy) for a *shallow embedding* of the state logic. By hand only: that the checker's QF-LIA formulas denote those predicates, that Z3 answers correctly (a timeout counts as satisfiable, which can only prevent a refutation), and that loop pruning loses no goal state.`},
      ],
    },
    {
      id: "thm-2", short: "Theorem 2", kind: "Theorem 2", name: "Tolerance soundness", tag: "abstraction", tex: "thm:tol",
      claim: "Ignoring detail never makes an \"impossible\" verdict wrong.",
      bullets: [
        "A coarser checker tells fewer things apart, so it allows more steps.",
        "If even the coarser checker cannot reach the goal, a finer one cannot either.",
        "So the checker can ignore detail and every \"impossible\" verdict stays correct.",
        "Example: treat \"booked economy\" and \"booked business\" both as \"booked\". If the goal is unreachable this way, it is unreachable when they are kept apart.",
      ],
      visual: "thm2",
      formal: [
        R`If a *coarser* over-approximation (more edges) cannot reach the goal, neither can any finer system. Hence coarsening $α$ to tolerate more detail never produces a false refutation.`,
        {note: R`Proof: every fine step is a coarse step, so by Lemma 2 a fine run to the goal is a coarse run to the goal. Mechanized as {{tolerance_sound}}, without axioms.`},
      ],
    },
    {
      id: "thm-3", short: "Theorem 3", kind: "Theorem 3", name: "Capability monotonicity", tag: "tools", tex: "thm:cap",
      claim: "Adding tools never makes a reachable goal unreachable.",
      bullets: [
        "If the goal is reachable with a set of tools, it is still reachable after adding tools, because the same run still works.",
        "Example: booking works with search, hold, pay; it still works when email is added.",
        "The reverse is not claimed: removing a tool can make a goal impossible.",
      ],
      visual: "thm3",
      formal: [
        R`If $Γ ⊆ Γ'$ and $Γ$ reaches $\gphi$, then $Γ'$ reaches $\gphi$. Granting tools never makes an achievable goal impossible.`,
        {note: R`$Γ ⊆ Γ'$: $Γ'$ has every tool of $Γ$ *with the same guard and effect*. The transport half is mechanized as {{cap_monotone}}, without axioms; the reduction of $Γ ⊆ Γ'$ to an inclusion of step relations (the World-Act argument) is argued by hand.`},
      ],
    },
    {
      id: "lem-4", short: "Lemma 4", kind: "Lemma 4", name: "Residual capability", tag: "protocol", tex: "lem:res-cap",
      claim: "A protocol only makes steps that are written in it.",
      bullets: [
        "Every step a protocol makes is a step written somewhere in that protocol.",
        "Example: a protocol with \"booker searches\" and \"auditor logs\" can only make these two steps.",
      ],
      visual: "lem4",
      formal: [
        R`If $(G,W) ↝_Λ (G',W')$, then $Λ ∈ \k{cap}(G)$.`,
        {note: R`By induction on the transition derivation.`},
      ],
    },
    {
      id: "lem-5", short: "Lemma 5", kind: "Lemma 5", name: "Participant agreement", tag: "protocol", tex: "lem:parts",
      claim: "A session that follows a protocol has exactly the protocol's roles.",
      bullets: [
        "If a session follows a protocol, the roles named in the protocol are exactly the roles still active in the session.",
        "No role is missing and no extra role exists.",
      ],
      visual: "lem5",
      formal: [
        R`If $G ⊢ (𝕄;W)$, then $\k{prt}(G) = \k{prt}(𝕄)$.`,
        {note: R`By induction on the typing derivation. Lemmas 4 and 5 are the capability-membership and participant invariants used in the interleaving cases of Theorems 4 and 5.`},
      ],
    },
    {
      id: "thm-4", short: "Theorem 4", kind: "Theorem 4", name: "Subject reduction", tag: "protocol", tex: "thm:sr",
      claim: "A session that follows the protocol keeps following it after every step.",
      bullets: [
        "If a session follows the protocol and makes a step, the protocol allows that step, and the session still follows the protocol afterwards.",
        "So \"follows the protocol\" holds for the whole run, not only at the start.",
        "Example: the protocol says search, then book. After the booker searches, what remains (book) still matches what remains of the protocol.",
      ],
      visual: "thm4",
      formal: [
        R`If $G ⊢ (𝕄;W)$ and $(𝕄,W)\ \xto{Λ}\ (𝕄',W')$, then $(G,W) ↝_Λ (G',W')$ for some $G'$ with $G' ⊢ (𝕄';W')$.`,
        {note: R`Assumption of this section: when actions by different participants change the world, their effects commute (communication needs no such condition). Mechanized without axioms for the single-label communication fragment in {{DirectTypingSR.v}} ({{subject_reduction}}); the head-move case for actions in {{DirectTyping.v}}. Participant side conditions, labelled action interleaving and multi-branch choice are not yet mechanized.`},
      ],
    },
    {
      id: "thm-5", short: "Theorem 5", kind: "Theorem 5", name: "Session fidelity", tag: "protocol", tex: "thm:sf",
      claim: "A session that follows the protocol can make every step the protocol offers next.",
      bullets: [
        "This is the other direction: if the protocol has a next step, the session can make it.",
        "So a session that follows the protocol does not get stuck, for example two agents each waiting for the other's message.",
      ],
      visual: "thm5",
      formal: [
        R`If $G ⊢ (𝕄;W)$ and $(G,W) ↝_Λ (G',W')$, then $(𝕄,W)\ \xto{Λ}\ (𝕄',W')$ for some $𝕄'$ and $W'$ with $G' ⊢ (𝕄';W')$.`,
        {note: R`Same commuting-effects assumption as Theorem 4. Mechanized for the single-label communication fragment in {{DirectTypingSR.v}} ({{session_fidelity}}). {{HandoffInstance}} proves that the deadlocking planner/worker handoff is stuck and that no non-trivial global type can type it.`},
      ],
    },
    {
      id: "prop-1", short: "Prop. 1", kind: "Proposition 1", name: "Incompleteness", tag: "limits", tex: "prop:inc",
      claim: "\"Achievable\" can be wrong: it only means \"not ruled out\".",
      bullets: [
        "\"Achievable\" can be wrong. The checker's path may use a step that no real run can make.",
        "Example: the pack says the fare is at least 300, and the checker finds a path with fare 420. In reality the only fare is 800, and payment fails.",
        "So \"impossible\" is a guarantee, and \"achievable\" means only \"not ruled out\".",
      ],
      visual: "prop1",
      formal: [
        R`$Γ;G \achinit \gphi$ may hold while no concrete runtime execution reaches $\gphi$: the witnessing abstract path can be spurious when $α$ collapses a distinction that mattered. The system is *sound for ✗ and incomplete for ✓*.`,
        {note: R`The residue is confined to two edges: *payload faithfulness* (a tool's declared post-condition may be false; a run-time obligation) and *intent fidelity* (the formal goal may not capture what the user meant; a human checkpoint).`},
      ],
    },
    {
      id: "thm-6", short: "Theorem 6", kind: "Theorem 6", name: "Termination", tag: "checker", tex: "thm:dec",
      paperName: "Termination and soundness of the widened search",
      claim: "Under four conditions the checker always stops with an answer.",
      bullets: [
        {text: "The checker always stops with an answer when four conditions hold:", sub: [
          "a. The set of roles is fixed.",
          "b. The protocol may loop but has finitely many parts.",
          "c. Questions in the state logic can be computed.",
          "d. Every tool effect can be written in that logic.",
        ]},
        "Example: a loop that books again and again and lowers the budget has endlessly many budget values. With widening, the checker visits the loop once more with \"any budget\" and stops.",
      ],
      visual: "thm6",
      formal: [
        R`In the fragment with finitely many roles (static topology), regular global types represented by finite tail-recursive control graphs, decidable state logic $ℒ$, and $ℒ$-definable effects, the widened symbolic search terminates on every pack. It decides the widened abstract judgment; for $Γ;G \achinit \gphi$ its *impossible* answer is sound (Theorem 1 with Lemma 3) and its *achievable* answer may be spurious (Proposition 1).`,
        {note: R`Why not exact decidability: with unbounded integers, updates $x \op{:=} x ± 1$ and guards $x = 0$, $x ≥ 1$ under recursive control, packs encode two-counter machines, so the *exact* judgment is undecidable even with a fixed set of roles. Widening buys termination; the price is Proposition 1.`},
      ],
    },
    {
      id: "prop-2", short: "Prop. 2", kind: "Proposition 2", name: "Undecidability", tag: "limits", tex: "thm:undec",
      paperName: "Undecidability in a dynamic-topology extension",
      claim: "With unbounded creation of new roles, no program decides achievability for every pack.",
      bullets: [
        "If a protocol may create new roles while it runs, with no bound, no program can decide achievability for every pack.",
        "Widening does not help, because the problem is the number of roles, not the numbers.",
        "Example: a planner that starts a new helper for every task it finds. For such a pack skillc answers \"unknown\".",
      ],
      visual: "prop2",
      formal: [
        R`Consider the extension $G^+$ of the grammar with $\k{add}\ \r{r}.\,G$, which creates (adds) a new participant during execution: the new participant runs a declared finite behaviour template and brings one fresh numeric variable, initialized by the step that adds it. With an unbounded role population and dynamic channels, achievability in $G^+$ is undecidable, and no widening restores termination, since the reachable control space itself becomes infinite.`,
        {note: R`Proof sketch: a reduction from control-state reachability of communicating finite-state machines; each message in a channel becomes a new participant. The implementation answers Unknown for a pack outside the static-topology fragment, unless an independent capability or establisher refutation has already proved it impossible.`},
      ],
    },
    {
      id: "cor-1", short: "Corollary 1", kind: "Corollary 1", name: "Partition of obligations", tag: "limits", tex: "cor:tri",
      claim: "A verdict answers one of four questions: can the goal be reached at all.",
      bullets: [
        {text: "\"Will the goal be achieved?\" splits into four questions:", sub: [
          "a. Can the goal be reached at all? The checker answers this, before execution.",
          "b. Is every single step allowed? Future work.",
          "c. Do the tools really do what the pack says? Only a run-time check can answer; future work.",
          "d. Does the pack say what the user meant? A person reviews this once.",
        ]},
        "A verdict from the checker answers the first question only.",
      ],
      visual: "cor1",
      formal: [
        R`The architecture separates "will the goal be achieved" into four obligations on disjoint substrates:`,
        {table: [["Concern", "Where", "Mechanism"],
          ["goal achievability", "static, terminating", "Coq specification; deterministic search; no LLM"],
          ["per-step safety / least privilege", "Layer B (future)", "same engine, □ + permission tiers"],
          ["payload faithfulness", "Layer C (future), runtime", "deterministic monitors with blame"],
          ["intent fidelity", "top edge, synthesis", "one human checkpoint"]]},
        {note: R`The corollary has no name and no proof of its own; it follows from the results above.`},
      ],
    },
  ];
  const RES = Object.fromEntries(RESULTS.map(r => [r.id, r]));

  /* The dependency map. kind "uses": the proof cites it. "inst": it shows that the hypotheses
     of the target hold for skillc's checker. "rel": related, but not a step of a proof. */
  const EDGES = [
    {from: "res-setup", to: "lem-1", kind: "uses", src: "Proof of Lemma 1: each step of the run is carried over by step-sim."},
    {from: "lem-1", to: "thm-1", kind: "uses", src: "Proof of Theorem 1: \"By Lemma 1, there is an A with A₀ ↝̂* A and abs(C, A)\"."},
    {from: "res-setup", to: "thm-1", kind: "uses", src: "Proof of Theorem 1: \"by goal-sim, ĝoal(A)\"."},
    {from: "lem-2", to: "thm-2", kind: "uses", src: "Proof of Theorem 2: \"By Lemma 2 (with ↝₁ = fine, ↝₂ = coarse)\"."},
    {from: "lem-2", to: "thm-3", kind: "uses", src: "Proof of Theorem 3: \"By Lemma 2, the same configuration is reachable under Γ′\"."},
    {from: "thm-2", to: "lem-3", kind: "uses", src: "Proof of Lemma 3: \"by Theorem 2 widening can only enlarge the reachable set\"."},
    {from: "lem-3", to: "thm-1", kind: "inst", label: "meets its hypotheses", src: "Proof of Lemma 3: step-sim and goal-sim hold for the checker's abstraction, \"Hence Theorem 1 applies to the search the implementation runs\"."},
    {from: "thm-1", to: "thm-6", kind: "uses", src: "Statement and proof of Theorem 6: the impossible answer is sound by \"Theorem 1 with Lemma 3\"."},
    {from: "lem-3", to: "thm-6", kind: "uses", src: "Statement and proof of Theorem 6: \"Theorem 1 with Lemma 3\"; widening is the step of Lemma 3."},
    {from: "thm-2", to: "thm-6", kind: "uses", src: "Proof of Theorem 6: widening adds edges, \"so by Theorem 2 it never introduces a false refutation\"."},
    {from: "prop-1", to: "thm-6", kind: "uses", src: "Statement and proof of Theorem 6: the achievable answer may be spurious (Proposition 1)."},
    {from: "lem-4", to: "thm-4", kind: "uses", src: "Text after Lemmas 4 and 5: \"the capability-membership and participant invariants used in the interleaving cases below\"."},
    {from: "lem-5", to: "thm-4", kind: "uses", src: "Same sentence; the participant side conditions let a bystander move be matched to a move of the type."},
    {from: "lem-4", to: "thm-5", kind: "rel", src: "The same sentence covers \"the interleaving cases below\"; the proof of Theorem 5 does not cite the lemma by name."},
    {from: "lem-5", to: "thm-5", kind: "rel", src: "As for Lemma 4: stated as an invariant of the interleaving cases, not cited by name in the proof of Theorem 5."},
    {from: "thm-4", to: "thm-5", kind: "rel", label: "two directions", src: "The two directions of the operational correspondence; the proof of Theorem 5 says \"The action cases mirror those of Theorem 4\"."},
    {from: "thm-6", to: "prop-2", kind: "rel", label: "boundary of decidability", src: "Text after Proposition 2: \"The two results identify a concrete boundary\"; the proof sketch breaks exactly the finiteness argument of Theorem 6."},
    {from: "thm-6", to: "cor-1", kind: "rel", src: "Corollary 1 has no proof of its own. Its first row says goal achievability is \"static, terminating\" (Theorem 6)."},
    {from: "prop-1", to: "cor-1", kind: "rel", src: "Proposition 1 confines the residue to payload faithfulness and intent fidelity, two rows of Corollary 1."},
  ];
  const MAP_POS = {
    "res-setup": [10, 20], "lem-1": [225, 20], "thm-1": [440, 20],
    "lem-2": [10, 150], "thm-2": [225, 115], "thm-3": [225, 215], "lem-3": [440, 170],
    "prop-1": [440, 300], "thm-6": [655, 110], "prop-2": [655, 380], "cor-1": [870, 200],
    "lem-4": [10, 380], "lem-5": [10, 460], "thm-4": [225, 380], "thm-5": [225, 460],
  };
  const NODE_W = 176, NODE_H = 52;

  /* results that use a rule: the reverse of RULES[*].thms */
  const THM_RULES = {};
  for (const r of Object.values(RULES)) for (const t of r.thms || []) (THM_RULES[t] = THM_RULES[t] || []).push(r);

  /* ================================================================ shared rendering */
  function inference(prems, concl, name, opts) {
    opts = opts || {};
    const top = el("div", {class: "fm-prems"});
    if (!prems.length) top.appendChild(el("span", {class: "fm-axiom", "aria-label": "no premise"}));
    prems.forEach((p, k) => {
      const m = math(p.f);
      let node;
      if (opts.onPrem) {
        node = el("button", {type: "button", class: "fm-prem", "aria-expanded": "false",
          "aria-label": `Premise ${k + 1} of ${prems.length}: show what it demands`}, m);
        node.addEventListener("click", () => opts.onPrem(k, node));
      } else {
        const st = p.ok === true ? "yes" : p.ok === false ? "no" : "";
        node = el("span", {class: "fm-prem" + (st ? " " + st : "")},
          st ? el("span", {class: "fm-st", "aria-hidden": "true", text: st === "yes" ? "✓" : "✗"}) : null,
          st ? el("span", {class: "fm-sr", text: st === "yes" ? "holds: " : "does not hold: "}) : null, m);
      }
      top.appendChild(node);
    });
    const concNode = el("div", {class: "fm-concl" + (opts.conclState ? " " + opts.conclState : "")},
      opts.conclState === "absent" ? el("span", {class: "fm-sr", text: "not derivable: "}) : null, math(concl));
    const ir = el("div", {class: "fm-ir"}, top, el("div", {class: "fm-bar"}), concNode,
      el("span", {class: "fm-rname", text: name}));
    return el("div", {class: "fm-irwrap"}, ir);
  }

  function statusLine(ok, text) {
    return el("span", {class: "fm-stl " + (ok ? "yes" : "no")}, el("span", {"aria-hidden": "true", text: ok ? "✓ " : "✗ "}), text);
  }

  /* ===================================================================== RULES ACT */
  function renderRules(root) {
    root.classList.add("fm", "fm-rules");
    const legendSym = el("div", {class: "fm-leg-sym"});
    const legendText = el("p", {class: "fm-leg-text", text: "Hover or focus a symbol of a rule, or one of the symbol chips below a rule, to see what it means."});
    const legend = el("aside", {class: "fm-legend", "aria-label": "Legend", "aria-live": "polite"},
      el("h3", {text: "Legend"}), legendSym, legendText,
      el("p", {class: "fm-leg-key"}, el("span", {class: "fm-swatch hl"}), " this symbol ", el("span", {class: "fm-swatch hl2"}), " the same letter with a prime"));

    function showLegend(key, node) {
      legendSym.replaceChildren();
      if (node) {
        const m = doc.createElementNS(MML, "math");
        const c = node.cloneNode(true);
        c.removeAttribute("data-mv"); c.querySelectorAll && c.querySelectorAll("[data-mv]").forEach(x => x.removeAttribute("data-mv"));
        c.classList && c.classList.remove("fm-hl", "fm-hl2");
        m.appendChild(c);
        legendSym.appendChild(m);
      }
      legendText.textContent = meaning(key) || "";
    }
    function highlight(scope, key) {
      scope.querySelectorAll("[data-mv]").forEach(e => {
        const k = e.getAttribute("data-mv");
        e.classList.toggle("fm-hl", key != null && k === key);
        e.classList.toggle("fm-hl2", key != null && k !== key && baseKey(k) === baseKey(key));
      });
    }
    function wireSymbols(art, irs) {
      // the chips: one per symbol of the rule itself, in order of appearance
      const seen = new Map();
      irs.forEach(ir => ir.querySelectorAll("[data-mv]").forEach(n => { const k = n.getAttribute("data-mv"); if (!seen.has(k)) seen.set(k, n); }));
      const chips = el("div", {class: "fm-chips", role: "group", "aria-label": "Symbols of " + (art.dataset.title || "this rule")});
      seen.forEach((node, key) => {
        const m = doc.createElementNS(MML, "math");
        const c = node.cloneNode(true);
        c.removeAttribute("data-mv"); c.querySelectorAll("[data-mv]").forEach(x => x.removeAttribute("data-mv"));
        m.appendChild(c);
        const b = el("button", {type: "button", class: "fm-chip", "aria-label": "Symbol: " + (meaning(key) || key)}, m);
        const on = () => { highlight(art, key); showLegend(key, node); b.classList.add("on"); };
        const off = () => { highlight(art, null); b.classList.remove("on"); };
        b.addEventListener("mouseenter", on); b.addEventListener("focus", on);
        b.addEventListener("mouseleave", off); b.addEventListener("blur", off);
        b.addEventListener("click", on);
        chips.appendChild(b);
      });
      art.addEventListener("mouseover", ev => {
        const t = ev.target.closest && ev.target.closest("[data-mv]");
        if (t && art.contains(t)) { highlight(art, t.getAttribute("data-mv")); showLegend(t.getAttribute("data-mv"), t); }
      });
      art.addEventListener("mouseleave", () => highlight(art, null));
      return seen.size ? chips : null;
    }

    function ruleCard(r) {
      const art = el("article", {class: "fm-rule", id: r.id, "data-name": (r.name + " " + r.id + " " + r.kind).toLowerCase(), "data-title": r.name, tabindex: "-1"});
      const note = el("p", {class: "fm-premnote", "aria-live": "polite", hidden: true});
      let openK = -1, openBtn = null;
      const onPrem = (k, btn) => {
        if (openBtn) openBtn.setAttribute("aria-expanded", "false");
        if (openK === k) { openK = -1; openBtn = null; note.hidden = true; return; }
        openK = k; openBtn = btn; btn.setAttribute("aria-expanded", "true");
        note.replaceChildren(el("strong", {text: `Premise ${k + 1} demands: `}), ...rich(r.prem[k].say));
        note.hidden = false;
      };
      const head = el("header", {class: "fm-rhead"},
        el("h4", {class: "fm-rtitle", text: r.name}),
        el("span", {class: "fm-kind", text: r.kind}),
        r.fig ? el("span", {class: "fm-figtag", text: "used in the worked example"}) : null);
      const main = inference(r.prem, r.concl, r.name, {onPrem: r.prem.length ? onPrem : null});
      art.append(head, main, note);
      if (r.prem.length) art.appendChild(el("p", {class: "fm-hint fm-plain", text: "Click a premise to see what it demands."}));
      const chips = wireSymbols(art, [main]);
      if (chips) art.appendChild(chips);
      art.appendChild(P(r.plain, "fm-plain fm-reading"));
      if (r.where) {
        const w = el("div", {class: "fm-where"}, el("span", {class: "fm-where-h", text: "where"}));
        for (const x of r.where) {
          if (typeof x === "string") w.appendChild(P(x, "fm-plain"));
          else if (x.m) w.appendChild(el("div", {class: "fm-disp"}, math(x.m, true)));
          else if (x.cases) w.appendChild(casesBlock(x));
        }
        art.appendChild(w);
      }
      if (r.inst) {
        const box = el("div", {class: "fm-insts"}, el("h5", {text: "In the worked example"}));
        for (const ins of r.inst) {
          const allOk = ins.prem.every(p => p.ok);
          const blk = el("div", {class: "fm-inst " + (allOk ? "ok" : "bad")},
            el("div", {class: "fm-inst-h"}, statusLine(allOk, ins.label + (allOk ? ": the conclusion holds" : ": no conclusion"))),
            inference(ins.prem, ins.concl, r.name, {conclState: allOk ? "derived" : "absent"}),
            el("ul", {class: "fm-why"}, ins.prem.map(p => el("li", {class: p.ok ? "yes" : "no"},
              el("span", {class: "fm-st", "aria-hidden": "true", text: p.ok ? "✓" : "✗"}), " ", ...rich(p.why)))),
            ins.note ? P(ins.note, "fm-inst-note") : null);
          box.appendChild(blk);
        }
        art.appendChild(box);
      }
      const links = el("div", {class: "fm-rlinks"});
      if (r.thms && r.thms.length) {
        links.appendChild(el("span", {class: "fm-faint", text: "Used by "}));
        r.thms.forEach((t, i) => { if (i) links.appendChild(doc.createTextNode(", ")); links.appendChild(linkBtn(RES[t].kind, "act-theorems", t)); });
      }
      if (r.fig) links.appendChild(fig2Btn());
      if (links.childNodes.length) art.appendChild(links);
      return art;
    }
    function casesBlock(x) {
      const rows = el("div", {class: "fm-cases-rows"});
      x.rows.forEach(([f, c]) => rows.append(el("div", {class: "fm-cv"}, math(f)), el("div", {class: "fm-cc"}, math(c))));
      return el("div", {class: "fm-cases"}, el("div", {class: "fm-cl"}, math(x.cases)), el("div", {class: "fm-brace", "aria-hidden": "true"}), rows);
    }
    function defCard(d) {
      const art = el("article", {class: "fm-rule fm-def", id: d.id, "data-name": (d.name + " " + d.id).toLowerCase(), "data-title": d.name, tabindex: "-1"},
        el("header", {class: "fm-rhead"}, el("h4", {class: "fm-rtitle", text: d.name}), el("span", {class: "fm-kind", text: d.kind})));
      const box = el("div", {class: "fm-deflines"}, d.lines.map(l => el("div", {class: "fm-disp"}, math(l, true))));
      art.appendChild(box);
      const chips = wireSymbols(art, [box]);
      if (chips) art.appendChild(chips);
      art.appendChild(P(d.plain, "fm-plain fm-reading"));
      return art;
    }
    function grammarCard(g) {
      const art = el("article", {class: "fm-rule fm-gram", id: g.id, "data-name": (g.name + " grammar syntax " + g.id).toLowerCase(), "data-title": g.name, tabindex: "-1"},
        el("header", {class: "fm-rhead"}, el("h4", {class: "fm-rtitle", text: g.name}), el("span", {class: "fm-kind", text: g.kind}),
          g.fig ? el("span", {class: "fm-figtag", text: "used in the worked example"}) : null),
        P(g.intro, "fm-intro"));
      const mathParts = [];
      if (g.rows) {
        const tb = el("table", {class: "fm-gtab"});
        const body = el("tbody");
        for (const row of g.rows) {
          row.prods.forEach(([f, say], k) => {
            const lhs = k === 0 ? math(row.lhs) : null;
            const op = k === 0 ? math(row.op || R`\op{::=}`) : math("|");
            const fm = math(f);
            mathParts.push(fm); if (lhs) mathParts.push(lhs);
            body.appendChild(el("tr", null,
              el("td", {class: "fm-glhs"}, lhs), el("td", {class: "fm-gop"}, op), el("td", {class: "fm-gprod"}, fm),
              el("td", {class: "fm-gsay fm-plain"}, rich(say))));
          });
          if (row.side) {
            const sm = math(row.side);
            mathParts.push(sm);
            body.appendChild(el("tr", {class: "fm-gside"}, el("td"), el("td"), el("td", {colspan: "2"}, el("span", {class: "fm-faint", text: "where "}), sm)));
          }
        }
        tb.appendChild(body);
        art.appendChild(el("div", {class: "fm-gwrap"}, tb));
      }
      if (g.defs) {
        const dl = el("div", {class: "fm-gdefs"});
        for (const [f, say] of g.defs) {
          const fm = math(f, true);
          mathParts.push(fm);
          dl.append(el("div", {class: "fm-disp"}, fm), P(say, "fm-plain fm-gdsay"));
        }
        art.appendChild(dl);
      }
      for (const n of g.notes || []) art.appendChild(P(n, "fm-note2"));
      const chips = wireSymbols(art, mathParts);
      if (chips) art.insertBefore(chips, art.children[2] || null);
      if (g.fig) art.appendChild(el("div", {class: "fm-rlinks"}, fig2Btn()));
      return art;
    }
    function section(id, title, blurb, items, more) {
      const sec = el("section", {class: "fm-sec", id: id, "aria-labelledby": id + "-h"},
        el("h2", {id: id + "-h", text: title}), P(blurb, "fm-secblurb"), items);
      if (more) sec.appendChild(more);
      return sec;
    }
    function moreGroup(summary, items) {
      return el("details", {class: "fm-more"}, el("summary", null, summary), el("div", {class: "fm-more-body"}, items));
    }

    /* --- the sections --- */
    const syn = section("rules-syntax", "Syntax", "The grammars that the rules talk about. Each production is read in plain words on its right.",
      SYNTAX.filter(g => !g.collapsed).map(grammarCard),
      moreGroup("Processes and sessions (the running agents)", SYNTAX.filter(g => g.collapsed).map(grammarCard)));
    const sem = section("rules-semantics", "Semantics", "How a tool changes the world state, how a running session moves, and how a protocol moves. Premises are above the line, the conclusion below, the rule name at the side.",
      [el("h3", {class: "fm-sub", text: "World transitions"}), ruleCard(RULES.worldAct),
        el("h3", {class: "fm-sub", text: "Sessions"}), ruleCard(RULES.sAct), ruleCard(RULES.sComm),
        el("h3", {class: "fm-sub", text: "Global types: head rules (used by the search)"}), ruleCard(RULES.gActE), ruleCard(RULES.gCommE), ruleCard(RULES.gGoalE),
        defCard(DEFS.goal)],
      moreGroup("More rules: interleaving, the fused goal rule, and the auxiliary maps",
        [P("These rules are needed only to compare a protocol with a running session, where roles that do not depend on each other can act in any order. The achievability search uses only the three head rules.", "fm-secblurb"),
          ruleCard(RULES.gActI), ruleCard(RULES.gCommI), ruleCard(RULES.gGoalF), defCard(DEFS.parts)]));
    const typ = section("rules-typing", "Typing rules", "Achievability factors into three premises, each checked by a separate terminating procedure and combined by the top rule Ach.",
      [el("h3", {class: "fm-sub", text: "Capability and goal typing"}), ruleCard(RULES.tEff), ruleCard(RULES.tMiss),
        el("h3", {class: "fm-sub", text: "Direct conformance: a session typed directly against G"}), ruleCard(RULES.tAct), ruleCard(RULES.tEnd), ruleCard(RULES.tGoal), ruleCard(RULES.tComm),
        el("h3", {class: "fm-sub", text: "The achievability judgment"}), ruleCard(RULES.ach),
        el("h3", {class: "fm-sub", text: "Reachability: decided on the pack alone"}), ruleCard(RULES.reachGoal), ruleCard(RULES.reachStep)],
      moreGroup("More rules: Reach-Or", [ruleCard(RULES.reachOr)]));
    const exp = explorer();

    /* --- the bar: index, plain-reading toggle, filter --- */
    const idx = el("nav", {class: "fm-index", "aria-label": "Parts of this act"},
      [["rules-syntax", "Syntax"], ["rules-semantics", "Semantics"], ["rules-typing", "Typing rules"], ["rule-explorer", "Rule explorer"]].map(([id, label]) =>
        el("button", {type: "button", class: "fm-idx", onclick: () => { const t = doc.getElementById(id); if (t) { revealTarget(t); t.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"}); } }}, label)));
    const plainBtns = [["plain", "Formal with plain reading"], ["formal", "Formal only"]].map(([v, label]) =>
      el("button", {type: "button", "aria-pressed": String(v === "plain"), onclick: () => {
        root.classList.toggle("fm-noplain", v === "formal");
        plainBtns.forEach(b => b.setAttribute("aria-pressed", String(b === plainBtns[v === "plain" ? 0 : 1])));
      }}, label));
    const filt = el("input", {type: "search", class: "fm-filter", placeholder: "Find a rule by name", "aria-label": "Find a rule by name", autocomplete: "off", spellcheck: "false"});
    const count = el("span", {class: "fm-count", "aria-live": "polite"});
    function applyFilter() {
      const q = filt.value.trim().toLowerCase();
      let n = 0;
      root.querySelectorAll("[data-name]").forEach(item => {
        const hit = !q || item.dataset.name.includes(q);
        item.hidden = !hit;
        if (hit) {
          n++;
          if (q) { let d = item.parentElement && item.parentElement.closest("details"); while (d) { d.open = true; d = d.parentElement && d.parentElement.closest("details"); } }
        }
      });
      root.querySelectorAll(".fm-sub").forEach(h => { h.hidden = !!q; });
      count.textContent = q ? (n === 0 ? "No rule matches." : n === 1 ? "1 match" : `${n} matches`) : "";
    }
    filt.addEventListener("input", applyFilter);
    root.fmClearFilters = () => { filt.value = ""; applyFilter(); };
    const bar = el("div", {class: "fm-bar-top"}, idx,
      el("div", {class: "fm-seg", role: "group", "aria-label": "Show the plain reading"}, plainBtns),
      el("div", {class: "fm-find"}, filt, count));

    root.append(
      el("div", {class: "fm-head"}, el("h1", {text: "Rules"}),
        el("p", {text: "The syntax, semantics and typing rules, each with a plain reading. The six rules that the worked example uses also show their instance from it."})),
      bar,
      el("div", {class: "fm-layout"}, el("div", {class: "fm-main"}, syn, sem, typ, exp), legend));
  }

  /* ---------------------------------------------------------------- the rule explorer
     The bound pack of the worked example, as the checker computed it (see the note above FIG2).
     mode "recorded": the frozen runtime; write is withdrawn (not in Γ), MISSING_CAPABILITY.
     mode "tool": what-if, the runtime also has a tool writable_home_directory; write is in Γ with
       the checker's guard ⊥ ∧ needs:writable_home_directory ∧ example_read ∧ home_resolved,
       BLOCKED_GUARD.
     mode "both": what-if, that tool and the grant writable_home_directory; ACHIEVABLE. */
  const TOOLS = {
    read: {guard: [{fact: "needs:file_read"}], add: ["example_read"], pack: "read_example", via: "execute_python"},
    resolve: {guard: [{fact: "needs:file_read"}], add: ["home_resolved"], pack: "resolve_home_directory", via: "execute_python"},
    write: {guard: [{grant: "writable_home_directory"}, {fact: "example_read"}, {fact: "home_resolved"}], add: ["review_command_installed"], pack: "write_personal_command", via: "writable_home_directory"},
  };
  const ORDER = ["read", "resolve", "write"];
  const GOAL_FACTS = ["review_command_installed"];
  const RESIDUAL = [FIG2.replace(/^G = /, ""), G1, G2, R`\k{End}`];
  const MODES = [
    ["recorded", "Recorded environment"],
    ["tool", "What if it had a tool writable_home_directory"],
    ["both", "… and also granted writable_home_directory"],
  ];

  function explorer() {
    const st = {w: 0, tool: "read", mode: "recorded"};
    const inGamma = (tool, mode) => !(tool === "write" && mode === "recorded");
    const guardParts = (tool, mode) => !inGamma(tool, mode) ? null
      : TOOLS[tool].guard.map(g => g.grant ? (mode === "both" ? {fact: "needs:" + g.grant} : {bot: true, grant: g.grant}) : {fact: g.fact});
    const holds = (tool, W, mode) => { const ps = guardParts(tool, mode); return !!ps && ps.every(p => !p.bot && W.has(p.fact)); };
    function worlds(mode) {
      const ws = [new Set(mode === "both" ? ["needs:file_read", "needs:writable_home_directory"] : ["needs:file_read"])];
      for (const t of ORDER) {
        const W = ws[ws.length - 1];
        if (!holds(t, W, mode)) break;
        ws.push(new Set([...W, ...TOOLS[t].add]));
      }
      return ws;
    }
    const setSrc = W => R`\{` + [...W].map(f => R`\c{${f}}`).join(",\\ ") + R`\}`;
    const guardSrc = (tool, mode) => (guardParts(tool, mode) || []).map(p => p.bot ? "⊥" : R`\c{${p.fact}}`).join(" ∧ ");

    const box = el("section", {class: "fm-sec fm-explorer", id: "rule-explorer", "aria-labelledby": "rule-explorer-h"});
    const wSeg = el("div", {class: "fm-seg", role: "group", "aria-label": "World state"});
    const tSeg = el("div", {class: "fm-seg", role: "group", "aria-label": "Tool"});
    const mSeg = el("div", {class: "fm-seg fm-xmode", role: "group", "aria-label": "Environment"});
    const mNote = el("p", {class: "fm-faint fm-small"});
    const wView = el("div", {class: "fm-xw"});
    const actPanel = el("div", {class: "fm-xpanel"});
    const reachPanel = el("div", {class: "fm-xpanel"});
    const verdict = el("p", {class: "fm-verdict", "aria-live": "polite"});
    box.append(
      el("h2", {id: "rule-explorer-h", text: "Rule explorer: the search of the worked example"}),
      P(R`Pick a world state and a tool, and watch each premise of World-Act turn true or false; below, Reach-Goal and Reach-Step are tried at the matching point of the protocol $${FIG2}$. The environment: one tool, execute_python; grants python, file_read, work_write. The account's home directory is recorded as a path that does not exist on a read-only system.`, "fm-secblurb"),
      el("div", {class: "fm-xctl"},
        el("div", null, el("span", {class: "fm-xlab", text: "Environment"}), mSeg),
        el("div", null, el("span", {class: "fm-xlab", text: "World state"}), wSeg),
        el("div", null, el("span", {class: "fm-xlab", text: "Tool"}), tSeg)),
      mNote,
      wView,
      el("div", {class: "fm-xgrid"}, actPanel, reachPanel),
      verdict);

    function segButtons(seg, items, cur, pick) {
      seg.replaceChildren(...items.map(([v, label, aria, title]) => {
        const b = el("button", {type: "button", "aria-pressed": String(v === cur), "aria-label": aria || null, title: title || null, "data-v": String(v), onclick: () => pick(v)});
        b.appendChild(typeof label === "string" ? doc.createTextNode(label) : label);
        return b;
      }));
    }
    function premRow(src, ok, why, na) {
      return el("div", {class: "fm-xprem " + (na ? "na" : ok ? "yes" : "no")},
        el("span", {class: "fm-st", "aria-hidden": "true", text: na ? "–" : ok ? "✓" : "✗"}),
        el("span", {class: "fm-sr", text: na ? "not needed: " : ok ? "holds: " : "does not hold: "}),
        el("div", {class: "fm-xpf"}, math(src), why ? el("p", null, rich(why)) : null));
    }
    function conclRow(src, on, offText) {
      return el("div", {class: "fm-xconcl " + (on ? "on" : "off")},
        el("div", {class: "fm-xbar"}),
        el("div", {class: "fm-xpf"}, el("span", {class: "fm-sr", text: on ? "conclusion derived: " : "no conclusion: "}), math(src),
          el("p", {class: "fm-xc-say"}, on ? "The conclusion holds." : offText)));
    }
    function render() {
      const mode = st.mode, ws = worlds(mode);
      if (st.w >= ws.length) st.w = ws.length - 1;
      const k = st.w, W = ws[k];
      segButtons(mSeg, MODES.map(([v, label]) => [v, label]), mode, v => { st.mode = v; render(); });
      segButtons(wSeg, ws.map((_, i) => [i, math(R`W_${i}`), "W" + i]), k, v => { st.w = v; render(); });
      segButtons(tSeg, ORDER.map(t => [t, t, t + " (" + TOOLS[t].pack + ")", "Tool " + TOOLS[t].pack + " in the pack, via " + TOOLS[t].via]), st.tool, v => { st.tool = v; render(); });
      mNote.textContent = mode === "recorded"
        ? "As recorded. write is bound via writable_home_directory, which is not a tool of this environment, so the checker removes write from Γ."
        : mode === "tool" ? "Not the recorded environment: a tool writable_home_directory is added by hand. write is now in Γ, but its need writable_home_directory is not granted, so the checker writes ⊥ in its guard."
          : "Not the recorded environment: the tool is added and writable_home_directory is granted, so needs:writable_home_directory is true from the start.";
      wView.replaceChildren(el("div", {class: "fm-xwl"}, math(R`W_${k} = ${setSrc(W)}`)),
        k === 0 ? P(R`At the start the only true fact is that reading files is granted${mode === "both" ? " (and, in this what-if, writing in the home directory)" : ""}.`, "fm-faint") :
          P(R`$W_${k} = W_${k - 1} ∪ \{\c{${TOOLS[ORDER[k - 1]].add[0]}}\}$: the world state after ${ORDER[k - 1]}.`, "fm-faint"));

      /* World-Act for the chosen tool at W_k */
      const t = st.tool, parts = guardParts(t, mode), ok1 = holds(t, W, mode);
      const W2 = new Set([...W, ...TOOLS[t].add]);
      const idxNext = ws.findIndex(x => x.size === W2.size && [...W2].every(f => x.has(f)));
      const wName = idxNext >= 0 && idxNext !== k ? R`W_${idxNext}` : "W'";
      const head = el("h3", null, "World-Act ", el("span", {class: "fm-faint", text: "for " + t + " in "}), math(R`W_${k}`));
      const tail = P("World-Act does not look at the protocol. The protocol decides which tool comes next (rule G-Act-E): here " + (k < 3 ? ORDER[k] : "none, the protocol has ended") + ".", "fm-faint fm-small");
      if (!parts) {
        actPanel.replaceChildren(head,
          premRow(R`\c{${t}} ∈ \rm{dom}(Γ)`, false, R`The rule presupposes it: the guard is looked up in $Γ$. write is bound *via writable_home_directory*, and this environment's only tool is execute_python, so write has no entry in $Γ$.`),
          premRow(R`W_${k} ⊨ \it{pre}_{\c{${t}}}`, false, R`Undefined: there is no guard to look up. The pack's own guard, $\c{example_read} ∧ \c{home_resolved}$, is not what fails.`, true),
          conclRow(R`⟨W_${k}⟩\;\c{${t}}\;⟨W'⟩`, false, "No instance: the tool does not exist in this environment (missing capability), in every world state."),
          tail);
      } else {
        const missing = parts.filter(p => !p.bot && !W.has(p.fact)).map(p => p.fact);
        const why1 = parts.some(p => p.bot) ? R`$⊥$ stands for *needs writable_home_directory*, which this environment does not grant. A guard with $⊥$ as a conjunct is false in every world state.`
          : missing.length ? R`$W_${k}$ does not contain $\c{${missing[0]}}$.` : R`Every conjunct of the guard is in $W_${k}$.`;
        actPanel.replaceChildren(head,
          premRow(R`W_${k} ⊨ ${guardSrc(t, mode)}`, ok1, why1),
          premRow(R`${wName} = W_${k} ∪ \{\c{${TOOLS[t].add[0]}}\} ∈ \rm{apply}(\it{eff}_{\c{${t}}},W_${k})`, true,
            R`$\rm{apply}$ is always defined; this premise alone does not let the tool run.`),
          conclRow(R`⟨W_${k}⟩\;\c{${t}}\;⟨${wName}⟩`, ok1, "No conclusion: the first premise fails, so the tool cannot run in this world state."),
          tail);
      }

      /* Reach-Goal and Reach-Step at (G_k, W_k) */
      const goalAt = j => j < ws.length && GOAL_FACTS.every(f => ws[j].has(f));
      const stepAt = j => j < 3 && j < ws.length && holds(ORDER[j], ws[j], mode);
      const achAt = j => (j === 3 && goalAt(3)) || (stepAt(j) && achAt(j + 1));
      const g1 = goalAt(k), g2 = k === 3;
      const s1 = stepAt(k), s2 = s1 && achAt(k + 1);
      const whyNoStep = j => !inGamma(ORDER[j], mode) ? `${ORDER[j]} has no entry in Γ here, so G-Act-E has no instance and the protocol cannot move.`
        : `${ORDER[j]} cannot run here (its guard fails), so the protocol cannot move.`;
      reachPanel.replaceChildren(
        el("h3", null, "Reach-Goal and Reach-Step ", el("span", {class: "fm-faint", text: "at "}), math(R`(G_${k},W_${k})`)),
        el("div", {class: "fm-xw fm-small"}, math(R`G_${k} = ${RESIDUAL[k]}`)),
        el("h4", {text: "Reach-Goal"}),
        premRow(R`W_${k} ⊨ ${GOALF}`, g1, g1 ? "The goal fact is in the world state." : "The goal fact is not in the world state."),
        premRow(R`G_${k} = \k{End}\ ∨\ ∃G'.\,G_${k} = ✓\gphi.G'`, g2, g2 ? "The protocol has ended." : "The protocol has not ended, and it has no goal marker."),
        conclRow(R`Γ;(G_${k},W_${k}) \ach \gphi`, g1 && g2, "Reach-Goal does not apply here."),
        el("h4", {text: "Reach-Step"}),
        k < 3
          ? premRow(R`(G_${k},W_${k}) ↝ (G_${k + 1},${s1 ? "W_" + (k + 1) : "W'"})`, s1, s1 ? `By G-Act-E: ${ORDER[k]} can run in this world state.` : whyNoStep(k))
          : premRow(R`(\k{End},W_${k}) ↝ (G',W')`, false, "The finished protocol makes no step."),
        premRow(s1 ? R`Γ;(G_${k + 1},W_${k + 1}) \ach \gphi` : R`Γ;(G',W') \ach \gphi`, s2,
          s1 ? (s2 ? "The goal is achievable from the next state." : "From the next state no rule leads to the goal.") : "Nothing to check: there is no next state.", !s1),
        conclRow(R`Γ;(G_${k},W_${k}) \ach \gphi`, s2, "Reach-Step does not apply here."));

      const ach0 = achAt(0);
      verdict.className = "fm-verdict " + (ach0 ? "ok" : "bad");
      verdict.replaceChildren(...(ach0
        ? [el("strong", {text: "Achievable"}), " in this what-if environment: witness read · resolve · write, and Reach-Goal applies at ", math(R`(\k{End},W_3)`), "."]
        : mode === "recorded"
          ? [el("strong", {text: "Impossible"}), ", reason ", el("code", {text: "MISSING_CAPABILITY"}), ", detail ", el("code", {text: CHECKER_DETAIL}),
            ". No rule applies at ", math(R`(G_2,W_2)`), ", so ", math(R`Γ;(G_0,W_0) ⊭◇ \gphi`), ". The tool write_personal_command cannot run here: writable_home_directory."]
          : [el("strong", {text: "Impossible"}), ", reason ", el("code", {text: "BLOCKED_GUARD"}), ": no rule applies at ", math(R`(G_2,W_2)`),
            ", so ", math(R`Γ;(G_0,W_0) ⊭◇ \gphi`), ". Tool write_personal_command is blocked: the runtime does not grant writable_home_directory."]));
    }
    render();
    return box;
  }

  /* =================================================================== THEOREMS ACT */
  function renderTheorems(root) {
    root.classList.add("fm", "fm-thms");
    const cards = {};

    /* --- what you get --- */
    const TILES = [
      ["thm-1", "\"Impossible\" is a guarantee for the pack.", "Theorem 1", "ok"],
      ["prop-1", "\"Achievable\" means only \"not ruled out\".", "Proposition 1", "warn"],
      ["thm-6", "The checker always stops, under four conditions.", "Theorem 6", "accent"],
      ["prop-2", "With unbounded creation of roles, the answer is \"unknown\".", "Proposition 2", "wait"],
      ["cor-1", "A verdict answers only the first of four questions.", "Corollary 1", "accent"],
    ];
    const summary = el("section", {class: "fm-sec fm-summary", "aria-labelledby": "thm-sum-h"},
      el("h2", {id: "thm-sum-h", text: "What you get"}),
      el("ul", {class: "fm-tiles"}, TILES.map(([id, text, ref, tone]) => el("li", null,
        el("button", {type: "button", class: "fm-tile " + tone, onclick: () => openCard(id, true)},
          el("span", {class: "fm-tile-t", text: text}), el("span", {class: "fm-tile-r", text: ref + " →"}))))));

    /* --- the setup picture --- */
    const setup = setupAnimation();

    /* --- the map --- */
    const mapInfo = el("div", {class: "fm-mapinfo", "aria-live": "polite"},
      P("Click a result to see what its proof uses (amber) and what uses it (green).", "fm-faint"));
    const map = dependencyMap(id => selectNode(id));
    const mapSec = el("section", {class: "fm-sec", id: "thm-map", "aria-labelledby": "thm-map-h"},
      el("h2", {id: "thm-map-h", text: "How the results depend on each other"}),
      P("Each arrow is drawn from the proofs. A solid arrow: the proof uses it. Blue: it shows that skillc's checker meets the hypotheses. Dashed: related, but not a step of a proof.", "fm-secblurb"),
      el("div", {class: "fm-mapwrap"}, map.svg),
      el("div", {class: "fm-maplegend"},
        el("span", null, el("i", {class: "fm-lg solid"}), "the proof uses it"),
        el("span", null, el("i", {class: "fm-lg inst"}), "meets the hypotheses of"),
        el("span", null, el("i", {class: "fm-lg rel"}), "related, not a proof step"),
        el("span", null, el("i", {class: "fm-lg dep"}), "depends on"),
        el("span", null, el("i", {class: "fm-lg use"}), "used by")),
      mapInfo);

    function selectNode(id) {
      map.select(id);
      const r = RES[id];
      const ins = EDGES.filter(e => e.to === id), outs = EDGES.filter(e => e.from === id);
      const item = e => {
        const other = e.from === id ? e.to : e.from;
        return el("li", null, el("button", {type: "button", class: "fm-link", onclick: () => selectNode(other), text: RES[other].kind + (RES[other].name ? ", " + RES[other].name : "")}),
          e.kind === "rel" ? el("span", {class: "fm-faint", text: " (related)"}) : e.kind === "inst" ? el("span", {class: "fm-faint", text: " (meets the hypotheses)"}) : null,
          el("span", {class: "fm-faint", text: ": " + e.src}));
      };
      mapInfo.replaceChildren(
        el("h3", null, r.kind, r.name ? ", " + r.name : ""),
        el("p", {class: "fm-claim", text: r.claim}),
        el("div", {class: "fm-dep2"},
          el("div", null, el("h4", {class: "dep", text: "Depends on"}), ins.length ? el("ul", null, ins.map(item)) : el("p", {class: "fm-faint", text: "Nothing among these results."})),
          el("div", null, el("h4", {class: "use", text: "Used by"}), outs.length ? el("ul", null, outs.map(item)) : el("p", {class: "fm-faint", text: "Nothing among these results."}))),
        el("button", {type: "button", class: "fm-btn small", onclick: () => openCard(id, true), text: "Go to its card ↓"}));
      openCard(id, false);
    }

    /* --- the cards --- */
    let curTag = "all";
    const filterBtns = [["all", "all"], ...TAGS].map(([v, label]) =>
      el("button", {type: "button", "aria-pressed": String(v === "all"), onclick: () => { curTag = v; applyTag(); }, text: label}));
    function applyTag() {
      filterBtns.forEach((b, i) => b.setAttribute("aria-pressed", String(([["all"], ...TAGS][i][0]) === curTag)));
      RESULTS.forEach(r => { cards[r.id].hidden = curTag !== "all" && r.tag !== curTag; });
    }
    root.fmClearFilters = () => { curTag = "all"; applyTag(); };
    const cardsBar = el("div", {class: "fm-cardsbar"},
      el("div", {class: "fm-seg", role: "group", "aria-label": "Show results about"}, filterBtns),
      el("div", {class: "fm-exp"},
        el("button", {type: "button", class: "fm-btn ghost small", onclick: () => RESULTS.forEach(r => cards[r.id].fmSetOpen(true)), text: "Expand all"}),
        el("button", {type: "button", class: "fm-btn ghost small", onclick: () => RESULTS.forEach(r => cards[r.id].fmSetOpen(false)), text: "Collapse all"})));
    const list = el("div", {class: "fm-cards"});
    RESULTS.forEach(r => { cards[r.id] = resultCard(r); list.appendChild(cards[r.id]); });
    const cardsSec = el("section", {class: "fm-sec", id: "thm-cards", "aria-labelledby": "thm-cards-h"},
      el("h2", {id: "thm-cards-h", text: "The results, one by one"}),
      P("In the order of the proofs. Each card has the claim in plain words, an example, and, collapsed, the formal statement.", "fm-secblurb"),
      cardsBar, list);

    function openCard(id, scroll) {
      const c = cards[id];
      if (!c) return;
      if (c.hidden) { curTag = "all"; applyTag(); }
      c.fmSetOpen(true);
      if (scroll) {
        c.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"});
        setTimeout(() => { try { c.focus({preventScroll: true}); } catch (e) { /* old browser */ } }, REDUCED ? 0 : 350);
      }
    }

    function resultCard(r) {
      const bodyId = nextId("card");
      const art = el("article", {class: "fm-card tag-" + r.tag, id: r.id, tabindex: "-1", "data-tag": r.tag});
      const tagLabel = (TAGS.find(t => t[0] === r.tag) || [r.tag, r.tag])[1];
      const btn = el("button", {type: "button", class: "fm-card-h", "aria-expanded": "false", "aria-controls": bodyId},
        el("span", {class: "fm-card-kind", text: r.kind}),
        el("span", {class: "fm-card-name"}, r.name + (r.sub ? " (" + r.sub + ")" : "")),
        el("span", {class: "fm-card-tag", text: tagLabel}),
        el("span", {class: "fm-card-claim", text: r.claim}),
        el("span", {class: "fm-card-chev", "aria-hidden": "true", text: "▸"}));
      const body = el("div", {class: "fm-card-b", id: bodyId, hidden: true});
      body.appendChild(el("ul", {class: "fm-bul"}, r.bullets.map(b => typeof b === "string" ? el("li", {text: b})
        : el("li", null, b.text, el("ul", {class: "fm-abcd"}, b.sub.map(s => el("li", {text: s})))))));
      const vis = VISUALS[r.visual];
      if (vis) body.appendChild(vis());
      if (r.mech) body.appendChild(P(r.mech, "fm-mech"));
      const fdet = el("details", {class: "fm-formal"},
        el("summary", null, "Formal statement", el("span", {class: "fm-faint", text: "  " + (r.label || "")})));
      if (r.paperName) fdet.appendChild(P("Full name: *" + r.kind + " (" + r.paperName + ")*.", "fm-faint"));
      for (const part of r.formal) {
        if (typeof part === "string") fdet.appendChild(P(part, "fm-fstate"));
        else if (part.m) fdet.appendChild(el("div", {class: "fm-disp fm-flab"}, part.label ? el("span", {class: "fm-sc2", text: part.label}) : null, math(part.m, true)));
        else if (part.code) fdet.appendChild(el("pre", {class: "fm-code", text: part.code}));
        else if (part.note) fdet.appendChild(P(part.note, "fm-fnote"));
        else if (part.table) fdet.appendChild(el("div", {class: "fm-gwrap"}, el("table", {class: "fm-ctab"},
          el("thead", null, el("tr", null, part.table[0].map(h => el("th", {text: h})))),
          el("tbody", null, part.table.slice(1).map(row => el("tr", null, row.map(c => el("td", {text: c}))))))));
      }
      body.appendChild(fdet);
      const ins = EDGES.filter(e => e.to === r.id), outs = EDGES.filter(e => e.from === r.id);
      const lk = (e, other) => el("button", {type: "button", class: "fm-link", title: e.src, onclick: () => openCard(other, true),
        text: RES[other].kind + (e.kind === "rel" ? " (related)" : "")});
      const deps = el("div", {class: "fm-deps"});
      if (ins.length) deps.append(el("span", {class: "fm-faint", text: "Depends on: "}), ...joinNodes(ins.map(e => lk(e, e.from))));
      if (outs.length) deps.append(el("span", {class: "fm-faint", text: (ins.length ? "  ·  " : "") + "Used by: "}), ...joinNodes(outs.map(e => lk(e, e.to))));
      deps.append(el("span", {class: "fm-faint", text: "  ·  "}), el("button", {type: "button", class: "fm-link", text: "Show on the map", onclick: () => { selectNode(r.id); doc.getElementById("thm-map").scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"}); }}));
      body.appendChild(deps);
      const rules = THM_RULES[r.id];
      if (rules && rules.length) {
        body.appendChild(el("div", {class: "fm-deps"}, el("span", {class: "fm-faint", text: "Rules it is about: "}),
          ...joinNodes(rules.map(x => linkBtn(x.name, "act-rules", x.id)))));
      }
      art.append(btn, body);
      art.fmSetOpen = open => {
        btn.setAttribute("aria-expanded", String(open));
        body.hidden = !open;
        art.classList.toggle("open", open);
      };
      btn.addEventListener("click", () => art.fmSetOpen(btn.getAttribute("aria-expanded") !== "true"));
      return art;
    }

    root.append(
      el("div", {class: "fm-head"}, el("h1", {text: "Theorems"}),
        el("p", {text: "What the theorems prove for skillc, in plain words, with the formal statements one click away."})),
      summary, setup, mapSec, cardsSec);
  }
  function joinNodes(nodes) {
    const out = [];
    nodes.forEach((n, i) => { if (i) out.push(doc.createTextNode(", ")); out.push(n); });
    return out;
  }

  /* --------------------------------------------------------------- the setup picture
     Two examples of the same task. Each takes exactly three presses of Step from the start. */
  const SETUP_EXAMPLES = {
    ok: {
      label: "Achievable",
      blurb: "Budget 500. The real run search, hold, pay with fare = 420, and the checker's matching path through states that say fare ≥ 300.",
      tools: ["search", "hold", "pay"],
      real: [
        {facts: [], nums: "budget = 500"},
        {facts: [], nums: "fare = 420, budget = 500"},
        {facts: ["held"], nums: "fare = 420, budget = 500"},
        {facts: ["held", "booked"], nums: "fare = 420, budget = 80"},
      ],
      abs: [
        {facts: [], nums: "budget = 500"},
        {facts: [], nums: "fare ≥ 300, budget = 500", many: ["300", "…", "420", "…", "800", "…"], pick: 2},
        {facts: ["held"], nums: "fare ≥ 300, budget = 500", many: ["300", "…", "420", "…", "800", "…"], pick: 2},
        {facts: ["held", "booked"], nums: "300 ≤ fare ≤ 500, budget = 500 − fare", many: ["300", "…", "420", "…", "500"], pick: 2},
      ],
      say: [
        "Start. The checker's state A₀ represents the real state C₀. Press Step three times.",
        "Step-sim: the real agent runs search and gets fare = 420. The checker has the matching step search. Its state only says fare ≥ 300, so it stands for many real states, the real one among them.",
        "Step-sim again: hold on both sides. The fact held is kept exactly; only the numbers are abstract.",
        "pay needs held ∧ fare ≤ budget: 420 ≤ 500 holds, and the checker's fare ≥ 300 ∧ fare ≤ 500 can hold, so both sides pay. Goal-sim: booked holds in C₃, and the checker counts A₃ as a goal state.",
      ],
    },
    bad: {
      label: "Impossible, rejected by the checker",
      blurb: "The same task with budget 200, while every fare is at least 300. The checker explores everything and rejects the goal.",
      tools: ["search", "hold", "pay"],
      blockedAt: 3,
      real: [
        {facts: [], nums: "budget = 200"},
        {facts: [], nums: "fare = 420, budget = 200"},
        {facts: ["held"], nums: "fare = 420, budget = 200"},
      ],
      abs: [
        {facts: [], nums: "budget = 200"},
        {facts: [], nums: "fare ≥ 300, budget = 200", many: ["300", "…", "420", "…", "800", "…"], pick: 2},
        {facts: ["held"], nums: "fare ≥ 300, budget = 200", many: ["300", "…", "420", "…", "800", "…"], pick: 2},
      ],
      blockedReal: "420 ≤ 200 is false",
      blockedAbs: "fare ≥ 300 ∧ fare ≤ 200 is unsatisfiable",
      samples: [300, 420, 800],
      say: [
        "Start, with budget = 200. Press Step three times.",
        "search on both sides: the real fare is 420; the checker only knows fare ≥ 300.",
        "hold on both sides. The fact held is kept exactly.",
        "pay needs held ∧ fare ≤ budget. For every real fare (at least 300) it is false; in the checker's state, fare ≥ 300 ∧ fare ≤ 200 is unsatisfiable, so neither side has a pay step. The checker has explored every state, found no goal state, and answers IMPOSSIBLE. By Theorem 1, no real run reaches booked.",
      ],
    },
  };
  function setupAnimation() {
    let f = 0, ex = "ok";
    const N = 3;
    const grid = el("div", {class: "fm-sim", role: "img", "aria-label": "The real run and the checker's path, side by side"});
    const cap = el("p", {class: "fm-simcap", "aria-live": "polite"});
    const blurb = el("p", {class: "fm-secblurb"});
    const prog = el("span", {class: "fm-faint fm-simprog"});
    const back = el("button", {type: "button", class: "fm-btn ghost small", text: "◂ Back"});
    const step = el("button", {type: "button", class: "fm-btn small", text: "Step ▸"});
    const again = el("button", {type: "button", class: "fm-btn ghost small", text: "Restart"});
    const exBtns = Object.entries(SETUP_EXAMPLES).map(([k, e]) =>
      el("button", {type: "button", "aria-pressed": String(k === ex), "data-example": k, text: e.label, onclick: () => { ex = k; f = 0; draw(); }}));
    function stateBox(side, i, s, goal) {
      const name = (side === "real" ? "C" : "A") + "₀₁₂₃"[i];
      return el("div", {class: "fm-simst " + side + (goal ? " goal" : "")},
        el("div", {class: "fm-simst-h"}, el("b", {text: name}), goal ? el("span", {class: "fm-goalbadge", text: side === "real" ? "goal booked holds ✓" : "counted as goal ✓"}) : null),
        el("div", {class: "fm-simfacts"}, s.facts.length ? s.facts.map(x => el("span", {class: "fm-fact", text: x})) : el("span", {class: "fm-faint", text: "no facts yet"})),
        el("div", {class: "fm-simnums", text: s.nums}),
        side === "abs" && s.many ? el("div", {class: "fm-many", title: "One checker state stands for many real states"},
          el("span", {class: "fm-faint", text: "stands for fare ="}),
          s.many.map((m, k) => el("span", {class: "fm-ghost" + (k === s.pick ? " real" : ""), text: m}))) : null);
    }
    function draw() {
      const E = SETUP_EXAMPLES[ex];
      exBtns.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.example === ex)));
      blurb.textContent = E.blurb;
      grid.className = "fm-sim ex-" + ex;
      grid.replaceChildren(
        el("div", {class: "fm-simhead real", text: "The real system: the agent as it runs"}),
        el("div", {class: "fm-simhead mid", text: ""}),
        el("div", {class: "fm-simhead abs", text: "The checker's system: what the search explores"}));
      for (let i = 0; i <= f; i++) {
        const cur = i === f ? " cur" : "";
        const blocked = E.blockedAt === i;
        if (i > 0 && !blocked) {
          grid.append(
            el("div", {class: "fm-simstep real" + cur}, el("span", {class: "fm-arrow", text: "↓"}), " ", el("code", {text: E.tools[i - 1]})),
            el("div", {class: "fm-simstep mid" + cur, text: "matching step"}),
            el("div", {class: "fm-simstep abs" + cur}, el("span", {class: "fm-arrow", text: "↓"}), " ", el("code", {text: E.tools[i - 1]})));
        }
        if (blocked) {
          grid.append(
            el("div", {class: "fm-simstep real no" + cur}, el("span", {class: "fm-arrow", text: "✗"}), " ", el("code", {text: E.tools[i - 1]}), el("small", {text: " " + E.blockedReal})),
            el("div", {class: "fm-simstep mid" + cur, text: "no step on either side"}),
            el("div", {class: "fm-simstep abs no" + cur}, el("span", {class: "fm-arrow", text: "✗"}), " ", el("code", {text: E.tools[i - 1]}), el("small", {text: " " + E.blockedAbs})));
          grid.append(
            el("div", {class: "fm-simrow" + cur}, el("div", {class: "fm-simst real fm-noreach"},
              el("div", {class: "fm-simst-h"}, el("b", {text: "every real run"})),
              el("ul", {class: "fm-samples"}, E.samples.map(v => el("li", null,
                el("span", {class: "fm-st", "aria-hidden": "true", text: "✗"}), ` fare = ${v}: pay blocked (${v} > 200), no run reaches booked`))))),
            el("div", {class: "fm-simabs" + cur}, el("span", {text: "Theorem 1"})),
            el("div", {class: "fm-simrow" + cur}, el("div", {class: "fm-simst abs fm-rejected"},
              el("div", {class: "fm-stamp", text: "REJECTED"}),
              el("b", {text: "Searched every state: no goal state"}),
              el("span", {text: "The checker answers IMPOSSIBLE."}))),
            el("div", {class: "fm-simverdict"}, el("strong", {text: "IMPOSSIBLE"}),
              " The checker found no goal state; by Theorem 1, no real run reaches booked, whatever the fare."));
          continue;
        }
        const goal = !E.blockedAt && i === N && f === N;
        grid.append(
          el("div", {class: "fm-simrow" + cur}, stateBox("real", i, E.real[i], goal)),
          el("div", {class: "fm-simabs" + cur}, el("span", {text: "represents"})),
          el("div", {class: "fm-simrow" + cur}, stateBox("abs", i, E.abs[i], goal)));
      }
      cap.textContent = E.say[f];
      prog.textContent = `Step ${f} of ${N}`;
      back.disabled = f === 0;
      step.disabled = f === N;
    }
    back.addEventListener("click", () => { if (f > 0) { f--; draw(); } });
    step.addEventListener("click", () => { if (f < N) { f++; draw(); if (step.disabled) again.focus(); } });
    again.addEventListener("click", () => { f = 0; draw(); step.focus(); });
    draw();
    return el("section", {class: "fm-sec", id: "thm-setup", "aria-labelledby": "thm-setup-h"},
      el("h2", {id: "thm-setup-h", text: "The setup: two systems, step-sim and goal-sim"}),
      el("div", {class: "fm-seg fm-exsw", role: "group", "aria-label": "Example"}, exBtns),
      blurb,
      el("div", {class: "fm-simctl"}, back, step, again, prog),
      cap, el("div", {class: "fm-simwrap"}, grid));
  }

  /* --------------------------------------------------------------- the dependency map */
  function dependencyMap(onPick) {
    const W = 1060, H = 540;
    const svgEl = sv("svg", {viewBox: `0 -36 ${W} ${H + 36}`, class: "fm-map", role: "group", "aria-label": "Dependency map of the results"});
    const defs = sv("defs");
    const mk = (id, cls) => sv("marker", {id, viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse"},
      sv("path", {d: "M0,0 L10,5 L0,10 z", class: cls}));
    const mid = nextId("arr");
    defs.append(mk(mid, "fm-mk"), mk(mid + "-i", "fm-mk inst"), mk(mid + "-d", "fm-mk dep"), mk(mid + "-u", "fm-mk use"));
    svgEl.appendChild(defs);
    const gEdges = sv("g", {class: "fm-edges"}), gLabels = sv("g", {class: "fm-elabels"}), gNodes = sv("g", {class: "fm-nodes"});
    const nodeEls = {}, edgeEls = [];
    for (const e of EDGES) {
      const [sx0, sy0] = MAP_POS[e.from], [tx0, ty0] = MAP_POS[e.to];
      let d, lx, ly;
      if (Math.abs(sx0 - tx0) < 5) {
        const x = sx0 + NODE_W / 2 + (e.kind === "inst" ? 0 : 0);
        const up = ty0 < sy0;
        const y1 = up ? sy0 : sy0 + NODE_H, y2 = up ? ty0 + NODE_H : ty0;
        d = `M${x},${y1} L${x},${y2}`;
        lx = e.kind === "inst" ? x - 8 : x + 8; ly = up ? y2 + 18 : y2 - 14;
      } else if (sy0 === ty0 && tx0 - sx0 > NODE_W + 60) {
        // same row, skipping a node: arc above the row
        const x1 = sx0 + NODE_W / 2, x2 = tx0 + NODE_W / 2, y = sy0;
        d = `M${x1},${y} C${x1},${y - 40} ${x2},${y - 40} ${x2},${y}`;
        lx = (x1 + x2) / 2; ly = y - 34;
      } else {
        const x1 = sx0 + NODE_W, y1 = sy0 + NODE_H / 2, x2 = tx0, y2 = ty0 + NODE_H / 2;
        const dx = Math.max(30, (x2 - x1) / 2);
        d = `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
        lx = (x1 + x2) / 2; ly = (y1 + y2) / 2 - 6;
      }
      const path = sv("path", {d, class: "fm-edge " + e.kind, "marker-end": `url(#${e.kind === "inst" ? mid + "-i" : mid})`},
        sv("title", {text: e.src}));
      gEdges.appendChild(path);
      edgeEls.push({e, path, mid});
      if (e.label) {
        const vertical = Math.abs(sx0 - tx0) < 5;
        gLabels.appendChild(sv("text", {x: lx, y: ly, class: "fm-elabel", "text-anchor": vertical ? (e.kind === "inst" ? "end" : "start") : "middle", text: e.label}));
      }
    }
    for (const r of RESULTS) {
      const [x, y] = MAP_POS[r.id];
      const g = sv("g", {class: "fm-node tag-" + r.tag, tabindex: "0", role: "button", transform: `translate(${x},${y})`,
        "aria-label": `${r.kind}${r.name ? ", " + r.name : ""}: show what it depends on and what uses it`},
        sv("rect", {width: NODE_W, height: NODE_H, rx: "10", class: "fm-nbox"}),
        sv("rect", {width: "6", height: NODE_H - 16, x: "6", y: "8", rx: "3", class: "fm-ntag"}),
        sv("text", {x: "20", y: "21", class: "fm-nk", text: r.kind}),
        sv("text", {x: "20", y: "40", class: "fm-nn", text: r.id === "res-setup" ? "step-sim, goal-sim" : r.name}));
      const pick = () => onPick(r.id);
      g.addEventListener("click", pick);
      g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
      nodeEls[r.id] = g;
      gNodes.appendChild(g);
    }
    svgEl.append(gEdges, gLabels, gNodes);
    function select(id) {
      Object.entries(nodeEls).forEach(([k, g]) => g.classList.remove("sel", "dep", "use"));
      nodeEls[id].classList.add("sel");
      for (const {e, path} of edgeEls) {
        path.classList.remove("dep", "use");
        let mkId = e.kind === "inst" ? mid + "-i" : mid;
        if (e.to === id) { path.classList.add("dep"); nodeEls[e.from].classList.add("dep"); mkId = mid + "-d"; }
        if (e.from === id) { path.classList.add("use"); nodeEls[e.to].classList.add("use"); mkId = mid + "-u"; }
        path.setAttribute("marker-end", `url(#${mkId})`);
      }
      svgEl.classList.add("has-sel");
    }
    return {svg: svgEl, select};
  }

  /* ------------------------------------------------------------- the small visuals
     One picture per result. Stepped pictures move only when Step is pressed, so they are
     static under reduced motion as well. */
  function chain(label, items, tone) {
    const row = el("div", {class: "fm-chain" + (tone ? " " + tone : "")});
    items.forEach((it, i) => {
      if (i) row.appendChild(el("span", {class: "fm-carr", "aria-hidden": "true"}, it.via ? el("small", {text: it.via}) : null, "→"));
      row.appendChild(el("span", {class: "fm-cbox " + (it.st || "")},
        el("b", {text: it.t}), it.sub ? el("small", {text: it.sub}) : null));
    });
    return el("div", {class: "fm-chainrow"}, el("div", {class: "fm-clabel", text: label}), row);
  }
  /* a picture with Step / Reset buttons; draw(k) returns the content of step k (0..n) */
  function stepper(label, n, draw, say) {
    let k = 0;
    const area = el("div", {class: "fm-stp-area"});
    const cap = el("p", {class: "fm-stp-say", "aria-live": "polite"});
    const cnt = el("span", {class: "fm-faint fm-small"});
    const stepB = el("button", {type: "button", class: "fm-btn small", text: "Step ▸"});
    const resetB = el("button", {type: "button", class: "fm-btn ghost small", text: "Reset"});
    function upd() {
      area.replaceChildren(draw(k));
      cap.textContent = say ? say[k] : "";
      cnt.textContent = `Step ${k} of ${n}`;
      stepB.disabled = k === n; resetB.disabled = k === 0;
    }
    stepB.addEventListener("click", () => { if (k < n) { k++; upd(); if (k === n) resetB.focus(); } });
    resetB.addEventListener("click", () => { k = 0; upd(); stepB.focus(); });
    upd();
    return el("div", {class: "fm-vis fm-stp"},
      el("div", {class: "fm-stp-h"}, el("span", {class: "fm-clabel", text: label}), stepB, resetB, cnt), area, cap);
  }
  /* small SVG helpers */
  function svgBox(w, h, label) {
    const s = sv("svg", {viewBox: `0 0 ${w} ${h}`, class: "fm-vsvg", role: "img", "aria-label": label});
    const id = nextId("vm");
    s.appendChild(sv("defs", null, sv("marker", {id, viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "6", markerHeight: "6", orient: "auto-start-reverse"},
      sv("path", {d: "M0,0 L10,5 L0,10 z", class: "fm-vmk"}))));
    s.fmArrow = id;
    return s;
  }
  function vEdge(s, a, b, r, cls) {
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1;
    return sv("line", {x1: a[0] + dx / L * r, y1: a[1] + dy / L * r, x2: b[0] - dx / L * (r + 2), y2: b[1] - dy / L * (r + 2),
      class: "fm-ve " + (cls || ""), "marker-end": `url(#${s.fmArrow})`});
  }
  const vText = (x, y, t, cls, anchor) => sv("text", {x, y, class: "fm-vt " + (cls || ""), "text-anchor": anchor || "middle", text: t});
  const tag = (t, cls) => el("span", {class: "fm-vtag " + (cls || ""), text: t});

  const VISUALS = {
    setupLink: () => el("p", {class: "fm-vis-link"}, el("button", {type: "button", class: "fm-link", text: "Play it in the setup picture ↑",
      onclick: () => { const t = doc.getElementById("thm-setup"); if (t) t.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"}); }})),

    /* Lemma 1: a real run of three steps, the checker path built under it one step at a time */
    lem1: () => stepper("A real run, and the checker's path built under it", 3, k => {
      const tools = ["search", "hold", "pay"];
      const real = ["budget = 500", "fare = 420", "fare = 420, held", "booked"];
      const abs = ["budget = 500", "fare ≥ 300", "fare ≥ 300, held", "booked"];
      const g = el("div", {class: "fm-l1"});
      const cell = (row, col, node) => { node.style.gridRow = row; node.style.gridColumn = col; g.appendChild(node); };
      for (let i = 0; i < 4; i++) {
        cell(1, 2 * i + 1, el("div", {class: "fm-l1box real"}, el("b", {text: "C" + "₀₁₂₃"[i]}), el("small", {text: real[i]})));
        cell(2, 2 * i + 1, el("div", {class: "fm-l1rep" + (i <= k ? " on" : ""), text: i <= k ? "represents" : ""}));
        cell(3, 2 * i + 1, i <= k ? el("div", {class: "fm-l1box abs" + (i === k ? " cur" : "")}, el("b", {text: "A" + "₀₁₂₃"[i]}), el("small", {text: abs[i]}))
          : el("div", {class: "fm-l1box ghost", text: "?"}));
        if (i < 3) {
          cell(1, 2 * i + 2, el("div", {class: "fm-l1arr"}, el("small", {text: tools[i]}), "→"));
          cell(3, 2 * i + 2, el("div", {class: "fm-l1arr" + (i < k ? "" : " off")}, el("small", {text: tools[i]}), "→"));
        }
      }
      return el("div", {class: "fm-l1wrap"}, el("div", {class: "fm-l1lab"}, el("span", {text: "real"}), el("span"), el("span", {text: "checker"})), g);
    }, ["The checker starts at A₀, which represents C₀.",
      "One real step, one matching checker step (step-sim).",
      "Again: the path is extended by the next matching step.",
      "The whole run is carried over: n real steps, n matching checker steps, whatever n is."]),

    /* Lemma 2: system 2 has every edge of system 1 plus more; reachable sets nested */
    lem2: () => {
      const s = svgBox(600, 200, "Two systems on the same states. System 2 has every step of system 1 and more; its reachable set contains that of system 1.");
      const P = {s: [30, 100], a: [100, 50], b: [175, 50], c: [100, 150], d: [175, 150], e: [245, 100]};
      const E1 = [["s", "a"], ["a", "b"], ["s", "c"]], EX = [["c", "d"], ["b", "e"], ["d", "e"]];
      const R1 = new Set(["s", "a", "b", "c"]);
      [[0, "System 1", false], [320, "System 2: the same steps, and more", true]].forEach(([ox, title, two]) => {
        const g = sv("g", {transform: `translate(${ox},0)`});
        g.appendChild(vText(0, 16, title, "fm-vth", "start"));
        const edges = two ? E1.concat(EX) : E1;
        edges.forEach(([x, y]) => g.appendChild(vEdge(s, P[x], P[y], 14, EX.some(e => e[0] === x && e[1] === y) ? "extra" : "")));
        Object.entries(P).forEach(([n, [x, y]]) => {
          const cls = R1.has(n) ? "r1" : two ? "r2" : "";
          g.append(sv("circle", {cx: x, cy: y, r: 14, class: "fm-vn " + cls}), vText(x, y + 4, n, "fm-vnl"));
        });
        if (two) g.appendChild(vText(208, 186, "extra steps", "fm-vextra", "middle"));
        s.appendChild(g);
      });
      return el("div", {class: "fm-vis"}, s,
        el("div", {class: "fm-vleg"}, el("span", null, el("i", {class: "fm-vsw r1"}), "reachable from s in system 1"),
          el("span", null, el("i", {class: "fm-vsw r2"}), "reachable from s only in system 2"),
          el("span", null, el("i", {class: "fm-vsw extra"}), "steps only system 2 has")),
        el("p", {class: "fm-faint fm-small", text: "System 2 can follow every route of system 1, so what system 1 reaches is inside what system 2 reaches."}));
    },

    /* Theorem 1: the explored state space, no goal state in it, the real runs inside it */
    thm1: () => {
      const s = svgBox(600, 210, "The checker's fully explored state space contains no goal state; every real run stays inside it and none reaches the goal.");
      s.appendChild(sv("rect", {x: 10, y: 28, width: 400, height: 170, rx: 22, class: "fm-vregion"}));
      s.appendChild(vText(20, 20, "every state the checker can reach: searched to the end", "fm-vth", "start"));
      const N = [[45, 110], [115, 65], [115, 155], [190, 60], [190, 115], [265, 70], [265, 160], [340, 110], [190, 170]];
      const L = [[0, 1], [0, 2], [1, 3], [1, 4], [2, 8], [3, 5], [4, 5], [4, 6], [5, 7], [6, 7], [8, 6]];
      L.forEach(([a, b]) => s.appendChild(vEdge(s, N[a], N[b], 9, "")));
      N.forEach(([x, y], i) => s.appendChild(sv("circle", {cx: x, cy: y, r: 9, class: "fm-vn r1" + (i === 0 ? " start" : "")})));
      s.appendChild(sv("path", {d: "M45,118 C90,150 150,180 190,178 S250,168 265,168 S320,140 340,118", class: "fm-vrun"}));
      s.appendChild(sv("path", {d: "M45,102 C80,70 100,62 115,58 S170,52 190,52 S245,62 265,62", class: "fm-vrun"}));
      s.appendChild(vText(300, 52, "real runs", "fm-vrunl", "start"));
      s.appendChild(sv("rect", {x: 440, y: 55, width: 150, height: 110, rx: 16, class: "fm-vgoal"}));
      s.appendChild(vText(515, 90, "goal states", "fm-vgoall"));
      s.appendChild(vText(515, 108, "booked and", "fm-vsmall"));
      s.appendChild(vText(515, 123, "confirmation sent", "fm-vsmall"));
      s.appendChild(vText(515, 150, "none reached ✗", "fm-vbad"));
      return el("div", {class: "fm-vis"}, s,
        el("p", {class: "fm-faint fm-small", text: "Example: tools search, filter, book and no email tool. No checker state has the confirmation sent; every real run is followed by the checker (Lemma 1), so no real run sends it either."}));
    },

    /* Lemma 3: the formula after each tool, then "any value" at the loop; covered real states */
    lem3: () => {
      const FR = [
        {at: "start", psi: "budget = 500", ok: (f, b) => b === 500},
        {at: "after search", psi: "fare ≥ 300 ∧ budget = 500", ok: (f, b) => f >= 300 && b === 500},
        {at: "after pay", psi: "300 ≤ fare ≤ 500 ∧ budget = 500 − fare", ok: (f, b) => f >= 300 && f <= 500 && b === 500 - f},
        {at: "back at the loop: widening", psi: "⊤  (any value)", ok: () => true},
      ];
      const FARES = [100, 300, 420, 800], BUDGETS = [500, 200, 80];
      return stepper("The formula about the numbers, and the real states it covers", 3, k => {
        const fr = FR[k];
        const track = el("div", {class: "fm-l3track"}, FR.map((x, i) => el("span", {class: "fm-vtag" + (i === k ? " on" : i < k ? " done" : ""), text: x.at})));
        let n = 0;
        const tb = el("table", {class: "fm-l3grid"},
          el("thead", null, el("tr", null, el("th", {text: "budget \\ fare"}), FARES.map(f => el("th", {text: String(f)})))),
          el("tbody", null, BUDGETS.map(b => el("tr", null, el("th", {text: String(b)}), FARES.map(f => {
            const on = fr.ok(f, b); if (on) n++;
            return el("td", {class: on ? "on" : "", "aria-label": on ? "covered" : "not covered", text: on ? "●" : "○"});
          })))));
        return el("div", {class: "fm-l3"}, track,
          el("div", {class: "fm-l3psi" + (k === 3 ? " widen" : "")}, el("span", {class: "fm-faint", text: "ψ = "}), el("code", {text: fr.psi})),
          el("div", {class: "fm-l3row"}, tb, el("p", {class: "fm-small"}, el("b", {text: `${n} of 12`}), " sample real states are covered by this checker state.")));
      }, ["The checker starts with one formula about the numbers.",
        "After search it adds what search guarantees: fare ≥ 300.",
        "After pay the formula is the strongest postcondition: what is true of the numbers now.",
        "At the loop it forgets the formula (widening): every real state is covered. More, never fewer, so the checker still follows every real run."]);
    },

    /* Theorem 2: two fine states merged into one coarse state; the goal stays unreachable */
    thm2: () => {
      const s = svgBox(620, 200, "Two fine states are merged into one coarse state. The coarse system still does not reach the goal, so the fine one does not either.");
      const node = (x, y, t, cls, r) => [sv("circle", {cx: x, cy: y, r: r || 16, class: "fm-vn " + (cls || "")}), vText(x, y + (r ? 4 : 34), t, "fm-vnl2")];
      s.appendChild(vText(10, 18, "fine: more detail", "fm-vth", "start"));
      s.append(vEdge(s, [35, 100], [135, 55], 16), vEdge(s, [35, 100], [135, 145], 16));
      s.append(...node(35, 100, "start", "r1"), ...node(135, 55, "booked economy", "r1"), ...node(135, 145, "booked business", "r1"));
      s.append(sv("circle", {cx: 245, cy: 100, r: 18, class: "fm-vgoalc"}), vText(245, 104, "goal", "fm-vnl"), vText(245, 136, "unreachable", "fm-vbad"));
      s.appendChild(vText(310, 92, "merge", "fm-vth"));
      s.appendChild(sv("path", {d: "M285,100 L335,100", class: "fm-ve extra", "marker-end": `url(#${s.fmArrow})`}));
      s.appendChild(vText(360, 18, "coarse: the two become one", "fm-vth", "start"));
      s.append(sv("line", {x1: 406, y1: 100, x2: 458, y2: 100, class: "fm-ve", "marker-end": `url(#${s.fmArrow})`}));
      s.append(...node(390, 100, "start", "r1"), sv("circle", {cx: 490, cy: 100, r: 30, class: "fm-vn r1 merged"}), vText(490, 104, "booked", "fm-vnl"), vText(490, 148, "economy or business", "fm-vnl2"));
      s.append(sv("circle", {cx: 585, cy: 100, r: 18, class: "fm-vgoalc"}), vText(585, 104, "goal", "fm-vnl"), vText(570, 136, "still unreachable", "fm-vbad"));
      return el("div", {class: "fm-vis"}, s,
        el("p", {class: "fm-faint fm-small", text: "Every fine step is also a coarse step. The coarse system cannot reach the goal, so the fine system cannot either: the \"impossible\" verdict stays correct."}));
    },

    /* Theorem 3: the tool set grows while the same run stays valid */
    thm3: () => stepper("The tool set grows; the same run still works", 2, k => {
      const tools = [["search", "hold", "pay"], ["search", "hold", "pay", "email"], ["search", "hold", "pay", "email", "filter"]][k];
      return el("div", {class: "fm-t3"},
        el("div", {class: "fm-t3tools"}, el("span", {class: "fm-faint", text: "tools: "}), tools.map((t, i) => tag(t, i >= 3 ? "added" : ""))),
        chain("the run", [{t: "search", st: "ok"}, {t: "hold", st: "ok"}, {t: "pay", st: "ok"}, {t: "booked ✓", st: "goal"}]),
        el("p", {class: "fm-faint fm-small", text: k === 0 ? "Not claimed in reverse: without pay, the goal can become impossible."
          : "The added tools are not needed: the same run, with the same guards and effects, still reaches the goal."}));
    }, ["Booking works with search, hold, pay.", "Add email: the same run still works.", "Add another tool: still the same run, still the goal."]),

    /* Lemma 4: the written steps of a protocol; each step taken comes from that list */
    lem4: () => stepper("A protocol only takes steps that are written in it", 2, k => {
      const residual = ["search@booker . log@auditor . End", "search@booker . End", "End"][k];
      const taken = [[], ["log@auditor"], ["log@auditor", "search@booker"]][k];
      return el("div", {class: "fm-l4"},
        el("div", null, el("span", {class: "fm-faint", text: "protocol now: "}), el("code", {text: residual})),
        el("div", {class: "fm-l4list"}, el("span", {class: "fm-faint", text: "steps written in the protocol: "}),
          ["search@booker", "log@auditor"].map(x => tag(x + (taken.includes(x) ? " ✓ taken" : ""), taken.includes(x) ? "on" : "")),
          tag("book@booker: not written, never taken", "off")),
        el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "steps taken: "}), taken.length ? taken.join(", then ") : "none yet"));
    }, ["The protocol: the booker searches, the auditor logs. Two steps are written in it.",
      "The auditor logs first (the two roles do not wait for each other). The step is from the list.",
      "Then the booker searches: also from the list. No other step was ever possible."]),

    /* Lemma 5: the roles of the protocol and the active roles of the session, equal after each step */
    lem5: () => stepper("Roles of the protocol = roles still active in the session", 2, k => {
      const F = [
        {g: "planner→booker: find . search@booker . End", m: "planner[booker!find] ‖ booker[planner?find . search]", roles: ["planner", "booker"]},
        {g: "search@booker . End", m: "planner[0] ‖ booker[search]", roles: ["booker"]},
        {g: "End", m: "planner[0] ‖ booker[0]", roles: []},
      ][k];
      const set = (title, roles) => el("div", {class: "fm-l5set"}, el("span", {class: "fm-faint fm-small", text: title}),
        el("div", null, roles.length ? roles.map(r => tag(r, "role")) : el("span", {class: "fm-faint", text: "∅ (none)"})));
      return el("div", {class: "fm-l5"},
        el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "protocol: "}), el("code", {text: F.g})),
        el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "session: "}), el("code", {text: F.m})),
        el("div", {class: "fm-l5eq"}, set("roles named in the protocol", F.roles), el("b", {class: "fm-l5is", text: "= ✓"}), set("roles still active in the session", F.roles)));
    }, ["Two roles on each side.", "After the message find, the planner has nothing left to do: one role on each side.", "At the end: no role on either side."]),

    /* Theorem 4: session and protocol move together; what remains still matches */
    thm4: () => stepper("The session steps, the protocol makes the same step", 2, k => {
      const F = [
        ["search@booker . book@booker . End", "booker[search . book]", ""],
        ["book@booker . End", "booker[book]", "search@booker"],
        ["End", "booker[0]", "book@booker"],
      ][k];
      return el("div", {class: "fm-t4"},
        el("div", {class: "fm-t4row"}, el("span", {class: "fm-t4lab", text: "protocol"}), el("code", {text: F[0]})),
        el("div", {class: "fm-t4mid"}, F[2] ? tag("same step: " + F[2], "on") : tag("start", ""), tag("still follows ✓", "ok")),
        el("div", {class: "fm-t4row"}, el("span", {class: "fm-t4lab", text: "session"}), el("code", {text: F[1]})));
    }, ["The session follows the protocol at the start.", "The booker searches; the protocol allows that step, and what remains (book) still matches.", "The booker books; both are finished, and still match."]),

    /* Theorem 5: the protocol's next step can be taken; a deadlock cannot be typed */
    thm5: () => el("div", {class: "fm-vis fm-t5"},
      el("div", {class: "fm-t5p ok"}, el("b", {text: "Follows the protocol"}),
        el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "protocol's next step: "}), el("code", {text: "planner→worker: task"})),
        el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "session: "}), el("code", {text: "planner[worker!task …] ‖ worker[planner?task …]"})),
        tag("the session can take the step ✓", "ok")),
      el("div", {class: "fm-t5p bad"}, el("b", {text: "Deadlock: cannot follow any protocol"}),
        el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "session: "}), el("code", {text: "planner[worker?result …] ‖ worker[planner?task …]"})),
        el("div", {class: "fm-small fm-faint", text: "both wait for the other's message"}),
        el("div", {class: "fm-cross", "aria-hidden": "true"}),
        tag("no protocol types it ✗", "bad"))),

    /* Proposition 1: the checker's path with fare 420 against the real fare 800 */
    prop1: () => el("div", {class: "fm-vis"},
      chain("The checker's path (pack: search gives fare ≥ 300)", [{t: "search", sub: "fare = 420 is possible", st: "ok"}, {t: "hold", st: "ok"}, {t: "pay", sub: "420 ≤ 500", st: "ok"}, {t: "achievable", st: "goal"}]),
      chain("The real run (the only fare on sale is 800)", [{t: "search", sub: "fare = 800", st: "ok"}, {t: "hold", st: "ok"}, {t: "pay", sub: "800 > 500: fails", st: "bad"}, {t: "goal not reached", st: "faint"}])),

    /* Theorem 6: the loop with widening */
    thm6: () => stepper("A loop that lowers the budget", 3, k => el("div", {class: "fm-vis-in"},
      chain("Without widening", [{t: "budget = 500"}, {t: "380", via: "book"}, {t: "260", via: "book"}, {t: "140", via: "book"}, {t: "…", sub: "never ends", st: "bad", via: "book"}].slice(0, k === 3 ? 5 : k + 1)),
      chain("With widening", [{t: "budget = 500"}, {t: "any budget", via: "book", st: "accent", sub: "the formula is forgotten"}, {t: "any budget", via: "book", st: "ok", sub: "seen before: stop ■"}].slice(0, Math.min(k + 1, 3)))),
    ["Both searches start with budget = 500.", "Without widening a new value appears; with widening the formula becomes \"any budget\".",
      "Without widening, yet another value. With widening the state is one already seen, so the search stops.",
      "Without widening the values never end. With widening the search has stopped with an answer."]),

    /* Proposition 2: helpers created without bound; the answer is unknown */
    prop2: () => stepper("A planner that starts a new helper for every task", 3, k => el("div", {class: "fm-p2"},
      el("div", {class: "fm-p2roles"}, tag("planner", "role"), Array.from({length: k}, (_, i) => tag("helper " + (i + 1), "role added")),
        k === 3 ? tag("helper 4, 5, … no bound", "off") : null),
      el("div", {class: "fm-small"}, el("span", {class: "fm-faint", text: "roles: "}), el("b", {text: String(k + 1) + (k === 3 ? " and counting" : "")}),
        el("span", {class: "fm-faint", text: " · the set of roles is not fixed"})),
      k === 3 ? el("div", {class: "fm-p2ans"}, el("b", {text: "UNKNOWN"}), " The pack is outside the fragment where the checker always stops; widening forgets numbers, not roles.") : null),
    ["The planner alone.", "It finds a task and starts a helper.", "Another task, another helper.", "There is no bound on the number of helpers, so skillc answers unknown."]),

    /* Corollary 1: four questions and who answers each */
    cor1: () => el("div", {class: "fm-quad"}, [
      ["a", "Can the goal be reached at all?", "The checker, before execution", "this is what a verdict answers"],
      ["b", "Is every single step allowed?", "Future work", ""],
      ["c", "Do the tools really do what the pack says?", "A run-time check; future work", ""],
      ["d", "Does the pack say what the user meant?", "A person reviews it once", ""],
    ].map(([k, q, who, note]) => el("div", {class: "fm-qbox" + (k === "a" ? " on" : "")},
      el("span", {class: "fm-qk", text: k}), el("b", {text: q}), el("span", {class: "fm-qwho", text: who}), note ? el("small", {text: note}) : null))),
  };

  /* ======================================================================== the API */
  const done = {};
  function show(which) {
    const id = which === "rules" ? "rules-root" : which === "theorems" ? "theorems-root" : null;
    if (!id || done[which]) return;
    const root = doc.getElementById(id);
    if (!root) return;
    done[which] = true;
    try {
      if (which === "rules") renderRules(root); else renderTheorems(root);
    } catch (e) {
      done[which] = false;
      console.error(e);
      root.replaceChildren(el("p", {class: "fm-err", text: "This act could not be drawn: " + e.message}));
    }
  }
  window.SkillcFormal = {show};
  // a tab may already be showing (the page opened on it)
  const boot = () => {
    const a = doc.getElementById("act-rules"), b = doc.getElementById("act-theorems");
    if (a && a.classList.contains("on")) show("rules");
    if (b && b.classList.contains("on")) show("theorems");
  };
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", boot); else boot();
})();
