/* Fracktal Intelligence views: Memory Atlas, Context Inspector, Fractal Explorer,
   Project Briefing, Session Replay and Memory Time Machine. */
(function () {
  "use strict";
  var FT = window.FT;
  var el = FT.el, add = FT.add, clear = FT.clear, api = FT.api, qs = FT.qs;
  var fmtNum = FT.fmtNum, fmtBytes = FT.fmtBytes, fmtTime = FT.fmtTime, badge = FT.badge;
  var $ = FT.$, $$ = FT.$$;

  function stateBadge(state) {
    return badge(state || "active", state || "active");
  }

  function projectToolbar(projects, selected, extra, onChange) {
    var select = FT.projectSelect(projects, selected);
    select.addEventListener("change", function () { onChange(select.value); });
    return el("div", { class: "toolbar" },
      el("label", { class: "field" }, "Project", select),
      extra || null
    );
  }

  /* ================================================================== */
  /* Memory Atlas                                                        */
  /* ================================================================== */
  var atlasState = {
    data: null, view: { x: 0, y: 0, scale: 1 }, layout: null,
    selected: null, hovered: null, drag: null, projectId: "", query: "",
    stateFilter: "", kindFilter: "", maxNodes: 600, canvas: null, inspector: null,
    stage: null, seq: 0
  };

  function atlasHash(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return ((h >>> 0) % 10000) / 10000;
  }

  function atlasLayout(data) {
    var nodes = data.nodes || [];
    var groups = { project: [], session: [], agent: [], checkpoint: [], decision: [], event: [] };
    nodes.forEach(function (n) { (groups[n.kind] || groups.event).push(n); });
    var pos = {};
    var base = 300;
    groups.project.forEach(function (n, i) {
      pos[n.id] = { x: 0, y: 0, r: 14 };
    });
    function ring(list, radius, startAngle, rsize) {
      var count = Math.max(1, list.length);
      list.forEach(function (n, i) {
        var angle = startAngle + (i / count) * Math.PI * 2;
        var wobble = 1 + (atlasHash(n.id) - 0.5) * 0.16;
        pos[n.id] = { x: Math.cos(angle) * radius * wobble, y: Math.sin(angle) * radius * wobble, r: rsize };
      });
    }
    ring(groups.agent, base * 0.42, -Math.PI / 2, 8);
    ring(groups.session, base * 0.25, 0, 8);
    ring(groups.decision, base * 0.38, Math.PI * 0.15, 8);
    ring(groups.checkpoint, base * 0.52, Math.PI * 0.72, 9);
    // Events: deterministic golden-angle spiral from the center outward.
    var events = groups.event.slice().sort(function (a, b) { return (b.timestamp || 0) - (a.timestamp || 0); });
    var golden = Math.PI * (3 - Math.sqrt(5));
    events.forEach(function (n, i) {
      var t = events.length <= 1 ? 0.4 : i / (events.length - 1);
      var radius = base * (0.62 + Math.sqrt(t) * 0.72);
      var angle = i * golden + atlasHash(n.id) * 0.4;
      var size = 4.2 + Math.min(5, Math.log10((n.raw_bytes || 100) + 10) * 1.3);
      pos[n.id] = { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius, r: size };
    });
    return pos;
  }

  function atlasColor(node) { return FT.STATE_COLORS[node.state] || "#00FF66"; }

  function atlasDraw() {
    var canvas = atlasState.canvas;
    if (!canvas || !atlasState.data) return;
    var dpr = window.devicePixelRatio || 1;
    var rect = canvas.getBoundingClientRect();
    var w = Math.max(100, rect.width || 600), h = Math.max(100, rect.height || 500);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    var data = atlasState.data;
    var pos = atlasState.layout || {};
    var view = atlasState.view;
    var selected = atlasState.selected;
    var hovered = atlasState.hovered;
    var matched = {};
    (data.matched_ids || []).forEach(function (id) { matched[id] = true; });
    var related = {};
    if (selected) {
      related[selected] = true;
      (data.edges || []).forEach(function (e) {
        if (e.source === selected) related[e.target] = true;
        if (e.target === selected) related[e.source] = true;
      });
    }
    function screen(p) { return { x: w / 2 + view.x + p.x * view.scale, y: h / 2 + view.y + p.y * view.scale }; }

    // Edges
    (data.edges || []).forEach(function (e) {
      var a = pos[e.source], b = pos[e.target];
      if (!a || !b) return;
      var pa = screen(a), pb = screen(b);
      var active = selected && (e.source === selected || e.target === selected);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.strokeStyle = active ? "rgba(124,192,255,0.62)" : "rgba(124,163,210,0.13)";
      ctx.lineWidth = active ? 1.3 : 0.8;
      ctx.stroke();
    });

    // Nodes. Labels are placed with collision avoidance so dense graphs stay readable.
    var labelJobs = [];
    (data.nodes || []).forEach(function (n) {
      var p = pos[n.id];
      if (!p) return;
      var s = screen(p);
      if (s.x < -40 || s.y < -40 || s.x > w + 40 || s.y > h + 40) return;
      var r = Math.max(3, p.r * view.scale);
      var color = atlasColor(n);
      var isSel = selected === n.id, isHover = hovered === n.id, isMatch = matched[n.id];
      var dim = (selected && !related[n.id]) || (atlasState.query && !isMatch && n.kind !== "project");
      ctx.globalAlpha = dim ? 0.22 : 1;
      if (isSel || isHover || isMatch) {
        ctx.beginPath();
        ctx.arc(s.x, s.y, r + (isSel ? 7 : 4), 0, Math.PI * 2);
        ctx.fillStyle = isSel ? "rgba(124,192,255,0.24)" : (isMatch ? "rgba(240,189,94,0.22)" : "rgba(124,192,255,0.16)");
        ctx.fill();
      }
      ctx.beginPath();
      if (n.kind === "project" || n.kind === "decision") {
        var k = r * 1.25;
        ctx.moveTo(s.x, s.y - k); ctx.lineTo(s.x + k, s.y); ctx.lineTo(s.x, s.y + k); ctx.lineTo(s.x - k, s.y); ctx.closePath();
      } else if (n.kind === "checkpoint") {
        ctx.rect(s.x - r, s.y - r, r * 2, r * 2);
      } else {
        ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
      }
      if (n.kind === "agent") {
        ctx.fillStyle = "#050908";
        ctx.fill();
        ctx.strokeStyle = color;
        ctx.lineWidth = Math.max(1.4, r * 0.28);
        ctx.stroke();
      } else if (n.kind === "session") {
        ctx.fillStyle = "rgba(77,163,255,0.16)";
        ctx.fill();
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.4;
        ctx.stroke();
      } else {
        ctx.fillStyle = color;
        ctx.fill();
        if (isSel || isHover) { ctx.strokeStyle = "#F0F0E6"; ctx.lineWidth = 1.4; ctx.stroke(); }
      }
      var always = isSel || isHover || isMatch;
      if ((!dim || always) && view.scale > 0.55) {
        var priority = isSel ? 0 : (isHover ? 1 : (isMatch ? 2 : (n.kind === "project" ? 3 : (n.kind === "decision" ? 4 : (n.kind === "checkpoint" ? 5 : (n.kind === "constraint" ? 6 : (n.kind === "session" ? 7 : (n.kind === "agent" ? 8 : 9))))))));
        labelJobs.push({ n: n, s: s, r: r, priority: always ? priority : 10 + priority, always: always });
      }
      ctx.globalAlpha = 1;
    });
    labelJobs.sort(function (a, b) { return a.priority - b.priority; });
    var placed = [];
    var fontFamily = getComputedStyle(document.body).fontFamily || "sans-serif";
    labelJobs.forEach(function (job) {
      var n = job.n, s = job.s, r = job.r;
      var isImportant = job.always || job.priority < 10;
      if (!isImportant && placed.length > 22) return;
      ctx.font = (n.kind === "project" ? "650 13px " : "500 10.5px ") + fontFamily;
      var label = String(n.label || n.raw_id || n.id);
      if (label.length > 30) label = label.slice(0, 29) + "…";
      var tw = ctx.measureText(label).width;
      var lx = s.x - tw / 2, ly = s.y + r + 5, lw = tw + 6, lh = n.kind === "project" ? 17 : 14;
      if (!job.always) {
        var collides = placed.some(function (b) { return lx < b.x + b.w && lx + lw > b.x && ly < b.y + b.h && ly + lh > b.y; });
        if (collides) return;
      }
      placed.push({ x: lx, y: ly, w: lw, h: lh });
      ctx.globalAlpha = job.always ? 1 : 0.88;
      ctx.fillStyle = n.kind === "project" ? "#F0F0E6" : "#a9b2a4";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(label, s.x, ly);
      ctx.globalAlpha = 1;
    });

    // HUD hover hint
    var hud = atlasState.hoverLabel;
    if (hud) {
      var text = String(hud).slice(0, 70);
      ctx.font = "11px " + (getComputedStyle(document.body).fontFamily || "sans-serif");
      var tw = ctx.measureText(text).width;
      ctx.fillStyle = "rgba(8,12,17,0.88)";
      ctx.strokeStyle = "rgba(77,163,255,0.35)";
      ctx.lineWidth = 1;
      var bw = tw + 16, bx = 12, by = 44;
      ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(bx, by, bw, 24, 6); else ctx.rect(bx, by, bw, 24);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#d6d9cc"; ctx.textAlign = "left"; ctx.textBaseline = "middle";
      ctx.fillText(text, bx + 8, by + 12.5);
    }
  }

  function atlasHit(mx, my) {
    var canvas = atlasState.canvas;
    if (!canvas || !atlasState.data) return null;
    var rect = canvas.getBoundingClientRect();
    var w = rect.width || 600, h = rect.height || 500;
    var view = atlasState.view, pos = atlasState.layout || {};
    var worldX = (mx - (w / 2 + view.x)) / view.scale;
    var worldY = (my - (h / 2 + view.y)) / view.scale;
    var best = null, bestDist = Infinity;
    (atlasState.data.nodes || []).forEach(function (n) {
      var p = pos[n.id];
      if (!p) return;
      var dx = worldX - p.x, dy = worldY - p.y;
      var dist = Math.sqrt(dx * dx + dy * dy);
      var hit = Math.max(p.r + 6 / view.scale, 9 / view.scale);
      if (dist <= hit && dist < bestDist) { best = n; bestDist = dist; }
    });
    return best;
  }

  function atlasRenderInspector() {
    var box = atlasState.inspector;
    if (!box) return;
    clear(box);
    var data = atlasState.data;
    var node = null;
    if (data && atlasState.selected) {
      node = (data.nodes || []).filter(function (n) { return n.id === atlasState.selected; })[0] || null;
    }
    if (!node) {
      box.appendChild(el("div", { class: "card-title", text: "Node inspector" }));
      box.appendChild(el("div", { class: "muted small", text: "Select a node in the graph to inspect stored details and real relationships. Drag to pan. Scroll to zoom." }));
      box.appendChild(el("div", { class: "card-title mt-16", text: "Status legend" }));
      Object.keys(FT.STATE_COLORS).forEach(function (key) {
        box.appendChild(el("div", { class: "legend-row" },
          el("span", { class: "legend-dot", style: { background: FT.STATE_COLORS[key] } }),
          el("span", { class: "legend-name", text: key }),
          el("span", { class: "legend-desc", text: (data && data.status_legend && data.status_legend[key]) || "" })
        ));
      });
      return;
    }
    box.appendChild(el("div", { class: "row", style: { justifyContent: "space-between" } },
      el("div", { class: "eyebrow", text: node.kind }),
      stateBadge(node.state)
    ));
    box.appendChild(el("div", { style: { fontSize: "15px", fontWeight: "650", margin: "8px 0 4px", color: "#F0F0E6" }, text: node.label }));
    if (node.summary && node.summary !== node.label) {
      box.appendChild(el("div", { class: "dim small", style: { marginBottom: "10px" }, text: node.summary }));
    }
    var detail = {};
    ["project_id", "session_id", "agent_id", "memory_type", "event_type", "status", "importance",
      "timestamp", "raw_bytes", "codec", "path", "scope", "parent_id", "content_event_id", "superseded_by", "supersedes"]
      .forEach(function (k) { if (node[k] !== null && node[k] !== undefined && node[k] !== "") detail[k] = node[k]; });
    if (node.state_note) detail["state note"] = node.state_note;
    var kv = el("dl", { class: "kv" });
    Object.keys(detail).forEach(function (k) {
      var v = detail[k];
      if (k === "timestamp" && typeof v === "number") v = fmtTime(v);
      if (k === "raw_bytes" && typeof v === "number") v = fmtBytes(v);
      kv.appendChild(el("dt", { text: k.replace(/_/g, " ") }));
      kv.appendChild(el("dd", { class: "mono", text: String(v).slice(0, 180) }));
    });
    box.appendChild(kv);
    var actions = el("div", { class: "row mt-12" });
    if (node.raw_id) actions.appendChild(FT.evidenceButton(node.raw_id, {
      label: "Open evidence", onChanged: function () { atlasLoad(atlasState.seq); }
    }));
    if (node.session_id) {
      actions.appendChild(el("a", { class: "btn tiny", href: "#/replay?project_id=" + encodeURIComponent(node.project_id || atlasState.projectId) + "&session=" + encodeURIComponent(node.session_id), text: "Open session replay" }));
    }
    if (node.kind === "checkpoint" || node.kind === "decision") {
      actions.appendChild(el("a", { class: "btn tiny", href: "#/timeline?project_id=" + encodeURIComponent(node.project_id || atlasState.projectId), text: "Open Time Machine" }));
    }
    box.appendChild(actions);
    var neighbors = [];
    if (data) {
      (data.edges || []).forEach(function (e) {
        if (e.source !== node.id && e.target !== node.id) return;
        var otherId = e.source === node.id ? e.target : e.source;
        var other = (data.nodes || []).filter(function (n) { return n.id === otherId; })[0];
        if (other) neighbors.push({ node: other, relation: e.relation, direction: e.source === node.id ? "→" : "←" });
      });
    }
    box.appendChild(el("div", { class: "card-title mt-16", text: "Relationships (" + neighbors.length + ")" }));
    if (!neighbors.length) {
      box.appendChild(el("div", { class: "muted small", text: "No stored relationship edges for this node." }));
    } else {
      neighbors.slice(0, 40).forEach(function (item) {
        var chip = el("button", {
          class: "node-chip", type: "button", title: item.relation,
          onclick: function () { atlasSelect(item.node.id); }
        }, el("span", { style: { color: atlasColor(item.node) }, text: "●" }),
          el("span", { text: item.direction + " " + item.relation + " · " + item.node.kind + ": " + String(item.node.label).slice(0, 34) }));
        box.appendChild(chip);
      });
      if (neighbors.length > 40) box.appendChild(el("div", { class: "muted small", text: "+" + (neighbors.length - 40) + " more relationship(s)" }));
    }
  }

  function atlasSelect(nodeId) {
    atlasState.selected = nodeId;
    atlasState.view.x = 0; atlasState.view.y = 0;
    atlasDraw();
    atlasRenderInspector();
  }

  function atlasLoad(seq) {
    var projectId = atlasState.projectId;
    if (!projectId) return Promise.resolve();
    var kind = atlasState.kindFilter;
    var kinds = kind ? (kind + ",project").split(",") : "";
    var params = {
      project_id: projectId, query: atlasState.query, state: atlasState.stateFilter,
      kinds: kinds, max_nodes: atlasState.maxNodes, max_events: Math.min(1500, atlasState.maxNodes)
    };
    return api("/api/atlas" + qs(params)).then(function (data) {
      if (seq !== atlasState.seq) return;
      atlasState.data = data;
      atlasState.layout = atlasLayout(data);
      atlasState.view = { x: 0, y: 0, scale: 1 };
      if (atlasState.selected && !(data.nodes || []).some(function (n) { return n.id === atlasState.selected; })) {
        atlasState.selected = null;
      }
      var stats = atlasState.stats;
      if (stats) {
        clear(stats);
        stats.appendChild(el("span", { text: fmtNum(data.counts.nodes) + " nodes" }));
        stats.appendChild(el("span", { text: fmtNum(data.counts.edges) + " real edges" }));
        if (data.truncated) stats.appendChild(el("span", { style: { color: "#f0bd5e" }, text: "showing latest records · " + fmtNum(data.counts.total_events) + " total events" }));
        else stats.appendChild(el("span", { text: fmtNum(data.counts.total_events) + " total events" }));
      }
      atlasDraw();
      atlasRenderInspector();
    }).catch(function (err) {
      if (seq === atlasState.seq) FT.toast(err.message, "error");
    });
  }

  FT.registerView("atlas", {
    title: "Memory Atlas",
    subtitle: "Interactive map of stored knowledge and real relationships. No inferred connections.",
    crumb: "FRACKTAL / INTELLIGENCE",
    render: function (seq, ctx) {
      atlasState.seq = seq;
      atlasState.projectId = ctx.params.project_id || atlasState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) {
          FT.setView(FT.empty("No projects yet. Run `fracktal onboard` or store a memory to build an atlas."));
          return;
        }
        if (!atlasState.projectId || !projects.some(function (p) { return p.project_id === atlasState.projectId; })) {
          atlasState.projectId = FT.defaultProject(projects, atlasState.projectId);
        }
        var projectSel = FT.projectSelect(projects, atlasState.projectId);
        projectSel.addEventListener("change", function () { atlasState.projectId = projectSel.value; atlasState.selected = null; atlasLoad(seq); });
        var searchInput = el("input", { type: "search", placeholder: "Search summaries and content…", value: atlasState.query });
        var searchTimer = null;
        searchInput.addEventListener("input", function () {
          atlasState.query = searchInput.value;
          clearTimeout(searchTimer);
          searchTimer = setTimeout(function () { atlasLoad(seq); }, 220);
        });
        var stateSel = el("select", {}, el("option", { value: "", text: "All states" }),
          Object.keys(FT.STATE_COLORS).map(function (s) { return el("option", { value: s, text: s, selected: atlasState.stateFilter === s }); }));
        stateSel.addEventListener("change", function () { atlasState.stateFilter = stateSel.value; atlasLoad(seq); });
        var kindSel = el("select", {},
          el("option", { value: "", text: "All kinds" }),
          [["event", "Events & memories"], ["decision", "Decisions"], ["checkpoint", "Checkpoints"], ["session", "Sessions"], ["agent", "Agents"]].map(function (pair) {
            return el("option", { value: pair[0], text: pair[1], selected: atlasState.kindFilter === pair[0] });
          }));
        kindSel.addEventListener("change", function () { atlasState.kindFilter = kindSel.value; atlasLoad(seq); });
        var maxSel = el("select", {},
          [[250, "250 nodes"], [600, "600 nodes"], [1200, "1,200 nodes"], [2000, "2,000 nodes"]].map(function (pair) {
            return el("option", { value: String(pair[0]), text: pair[1], selected: atlasState.maxNodes === pair[0] });
          }));
        maxSel.addEventListener("change", function () { atlasState.maxNodes = parseInt(maxSel.value, 10); atlasLoad(seq); });

        var canvas = el("canvas", { "aria-label": "Memory Atlas graph" });
        var stats = el("div", { class: "atlas-stats" });
        var hud = el("div", { class: "atlas-hud" },
          el("button", { class: "btn tiny ghost", type: "button", text: "−", title: "Zoom out", onclick: function () { atlasZoom(0.82); } }),
          el("button", { class: "btn tiny ghost", type: "button", text: "+", title: "Zoom in", onclick: function () { atlasZoom(1.22); } }),
          el("button", { class: "btn tiny ghost", type: "button", text: "Fit", onclick: function () { atlasState.view = { x: 0, y: 0, scale: 1 }; atlasDraw(); } })
        );
        var stage = el("div", { class: "atlas-stage" }, canvas, stats, hud);
        var inspector = el("div", { class: "card atlas-inspector" });
        atlasState.canvas = canvas; atlasState.stage = stage; atlasState.inspector = inspector; atlasState.stats = stats;
        atlasState.selected = null; atlasState.view = { x: 0, y: 0, scale: 1 };

        canvas.addEventListener("mousedown", function (ev) {
          atlasState.drag = { x: ev.clientX, y: ev.clientY, vx: atlasState.view.x, vy: atlasState.view.y, moved: false };
          canvas.classList.add("dragging");
        });
        window.addEventListener("mousemove", atlasMouseMove);
        window.addEventListener("mouseup", atlasMouseUp);
        canvas.addEventListener("wheel", function (ev) {
          ev.preventDefault();
          var rect = canvas.getBoundingClientRect();
          var mx = ev.clientX - rect.left, my = ev.clientY - rect.top;
          var factor = ev.deltaY < 0 ? 1.12 : 0.89;
          var newScale = Math.max(0.25, Math.min(6, atlasState.view.scale * factor));
          var ratio = newScale / atlasState.view.scale;
          var cx = rect.width / 2, cy = rect.height / 2;
          atlasState.view.x = mx - cx - (mx - cx - atlasState.view.x) * ratio;
          atlasState.view.y = my - cy - (my - cy - atlasState.view.y) * ratio;
          atlasState.view.scale = newScale;
          atlasDraw();
        }, { passive: false });
        canvas.addEventListener("click", function (ev) {
          if (atlasState.drag && atlasState.drag.moved) return;
          var rect = canvas.getBoundingClientRect();
          var hit = atlasHit(ev.clientX - rect.left, ev.clientY - rect.top);
          atlasState.selected = hit ? hit.id : null;
          atlasDraw();
          atlasRenderInspector();
        });
        function atlasMouseMove(ev) { atlasMouseMoveHandler(ev); }
        function atlasMouseUp(ev) { atlasMouseUpHandler(ev); }
        function atlasMouseMoveHandler(ev) {
          var drag = atlasState.drag;
          if (drag) {
            var dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
            if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
            atlasState.view.x = drag.vx + dx;
            atlasState.view.y = drag.vy + dy;
            atlasDraw();
            return;
          }
          var rect = canvas.getBoundingClientRect();
          if (ev.clientX < rect.left || ev.clientX > rect.right || ev.clientY < rect.top || ev.clientY > rect.bottom) return;
          var hit = atlasHit(ev.clientX - rect.left, ev.clientY - rect.top);
          var newHover = hit ? hit.id : null;
          if (newHover !== atlasState.hovered) {
            atlasState.hovered = newHover;
            atlasState.hoverLabel = hit ? (hit.kind + " · " + hit.label + (hit.state ? " · " + hit.state : "")) : "";
            canvas.style.cursor = hit ? "pointer" : "grab";
            atlasDraw();
          }
        }
        function atlasMouseUpHandler() {
          if (atlasState.drag) {
            setTimeout(function () { atlasState.drag = null; }, 0);
            canvas.classList.remove("dragging");
          }
        }

        FT.setView(el("div", {},
          el("div", { class: "row-between mb-8" },
            el("div", { class: "hint grow", text: "The Atlas shows stored records and explicit relationships only: session, agent, project, decision evidence, supersession, checkpoint parent/content and stored evidence dependencies. Pan, zoom and select nodes to inspect evidence." }),
            el("button", { class: "btn small", type: "button", text: "Reset filters", onclick: function () {
              atlasState.query = ""; atlasState.stateFilter = ""; atlasState.kindFilter = "";
              FT.renderRoute();
            } })
          ),
          el("div", { class: "card tight mb-8" },
            el("div", { class: "toolbar" },
              el("label", { class: "field" }, "Project", projectSel),
              el("label", { class: "field grow" }, "Search", searchInput),
              el("label", { class: "field" }, "State", stateSel),
              el("label", { class: "field" }, "Kind", kindSel),
              el("label", { class: "field" }, "Scale limit", maxSel)
            )
          ),
          el("div", { class: "atlas-layout" }, stage, inspector)
        ));
        atlasRenderInspector();
        atlasLoad(seq).then(function () { requestAnimationFrame(atlasDraw); });
      });
    }
  });

  function atlasZoom(factor) {
    atlasState.view.scale = Math.max(0.25, Math.min(6, atlasState.view.scale * factor));
    atlasDraw();
  }

  window.addEventListener("resize", function () { if (atlasState.canvas && $("#view") && document.body.contains(atlasState.canvas)) atlasDraw(); });

  /* ================================================================== */
  /* Context Inspector                                                   */
  /* ================================================================== */
  var contextState = { projectId: "", query: "", budget: 1500, mode: "expanded", agentId: "", data: null };

  function contextItemCard(item, seq) {
    var roleBadge = badge(item.role || item.event_type || "item", item.critical ? "warn" : "accent");
    var top = el("div", { class: "row", style: { justifyContent: "space-between", alignItems: "flex-start" } },
      el("div", { class: "grow" },
        el("div", { class: "title", text: item.summary || item.event_type || "(untitled)" }),
        el("div", { class: "row", style: { marginTop: "5px", gap: "5px" } },
          roleBadge,
          item.event_type ? badge(item.event_type, "") : null,
          badge((item.tokens || 0) + " tok", ""),
          item.full === false ? badge("compact/partial", "warn") : badge("full", "good"),
          item.relevance != null ? badge("relevance " + item.relevance, "") : null,
          item.occurrences && item.occurrences.length ? badge("+" + item.occurrences.length + " duplicate(s) merged", "accent") : null
        )
      ),
      item.evidence_ids && item.evidence_ids[0] ? FT.evidenceButton(item.evidence_ids[0], { label: "evidence", onChanged: function () { if (contextState.run) contextState.run(); } }) : null
    );
    var reasons = el("div", { class: "reason mt-8" });
    (item.reasons || []).forEach(function (r, i) {
      if (i > 0) reasons.appendChild(document.createTextNode(" · "));
      reasons.appendChild(document.createTextNode(r));
    });
    return el("div", { class: "ctx-item " + (item.critical ? "critical" : "") }, top, reasons);
  }

  FT.registerView("context", {
    title: "Context Inspector",
    subtitle: "See exactly what Fracktal gives an agent, why each item was selected and what was excluded.",
    crumb: "FRACKTAL / INTELLIGENCE",
    render: function (seq, ctx) {
      contextState.projectId = ctx.params.project_id || contextState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Store a memory or run `fracktal onboard` first.")); return; }
        if (!contextState.projectId || !projects.some(function (p) { return p.project_id === contextState.projectId; })) {
          contextState.projectId = FT.defaultProject(projects, contextState.projectId);
        }
        var projectSel = FT.projectSelect(projects, contextState.projectId);
        var queryInput = el("input", { type: "search", placeholder: "Question or topic (optional)…", value: contextState.query });
        var agentInput = el("input", { type: "text", placeholder: "agent_id (optional)", value: contextState.agentId });
        var budgetRange = el("input", { type: "range", min: "100", max: "8000", step: "50", value: String(contextState.budget) });
        var budgetNum = el("input", { type: "number", min: "100", max: "20000", step: "50", value: String(contextState.budget), style: { width: "92px" } });
        var modeSel = el("select", {},
          el("option", { value: "expanded", text: "Expanded evidence", selected: contextState.mode === "expanded" }),
          el("option", { value: "outline", text: "Outline (references only)", selected: contextState.mode === "outline" })
        );
        function syncBudget(value) {
          var v = Math.max(100, Math.min(20000, parseInt(value, 10) || 1500));
          contextState.budget = v;
          budgetRange.value = String(Math.min(8000, v));
          budgetNum.value = String(v);
        }
        budgetRange.addEventListener("input", function () { syncBudget(budgetRange.value); });
        budgetNum.addEventListener("change", function () { syncBudget(budgetNum.value); });
        var runBtn = el("button", { class: "btn primary", type: "button", text: "Inspect context" });
        var output = el("div", { class: "mt-16" }, FT.loading("Building context preview…"));

        function runInspect() {
          contextState.projectId = projectSel.value;
          contextState.query = queryInput.value;
          contextState.agentId = agentInput.value.trim();
          contextState.mode = modeSel.value;
          runBtn.disabled = true;
          runBtn.textContent = "Inspecting…";
          clear(output);
          output.appendChild(FT.loading("Building context preview…"));
          api("/api/context/inspect", {
            method: "POST",
            body: {
              project_id: contextState.projectId, query: contextState.query || null,
              token_budget: contextState.budget, mode: contextState.mode,
              agent_id: contextState.agentId || null
            }
          }).then(function (data) {
            if (seq !== FT.state.renderSeq) return;
            contextState.data = data;
            runBtn.disabled = false; runBtn.textContent = "Inspect context";
            renderContextOutput(output, data, seq);
          }).catch(function (err) {
            runBtn.disabled = false; runBtn.textContent = "Inspect context";
            clear(output);
            output.appendChild(FT.errorCard(err));
          });
        }
        contextState.run = runInspect;
        runBtn.addEventListener("click", runInspect);
        queryInput.addEventListener("keydown", function (ev) { if (ev.key === "Enter") runInspect(); });
        [projectSel, modeSel].forEach(function (input) { input.addEventListener("change", runInspect); });

        FT.setView(el("div", {},
          el("div", { class: "hint", text: "The inspector builds the real context pack locally. Token counts use Fracktal's estimator (ceil characters ÷ 4). They measure context-pack size, not measured end-to-end agent token usage. No provider usage is collected." }),
          el("div", { class: "card tight mt-12" },
            el("div", { class: "toolbar" },
              el("label", { class: "field" }, "Project", projectSel),
              el("label", { class: "field grow" }, "Query", queryInput),
              el("label", { class: "field" }, "Token budget", el("div", { class: "row", style: { flexWrap: "nowrap", gap: "8px" } }, budgetRange, budgetNum)),
              el("label", { class: "field" }, "Representation", modeSel),
              el("label", { class: "field" }, "Agent filter", agentInput),
              el("div", { class: "field" }, runBtn)
            )
          ),
          output
        ));
        runInspect();
      });
    }
  });

  function renderContextOutput(output, data, seq) {
    clear(output);
    var f = data.fractal || {};
    var c = data.conventional;
    var cmp = data.comparison || {};
    var critical = f.critical || {};
    var overflow = f.critical_overflow || [];
    var budget = data.token_budget || 1;
    var usedPct = Math.min(100, Math.round((f.used_tokens || 0) / budget * 100));
    var conventionalPct = c ? Math.min(100, Math.round((c.used_tokens || 0) / budget * 100)) : 0;

    output.appendChild(el("div", { class: "grid cols-4 mt-16" },
      FT.statCard("Fractal context size", fmtNum(f.used_tokens) + " tok", usedPct + "% of " + fmtNum(budget) + " budget · estimate", "blue"),
      FT.statCard("Retrieval latency", (f.latency_ms || 0) + " ms", "measured on this machine", "good"),
      FT.statCard("Items selected", fmtNum((f.items || []).length), fmtNum(f.omitted_items || 0) + " omitted · " + fmtNum((f.excluded || []).length) + " excluded/deferred", ""),
      FT.statCard("Duplicates eliminated", fmtNum((f.duplicates && f.duplicates.merged_count) || 0), "critical overflow: " + fmtNum(overflow.length), overflow.length ? "warn" : "good")
    ));

    if (overflow.length || (critical.total && critical.included === 0)) {
      output.appendChild(el("div", { class: "hint danger mt-12",
        text: "Critical overflow warning: " + fmtNum(overflow.length) + " critical item(s) could not fit in this budget. Increase the budget to include all constraints, failures and decisions. Overflow ids: " + overflow.slice(0, 6).join(", ")
      }));
    }

    var cmpCard = el("div", { class: "card accent-edge mt-16" },
      el("div", { class: "card-title" }, "Fractal vs conventional builder", badge("estimated context size only", "warn")),
      el("div", { class: "ctx-grid" },
        el("div", { class: "builder-card fractal" },
          el("div", { class: "row-between" }, el("div", { class: "eyebrow", text: "Fractal context builder" }), badge(f.representation || "expanded", "accent")),
          el("div", { class: "metric-row" },
            el("div", { class: "metric" }, el("div", { class: "v", text: fmtNum(f.used_tokens) }), el("div", { class: "l", text: "tokens (estimate)" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: (f.latency_ms || 0) + " ms" }), el("div", { class: "l", text: "latency" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: String((f.items || []).length) }), el("div", { class: "l", text: "items included" }))
          ),
          el("div", { class: "bar-track" }, el("div", { class: "bar-fill", style: { width: usedPct + "%" } })),
          el("div", { class: "row mt-8" },
            badge("critical protection: " + fmtNum(critical.included || 0) + "/" + fmtNum(critical.total || 0), (critical.total && critical.included < critical.total) ? "warn" : "good"),
            badge("duplicate elimination: " + fmtNum((f.duplicates && f.duplicates.merged_count) || 0), "good")
          )
        ),
        el("div", { class: "builder-card" },
          el("div", { class: "row-between" }, el("div", { class: "eyebrow", text: "Conventional context builder" }), badge("flat list", "")),
          c ? el("div", { class: "metric-row" },
            el("div", { class: "metric" }, el("div", { class: "v", text: fmtNum(c.used_tokens) }), el("div", { class: "l", text: "tokens (estimate)" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: (c.latency_ms || 0) + " ms" }), el("div", { class: "l", text: "latency" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: String((c.items || []).length) }), el("div", { class: "l", text: "items included" }))
          ) : null,
          c ? el("div", { class: "bar-track" }, el("div", { class: "bar-fill warm", style: { width: conventionalPct + "%" } })) : null,
          c ? el("div", { class: "row mt-8" },
            badge("critical protection: none", "warn"),
            badge("duplicate elimination: none", "warn")
          ) : null
        )
      ),
      el("div", { class: "hint mt-12",
        text: (cmp.estimated_token_reduction_percent != null
          ? (cmp.estimated_token_reduction_percent >= 0
            ? "Estimated context-size reduction: " + cmp.estimated_token_reduction_percent + "% (" + fmtNum(cmp.estimated_token_difference) + " fewer estimated tokens than conventional at this budget and mode). "
            : "Estimated context-size increase: " + Math.abs(cmp.estimated_token_reduction_percent) + "% (" + fmtNum(Math.abs(cmp.estimated_token_difference)) + " more estimated tokens than conventional at this budget and mode). ")
          : "") + (cmp.note || "")
      })
    );
    output.appendChild(cmpCard);

    // Included items
    var selectedSection = el("div", { class: "stack" });
    if (!(f.items || []).length) selectedSection.appendChild(FT.empty("No items were selected with this budget."));
    (f.items || []).forEach(function (item) { selectedSection.appendChild(contextItemCard(item, seq)); });
    var selectedCard = el("div", { class: "card mt-16" },
      el("div", { class: "card-title" }, "Selected context · " + fmtNum((f.items || []).length) + " item(s)", badge("fractal", "accent")),
      selectedSection
    );
    var excludedSection = el("div", { class: "stack" });
    if (!(f.excluded || []).length) excludedSection.appendChild(el("div", { class: "muted small", text: "Nothing was excluded or truncated." }));
    (f.excluded || []).forEach(function (item) {
      excludedSection.appendChild(el("div", { class: "ctx-item" },
        el("div", { class: "row", style: { justifyContent: "space-between" } },
          el("div", { class: "grow" },
            el("div", { class: "title", text: item.summary || item.event_type || item.id }),
            el("div", { class: "row mt-4", style: { gap: "5px" } },
              badge(item.status || "excluded", "warn"),
              item.event_type ? badge(item.event_type, "") : null,
              item.relevance != null ? badge("relevance " + item.relevance, "") : null,
              el("span", { class: "reason", text: (item.reasons || []).join(", ") })
            )
          ),
          item.id ? FT.evidenceButton(item.id, { label: "evidence" }) : null
        )
      ));
    });
    var excludedCard = el("div", { class: "card mt-16" },
      el("div", { class: "card-title" }, "Excluded / deferred information · " + fmtNum((f.excluded || []).length)),
      excludedSection
    );
    output.appendChild(el("div", { class: "two-col mt-16" }, selectedCard, excludedCard));

    // Conventional detail + pack preview
    if (c) {
      var convList = el("div", { class: "stack mt-8" });
      if (!(c.items || []).length) convList.appendChild(el("div", { class: "muted small", text: "The conventional builder selected no items." }));
      (c.items || []).forEach(function (item) {
        convList.appendChild(el("div", { class: "ctx-item" },
          el("div", { class: "title", text: item.summary || item.event_type || "(item)" }),
          el("div", { class: "row mt-4", style: { gap: "5px" } },
            badge(item.role || "item", ""), badge((item.tokens || 0) + " tok", ""),
            el("span", { class: "reason", text: (item.reasons || []).join(" · ") })
          )
        ));
      });
      output.appendChild(el("div", { class: "card mt-16" },
        el("div", { class: "card-title" }, "Conventional builder items", badge("no critical protection · no duplicate elimination", "warn")),
        convList
      ));
    }

    var previewText = f.text || "";
    var textBlock = el("div", { class: "code-block", text: previewText });
    output.appendChild(el("div", { class: "card mt-16" },
      el("div", { class: "card-title" },
        "Generated context pack (fractal)",
        el("div", { class: "row" },
          el("span", { class: "muted tiny", text: fmtNum(f.used_tokens) + " / " + fmtNum(budget) + " estimated tokens" }),
          el("button", { class: "btn tiny", type: "button", text: "Copy pack", onclick: function () { FT.copyText(previewText); } })
        )
      ),
      el("div", { class: "stack" },
        el("div", { class: "muted small", text: "Method: " + (f.method || "estimate") + ". Items are ordered by priority: checkpoint, critical constraints/failures, active decisions, then query and recent evidence." }),
        textBlock
      )
    ));
  }

  /* ================================================================== */
  /* Fractal Explorer                                                    */
  /* ================================================================== */
  var fractalState = { projectId: "", data: null, recordId: null, recordData: null, recordFilter: "" };

  function codecSummary(structure) {
    if (!structure) return "—";
    var codecs = structure.block_codecs || {};
    return Object.keys(codecs).map(function (k) { return k + ": " + codecs[k]; }).join(" · ") || "none";
  }

  function ruleTreeText(tree, prefix, isLast) {
    var out = "";
    (tree || []).forEach(function (node, idx) {
      var last = idx === tree.length - 1;
      var branch = prefix + (last ? "└─ " : "├─ ");
      if (node.type === "chunk") {
        out += branch + "chunk #" + node.node + " · " + node.bytes + " B\n";
      } else if (node.type === "rule") {
        out += branch + "rule #" + node.node + (node.truncated ? " … (depth limit)" : "") + "\n";
        if (node.children && node.children.length) {
          out += ruleTreeText(node.children, prefix + (last ? "   " : "│  "));
        }
      } else {
        out += branch + "missing #" + node.node + "\n";
      }
    });
    return out;
  }

  function renderFractalRecord(box, data) {
    clear(box);
    if (!data) {
      box.appendChild(el("div", { class: "muted small", text: "Choose a record to inspect its representation and reconstruction." }));
      return;
    }
    var rep = data.representation || {};
    var ev = data.event || {};
    box.appendChild(el("div", { class: "row-between" },
      el("div", { class: "eyebrow", text: "Record reconstruction" }),
      data.verified === true ? badge("SHA-256 verified", "good") : (data.verified === false ? badge("verification failed", "bad") : badge("not archived", ""))
    ));
    box.appendChild(el("div", { style: { fontWeight: "650", margin: "8px 0 2px" }, text: ev.summary || data.record_id }));
    box.appendChild(el("div", { class: "row mt-4" },
      badge(rep.type || "unknown", rep.type === "graph" ? "accent" : ""),
      badge((ev.raw_bytes || rep.raw_len || 0) + " B raw", ""),
      rep.archive_bytes_estimate != null ? badge(rep.archive_bytes_estimate + " B chunks", "") : null,
      FT.evidenceButton(data.record_id, { label: "open evidence" })
    ));
    if (rep.label) box.appendChild(el("div", { class: "dim small mt-8", text: rep.label }));
    if (data.error) box.appendChild(el("div", { class: "hint danger mt-8", text: data.error }));
    if (rep.type === "graph") {
      box.appendChild(el("div", { class: "card-title mt-16", text: "Expanded rule tree (sample)" }));
      var treeText = ruleTreeText(rep.rule_tree, "", true) || "(empty)";
      box.appendChild(el("div", { class: "tree", text: treeText }));
      box.appendChild(el("div", { class: "row mt-8" },
        badge("top refs: " + fmtNum(rep.top_node_count), ""),
        badge("grammar rules used: " + fmtNum(rep.rules_used), ""),
        badge("leaf chunks: " + fmtNum(rep.leaf_chunk_count), ""),
        badge("unique chunks: " + fmtNum(rep.unique_chunks), "accent")
      ));
    } else if (rep.type === "template") {
      box.appendChild(el("dl", { class: "kv mt-12" },
        el("dt", { text: "Template id" }), el("dd", { class: "mono", text: rep.template_id || "—" }),
        el("dt", { text: "Template bytes" }), el("dd", { text: String(rep.template_bytes != null ? rep.template_bytes : "—") }),
        el("dt", { text: "Residual values" }), el("dd", { text: String(rep.residual_count != null ? rep.residual_count : "—") }),
        el("dt", { text: "Residual bytes" }), el("dd", { text: String(rep.residual_bytes != null ? rep.residual_bytes : "—") })
      ));
    }
    box.appendChild(el("div", { class: "card-title mt-16", text: "Reconstruction steps" }));
    box.appendChild(el("ol", { class: "list-plain", style: { fontSize: "12px" } }, (data.reconstruction_steps || []).map(function (step) {
      return el("li", { text: step });
    })));
    if (data.decoded_preview) {
      box.appendChild(el("div", { class: "card-title mt-16", text: "Decoded content preview" }));
      box.appendChild(el("div", { class: "code-block", style: { maxHeight: "220px" }, text: data.decoded_preview }));
    }
  }

  FT.registerView("fractal", {
    title: "Fractal Explorer",
    subtitle: "Inspect real FRK3 archive structures: shared chunks, grammar rules, templates and reconstruction.",
    crumb: "FRACKTAL / INTELLIGENCE",
    render: function (seq, ctx) {
      fractalState.projectId = ctx.params.project_id || fractalState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Store memories and compact a project to build a fractal archive.")); return; }
        if (!fractalState.projectId || !projects.some(function (p) { return p.project_id === fractalState.projectId; })) {
          fractalState.projectId = FT.defaultProject(projects, fractalState.projectId);
        }
        fractalState.recordId = null; fractalState.recordData = null;
        var projectSel = FT.projectSelect(projects, fractalState.projectId);
        projectSel.addEventListener("change", function () { fractalState.projectId = projectSel.value; fractalState.recordId = null; FT.renderRoute(); });
        var output = el("div", { class: "mt-16" }, FT.loading("Reading archive structures…"));
        var compactBtn = el("button", { class: "btn", type: "button", text: "Start compaction", onclick: function () {
          compactBtn.disabled = true;
          api("/api/jobs/compact", { method: "POST", body: { project_id: fractalState.projectId } }).then(function (job) {
            FT.toast("Compaction job queued: " + String(job.id).slice(0, 8) + ". Refresh to see the archive.", "ok");
            compactBtn.disabled = false;
            setTimeout(function () { load(); }, 1200);
          }).catch(function (err) { FT.toast(err.message, "error"); compactBtn.disabled = false; });
        }});

        function load() {
          clear(output); output.appendChild(FT.loading("Reading archive structures…"));
          return api("/api/fractal" + qs({ project_id: fractalState.projectId })).then(function (data) {
            if (seq !== FT.state.renderSeq) return;
            fractalState.data = data;
            renderFractalOutput(output, data, seq);
          }).catch(function (err) { clear(output); output.appendChild(FT.errorCard(err)); });
        }

        FT.setView(el("div", {},
          el("div", { class: "row-between mb-8" },
            el("div", { class: "hint grow", text: "This view reads the real archive header and compressed blocks. Nothing is generated for visual effect. If a project has no archive yet, compaction is the only way to create one." }),
            el("div", { class: "row" },
              el("button", { class: "btn small", type: "button", text: "Refresh archive", onclick: load }),
              compactBtn
            )
          ),
          el("div", { class: "card tight mb-8" }, el("div", { class: "toolbar" },
            el("label", { class: "field" }, "Project", projectSel)
          )),
          output
        ));
        load();
      });
    }
  });

  function renderFractalOutput(output, data, seq) {
    clear(output);
    var physical = data.physical || {};
    var health = data.health || {};
    if (!data.available || !data.archive) {
      output.appendChild(el("div", { class: "grid cols-4" },
        FT.statCard("Records", fmtNum(data.events_fractal || 0), "fractal-coded events", ""),
        FT.statCard("Raw content", fmtBytes(data.raw_bytes), "all stored records", ""),
        FT.statCard("Inline storage", fmtBytes(data.inline_bytes), "zlib-compressed rows", ""),
        FT.statCard("Compression ratio", Number(physical.ratio || 1).toFixed(2) + "×", "raw ÷ inline physical bytes", "blue")
      ));
      output.appendChild(el("div", { class: "mt-16" }, FT.empty(data.message || "No fractal archive exists for this project yet.")));
      if ((data.compaction_jobs || []).length) {
        output.appendChild(FT.sectionTitle("Compaction jobs"));
        output.appendChild(FT.table(["Status", "Progress", "Message", "Created"], (data.compaction_jobs || []).map(function (j) {
          return [badge(j.status, FT.statusKind(j.status)), Math.round((j.progress || 0) * 100) + "%", j.message || "", fmtTime(j.created_at)];
        })));
      }
      return;
    }
    var s = data.structure || {};
    var rep = s.representations || {};
    var archive = data.archive || {};
    output.appendChild(el("div", { class: "grid cols-4" },
      FT.statCard("Archive size", fmtBytes(archive.archive_bytes), fmtNum(archive.record_count) + " records · " + fmtBytes(archive.raw_bytes) + " raw", "blue"),
      FT.statCard("Physical savings", fmtBytes(physical.savings_bytes), "raw " + fmtBytes(physical.raw_bytes) + " → physical " + fmtBytes(physical.physical_bytes), "good"),
      FT.statCard("Compression ratio", Number(physical.ratio || archive.ratio || 1).toFixed(2) + "×", "archive ratio " + Number(archive.ratio || 1).toFixed(2) + "×", ""),
      FT.statCard("Archive health", health.healthy ? "Healthy" : "Needs review", "SHA-256 " + (health.archive_sha256_matches ? "matches" : "mismatch") + " · sample decode " + (health.sample_decode_ok === false ? "failed" : "ok"), health.healthy ? "good" : "warn")
    ));

    // Structure overview + health
    var repTotal = (rep.graph || 0) + (rep.template || 0) + (rep.inline || 0);
    function repRow(label, count, color) {
      var pct = repTotal ? Math.round(count / repTotal * 100) : 0;
      return el("div", { class: "rule-bar-row" },
        el("span", { text: label }),
        el("div", { class: "rule-bar-track" }, el("div", { class: "rule-bar-fill", style: { width: pct + "%", background: color } })),
        el("span", { text: count + " (" + pct + "%)" })
      );
    }
    var healthCard = el("div", { class: "card" },
      el("div", { class: "card-title" }, "Archive health", badge(health.healthy ? "healthy" : "review", health.healthy ? "good" : "warn")),
      el("dl", { class: "kv" },
        el("dt", { text: "Archive SHA-256" }), el("dd", { class: "mono", text: (health.actual_sha256 || archive.sha256 || "—").slice(0, 32) + "…" }),
        el("dt", { text: "SHA check" }), el("dd", { text: health.archive_sha256_matches ? "matches stored digest" : "MISMATCH" }),
        el("dt", { text: "Records in archive" }), el("dd", { text: fmtNum(health.record_count_in_archive) + " (" + fmtNum(health.fractal_event_rows) + " fractal rows)" }),
        el("dt", { text: "Missing / orphan ids" }), el("dd", { text: fmtNum((health.missing_event_ids || []).length) + " / " + fmtNum((health.orphan_record_ids || []).length) }),
        el("dt", { text: "Sample decode" }), el("dd", { text: health.sample_decode_ok === false ? (health.sample_decode_error || "failed") : "verified" }),
        el("dt", { text: "Created" }), el("dd", { text: fmtTime(archive.created_at) })
      )
    );
    var structureCard = el("div", { class: "card" },
      el("div", { class: "card-title" }, "Structure", badge(fmtNum(s.unique_chunks) + " unique chunks · " + fmtNum(s.rules) + " rules", "accent")),
      el("div", { class: "rule-bars" },
        repRow("graph", rep.graph || 0, "linear-gradient(90deg,#00a844,#7bffae)"),
        repRow("template", rep.template || 0, "linear-gradient(90deg,#1f5a3a,#35e58a)"),
        repRow("inline", rep.inline || 0, "linear-gradient(90deg,#344039,#a9b2a4)")
      ),
      el("dl", { class: "kv mt-12" },
        el("dt", { text: "Grammar rules" }), el("dd", { text: fmtNum(s.rules) + " · max depth " + fmtNum(s.max_rule_depth) + " · rule→rule refs " + fmtNum(s.rules_referencing_rules) }),
        el("dt", { text: "Templates" }), el("dd", { text: fmtNum(s.templates) + " · " + fmtNum(s.template_instances) + " instances" }),
        el("dt", { text: "Chunk raw bytes" }), el("dd", { text: fmtBytes(s.chunk_raw_bytes) + " stored in " + fmtNum(s.unique_chunks) + " chunks" }),
        el("dt", { text: "Blocks" }), el("dd", { text: fmtNum(s.blocks) + " · " + codecSummary(s) + " · " + fmtBytes(s.compressed_block_bytes) + " compressed" }),
        el("dt", { text: "Record entries" }), el("dd", { text: fmtNum(data.records_total) + " (" + fmtNum((data.records || []).length) + " listed)" })
      )
    );
    output.appendChild(el("div", { class: "two-col mt-16" }, structureCard, healthCard));

    // Jobs progress
    if ((data.compaction_jobs || []).length) {
      output.appendChild(el("div", { class: "card mt-16" },
        el("div", { class: "card-title" }, "Compaction progress"),
        (data.compaction_jobs || []).map(function (j) {
          return el("div", { style: { marginBottom: "8px" } },
            el("div", { class: "row-between" }, el("div", { class: "row" }, badge(j.status, FT.statusKind(j.status)), el("span", { class: "small dim", text: j.message || "" })), el("span", { class: "small muted", text: Math.round((j.progress || 0) * 100) + "%" })),
            el("div", { class: "bar-track mt-4" }, el("div", { class: "bar-fill", style: { width: Math.round((j.progress || 0) * 100) + "%" } }))
          );
        })
      ));
    }

    // Sharing: top chunks, rules, templates
    var chunksCard = el("div", { class: "card" }, el("div", { class: "card-title" }, "Reusable chunks (most referenced)"));
    var chunks = data.chunks || [];
    if (!chunks.length) chunksCard.appendChild(el("div", { class: "muted small", text: "No chunk reuse in this archive." }));
    var maxRefs = Math.max.apply(null, chunks.map(function (c) { return c.references || 0; }).concat([1]));
    chunks.forEach(function (c) {
      chunksCard.appendChild(el("div", { class: "rule-bar-row" },
        el("span", { class: "mono", text: "#" + c.node + " " + c.bytes + "B" }),
        el("div", { class: "rule-bar-track" }, el("div", { class: "rule-bar-fill", style: { width: Math.round((c.references || 0) / maxRefs * 100) + "%" } })),
        el("span", { text: fmtNum(c.references) + " refs" })
      ));
    });
    var rulesCard = el("div", { class: "card" }, el("div", { class: "card-title" }, "Grammar rules (Re-Pair)", badge(fmtNum(s.rules) + " total", "")));
    var rules = data.rules || [];
    if (!rules.length) rulesCard.appendChild(el("div", { class: "muted small", text: "No grammar rules in this archive." }));
    else {
      rules.slice(0, 18).forEach(function (r) {
        rulesCard.appendChild(el("div", { class: "row-between", style: { padding: "4px 0", borderBottom: "1px solid rgba(28,38,50,0.55)" } },
          el("span", { class: "mono small", text: "rule #" + r.node + " → (" + r.left + ":" + r.left_kind + ", " + r.right + ":" + r.right_kind + ")" }),
          el("span", { class: "muted tiny", text: "depth " + r.depth + " · " + fmtNum(r.expanded_bytes) + " B · " + fmtNum(r.references) + " refs" })
        ));
      });
    }
    var templatesCard = el("div", { class: "card" }, el("div", { class: "card-title" }, "Parameterized templates", badge(fmtNum(s.templates) + " total", "")));
    var templates = data.templates || [];
    if (!templates.length) templatesCard.appendChild(el("div", { class: "muted small", text: "No parameterized templates in this archive." }));
    else templatesCard.appendChild(FT.table(["Template", "Bytes", "Instances"], templates.map(function (t) { return [el("span", { class: "mono", text: t.id }), fmtNum(t.bytes), fmtNum(t.instances)]; })));
    output.appendChild(el("div", { class: "three-col mt-16" }, chunksCard, rulesCard, templatesCard));

    // Record explorer + reconstruction
    var listBox = el("div", { style: { maxHeight: "460px", overflowY: "auto" } });
    var detailBox = el("div", {});
    var records = data.records || [];
    function drawRecordList() {
      clear(listBox);
      var filter = (fractalState.recordFilter || "").toLowerCase();
      var filtered = records.filter(function (r) {
        return !filter || String(r.id).toLowerCase().includes(filter) || String(r.representation).includes(filter) || String(r.sha256 || "").toLowerCase().includes(filter);
      });
      if (!filtered.length) listBox.appendChild(el("div", { class: "muted small", text: "No records match." }));
      filtered.slice(0, 120).forEach(function (r) {
        var item = el("div", { class: "rec-item " + (fractalState.recordId === r.id ? "active" : ""), onclick: function () { loadRecord(r.id); } },
          el("div", { class: "row-between" },
            el("span", { class: "mono small", text: String(r.id).slice(0, 14) + "…" }),
            badge(r.representation, r.representation === "graph" ? "accent" : (r.representation === "template" ? "good" : ""))
          ),
          el("div", { class: "muted tiny", text: fmtNum(r.raw_len) + " raw bytes" + (r.nodes ? " · " + r.nodes + " top refs" : "") })
        );
        listBox.appendChild(item);
      });
    }
    function loadRecord(recordId) {
      fractalState.recordId = recordId;
      drawRecordList();
      clear(detailBox); detailBox.appendChild(FT.loading("Reconstructing record…"));
      api("/api/fractal/record" + qs({ project_id: fractalState.projectId, record_id: recordId })).then(function (detail) {
        fractalState.recordData = detail;
        renderFractalRecord(detailBox, detail);
      }).catch(function (err) { clear(detailBox); detailBox.appendChild(FT.errorCard(err)); });
    }
    fractalState.loadRecordDetail = loadRecord;
    var filterInput = el("input", { type: "search", placeholder: "Filter records by id, type or hash…", oninput: function () { fractalState.recordFilter = filterInput.value; drawRecordList(); } });
    drawRecordList();
    if (records.length) loadRecord(records[0].id); else renderFractalRecord(detailBox, null);
    output.appendChild(el("div", { class: "two-col mt-16" },
      el("div", { class: "card" },
        el("div", { class: "card-title" }, "Stored records", badge(fmtNum(records.length) + " of " + fmtNum(data.records_total), "")),
        filterInput, el("div", { class: "mt-8" }, listBox)
      ),
      el("div", { class: "card" }, detailBox)
    ));
  }

  /* ================================================================== */
  /* Project Intelligence Briefing                                       */
  /* ================================================================== */
  var BRIEF_SECTIONS = [
    ["status", "Current project status", ""],
    ["active_tasks", "Active tasks", ""],
    ["recent_progress", "Recent progress", ""],
    ["verified_discoveries", "Verified discoveries and passed tests", ""],
    ["failed_approaches", "Failed approaches", ""],
    ["unresolved_issues", "Unresolved issues and resolutions", ""],
    ["decisions", "Important decisions (including superseded)", ""],
    ["constraints", "Project constraints", ""],
    ["recommended_next_actions", "Recommended next actions", "inferred"],
    ["missing_evidence", "Missing evidence", ""],
    ["stale_information", "Stale information (review candidates)", ""],
  ];
  var briefingState = { projectId: "" };

  FT.registerView("briefing", {
    title: "Project Briefing",
    subtitle: "Deterministic, evidence-linked project status. No external LLM required.",
    crumb: "FRACKTAL / INTELLIGENCE",
    render: function (seq, ctx) {
      briefingState.projectId = ctx.params.project_id || briefingState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Store memories to generate a briefing.")); return; }
        if (!briefingState.projectId || !projects.some(function (p) { return p.project_id === briefingState.projectId; })) {
          briefingState.projectId = FT.defaultProject(projects, briefingState.projectId);
        }
        var projectSel = FT.projectSelect(projects, briefingState.projectId);
        projectSel.addEventListener("change", function () { briefingState.projectId = projectSel.value; FT.renderRoute(); });
        var exportBtn = el("button", { class: "btn primary", type: "button", text: "Export Markdown", onclick: function () {
          fetch("/api/briefing?project_id=" + encodeURIComponent(briefingState.projectId) + "&format=md", { credentials: "same-origin" }).then(function (res) {
            if (!res.ok) throw new Error("Export failed (" + res.status + ")");
            return res.text();
          }).then(function (text) {
            FT.downloadText("fracktal-briefing-" + briefingState.projectId + ".md", text, "text/markdown;charset=utf-8");
            FT.toast("Markdown briefing downloaded", "ok");
          }).catch(function (err) { FT.toast(err.message, "error"); });
        }});
        var copyBtn = el("button", { class: "btn", type: "button", text: "Copy Markdown", onclick: function () {
          fetch("/api/briefing?project_id=" + encodeURIComponent(briefingState.projectId) + "&format=md", { credentials: "same-origin" }).then(function (res) { return res.text(); })
            .then(function (text) { FT.copyText(text); }).catch(function (err) { FT.toast(err.message, "error"); });
        }});
        var output = el("div", { class: "mt-16" }, FT.loading("Assembling briefing from stored evidence…"));
        FT.setView(el("div", {},
          el("div", { class: "hero" },
            el("div", {},
              el("div", { class: "eyebrow", text: "Deterministic briefing" }),
              el("h2", { text: "Project intelligence, grounded in stored evidence" }),
              el("p", { text: "Every factual statement links to the memory that supports it. Recommendations are marked inferred and come only from recorded plans, open tasks and open decisions. Agents can consume the exported Markdown directly." })
            ),
            el("div", { class: "hero-actions" }, copyBtn, exportBtn)
          ),
          el("div", { class: "card tight mt-12" }, el("div", { class: "toolbar" },
            el("label", { class: "field" }, "Project", projectSel)
          )),
          output
        ));
        api("/api/briefing" + qs({ project_id: briefingState.projectId })).then(function (data) {
          if (seq !== FT.state.renderSeq) return;
          renderBriefing(output, data, seq);
        }).catch(function (err) { clear(output); output.appendChild(FT.errorCard(err)); });
      });
    }
  });

  function renderBriefing(output, data, seq) {
    clear(output);
    var sections = data.sections || {};
    output.appendChild(el("div", { class: "hint good mt-16",
      text: "Generated " + fmtTime(data.generated_at) + " locally. Deterministic assembly only; no external LLM used. Recorded facts are separated from inferred recommendations below."
    }));
    var grid = el("div", { class: "grid cols-2 mt-16" });
    BRIEF_SECTIONS.forEach(function (spec) {
      var key = spec[0], title = spec[1], inferred = spec[2] === "inferred";
      var entries = sections[key] || [];
      var card = el("div", { class: "card brief-section" + (inferred ? " accent-edge" : "") },
        el("div", { class: "card-title" },
          el("span", { text: title }),
          el("div", { class: "row" }, inferred ? badge("inferred — not recorded facts", "inferred") : null, badge(fmtNum(entries.length), entries.length ? (inferred ? "warn" : "accent") : ""))
        )
      );
      if (!entries.length) {
        card.appendChild(el("div", { class: "muted small", text: inferred ? "No recorded plans, open tasks or open decisions to derive recommendations from." : "None recorded." }));
      } else {
        entries.forEach(function (entry) {
          var textBox = el("div", { class: "brief-text" }, entry.text || "");
          (entry.evidence_ids || []).forEach(function (id) {
            textBox.appendChild(FT.evidenceButton(id, { label: "evidence " + String(id).slice(0, 8), onChanged: function () { if (seq === FT.state.renderSeq) FT.renderRoute(); } }));
          });
          if (!(entry.evidence_ids || []).length) textBox.appendChild(el("span", { class: "muted tiny", text: "  (no stored evidence id)" }));
          if (entry.inferred && entry.details && entry.details.derived_from) {
            textBox.appendChild(el("div", { class: "muted tiny", text: "Derived from: " + entry.details.derived_from }));
          }
          card.appendChild(el("div", { class: "brief-item " + (entry.inferred ? "inferred" : "") },
            el("span", { class: "brief-bullet" }), textBox
          ));
        });
      }
      grid.appendChild(card);
    });
    output.appendChild(grid);
  }

  /* ================================================================== */
  /* Session Replay                                                      */
  /* ================================================================== */
  var replayState = { projectId: "", sessionId: "", data: null, query: "", kind: "" };
  var REPLAY_KINDS = [
    ["", "All activity"], ["decision", "Decisions"], ["checkpoint", "Checkpoints"],
    ["memory_write", "Memory writes"], ["tool_run", "Tool runs"], ["test", "Tests"],
    ["file_change", "File changes"], ["task_progress", "Task progress"],
    ["resolution", "Resolutions"], ["handoff", "Handoffs"]
  ];

  FT.registerView("replay", {
    title: "Session Replay",
    subtitle: "Chronological explorer of recorded agent activity. Only reported activity is shown.",
    crumb: "FRACKTAL / INTELLIGENCE",
    render: function (seq, ctx) {
      replayState.projectId = ctx.params.project_id || replayState.projectId || "";
      var requestedSession = ctx.params.session || ctx.params.id || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Sessions appear after agents report activity.")); return; }
        if (!replayState.projectId || !projects.some(function (p) { return p.project_id === replayState.projectId; })) {
          replayState.projectId = FT.defaultProject(projects, replayState.projectId);
        }
        var projectSel = FT.projectSelect(projects, replayState.projectId);
        projectSel.addEventListener("change", function () {
          replayState.projectId = projectSel.value; replayState.sessionId = ""; replayState.data = null;
          FT.renderRoute();
        });
        var listBox = el("div", { class: "timeline-list" }, FT.loading());
        var panel = el("div", { class: "card" }, FT.empty("Choose a session to replay its recorded activity."));
        function loadSessions(target) {
          clear(listBox); listBox.appendChild(FT.loading());
          return api("/api/sessions" + qs({ project_id: replayState.projectId, limit: 200 })).then(function (data) {
            if (seq !== FT.state.renderSeq) return;
            var sessions = data.sessions || [];
            clear(listBox);
            if (!sessions.length) {
              listBox.appendChild(FT.empty("No recorded sessions for this project yet. Agents report sessions when they store memories with a session_id or call session_start."));
              return;
            }
            if (!replayState.sessionId || !sessions.some(function (s) { return s.session_id === replayState.sessionId; })) {
              replayState.sessionId = target && sessions.some(function (s) { return s.session_id === target; }) ? target : sessions[0].session_id;
            }
            sessions.forEach(function (s) {
              var active = s.session_id === replayState.sessionId;
              listBox.appendChild(el("div", { class: "rec-item " + (active ? "active" : ""), onclick: function () {
                replayState.sessionId = s.session_id; replayState.data = null;
                $$(".rec-item", listBox).forEach(function (n) { n.classList.remove("active"); });
                loadReplay();
              } },
                el("div", { class: "row-between" },
                  el("span", { class: "mono small", text: s.session_id.length > 22 ? s.session_id.slice(0, 22) + "…" : s.session_id }),
                  el("span", { class: "muted tiny", text: FT.timeAgo(s.ended_at) })
                ),
                el("div", { class: "row mt-4", style: { gap: "5px" } },
                  badge(fmtNum(s.events) + " events", ""),
                  s.decisions ? badge(s.decisions + " decisions", "accent") : null,
                  s.checkpoints ? badge(s.checkpoints + " checkpoints", "good") : null,
                  s.failures ? badge(s.failures + " failures", "warn") : null
                ),
                el("div", { class: "muted tiny mt-4", text: "Agents: " + ((s.agents || []).join(", ") || "not reported") + " · " + fmtTime(s.started_at) })
              ));
            });
            loadReplay();
          }).catch(function (err) { clear(listBox); listBox.appendChild(FT.errorCard(err)); });
        }
        function loadReplay() {
          clear(panel); panel.appendChild(FT.loading("Loading recorded activity…"));
          api("/api/sessions/" + encodeURIComponent(replayState.sessionId) + "/replay" + qs({ project_id: replayState.projectId })).then(function (data) {
            if (seq !== FT.state.renderSeq) return;
            replayState.data = data;
            renderReplay(panel, data, seq);
          }).catch(function (err) { clear(panel); panel.appendChild(FT.errorCard(err)); });
        }
        FT.setView(el("div", {},
          el("div", { class: "hint", text: "Only activity reported by the agent is shown: stored memories, decisions, checkpoints, tool runs and test results that were actually recorded. Fracktal cannot see conversation text or tool calls the agent did not report." }),
          el("div", { class: "card tight mt-12 mb-12" }, el("div", { class: "toolbar" },
            el("label", { class: "field" }, "Project", projectSel)
          )),
          el("div", { class: "two-col" },
            el("div", {},
              el("div", { class: "card-title", text: "Recorded sessions" }),
              listBox
            ),
            panel
          )
        ));
        loadSessions(requestedSession);
      });
    }
  });

  function renderReplay(panel, data, seq) {
    clear(panel);
    var entries = data.entries || [];
    var counts = data.counts || {};
    panel.appendChild(el("div", { class: "card-title" }, "Session replay", badge(data.session_id, "accent")));
    panel.appendChild(el("div", { class: "row mb-8" },
      badge(fmtNum(data.total) + " recorded entries", ""),
      badge("decisions " + fmtNum(counts.decision || 0), ""),
      badge("checkpoints " + fmtNum(counts.checkpoint || 0), "good"),
      badge("errors " + fmtNum(data.errors || 0), (data.errors || 0) ? "warn" : ""),
      badge("tool runs " + fmtNum(counts.tool_run || 0), ""),
      badge("handoffs " + fmtNum(counts.handoff || 0), "")
    ));
    var queryInput = el("input", { type: "search", placeholder: "Filter this session…", value: replayState.query });
    var kindSel = el("select", {}, REPLAY_KINDS.map(function (k) { return el("option", { value: k[0], text: k[1], selected: replayState.kind === k[0] }); }));
    var listBox = el("div", { class: "timeline-list mt-8", style: { maxHeight: "520px" } });
    function draw() {
      clear(listBox);
      var q = replayState.query.trim().toLowerCase();
      var kind = replayState.kind;
      var filtered = entries.filter(function (e) {
        if (kind && e.kind !== kind) return false;
        if (!q) return true;
        return [e.title, e.summary, e.preview, e.kind, e.event_type, e.memory_type, e.agent_id, e.path]
          .join(" ").toLowerCase().includes(q);
      });
      if (!filtered.length) { listBox.appendChild(FT.empty("No recorded entries match this filter.")); return; }
      filtered.forEach(function (entry) {
        var dotClass = entry.error ? "error" : entry.kind;
        var meta = el("div", { class: "row mt-4", style: { gap: "5px" } },
          badge(entry.kind, entry.kind === "checkpoint" ? "good" : (entry.error ? "warn" : "accent")),
          entry.memory_type && entry.memory_type !== "handoff" ? badge(entry.memory_type, "") : null,
          entry.agent_id ? badge("agent: " + entry.agent_id, "") : null,
          entry.state ? badge(entry.state, entry.state) : null,
          entry.extra && entry.extra.tool_name ? badge("tool: " + entry.extra.tool_name, "") : null,
          entry.extra && entry.extra.result ? badge("result: " + entry.extra.result, /fail|error|timeout|blocked/i.test(String(entry.extra.result)) ? "warn" : "good") : null,
          entry.path ? el("span", { class: "muted mono tiny", text: entry.path }) : null
        );
        listBox.appendChild(el("div", { class: "timeline-entry " + (entry.error ? "error" : "") },
          el("div", { class: "timeline-time", text: fmtTime(entry.timestamp) }),
          el("div", { class: "timeline-dot " + dotClass }),
          el("div", { class: "grow" },
            el("div", { class: "row-between" },
              el("div", { class: "timeline-title", text: entry.title || entry.kind }),
              entry.evidence_id ? FT.evidenceButton(entry.evidence_id, { label: "evidence", onChanged: function () { if (seq === FT.state.renderSeq) FT.renderRoute(); } }) : null
            ),
            entry.summary && entry.summary !== entry.title ? el("div", { class: "dim small", text: entry.summary }) : null,
            entry.preview ? el("div", { class: "timeline-preview", text: entry.preview }) : null,
            meta
          )
        ));
      });
    }
    queryInput.addEventListener("input", function () { replayState.query = queryInput.value; draw(); });
    kindSel.addEventListener("change", function () { replayState.kind = kindSel.value; draw(); });
    panel.appendChild(el("div", { class: "toolbar" },
      el("label", { class: "field grow" }, "Search", queryInput),
      el("label", { class: "field" }, "Kind", kindSel)
    ));
    panel.appendChild(listBox);
    panel.appendChild(el("div", { class: "hint mt-12", text: data.note || "Only activity reported by the agent is shown." }));
    draw();
  }

  /* ================================================================== */
  /* Memory Time Machine                                                 */
  /* ================================================================== */
  var timeState = { projectId: "", selectedCheckpoint: null, compareA: "", compareB: "", compare: null };

  function renderStateDiff(diff) {
    var keys = Object.keys(diff || {});
    if (!keys.length) return el("div", { class: "muted small", text: "No differences in checkpoint state between these two checkpoints." });
    var list = el("div", { class: "stack" });
    keys.forEach(function (key) {
      var change = diff[key];
      var box = el("div", { class: "ctx-item" },
        el("div", { class: "title mono", text: key })
      );
      if (change.added_key) {
        box.appendChild(el("div", { class: "small diff-add", text: "+ added: " + JSON.stringify(change.after) }));
      } else if (change.removed_key) {
        box.appendChild(el("div", { class: "small diff-remove", text: "− removed: " + JSON.stringify(change.before) }));
      } else if (change.added || change.removed) {
        (change.added || []).forEach(function (v) { box.appendChild(el("div", { class: "small diff-add", text: "+ " + JSON.stringify(v) })); });
        (change.removed || []).forEach(function (v) { box.appendChild(el("div", { class: "small diff-remove", text: "− " + JSON.stringify(v) })); });
      } else {
        box.appendChild(el("div", { class: "small diff-remove", text: "− before: " + JSON.stringify(change.before) }));
        box.appendChild(el("div", { class: "small diff-add", text: "+ after: " + JSON.stringify(change.after) }));
      }
      list.appendChild(box);
    });
    return list;
  }

  FT.registerView("timeline", {
    title: "Memory Time Machine",
    subtitle: "Navigate project history, compare checkpoints and restore a working set safely.",
    crumb: "FRACKTAL / HISTORY",
    render: function (seq, ctx) {
      timeState.projectId = ctx.params.project_id || timeState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Save memories and checkpoints to build a timeline.")); return; }
        if (!timeState.projectId || !projects.some(function (p) { return p.project_id === timeState.projectId; })) {
          timeState.projectId = FT.defaultProject(projects, timeState.projectId);
        }
        timeState.selectedCheckpoint = null; timeState.compare = null; timeState.compareA = ""; timeState.compareB = "";
        var projectSel = FT.projectSelect(projects, timeState.projectId);
        projectSel.addEventListener("change", function () { timeState.projectId = projectSel.value; FT.renderRoute(); });
        var output = el("div", { class: "mt-16" }, FT.loading("Loading project history…"));
        FT.setView(el("div", {},
          el("div", { class: "hint", text: "Explore stored sessions, checkpoints and decisions in chronological order. Restore appends a record and rollback creates a new checkpoint; history is never deleted or overwritten silently. A backup is created before every restore or rollback." }),
          el("div", { class: "card tight mt-12" }, el("div", { class: "toolbar" },
            el("label", { class: "field" }, "Project", projectSel)
          )),
          output
        ));
        api("/api/timeline" + qs({ project_id: timeState.projectId })).then(function (data) {
          if (seq !== FT.state.renderSeq) return;
          renderTimeline(output, data, seq);
        }).catch(function (err) { clear(output); output.appendChild(FT.errorCard(err)); });
      });
    }
  });

  function renderTimeline(output, data, seq) {
    clear(output);
    var counts = data.counts || {};
    var checkpoints = data.checkpoints || [];
    var sessions = data.sessions || [];
    var decisions = data.decisions || [];
    output.appendChild(el("div", { class: "grid cols-4 mt-16" },
      FT.statCard("Recorded sessions", fmtNum(counts.sessions), "from stored events", ""),
      FT.statCard("Checkpoints", fmtNum(counts.checkpoints), "append-only history", "good"),
      FT.statCard("Decisions", fmtNum(counts.decisions), fmtNum(counts.superseded_decisions) + " superseded", ""),
      FT.statCard("Current state", sessions.length ? FT.timeAgo(sessions[0].ended_at) : "—", "last recorded activity", "blue")
    ));

    var previewBox = el("div", { class: "card", id: "checkpoint-preview" }, FT.empty("Select a checkpoint to preview restoration."));
    var compareBox = el("div", { class: "card mt-16" }, FT.empty("Choose two checkpoints and compare them."));
    var cpSelectA = el("select", {}, checkpoints.map(function (c, i) { return el("option", { value: c.id, text: (c.summary || "Checkpoint") + " · " + fmtTime(c.created_at), selected: i === Math.min(1, checkpoints.length - 1) }); }));
    var cpSelectB = el("select", {}, checkpoints.map(function (c, i) { return el("option", { value: c.id, text: (c.summary || "Checkpoint") + " · " + fmtTime(c.created_at), selected: i === 0 }); }));
    function runCompare() {
      if (!cpSelectA.value || !cpSelectB.value) return;
      clear(compareBox); compareBox.appendChild(FT.loading("Comparing checkpoints…"));
      api("/api/checkpoints/compare" + qs({ a: cpSelectA.value, b: cpSelectB.value })).then(function (cmp) {
        if (seq !== FT.state.renderSeq) return;
        renderCompare(compareBox, cmp);
      }).catch(function (err) { clear(compareBox); compareBox.appendChild(FT.errorCard(err)); });
    }
    var compareBtn = el("button", { class: "btn", type: "button", text: "Compare checkpoints", disabled: checkpoints.length < 2, onclick: runCompare });

    function loadPreview(checkpointId) {
      timeState.selectedCheckpoint = checkpointId;
      $$(".rec-item", cpListBox).forEach(function (node) { node.classList.toggle("active", node.dataset.id === checkpointId); });
      clear(previewBox); previewBox.appendChild(FT.loading("Building restore preview…"));
      api("/api/checkpoints/" + encodeURIComponent(checkpointId) + "/preview").then(function (preview) {
        if (seq !== FT.state.renderSeq) return;
        renderCheckpointPreview(previewBox, preview, seq);
      }).catch(function (err) { clear(previewBox); previewBox.appendChild(FT.errorCard(err)); });
    }

    var cpListBox = el("div", { style: { maxHeight: "330px", overflowY: "auto" } });
    if (!checkpoints.length) cpListBox.appendChild(FT.empty("No checkpoints saved yet."));
    checkpoints.forEach(function (cp) {
      cpListBox.appendChild(el("div", { class: "rec-item", dataset: { id: cp.id }, onclick: function () { loadPreview(cp.id); } },
        el("div", { class: "row-between" },
          el("strong", { style: { fontSize: "12.6px" }, text: cp.summary || "Checkpoint" }),
          badge(fmtNum((cp.state_keys || []).length) + " state keys", "")
        ),
        el("div", { class: "muted tiny", text: fmtTime(cp.created_at) + (cp.agent_id ? " · " + cp.agent_id : "") + (cp.parent_id ? " · parent " + cp.parent_id.slice(0, 8) : "") }),
        cp.plan ? el("div", { class: "muted tiny mt-4", text: "Plan: " + String(cp.plan).slice(0, 110) }) : null
      ));
    });

    // Sessions history
    var sessionList = el("div", { class: "timeline-list", style: { maxHeight: "360px" } });
    if (!sessions.length) sessionList.appendChild(FT.empty("No sessions recorded."));
    sessions.forEach(function (s) {
      sessionList.appendChild(el("div", { class: "timeline-entry" },
        el("div", { class: "timeline-time", text: fmtTime(s.started_at) }),
        el("div", { class: "timeline-dot " + (s.has_checkpoint ? "checkpoint" : "") }),
        el("div", { class: "grow" },
          el("div", { class: "row-between" },
            el("span", { class: "timeline-title mono", text: s.session_id }),
            el("a", { class: "btn tiny", href: "#/replay?project_id=" + encodeURIComponent(timeState.projectId) + "&session=" + encodeURIComponent(s.session_id), text: "Replay" })
          ),
          el("div", { class: "row mt-4", style: { gap: "5px" } },
            badge(fmtNum(s.events) + " events", ""),
            s.checkpoints ? badge(s.checkpoints + " checkpoints", "good") : null,
            s.decisions ? badge(s.decisions + " decisions", "accent") : null,
            s.failures ? badge(s.failures + " failures", "warn") : null,
            badge("agents: " + ((s.agents || []).join(", ") || "none"), "")
          )
        )
      ));
    });

    var decisionsBox = el("div", { class: "stack", style: { maxHeight: "300px", overflowY: "auto" } });
    if (!decisions.length) decisionsBox.appendChild(el("div", { class: "muted small", text: "No decisions recorded." }));
    decisions.forEach(function (d) {
      decisionsBox.appendChild(el("div", { class: "ctx-item" },
        el("div", { class: "row-between" },
          el("div", { class: "title", text: d.title }),
          badge(d.status, FT.statusKind(d.status === "superseded" ? "superseded" : d.status))
        ),
        d.rationale ? el("div", { class: "reason mt-4", text: d.rationale }) : null,
        el("div", { class: "row mt-4" },
          el("span", { class: "muted tiny", text: fmtTime(d.updated_at || d.created_at) + (d.supersedes ? " · supersedes " + String(d.supersedes).slice(0, 8) : "") + (d.superseded_by ? " · superseded by " + String(d.superseded_by).slice(0, 8) : "") }),
          d.event_id ? FT.evidenceButton(d.event_id, { label: "evidence" }) : null
        )
      ));
    });

    var failuresBox = el("div", { class: "stack", style: { maxHeight: "280px", overflowY: "auto" } }, FT.loading());
    api("/api/memories" + qs({ project_id: timeState.projectId, memory_type: "failed_approach", limit: 20 })).then(function (res) {
      if (seq !== FT.state.renderSeq) return;
      clear(failuresBox);
      var items = res.items || [];
      if (!items.length) failuresBox.appendChild(el("div", { class: "muted small", text: "No failed approaches recorded." }));
      items.forEach(function (item) { failuresBox.appendChild(FT.memoryItem(item, function () { FT.openMemoryModal(item.id, function () { FT.renderRoute(); }); })); });
    }).catch(function () { clear(failuresBox); failuresBox.appendChild(el("div", { class: "muted small", text: "Could not load failures." })); });

    var compareControls = el("div", { class: "card mt-16" },
      el("div", { class: "card-title" }, "Compare two checkpoints", badge("read-only", "")),
      checkpoints.length < 2
        ? el("div", { class: "muted small", text: "At least two checkpoints are needed for a comparison." })
        : el("div", {"class": "toolbar" },
            el("label", { class: "field grow" }, "Checkpoint A (older or any)", cpSelectA),
            el("label", { class: "field grow" }, "Checkpoint B (newer or any)", cpSelectB),
            compareBtn
          )
    );

    output.appendChild(el("div", { class: "two-col mt-16" },
      el("div", {},
        el("div", { class: "card-title", text: "Checkpoints (newest first)" }),
        cpListBox,
        el("div", { class: "card-title mt-16", text: "Restore preview" }),
        previewBox
      ),
      el("div", {},
        el("div", { class: "card-title", text: "Session timeline" }),
        sessionList,
        el("div", { class: "card-title mt-16", text: "Decision history (including superseded)" }),
        decisionsBox
      )
    ));
    output.appendChild(compareControls);
    output.appendChild(compareBox);
    if (checkpoints.length >= 2) runCompare();
    output.appendChild(el("div", { class: "two-col mt-16" },
      el("div", {},
        el("div", { class: "card-title", text: "Previous failures" }),
        failuresBox
      ),
      el("div", {},
        el("div", { class: "hint", text: "Restore is append-only: it records a restore event and keeps all existing checkpoints. Rollback creates a new checkpoint that reverts the working set to the selected checkpoint. Both actions create a database backup first." })
      )
    ));
    if (checkpoints.length) loadPreview(checkpoints[0].id);
  }

  function renderCheckpointPreview(box, preview, seq) {
    clear(box);
    var cp = preview.checkpoint || {};
    box.appendChild(el("div", { class: "row-between" },
      el("strong", { style: { fontSize: "13.5px" }, text: cp.summary || "Checkpoint" }),
      preview.is_latest ? badge("latest checkpoint", "good") : badge("historical", "warn")
    ));
    box.appendChild(el("div", { class: "muted small", text: fmtTime(cp.created_at) + (cp.agent_id ? " · agent " + cp.agent_id : "") + (cp.session_id ? " · session " + cp.session_id : "") }));
    if (cp.plan) box.appendChild(el("div", { class: "hint mt-8", text: "Recorded plan: " + cp.plan }));
    box.appendChild(el("div", { class: "card-title mt-12", text: "Checkpoint state" }));
    box.appendChild(el("div", { class: "code-block", style: { maxHeight: "180px" }, text: JSON.stringify(preview.checkpoint_state || {}, null, 2) }));
    box.appendChild(el("div", { class: "card-title mt-12", text: "Checkpoint content" }));
    box.appendChild(el("div", { class: "code-block", style: { maxHeight: "150px" }, text: preview.checkpoint_content || "" }));
    var after = preview.records_after || {};
    box.appendChild(el("div", { class: "card-title mt-12", text: "Records added after this checkpoint (" + fmtNum(after.count) + ")" }));
    if (!(after.items || []).length) box.appendChild(el("div", { class: "muted small", text: "No records were added after this checkpoint." }));
    (after.items || []).slice(0, 8).forEach(function (item) {
      box.appendChild(el("div", { class: "brief-item" }, el("span", { class: "brief-bullet" }),
        el("div", { class: "brief-text" }, "[" + (item.memory_type || item.event_type) + "] " + (item.summary || item.id), " ", FT.evidenceButton(item.id, { label: "evidence" }))));
    });
    if ((after.items || []).length > 8) box.appendChild(el("div", { class: "muted tiny", text: "+" + (after.items.length - 8) + " more shown in stored records." }));
    box.appendChild(el("div", { class: "hint mt-12", text: preview.safety || "A backup is created before restore or rollback." }));
    var restoreBtn = el("button", { class: "btn", type: "button", text: "Restore (append log)", onclick: function () {
      if (!window.confirm("Restore this checkpoint? Fracktal will back up the database and append a restore record. Existing history is kept.")) return;
      restoreBtn.disabled = true;
      api("/api/checkpoints/" + encodeURIComponent(cp.id) + "/restore", { method: "POST", body: { mode: "restore" } }).then(function (res) {
        FT.toast("Checkpoint restored. Backup: " + (res.backup && res.backup.backup ? res.backup.backup.split(/[\\/]/).pop() : "created"), "ok");
        restoreBtn.disabled = false;
      }).catch(function (err) { FT.toast(err.message, "error"); restoreBtn.disabled = false; });
    }});
    var rollbackBtn = el("button", { class: "btn primary", type: "button", text: "Rollback (new checkpoint)", onclick: function () {
      if (!window.confirm("Create a new checkpoint that reverts the working set to this checkpoint? Fracktal will back up the database first. History is kept.")) return;
      rollbackBtn.disabled = true;
      api("/api/checkpoints/" + encodeURIComponent(cp.id) + "/restore", { method: "POST", body: { mode: "rollback" } }).then(function (res) {
        FT.toast("Rollback checkpoint created. Backup: " + (res.backup && res.backup.backup ? res.backup.backup.split(/[\\/]/).pop() : "created"), "ok");
        FT.renderRoute();
      }).catch(function (err) { FT.toast(err.message, "error"); rollbackBtn.disabled = false; });
    }});
    box.appendChild(el("div", { class: "row mt-12" }, restoreBtn, rollbackBtn));
  }

  function renderCompare(box, cmp) {
    clear(box);
    var a = cmp.a || {}, b = cmp.b || {};
    box.appendChild(el("div", { class: "card-title" }, "Checkpoint comparison", badge(cmp.changed_keys.length + " state key(s) changed", cmp.changed_keys.length ? "warn" : "good")));
    box.appendChild(el("div", { class: "grid cols-2" },
      el("div", { class: "ctx-item" },
        el("div", { class: "eyebrow", text: "A · " + fmtTime(a.created_at) }),
        el("div", { class: "title mt-4", text: a.summary || "Checkpoint A" }),
        el("div", { class: "reason", text: (a.plan || "No plan recorded") + " · agent " + (a.agent_id || "—") })
      ),
      el("div", { class: "ctx-item" },
        el("div", { class: "eyebrow", text: "B · " + fmtTime(b.created_at) }),
        el("div", { class: "title mt-4", text: b.summary || "Checkpoint B" }),
        el("div", { class: "reason", text: (b.plan || "No plan recorded") + " · agent " + (b.agent_id || "—") })
      )
    ));
    box.appendChild(el("div", { class: "card-title mt-16", text: "State changes" }));
    box.appendChild(renderStateDiff(cmp.state_diff));
    var rb = cmp.records_between || {};
    box.appendChild(el("div", { class: "card-title mt-16", text: "Records added between A and B (" + fmtNum(rb.count) + ")" }));
    box.appendChild(el("div", { class: "row mb-8" }, Object.keys(rb.by_type || {}).map(function (k) { return badge(k + ": " + rb.by_type[k], ""); })));
    if ((rb.items || []).length) {
      var list = el("div", { class: "stack" });
      (rb.items || []).slice(0, 20).forEach(function (item) {
        list.appendChild(el("div", { class: "ctx-item" },
          el("div", { class: "row-between" },
            el("div", { class: "title", text: "[" + (item.memory_type || item.event_type) + "] " + (item.summary || item.id) }),
            item.id ? FT.evidenceButton(item.id, { label: "evidence" }) : null
          ),
          el("div", { class: "reason", text: fmtTime(item.created_at) + (item.agent_id ? " · " + item.agent_id : "") })
        ));
      });
      box.appendChild(list);
    } else box.appendChild(el("div", { class: "muted small", text: "No stored records fall between these checkpoints." }));
    if ((cmp.decisions_changed || []).length) {
      box.appendChild(el("div", { class: "card-title mt-16", text: "Decisions changed" }));
      box.appendChild(el("div", { class: "stack" }, cmp.decisions_changed.map(function (d) {
        return el("div", { class: "ctx-item" }, el("div", { class: "title", text: "[" + d.status + "] " + d.title }), el("div", { class: "reason", text: d.rationale || "" }));
      })));
    }
    if ((cmp.checkpoints_between || []).length) {
      box.appendChild(el("div", { class: "card-title mt-16", text: "Checkpoints between A and B (" + cmp.checkpoints_between.length + ")" }));
      box.appendChild(el("div", { class: "row" }, cmp.checkpoints_between.map(function (cp) { return badge((cp.summary || cp.id.slice(0, 8)) + " · " + fmtTime(cp.created_at), "good"); })));
    }
    box.appendChild(el("div", { class: "hint mt-12", text: cmp.note || "Comparison is read-only." }));
  }
})();
