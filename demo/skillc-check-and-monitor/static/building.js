/* The Building act: a bundled building graph drawn as a map, and skillc's exploration of the
   goal "set every room to N degrees C", step by step. Everything shown comes from
   GET /api/building (building_view.py): the floors, air handlers, VAV boxes, zones and rooms,
   and for each room the ordered steps skillc took (check_rooms(..., steps=True)). This file
   only draws them and plays them back; it decides nothing. */
"use strict";
(function () {
  const D = window.SkillcDemo;
  if (!D) return;
  const {api, esc, NS, REDUCED} = D;
  const root = document.getElementById("building-root");
  if (!root) return;

  const CHECK_NAMES = {
    reaches: "A set point reaches the room", writable: "It can be written (BACnet reference)",
    unit: "It is in degrees C", limits: "Its limits are recorded", range: "The target is inside the limits",
    policy: "Operating policies allow the target",
  };
  const CHECK_ORDER = ["reaches", "writable", "unit", "limits", "range", "policy"];
  const KIND_WORD = {ahu: "air handler", vav: "VAV box", zone: "zone", room: "room", floor: "floor", setpoint: "set point", policy: "policy", building: "building", equipment: "equipment"};
  const BASE_MS = 750;

  const B = {
    data: null, graph: "annex", target: null, seq: 0, loaded: false,
    frames: [], idx: -1, playing: false, timer: 0, speed: 1, replay: null,
    nodes: {}, el: {}, edgeEl: {}, roomIndex: {},
  };

  /* ---------------- helpers ---------------- */
  const svg = (tag, attrs, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };
  const deg = s => String(s).replace(/degC/g, "°C");
  const shortText = s => deg(s).replace(/(\d) to (\d)/g, "$1–$2");
  const num = v => (v == null ? "" : String(+v));
  const nameOf = id => (B.nodes[id] && B.nodes[id].name) || String(id || "").replace(/^[^:]*:/, "");
  const canvas = document.createElement("canvas").getContext("2d");
  function textW(text, size, bold) {
    canvas.font = `${bold ? "700 " : ""}${size}px ${getComputedStyle(document.body).fontFamily}`;
    return canvas.measureText(text).width;
  }
  function fit(text, size, bold, max) {
    if (textW(text, size, bold) <= max) return text;
    let t = text;
    while (t.length > 1 && textW(t + "…", size, bold) > max) t = t.slice(0, -1);
    return t + "…";
  }
  const icon = (id, size, cls) => `<svg width="${size}" height="${size}" aria-hidden="true"${cls ? ` class="${cls}"` : ""}><use href="#${id}"/></svg>`;

  /* ---------------- the shell ---------------- */
  root.innerHTML = `
  <div class="bd">
    <div class="card bd-bar">
      <div class="seg" id="bd-pick" role="group" aria-label="Building"></div>
      <div class="bd-goal">
        <span class="bd-step" role="group" aria-label="Target temperature">
          <button type="button" id="bd-minus" aria-label="Lower the target by half a degree">−</button>
          <input id="bd-target" type="number" min="15" max="30" step="0.5" inputmode="decimal" aria-label="Target temperature in degrees C">
          <button type="button" id="bd-plus" aria-label="Raise the target by half a degree">+</button>
        </span>
        <span class="bd-sentence" id="bd-sentence"></span>
      </div>
      <span class="bd-meta" id="bd-meta" aria-live="polite"></span>
    </div>
    <p class="bd-err" id="bd-err" role="alert" hidden></p>
    <div class="card bd-sketchcard" id="bd-sketch" hidden></div>
    <div class="bd-main">
      <div class="card bd-mapcard">
        <div class="bd-maphead"><h2>The building map</h2><p class="bd-src" id="bd-src"></p></div>
        <div class="bd-legend" aria-hidden="true">
          <span><svg width="22" height="14"><rect x="1" y="1" width="20" height="12" rx="3" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2"/></svg>being checked</span>
          <span><svg width="22" height="14"><rect x="1" y="1" width="20" height="12" rx="3" fill="var(--ok-soft)" stroke="var(--ok)" stroke-width="2"/></svg>${icon("g-check", 13)} possible / on a working path</span>
          <span><svg width="22" height="14"><rect x="1" y="1" width="20" height="12" rx="3" fill="var(--bad-soft)" stroke="var(--bad)" stroke-width="2"/></svg>${icon("g-x", 13)} impossible / the cause of a block</span>
          <span><svg width="22" height="14"><rect x="1" y="1" width="20" height="12" rx="3" fill="none" stroke="var(--line2)" stroke-width="1.5" stroke-dasharray="4 3"/></svg>zone</span>
          <span><svg width="16" height="14"><circle cx="8" cy="7" r="5" fill="none" stroke="var(--muted)" stroke-width="1.4"/><path d="M8 7V3" stroke="var(--muted)" stroke-width="1.4"/></svg>set point (limits)</span>
        </div>
        <div class="bd-mapwrap" id="bd-mapwrap"><svg id="bd-map" role="img" aria-label="Building map"></svg></div>
      </div>
      <div class="card bd-side" aria-label="The walk, step by step">
        <div class="bd-ctl">
          <button class="btn small" type="button" id="bd-play">${icon("g-play", 15)}<span>Play</span></button>
          <button class="btn small ghost" type="button" id="bd-back" aria-label="Step back">‹ Back</button>
          <button class="btn small ghost" type="button" id="bd-fwd" aria-label="Step forward">Step ›</button>
          <button class="btn small ghost" type="button" id="bd-skip">Skip to result</button>
          <label>Speed <select id="bd-speed" aria-label="Speed"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select></label>
        </div>
        <div class="bd-prog" aria-hidden="true"><i id="bd-prog"></i></div>
        <p class="bd-tally" id="bd-tally"></p>
        <p class="bd-now" id="bd-now" aria-live="polite"></p>
        <div class="bd-path" id="bd-path" aria-label="Path from the air handler to the room"></div>
        <p class="bd-sp" id="bd-sp"></p>
        <ol class="bd-checks" id="bd-checks" aria-label="Checks of the set point"></ol>
        <p class="bd-decide" id="bd-decide" hidden></p>
        <details class="ce" id="bd-ce" hidden><summary id="bd-ce-sum">Controlled English pack</summary><pre class="code" id="bd-ce-text"></pre></details>
      </div>
    </div>
    <div class="card bd-result">
      <h2>Result</h2>
      <p class="bd-verdict" id="bd-verdict"></p>
      <div class="bd-tablewrap"><table class="bd-table" id="bd-table"><thead><tr><th>Room</th><th>Verdict</th><th>Reason</th><th>What would have to change</th></tr></thead><tbody></tbody></table></div>
      <details class="ce"><summary>The whole building as one Controlled English pack</summary><pre class="code" id="bd-ce-all"></pre></details>
      <p class="bd-note">Computed now by skillc from the graph file, with no model: the walk, every check and the checker's verdict per room. Nothing is sent to a device; a verdict says what the graph supports.</p>
    </div>
  </div>`;
  const $ = id => document.getElementById(id);

  /* ---------------- loading ---------------- */
  async function load() {
    const seq = ++B.seq;
    stop();
    const t = B.target == null ? "" : `&target=${encodeURIComponent(B.target)}`;
    $("bd-meta").textContent = "checking…";
    try {
      const d = await api(`/api/building?graph=${encodeURIComponent(B.graph)}${t}`);
      if (seq !== B.seq) return;
      $("bd-err").hidden = true;
      B.data = d;
      B.target = d.target;
      B.replay = null;
      render();
    } catch (e) {
      if (seq !== B.seq) return;
      $("bd-err").hidden = false;
      $("bd-err").textContent = `Could not check the building: ${e.message}`;
      $("bd-meta").textContent = "";
    }
  }

  function render() {
    const d = B.data;
    B.nodes = Object.fromEntries(d.nodes.map(n => [n.id, n]));
    B.roomIndex = Object.fromEntries(d.rooms.map((r, i) => [r.room, i]));
    renderPicker(d);
    $("bd-target").value = num(d.target);
    $("bd-sentence").innerHTML = `Goal: set every room to <b>${esc(num(d.target))} °C</b>`;
    $("bd-meta").innerHTML = `checked in <b>${esc(Math.round(d.check_ms))} ms</b>, <b>${d.model_tokens}</b> model tokens`;
    const sk = $("bd-sketch");
    if (d.building.sketch) {
      sk.hidden = false;
      sk.innerHTML = `<h2>The original sketch</h2><div class="bd-sketch">
        <a href="${esc(d.building.sketch)}" target="_blank" rel="noopener" title="Open the drawing full size"><img src="${esc(d.building.sketch)}" alt="The original whiteboard drawing of the small campus: two floors, two air handlers, three VAV boxes, three zones and four rooms, with sticky notes for the set points"></a>
        <div><p><b>Source:</b> this hand drawing, typed as a few lines of text (<code>${esc(d.building.file)}</code>).</p>
        <p><b>Reading:</b> skillc's sketch reader turned the text into a building graph, with no model. The map below is drawn from that graph: compare the two.</p></div></div>`;
      $("bd-src").innerHTML = `Drawn from the graph skillc read from the sketch, <code>${esc(d.building.file)}</code>.`;
    } else {
      sk.hidden = true;
      sk.innerHTML = "";
      $("bd-src").innerHTML = `Drawn from the building's graph file, <code>${esc(d.building.file)}</code>. ${esc(d.building.about)}`;
    }
    $("bd-ce-all").textContent = d.ce;
    drawMap(d);
    buildFrames();
    renderTable();
    goTo(REDUCED ? B.frames.length - 1 : -1);
  }

  function renderPicker(d) {
    $("bd-pick").innerHTML = d.buildings.map(b =>
      `<button type="button" data-g="${esc(b.id)}" aria-pressed="${b.id === d.building.id}">${esc(b.title)}</button>`).join("");
    $("bd-pick").querySelectorAll("button").forEach(btn => btn.addEventListener("click", () => {
      if (btn.dataset.g === B.graph) return;
      B.graph = btn.dataset.g;
      B.target = null;                 // each building has its own default target
      load();
    }));
  }

  /* ---------------- the map ----------------
     A schematic floor plan. Each floor is a band. On it, the air handler(s) on the left, and
     the zones side by side like areas of the floor: above each zone the VAV box that feeds it
     (with its set point as a thermostat mark), inside the zone its rooms. The zones wrap to
     the width of the card. Ducts run from the air handler along the top of each line. */
  const P = {pad: 10, ahuW: 92, ahuH: 52, ahuGap: 30, vavW: 150, vavH: 62, drop: 24, roomW: 108, roomH: 64,
             roomGap: 8, zPad: 9, zHead: 30, unitGap: 20, lineGap: 18, duct: 18, fHead: 30, fPad: 12, fGap: 12};
  const MIN_SCALE = 0.88, MAX_SCALE = 1.15;   // all map text is 12.5px or more: never below 11px

  function unitOf(row) {
    const n = Math.max(1, row.rooms.length);
    const rooms = n * P.roomW + (n - 1) * P.roomGap + 2 * P.zPad;
    const head = textW(row.zone ? nameOf(row.zone) : "in no zone", 13, true) + 3 * P.zPad
      + row.policies.reduce((s, p) => s + polW(p) + 6, 0);
    const vavs = Math.max(1, row.vavs.length) * (P.vavW + 8) - 8;
    const w = Math.max(rooms, head, vavs);
    return {row, w, zh: P.zHead + P.roomH + 2 * P.zPad, h: P.vavH + P.drop + P.zHead + P.roomH + 2 * P.zPad};
  }

  function drawMap(d) {
    const map = $("bd-map"), wrap = $("bd-mapwrap");
    map.innerHTML = "";
    B.el = {}; B.edgeEl = {};
    const defs = svg("defs", {}, map);
    const mk = svg("marker", {id: "bd-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 9, markerHeight: 9, markerUnits: "userSpaceOnUse", orient: "auto-start-reverse"}, defs);
    svg("path", {d: "M0,0 L10,5 L0,10 z", fill: "var(--faint)"}, mk);
    const gFloors = svg("g", {}, map), gEdges = svg("g", {}, map), gNodes = svg("g", {}, map);
    B.gEdges = gEdges;
    const pos = {};
    const avail = Math.max(320, (wrap.clientWidth || 900) - 4);
    const xAhu = P.pad + P.fPad, x0 = xAhu + P.ahuW + P.ahuGap;
    const units = d.floors.map(f => f.rows.map(unitOf));
    const widest = Math.max(...units.flat().map(u => u.w));
    const lineMax = Math.max(x0 + widest + P.fPad + P.pad, avail / MIN_SCALE);
    // place the units of each floor in lines
    let y = P.pad, width = 0;
    const floorsPos = [];
    d.floors.forEach((f, fi) => {
      const fy = y, lines = [];
      let line = null;
      units[fi].forEach(u => {
        if (!line || line.x + u.w > lineMax - P.fPad - P.pad) {
          line = {x: x0, units: [], h: 0};
          lines.push(line);
        }
        u.x = line.x;
        line.units.push(u);
        line.x += u.w + P.unitGap;
        line.h = Math.max(line.h, u.h);
      });
      let ly = fy + P.fHead;
      lines.forEach(l => { l.y = ly; ly += P.duct + l.h + P.lineGap; width = Math.max(width, l.x - P.unitGap + P.fPad + P.pad); });
      const fh = ly - P.lineGap + P.fPad - fy;
      floorsPos.push({f, fy, fh, lines});
      y = fy + fh + P.fGap;
    });
    width = Math.max(width, x0 + 160);
    const height = y - P.fGap + P.pad;
    const placedAhu = new Set();
    floorsPos.forEach(({f, fy, fh, lines}) => {
      const fg = svg("g", {class: "floorband"}, gFloors);
      svg("rect", {class: "floor", x: P.pad, y: fy, width: width - 2 * P.pad, height: fh, rx: 14}, fg);
      svg("text", {class: "t-floor", x: P.pad + 14, y: fy + 20}, fg).textContent = fit(f.name, 12.5, true, width - 60);
      lines.forEach(l => l.units.forEach(u => drawUnit(gNodes, u, l.y + P.duct, pos)));
      const ahus = f.ahus.filter(a => !placedAhu.has(a));
      ahus.forEach((a, i) => {
        placedAhu.add(a);
        const ay = fy + P.fHead + P.duct + i * (P.ahuH + 12);
        const g = svg("g", {class: "node ahu"}, gNodes);
        svg("rect", {class: "bx", x: xAhu, y: ay, width: P.ahuW, height: P.ahuH, rx: 9}, g);
        svg("text", {class: "t-name", x: xAhu + P.ahuW / 2, y: ay + 21, "text-anchor": "middle"}, g).textContent = fit(nameOf(a), 13, true, P.ahuW - 14);
        svg("text", {class: "t-sub", x: xAhu + P.ahuW / 2, y: ay + 39, "text-anchor": "middle"}, g).textContent = fit("air handler", 12.5, false, P.ahuW - 10);
        svg("title", {}, g).textContent = `${a} (${KIND_WORD.ahu})`;
        badge(g, xAhu + P.ahuW, ay);
        B.el[a] = g;
        pos[a] = {x: xAhu, y: ay, w: P.ahuW, h: P.ahuH, ductYs: lines.map(l => l.y + P.duct / 2)};
      });
    });
    // edges, from the server's feeds links: air handler -> VAV along a duct, VAV -> zone down
    d.edges.filter(e => e.p === "feeds" && pos[e.s] && pos[e.t]).forEach(e => {
      const a = pos[e.s], b = pos[e.t];
      let dpath;
      if (B.nodes[e.t] && B.nodes[e.t].kind === "zone") {
        const cx = a.x + a.w / 2;
        dpath = `M${cx},${a.y + a.h} V${b.y}`;
      } else {
        const ductY = b.y - P.duct / 2, cx = b.x + b.w / 2, sx = a.x + a.w, sy = a.y + a.h / 2;
        dpath = `M${sx},${sy} H${sx + 14} V${ductY} H${cx} V${b.y}`;
      }
      const p = svg("path", {class: "edge", d: dpath, "marker-end": "url(#bd-arrow)"}, gEdges);
      B.edgeEl[`${e.s}>${e.t}`] = p;
    });
    const scale = Math.max(MIN_SCALE, Math.min(MAX_SCALE, avail / width));
    map.setAttribute("viewBox", `0 0 ${width} ${height}`);
    map.removeAttribute("width");
    map.style.width = `${Math.round(width * scale)}px`;
    map.style.height = `${Math.round(height * scale)}px`;
    B.mapAvail = avail;
    map.setAttribute("aria-label", `Map of ${d.building.title}: ${d.floors.length} floor${d.floors.length === 1 ? "" : "s"}, ${d.total} rooms. Select a room to replay its check.`);
  }

  function drawUnit(parent, u, top, pos) {
    const r = u.row;
    const zy = top + P.vavH + P.drop, zx = u.x, zw = u.w, zh = u.zh;
    // VAV boxes above the zone
    const nv = r.vavs.length;
    const vw = nv * (P.vavW + 8) - 8;
    r.vavs.forEach((v, i) => {
      const vx = zx + (zw - vw) / 2 + i * (P.vavW + 8);
      drawVav(parent, v, vx, top);
      pos[v] = {x: vx, y: top, w: P.vavW, h: P.vavH};
    });
    if (!nv) {
      const t = svg("text", {class: "t-none", x: zx + zw / 2, y: top + P.vavH / 2 + 8, "text-anchor": "middle"}, parent);
      t.textContent = fit("nothing feeds it", 12.5, false, zw);
    }
    const zg = svg("g", {class: "node zone" + (r.zone ? "" : " nozone")}, parent);
    svg("rect", {class: "bx", x: zx, y: zy, width: zw, height: zh, rx: 12}, zg);
    let px = zx + zw - P.zPad;
    r.policies.forEach(p => {
      const w = polW(p);
      px -= w;
      drawPolicy(zg, p, px, zy + 6, w);
      px -= 6;
    });
    svg("text", {class: "t-name", x: zx + P.zPad, y: zy + 20}, zg).textContent = fit(r.zone ? nameOf(r.zone) : "in no zone", 13, true, px - zx - 2 * P.zPad);
    if (r.zone) {
      B.el[r.zone] = zg;
      pos[r.zone] = {x: zx, y: zy, w: zw, h: zh};
      svg("title", {}, zg).textContent = `${r.zone} (${KIND_WORD.zone})`;
      badge(zg, zx + 9, zy - 9);           // on the zone's top-left corner
    }
    const rw = r.rooms.length * (P.roomW + P.roomGap) - P.roomGap;
    r.rooms.forEach((rid, i) => {
      const rx = zx + (zw - rw) / 2 + i * (P.roomW + P.roomGap), ry = zy + P.zHead + P.zPad - 2;
      drawRoom(parent, rid, rx, ry);
      pos[rid] = {x: rx, y: ry, w: P.roomW, h: P.roomH};
    });
  }

  function polW(p) {
    const n = B.nodes[p] || {};
    return Math.ceil(textW(`policy ${num(n.low) || "any"}–${num(n.high) || "any"}`, 12.5, false)) + 14;
  }
  function drawPolicy(parent, p, x, y, w) {
    const n = B.nodes[p] || {};
    const g = svg("g", {class: "pol"}, parent);
    svg("rect", {class: "pill", x, y, width: w, height: 20, rx: 10}, g);
    svg("text", {x: x + 7, y: y + 14.5}, g).textContent = `policy ${num(n.low) || "any"}–${num(n.high) || "any"}`;
    svg("title", {}, g).textContent = `${p}: operating policy, set points ${num(n.low) || "any"} to ${num(n.high) || "any"} °C`;
    B.el[p] = g;
  }
  function badge(parent, x, y) {
    const g = svg("g", {class: "badge", transform: `translate(${x - 9},${y + 9})`, "aria-hidden": "true"}, parent);
    svg("circle", {r: 8}, g);
    svg("use", {href: "#g-check", x: -6, y: -6, width: 12, height: 12, class: "i-ok"}, g);
    svg("use", {href: "#g-x", x: -6, y: -6, width: 12, height: 12, class: "i-x"}, g);
  }
  function drawVav(parent, v, x, y) {
    const n = B.nodes[v] || {};
    const g = svg("g", {class: "node vav"}, parent);
    svg("rect", {class: "bx", x, y, width: P.vavW, height: P.vavH, rx: 9}, g);
    svg("text", {class: "t-name", x: x + 10, y: y + 19}, g).textContent = fit(nameOf(v), 13, true, P.vavW - 28);
    svg("title", {}, g).textContent = `${v} (${KIND_WORD.vav})`;
    const sps = n.setpoints || [];
    if (!sps.length) {
      svg("text", {class: "t-none", x: x + 10, y: y + 44}, g).textContent = fit("no set point", 12.5, false, P.vavW - 20);
    }
    sps.slice(0, 1).forEach(sp => {
      const s = B.nodes[sp] || {};
      const sg = svg("g", {class: "sp"}, g);
      const px = x + 8, py = y + 29, pw = P.vavW - 16;
      svg("rect", {class: "pill", x: px, y: py, width: pw, height: 24, rx: 12}, sg);
      svg("circle", {class: "thermo", cx: px + 12, cy: py + 12, r: 6}, sg);
      svg("path", {class: "thermo", d: `M${px + 12},${py + 12} V${py + 7.5}`}, sg);
      const lim = s.low != null && s.high != null ? `${num(s.low)}–${num(s.high)} °C` : "no limits";
      svg("text", {x: px + 23, y: py + 16.5}, sg).textContent = fit(`set point ${lim}`, 12.5, false, pw - 30);
      svg("title", {}, sg).textContent = `${sp}: set point, ${s.low != null && s.high != null ? `limits ${num(s.low)} to ${num(s.high)} °C` : "no limits recorded"}, ${s.writable ? "has a BACnet reference" : "no BACnet reference"}${s.unit ? `, unit ${s.unit}` : ", no unit"}${sps.length > 1 ? ` (and ${sps.length - 1} more set point${sps.length > 2 ? "s" : ""})` : ""}`;
      B.el[sp] = sg;
    });
    badge(g, x + P.vavW, y);
    B.el[v] = g;
  }
  /* a room's status: up to two lines under its name; the first line leaves room for the icon */
  function wrapText(text, size, bold, w1, w2) {
    const words = String(text).split(" ");
    let a = "";
    while (words.length && textW((a ? a + " " : "") + words[0], size, bold) <= w1) a = (a ? a + " " : "") + words.shift();
    if (!a) return [fit(words.join(" "), size, bold, w1)];
    return words.length ? [a, fit(words.join(" "), size, bold, w2)] : [a];
  }
  function setStatus(g, x, lines, icon) {
    const t = g.querySelector(".t-st");
    t.textContent = "";
    lines.forEach((line, i) => {
      const s = svg("tspan", {x: x + (icon && i === 0 ? 24 : 8), dy: i ? 15 : 0}, t);
      s.textContent = line;
    });
  }
  function drawRoom(parent, rid, x, y) {
    const g = svg("g", {class: "node room", tabindex: "0", role: "button"}, parent);
    svg("rect", {class: "bx", x, y, width: P.roomW, height: P.roomH, rx: 6}, g);
    // a door mark, so a room reads as a room on a floor plan
    svg("path", {d: `M${x + P.roomW - 26},${y + P.roomH} a14,14 0 0 1 14,-14`, fill: "none", stroke: "var(--line2)", "stroke-width": 1.2}, g);
    svg("text", {class: "t-name", x: x + 8, y: y + 19}, g).textContent = fit(nameOf(rid), 13, true, P.roomW - 16);
    svg("use", {href: "#g-check", x: x + 6, y: y + 27, width: 14, height: 14, class: "st-icon i-ok"}, g);
    svg("use", {href: "#g-x", x: x + 6, y: y + 27, width: 14, height: 14, class: "st-icon i-x"}, g);
    svg("text", {class: "t-sub t-st", x: x + 8, y: y + 38}, g);
    setStatus(g, x, ["not checked"], false);
    svg("title", {}, g).textContent = rid;
    g.addEventListener("click", () => replayRoom(rid));
    g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); replayRoom(rid); } });
    B.el[rid] = g;
  }

  /* ---------------- the walk ---------------- */
  function buildFrames() {
    const rooms = B.data.rooms;
    const list = B.replay == null ? rooms.map((_, i) => i) : [B.replay];
    B.frames = [];
    list.forEach(ri => rooms[ri].steps.forEach((_, si) => B.frames.push({ri, si})));
  }

  function delay(f) {
    const s = B.data.rooms[f.ri].steps[f.si].step;
    const k = s === "verdict" ? 1.7 : s === "decide" ? 1.2 : s === "start" ? 0.8 : 1;
    return (BASE_MS * k) / B.speed;
  }

  function goTo(i) {
    B.idx = Math.max(-1, Math.min(i, B.frames.length - 1));
    paint();
  }
  function play() {
    if (!B.data) return;
    if (B.idx >= B.frames.length - 1) { B.replay = null; buildFrames(); B.idx = -1; }
    B.playing = true;
    setPlayLabel();
    const main = root.querySelector(".bd-main"), top = main.getBoundingClientRect().top;
    if (top > window.innerHeight * 0.45) main.scrollIntoView({block: "start", behavior: REDUCED ? "auto" : "smooth"});
    tick();
  }
  function tick() {
    clearTimeout(B.timer);
    if (!B.playing) return;
    if (B.idx >= B.frames.length - 1) { stop(); return; }
    goTo(B.idx + 1);
    B.timer = setTimeout(tick, delay(B.frames[B.idx]));
  }
  function stop() {
    B.playing = false;
    clearTimeout(B.timer);
    setPlayLabel();
  }
  function togglePlay() { if (B.playing) stop(); else play(); }
  function setPlayLabel() {
    const btn = $("bd-play");
    if (!btn) return;
    btn.innerHTML = B.playing ? `<svg width="15" height="15" aria-hidden="true"><rect x="3" y="2" width="3.5" height="11" fill="currentColor"/><rect x="8.5" y="2" width="3.5" height="11" fill="currentColor"/></svg><span>Pause</span>`
      : `${icon("g-play", 15)}<span>${B.idx >= B.frames.length - 1 && B.frames.length ? "Play again" : "Play"}</span>`;
  }

  function replayRoom(rid) {
    const ri = B.roomIndex[rid];
    if (ri == null) return;
    stop();
    B.replay = ri;
    buildFrames();
    goTo(REDUCED ? B.frames.length - 1 : 0);
    if (!REDUCED) play();
    const sel = B.el[rid];
    if (sel) sel.scrollIntoView({block: "nearest", inline: "nearest", behavior: "auto"});
  }

  /* the state after frames 0..idx, computed from scratch each time (a few hundred steps) */
  function paint() {
    const d = B.data, rooms = d.rooms;
    const done = new Set();                    // rooms whose verdict step has been shown
    if (B.replay != null) rooms.forEach((_, i) => { if (i !== B.replay) done.add(i); });
    let cur = null;
    for (let k = 0; k <= B.idx; k++) {
      const f = B.frames[k];
      if (rooms[f.ri].steps[f.si].step === "verdict") done.add(f.ri);
      cur = f;
    }
    // judged blocks: bad wins over ok
    const state = {};
    rooms.forEach((r, i) => {
      if (!done.has(i)) return;
      r.marks.forEach(m => { if (state[m.id] !== "bad") state[m.id] = m.state; });
    });
    // the current room's path, lit up to the current step
    const lit = new Set(), litEdges = new Set();
    let curRoom = null, curSp = null, steps = [], si = -1;
    if (cur) {
      curRoom = rooms[cur.ri];
      steps = curRoom.steps;
      si = cur.si;
      const atEnd = B.idx === B.frames.length - 1 && B.replay == null;   // the end state: no path lit
      if (!atEnd) steps.slice(0, si + 1).forEach(s => {
        if (s.step === "hop" && s.from) { lit.add(s.from.id); lit.add(s.to.id); litEdges.add(`${s.from.id}>${s.to.id}`); }
        if (s.step === "hop" && !s.from && s.to) lit.add(s.to.id);
        if (s.step === "setpoint" && s.node) { curSp = s.node.id; lit.add(s.node.id); }
      });
    }
    // paint nodes
    for (const [id, g] of Object.entries(B.el)) {
      const isRoom = g.classList.contains("room");
      const ri = B.roomIndex[id];
      let st = null;
      if (isRoom) st = done.has(ri) ? (rooms[ri].verdict === "ACHIEVABLE" ? "ok" : "bad") : null;
      else st = state[id] || null;
      const isCur = !!curRoom && (id === curRoom.room || id === curSp) && B.idx < B.frames.length - 1;
      g.classList.toggle("ok", st === "ok");
      g.classList.toggle("bad", st === "bad");
      g.classList.toggle("lit", lit.has(id) && !st);
      g.classList.toggle("cur", !!isCur && !st);
      if (isRoom) {
        const r = rooms[ri];
        const x = +g.querySelector(".bx").getAttribute("x");
        const label = st ? (st === "ok" ? `${num(d.target)} °C possible` : shortText(r.short))
          : (curRoom && curRoom.room === id ? "checking…" : "not checked");
        setStatus(g, x, st ? wrapText(label, 12.5, true, P.roomW - 30, P.roomW - 14) : [label], !!st);
        g.setAttribute("aria-label", `${r.room}: ${st ? (st === "ok" ? "possible" : "impossible, " + r.short) : "not checked yet"}. Replay its check.`);
        g.querySelector("title").textContent = st ? `${r.room}: ${r.verdict}${r.why.length ? ", " + r.why.join("; ") : ""}` : r.room;
      } else {
        const t = g.querySelector(":scope > title");
        const n = B.nodes[id];
        if (t && n) t.textContent = `${id} (${KIND_WORD[n.kind] || n.kind})${st ? ": " + (st === "ok" ? "on a working path" : "a cause of a block") : ""}`;
      }
    }
    for (const [k, p] of Object.entries(B.edgeEl)) {
      p.classList.toggle("lit", litEdges.has(k));
      if (litEdges.has(k)) B.gEdges.appendChild(p);       // a lit duct is drawn over the others
    }
    paintPanel(curRoom, steps, si, done);
    paintTable(done, curRoom);
    if (curRoom && B.el[curRoom.room] && B.playing) {
      const wrap = $("bd-mapwrap"), g = B.el[curRoom.room].getBoundingClientRect(), w = wrap.getBoundingClientRect();
      if (g.top < w.top || g.bottom > w.bottom) wrap.scrollTop += g.top - w.top - w.height / 2 + g.height / 2;
    }
  }

  function paintPanel(room, steps, si, done) {
    const d = B.data, total = d.rooms.length;
    const n = done.size, ok = [...done].filter(i => d.rooms[i].verdict === "ACHIEVABLE").length;
    $("bd-prog").style.width = B.frames.length ? `${((B.idx + 1) / B.frames.length) * 100}%` : "0";
    $("bd-tally").innerHTML = `${n} of ${total} checked: <span class="ok">${ok} possible</span>, <span class="bad">${n - ok} impossible</span>` + (B.replay != null ? ` <span class="faint">(replaying ${esc(d.rooms[B.replay].room)})</span>` : "");
    const s = room ? steps[si] : null;
    if (!room) {
      $("bd-now").innerHTML = `<small>Ready</small>Press Play: skillc takes the rooms floor by floor. For each it follows the air from the air handler to the room, tries the set point that controls it, and checks it.`;
    } else {
      const pos = B.roomIndex[room.room] + 1;
      $("bd-now").innerHTML = `<small>Room ${pos} of ${total}: ${esc(nameOf(room.room))} · step ${si + 1} of ${steps.length}</small>${esc(deg(s.text))}`;
    }
    // the path chips
    const hops = room ? room.steps.filter(x => x.step === "hop" && x.from) : [];
    const chain = hops.length ? [hops[0].from.id, ...hops.map(h => h.to.id)] : (room ? [room.room] : []);
    const litN = new Set();
    if (room) room.steps.slice(0, si + 1).forEach(x => { if (x.step === "hop" && x.from) { litN.add(x.from.id); litN.add(x.to.id); } if (x.step === "start") litN.add(room.room); });
    $("bd-path").innerHTML = chain.map((id, i) => `${i ? '<span class="ar" aria-hidden="true">→</span>' : ""}<span class="n${litN.has(id) ? " lit" : ""}" title="${esc(id)}">${esc(nameOf(id))}</span>`).join("")
      + (room && !hops.length ? ' <span class="faint">· nothing feeds it</span>' : "");
    // the set point being tried
    let spStep = null, k0 = 0;
    if (room) for (let k = 0; k <= si; k++) if (steps[k].step === "setpoint") { spStep = steps[k]; k0 = k; }
    $("bd-sp").innerHTML = spStep ? (spStep.node
      ? `Set point tried: <b>${esc(spStep.node.id)}</b>${spStep.on ? ` on ${esc(spStep.on.id)}` : ""}${spStep.facts && spStep.facts.length ? ` · ${esc(spStep.facts.join(", "))}` : ""}`
      : esc(spStep.text)) : (room ? "Set point: not reached yet" : "");
    // the checklist, for the plan being tried
    const seen = {};
    let decide = null;
    if (spStep) for (let k = k0 + 1; k <= si; k++) {
      if (steps[k].step === "check") seen[steps[k].check] = {c: steps[k], now: k === si};
      if (steps[k].step === "decide") decide = steps[k];
      if (steps[k].step === "setpoint") break;
    }
    const noSp = spStep && !spStep.node;
    $("bd-checks").innerHTML = room ? CHECK_ORDER.map(key => {
      const e = seen[key];
      if (!e) {
        const skip = noSp && key !== "reaches" && seen.reaches;
        return `<li class="${skip ? "skip" : "pending"}"><span class="ic" aria-hidden="true">${skip ? "–" : "…"}</span><div><b>${esc(CHECK_NAMES[key])}</b><p>${skip ? "not checked: there is no set point" : "not checked yet"}</p></div></li>`;
      }
      const c = e.c;
      const cls = c.ok === true ? "pass" : c.ok === false ? "fail" : "skip";
      const ic = c.ok === true ? icon("g-check", 14) : c.ok === false ? icon("g-x", 14) : "–";
      const word = c.ok === true ? "passes" : c.ok === false ? "blocks" : "not decided";
      return `<li class="${cls}${e.now ? " now" : ""}"><span class="ic" role="img" aria-label="${word}">${ic}</span><div><b>${esc(CHECK_NAMES[key])}</b><p>${esc(deg(c.text))}</p>${c.facts && c.facts.length ? `<p class="facts">${esc(deg(c.facts.join(" · ")))}</p>` : ""}</div></li>`;
    }).join("") : "";
    const dec = $("bd-decide");
    const fin = room && si === steps.length - 1 ? steps[si] : null;
    if (decide || fin) {
      const v = (fin || decide).verdict;
      dec.hidden = false;
      dec.className = "bd-decide " + (v === "ACHIEVABLE" ? "ok" : "bad");
      dec.innerHTML = `${icon(v === "ACHIEVABLE" ? "g-check" : "g-x", 16)}<span>${esc(fin ? deg(fin.text) : `The checker: ${v}`)}${!fin && decide.reason ? ` <span style="font-weight:500">(${esc(decide.reason)})</span>` : ""}</span>`;
    } else dec.hidden = true;
    const ce = $("bd-ce");
    if (room) {
      ce.hidden = false;
      $("bd-ce-sum").textContent = `Controlled English pack for ${room.room}`;
      $("bd-ce-text").textContent = room.ce;
    } else ce.hidden = true;
    setPlayLabel();
  }

  function renderTable() {
    const tb = $("bd-table").querySelector("tbody");
    tb.innerHTML = B.data.rooms.map(r => `<tr data-room="${esc(r.room)}"><td><button type="button" class="rm" title="Replay the check of ${esc(r.room)}">${esc(nameOf(r.room))}</button></td><td class="vc"></td><td class="rc"></td><td class="fc"></td></tr>`).join("");
    tb.querySelectorAll("button.rm").forEach(b => b.addEventListener("click", () => replayRoom(b.closest("tr").dataset.room)));
  }

  function paintTable(done, curRoom) {
    const d = B.data;
    const all = done.size === d.rooms.length;
    $("bd-verdict").innerHTML = all
      ? (d.verdict === "ACHIEVABLE"
        ? `<span class="chip ok">${icon("g-check", 16)}ACHIEVABLE</span><span>All ${d.total} rooms can be set to ${esc(num(d.target))} °C.</span>`
        : `<span class="chip bad">${icon("g-x", 16)}IMPOSSIBLE</span><span>${d.reachable} of ${d.total} rooms can be set to ${esc(num(d.target))} °C; ${d.total - d.reachable} cannot.</span>`)
      : `<span class="chip">${icon("g-clock", 16)}NOT DECIDED YET</span><span class="muted" style="font-weight:500">${done.size} of ${d.total} rooms checked. Play the walk, or skip to the result.</span>`;
    $("bd-table").querySelectorAll("tbody tr").forEach(tr => {
      const ri = B.roomIndex[tr.dataset.room], r = d.rooms[ri];
      const shown = done.has(ri);
      tr.classList.toggle("wait", !shown);
      tr.classList.toggle("sel", !!curRoom && curRoom.room === r.room);
      const ok = r.verdict === "ACHIEVABLE";
      tr.querySelector(".vc").innerHTML = shown ? `<span class="v ${ok ? "ok" : "bad"}">${icon(ok ? "g-check" : "g-x", 14)}${ok ? "possible" : "impossible"}</span>` : "not checked yet";
      tr.querySelector(".rc").textContent = shown ? (ok ? `through ${r.setpoint}${r.accepts ? ` (it accepts ${num(r.accepts[0])} to ${num(r.accepts[1])} °C)` : ""}` : r.why.map(deg).join("; ")) : "";
      tr.querySelector(".fc").innerHTML = shown ? (r.fix.length ? `<ul>${r.fix.map(f => `<li>${esc(deg(f))}</li>`).join("")}</ul>` : "nothing") : "";
    });
  }

  /* ---------------- controls ---------------- */
  function setTarget(v) {
    if (!isFinite(v)) return;
    v = Math.round(Math.min(30, Math.max(15, v)) * 2) / 2;
    if (v === B.target) { $("bd-target").value = num(v); return; }
    B.target = v;
    $("bd-target").value = num(v);
    $("bd-sentence").innerHTML = `Goal: set every room to <b>${esc(num(v))} °C</b>`;
    clearTimeout(B.debounce);
    B.debounce = setTimeout(load, 250);
  }
  $("bd-minus").addEventListener("click", () => setTarget((B.target || 22) - 0.5));
  $("bd-plus").addEventListener("click", () => setTarget((B.target || 22) + 0.5));
  $("bd-target").addEventListener("change", ev => setTarget(parseFloat(ev.target.value)));
  $("bd-target").addEventListener("keydown", ev => { if (ev.key === "Enter") setTarget(parseFloat(ev.target.value)); });
  $("bd-play").addEventListener("click", togglePlay);
  $("bd-fwd").addEventListener("click", () => { stop(); goTo(B.idx + 1); });
  $("bd-back").addEventListener("click", () => { stop(); goTo(B.idx - 1); });
  $("bd-skip").addEventListener("click", () => { stop(); if (B.replay != null) { B.replay = null; buildFrames(); } goTo(B.frames.length - 1); });
  $("bd-speed").addEventListener("change", ev => { B.speed = +ev.target.value || 1; });

  // the zones wrap to the width of the map card: draw again when that width changes
  if (window.ResizeObserver) {
    let last = 0, t = 0;
    new ResizeObserver(() => {
      const w = $("bd-mapwrap").clientWidth;
      if (!B.data || !w || Math.abs(w - last) < 24) return;
      last = w;
      clearTimeout(t);
      t = setTimeout(() => { drawMap(B.data); paint(); }, 150);
    }).observe($("bd-mapwrap"));
  }

  window.SkillcBuilding = {
    show() { if (!B.loaded) { B.loaded = true; load(); } },
    togglePlay,
    state: () => ({idx: B.idx, frames: B.frames.length, playing: B.playing, graph: B.graph, target: B.target, replay: B.replay}),
  };
  // the tab may already be showing (the page opened on it)
  const sec = document.getElementById("act-building");
  if (sec && sec.classList.contains("on")) window.SkillcBuilding.show();
})();
