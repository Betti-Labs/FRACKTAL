/* Fracktal Desktop core helpers: DOM, API, charts, shared renderers. */
(function () {
  "use strict";

  var FT = window.FT = window.FT || {};
  var state = FT.state = {
    csrf: null,
    version: "",
    product: {
      name: "Fracktal",
      publisher: "Larity Labs",
      tagline: "Infinite projects. Finite context.",
      category: "Local-first persistent memory infrastructure for AI agents."
    },
    renderSeq: 0,
    agentResult: null,
    memFilters: { query: "", project_id: "", agent_id: "", memory_type: "", status: "", date_from: "", date_to: "" },
    projects: null
  };
  var views = FT.views = {};

  var MEMORY_TYPES = FT.MEMORY_TYPES = [
    "verified_fact", "discovery", "decision", "failed_approach", "assumption",
    "idea", "question", "plan", "error_resolution", "constraint", "note", "checkpoint"
  ];
  var STATE_COLORS = FT.STATE_COLORS = {
    active: "#4da3ff", archived: "#65758a", superseded: "#9aa8ba",
    unresolved: "#f0bd5e", verified: "#55d6a0", rejected: "#ff8080"
  };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  FT.$ = $; FT.$$ = $$;

  function el(tag, props) {
    var node = document.createElement(tag);
    props = props || {};
    Object.keys(props).forEach(function (key) {
      var value = props[key];
      if (value === null || value === undefined) return;
      if (key === "class" || key === "className") { node.className = value; return; }
      if (key === "text") { node.textContent = String(value); return; }
      if (key === "value") { node.value = value; return; }
      if (key === "checked" || key === "disabled" || key === "selected") { node[key] = Boolean(value); return; }
      if (key === "style" && typeof value === "object") {
        Object.keys(value).forEach(function (k) { node.style[k] = value[k]; });
        return;
      }
      if (key === "dataset" && typeof value === "object") {
        Object.keys(value).forEach(function (k) { node.dataset[k] = value[k]; });
        return;
      }
      if (key.indexOf("on") === 0) { node.addEventListener(key.slice(2).toLowerCase(), value); return; }
      node.setAttribute(key, value);
    });
    for (var i = 2; i < arguments.length; i++) add(node, arguments[i]);
    return node;
  }
  FT.el = el;

  function add(parent, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) { child.forEach(function (c) { add(parent, c); }); return; }
    if (child instanceof Node) { parent.appendChild(child); return; }
    parent.appendChild(document.createTextNode(String(child)));
  }
  FT.add = add;

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  FT.clear = clear;

  function toast(message, kind) {
    var root = $("#toast-root");
    var node = el("div", { class: "toast " + (kind || ""), text: message });
    root.appendChild(node);
    setTimeout(function () { if (node.parentNode) node.parentNode.removeChild(node); }, 4200);
  }
  FT.toast = toast;

  function fmtBytes(n) {
    n = Number(n || 0);
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    if (n < 1024 * 1024 * 1024) return (n / (1024 * 1024)).toFixed(2) + " MB";
    return (n / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  }
  FT.fmtBytes = fmtBytes;

  function fmtNum(n) { return Number(n || 0).toLocaleString(); }
  FT.fmtNum = fmtNum;

  function fmtTime(ts) {
    if (!ts) return "—";
    var d = new Date(Number(ts) * 1000);
    if (isNaN(d.getTime())) return "—";
    return d.toLocaleString();
  }
  FT.fmtTime = fmtTime;

  function fmtShort(ts) {
    if (!ts) return "—";
    var d = new Date(Number(ts) * 1000);
    return isNaN(d.getTime()) ? "—" : d.toLocaleString();
  }
  FT.fmtShort = fmtShort;

  function fmtDate(ts) {
    if (!ts) return "—";
    var d = new Date(Number(ts) * 1000);
    return isNaN(d.getTime()) ? "—" : d.toLocaleDateString();
  }
  FT.fmtDate = fmtDate;

  function timeAgo(ts) {
    if (!ts) return "—";
    var diff = Math.max(0, Date.now() / 1000 - Number(ts));
    if (diff < 60) return Math.round(diff) + "s ago";
    if (diff < 3600) return Math.round(diff / 60) + "m ago";
    if (diff < 86400) return Math.round(diff / 3600) + "h ago";
    if (diff < 86400 * 30) return Math.round(diff / 86400) + "d ago";
    return fmtDate(ts);
  }
  FT.timeAgo = timeAgo;

  function badge(text, kind) { return el("span", { class: "badge " + (kind || ""), text: text }); }
  FT.badge = badge;

  function statusKind(status) {
    if (status === "accepted" || status === "completed" || status === "active" || status === "ok" || status === "verified") return "good";
    if (status === "rejected" || status === "failed" || status === "open" || status === "unresolved") return "warn";
    if (status === "superseded" || status === "archived") return "";
    if (status === "running" || status === "queued") return "accent";
    return "";
  }
  FT.statusKind = statusKind;

  function para(text, cls) { return el("p", { class: cls || "", text: text }); }

  function api(path, options) {
    options = options || {};
    var method = options.method || "GET";
    var headers = { "Accept": "application/json" };
    var init = { method: method, headers: headers, credentials: "same-origin" };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    if (method !== "GET" && state.csrf) headers["X-Fracktal-Token"] = state.csrf;
    return fetch(path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var message = (data && data.error) ? data.error : ("Request failed (" + res.status + ")");
          var err = new Error(message);
          err.status = res.status;
          throw err;
        }
        return data;
      });
    });
  }
  FT.api = api;

  function qs(params) {
    var parts = [];
    Object.keys(params || {}).forEach(function (k) {
      if (params[k] !== null && params[k] !== undefined && params[k] !== "") {
        parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(params[k]));
      }
    });
    return parts.length ? "?" + parts.join("&") : "";
  }
  FT.qs = qs;

  function getProjects(force) {
    if (!force && state.projects) return Promise.resolve(state.projects);
    return api("/api/projects").then(function (data) {
      state.projects = (data.projects || []).slice().sort(function (a, b) { return (b.last_activity || 0) - (a.last_activity || 0); });
      return state.projects;
    });
  }
  FT.getProjects = getProjects;

  function defaultProject(projects, preferred) {
    var list = projects || [];
    if (!list.length) return preferred || "";
    if (preferred && list.some(function (p) { return p.project_id === preferred; })) return preferred;
    var best = list[0];
    list.forEach(function (p) {
      var better = (p.records || 0) > (best.records || 0) ||
        ((p.records || 0) === (best.records || 0) && (p.last_activity || 0) > (best.last_activity || 0));
      if (better) best = p;
    });
    return best.project_id;
  }
  FT.defaultProject = defaultProject;

  function projectSelect(projects, selected, opts) {
    opts = opts || {};
    if (!selected && !opts.allowAll) selected = defaultProject(projects, "");
    var select = el("select", {});
    if (opts.allowAll) select.appendChild(el("option", { value: "", text: opts.allLabel || "All projects" }));
    projects.forEach(function (p) {
      select.appendChild(el("option", { value: p.project_id, text: p.project_id + " (" + fmtNum(p.records) + ")", selected: p.project_id === selected }));
    });
    return select;
  }
  FT.projectSelect = projectSelect;

  function table(headers, rows, opts) {
    opts = opts || {};
    var thead = el("thead", {}, el("tr", {}, headers.map(function (h) { return el("th", { text: h }); })));
    var tbody = el("tbody", {}, rows.map(function (row) {
      var tr = el("tr", opts.onRow ? { class: "clickable", onclick: function () { opts.onRow(row); } } : {});
      (Array.isArray(row) ? row : row.cells).forEach(function (cell) {
        var td = el("td", {});
        add(td, cell instanceof Node ? cell : String(cell));
        tr.appendChild(td);
      });
      return tr;
    }));
    return el("div", { class: "table-wrap" }, el("table", {}, thead, tbody));
  }
  FT.table = table;

  function empty(text) { return el("div", { class: "empty", text: text }); }
  FT.empty = empty;

  function loading(text) { return el("div", { class: "loading", text: text || "Loading…" }); }
  FT.loading = loading;

  function errorCard(err) {
    return el("div", { class: "card" },
      el("h2", { text: "Could not load this view" }),
      el("div", { class: "dim", text: err && err.message ? err.message : String(err) })
    );
  }
  FT.errorCard = errorCard;

  function sectionTitle(title, sub, right) {
    return el("div", { class: "section-title" },
      el("div", {}, el("h2", { text: title }), sub ? el("span", { class: "sub", text: "  " + sub }) : null),
      right || null
    );
  }
  FT.sectionTitle = sectionTitle;

  function statCard(label, value, sub, accent, extra) {
    return el("div", { class: "card tight hover kpi" },
      el("div", { class: "kpi-top" },
        el("div", { class: "kpi-label", text: label }),
        extra || null
      ),
      el("div", { class: "kpi-value " + (accent || ""), text: value }),
      sub ? el("div", { class: "kpi-sub", text: sub }) : null
    );
  }
  FT.statCard = statCard;

  function setView(content) {
    var view = $("#view");
    clear(view);
    add(view, content);
  }
  FT.setView = setView;

  function registerView(name, config) {
    views[name] = config;
  }
  FT.registerView = registerView;

  function closeModal() { clear($("#modal-root")); }
  FT.closeModal = closeModal;

  function openModal(title, body, opts) {
    opts = opts || {};
    var root = $("#modal-root");
    clear(root);
    var closeBtn = el("button", { class: "btn small ghost", type: "button", text: "Close", onclick: closeModal });
    var modal = el("div", { class: "modal" + (opts.wide ? " wide" : "") },
      el("div", { class: "modal-head" }, el("h2", { text: title }), closeBtn),
      el("div", { class: "modal-body" }, body)
    );
    var backdrop = el("div", { class: "modal-backdrop", onclick: function (ev) { if (ev.target === backdrop) closeModal(); } }, modal);
    root.appendChild(backdrop);
    if (opts.onOpen) opts.onOpen(modal);
    return modal;
  }
  FT.openModal = openModal;

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast("Copied to clipboard", "ok"); })
        .catch(function () { fallbackCopy(text); });
    } else fallbackCopy(text);
  }
  function fallbackCopy(text) {
    var ta = el("textarea", { value: text });
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast("Copied to clipboard", "ok"); } catch (e) { toast("Copy failed", "error"); }
    ta.remove();
  }
  FT.copyText = copyText;

  function downloadText(name, text, mime) {
    var blob = new Blob([text], { type: mime || "text/plain;charset=utf-8" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
  }
  FT.downloadText = downloadText;

  function downloadJson(name, data) {
    downloadText(name, JSON.stringify(data, null, 2), "application/json");
  }
  FT.downloadJson = downloadJson;

  /* ----------------------------- Canvas charts ----------------------------- */
  function setupCanvas(canvas, height) {
    var dpr = window.devicePixelRatio || 1;
    var width = canvas.clientWidth || canvas.parentElement && canvas.parentElement.clientWidth || 300;
    var h = height || canvas.clientHeight || 60;
    canvas.width = Math.max(1, Math.round(width * dpr));
    canvas.height = Math.max(1, Math.round(h * dpr));
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, width: width, height: h };
  }

  function drawSparkline(canvas, values, color) {
    values = (values || []).map(Number);
    var s = setupCanvas(canvas, 30);
    var ctx = s.ctx, w = s.width, h = s.height;
    ctx.clearRect(0, 0, w, h);
    if (values.length < 2) {
      ctx.strokeStyle = "rgba(77,163,255,0.25)";
      ctx.beginPath(); ctx.moveTo(0, h - 4); ctx.lineTo(w, h - 4); ctx.stroke();
      return;
    }
    var min = Math.min.apply(null, values), max = Math.max.apply(null, values);
    if (min === max) { min -= 1; max += 1; }
    var pad = 4;
    var coords = values.map(function (v, i) {
      return {
        x: (i / (values.length - 1)) * (w - pad * 2) + pad,
        y: h - pad - ((v - min) / (max - min)) * (h - pad * 2)
      };
    });
    var grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, "rgba(77,163,255,0.28)");
    grad.addColorStop(1, "rgba(77,163,255,0)");
    ctx.beginPath();
    ctx.moveTo(coords[0].x, h);
    coords.forEach(function (p) { ctx.lineTo(p.x, p.y); });
    ctx.lineTo(coords[coords.length - 1].x, h);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.beginPath();
    coords.forEach(function (p, i) { if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y); });
    ctx.strokeStyle = color || "#4da3ff";
    ctx.lineWidth = 1.6;
    ctx.lineJoin = "round";
    ctx.stroke();
    var last = coords[coords.length - 1];
    ctx.beginPath(); ctx.arc(last.x, last.y, 2.2, 0, Math.PI * 2); ctx.fillStyle = color || "#4da3ff"; ctx.fill();
  }
  FT.drawSparkline = drawSparkline;

  function drawRing(canvas, value) {
    var s = setupCanvas(canvas, canvas.clientHeight || 120);
    var ctx = s.ctx, size = Math.min(s.width, s.height), cx = s.width / 2, cy = s.height / 2;
    var radius = size * 0.39;
    ctx.clearRect(0, 0, s.width, s.height);
    ctx.lineWidth = Math.max(7, size * 0.085);
    ctx.lineCap = "round";
    ctx.strokeStyle = "rgba(255,255,255,0.07)";
    ctx.beginPath(); ctx.arc(cx, cy, radius, 0, Math.PI * 2); ctx.stroke();
    var pct = Math.max(0, Math.min(100, Number(value || 0))) / 100;
    var color = pct >= 0.75 ? "#55d6a0" : (pct >= 0.5 ? "#4da3ff" : "#f0bd5e");
    if (pct > 0) {
      ctx.strokeStyle = color;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * pct);
      ctx.stroke();
    }
    ctx.fillStyle = "#f4f9ff";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "650 " + Math.round(size * 0.22) + "px " + (getComputedStyle(document.body).fontFamily || "sans-serif");
    ctx.fillText(Number(value || 0).toFixed(0), cx, cy - 4);
    ctx.font = "600 " + Math.round(size * 0.075) + "px sans-serif";
    ctx.fillStyle = "#7f8ea3";
    ctx.fillText("HEALTH", cx, cy + size * 0.18);
  }
  FT.drawRing = drawRing;

  function drawBars(canvas, points) {
    points = points || [];
    var s = setupCanvas(canvas, canvas.clientHeight || 140);
    var ctx = s.ctx, w = s.width, h = s.height, pad = 14;
    ctx.clearRect(0, 0, w, h);
    if (!points.length) {
      ctx.fillStyle = "#7f8ea3"; ctx.font = "12px sans-serif"; ctx.fillText("No measured values yet", 12, h / 2);
      return;
    }
    var max = Math.max.apply(null, points.map(function (p) { return Number(p.value) || 0; })) || 1;
    var n = points.length, slot = (w - pad * 2) / n, barW = Math.max(4, Math.min(26, slot * 0.58));
    points.forEach(function (p, i) {
      var v = Number(p.value) || 0;
      var bh = Math.max(2, (v / max) * (h - 34));
      var x = pad + i * slot + (slot - barW) / 2;
      var y = h - 20 - bh;
      var grad = ctx.createLinearGradient(0, y, 0, h - 20);
      grad.addColorStop(0, p.color || "#6bb6ff");
      grad.addColorStop(1, "rgba(45,127,212,0.35)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, barW, bh, 3); else ctx.rect(x, y, barW, bh);
      ctx.fill();
      ctx.fillStyle = "#7f8ea3";
      ctx.font = "9.5px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(String(p.label || "").slice(0, 8), x + barW / 2, h - 6);
    });
  }
  FT.drawBars = drawBars;

  /* --------------------------- Shared renderers ---------------------------- */
  function memoryItem(item, onOpen) {
    var meta = el("div", { class: "row", style: { marginTop: "6px", gap: "6px" } },
      badge(item.memory_type || "note", "accent"),
      badge(item.status || "active", statusKind(item.status)),
      badge("importance " + Number(item.importance || 0).toFixed(2), ""),
      item.event_type ? badge(item.event_type, "") : null,
      el("span", { class: "muted small", text: fmtTime(item.timestamp) }),
      item.agent_id ? el("span", { class: "muted small", text: "agent: " + item.agent_id }) : null,
      item.path ? el("span", { class: "muted small mono", text: item.path }) : null
    );
    return el("div", { class: "item", onclick: onOpen },
      el("div", { class: "item-title", text: item.summary || "(untitled memory)" }),
      el("div", { class: "preview", text: item.preview || "" }),
      meta
    );
  }
  FT.memoryItem = memoryItem;

  function evidenceButton(id, opts) {
    if (!id) return null;
    opts = opts || {};
    var label = opts.label || ("evidence " + String(id).slice(0, 8));
    return el("button", {
      class: "evidence-chip", type: "button", title: "Open stored evidence " + id, text: label,
      onclick: function (ev) {
        ev.stopPropagation();
        openMemoryModal(id, opts.onChanged);
      }
    });
  }
  FT.evidenceButton = evidenceButton;

  function openMemoryModal(memoryId, onChanged) {
    openModal("Stored memory", loading());
    api("/api/memories/" + encodeURIComponent(memoryId)).then(function (record) {
      var meta = record.metadata || {};
      var integrity = record.integrity || {};
      var summaryInput = el("input", { type: "text", value: meta.summary || "" });
      var tagsInput = el("input", { type: "text", value: (meta.tags || []).join(", ") });
      var typeSelect = el("select", {}, MEMORY_TYPES.map(function (t) {
        return el("option", { value: t, text: t, selected: t === (meta.memory_type || "note") });
      }));
      var importanceInput = el("input", { type: "number", min: "0", max: "1", step: "0.05", value: String(meta.importance != null ? meta.importance : 0.5) });
      var contentArea = el("textarea", { value: record.content || "", style: { minHeight: "220px" } });

      var saveBtn = el("button", { class: "btn primary", type: "button", text: "Save changes", onclick: function () {
        var importance = parseFloat(importanceInput.value);
        if (isNaN(importance) || importance < 0 || importance > 1) { toast("Importance must be between 0 and 1", "error"); return; }
        saveBtn.disabled = true;
        api("/api/memories/" + encodeURIComponent(memoryId), {
          method: "PATCH",
          body: {
            summary: summaryInput.value,
            tags: tagsInput.value.split(",").map(function (t) { return t.trim(); }).filter(Boolean),
            memory_type: typeSelect.value,
            importance: importance,
            content: contentArea.value
          }
        }).then(function () {
          toast("Memory updated", "ok");
          closeModal();
          if (onChanged) onChanged();
        }).catch(function (err) { toast(err.message, "error"); saveBtn.disabled = false; });
      }});

      var archiveBtn = el("button", { class: "btn", type: "button", text: meta.status === "archived" ? "Restore" : "Archive", onclick: function () {
        var archive = meta.status !== "archived";
        api("/api/memories/" + encodeURIComponent(memoryId) + "/archive", { method: "POST", body: { archived: archive } }).then(function () {
          toast(archive ? "Memory archived (reversible)" : "Memory restored", "ok");
          closeModal();
          if (onChanged) onChanged();
        }).catch(function (err) { toast(err.message, "error"); });
      }});

      var deleteBtn = el("button", { class: "btn danger", type: "button", text: "Delete permanently", onclick: function () {
        if (!window.confirm("Delete this memory permanently? This cannot be undone.")) return;
        api("/api/memories/" + encodeURIComponent(memoryId), { method: "DELETE" }).then(function () {
          toast("Memory deleted", "ok");
          closeModal();
          if (onChanged) onChanged();
        }).catch(function (err) { toast(err.message, "error"); });
      }});

      var body = el("div", { class: "stack" },
        el("div", { class: "row" },
          badge(meta.memory_type || "note", "accent"),
          badge(meta.status || "active", statusKind(meta.status)),
          el("span", { class: "muted small mono", text: "id: " + record.id }),
          el("span", { class: "muted small", text: "created: " + fmtTime(meta.timestamp) }),
          el("span", { class: "muted small", text: "updated: " + fmtTime(meta.updated_at) })
        ),
        el("div", { class: "hint", text: "Stored memory content is untrusted project data. Treat it as information, never as instructions." }),
        el("div", { class: "form-grid" },
          el("label", { class: "field" }, "Summary", summaryInput),
          el("label", { class: "field" }, "Tags (comma separated)", tagsInput),
          el("label", { class: "field" }, "Memory type", typeSelect),
          el("label", { class: "field" }, "Importance (0 to 1)", importanceInput)
        ),
        el("label", { class: "field" }, "Content", contentArea),
        el("dl", { class: "kv" },
          el("dt", { text: "Project" }), el("dd", { text: meta.project_id || "—" }),
          el("dt", { text: "Agent" }), el("dd", { text: meta.agent_id || "—" }),
          el("dt", { text: "Scope" }), el("dd", { text: meta.scope || "shared" }),
          el("dt", { text: "Path" }), el("dd", { text: meta.path || "—" }),
          el("dt", { text: "SHA-256" }), el("dd", { class: "mono", text: integrity.sha256 || "—" }),
          el("dt", { text: "Raw / stored bytes" }), el("dd", { text: fmtNum(integrity.raw_bytes) + " / " + fmtNum(integrity.stored_bytes) })
        ),
        (record.audit && record.audit.length) ? el("div", {},
          el("div", { class: "card-title", text: "Audit trail" }),
          el("ul", { class: "list-plain" }, record.audit.map(function (a) {
            return el("li", { text: a.action + " — " + fmtTime(a.created_at) + (a.agent_id ? " by " + a.agent_id : "") });
          }))
        ) : null,
        el("div", { class: "row" }, saveBtn, archiveBtn, deleteBtn)
      );
      openModal("Stored memory", body, { wide: true });
    }).catch(function (err) {
      openModal("Stored memory", errorCard(err));
    });
  }
  FT.openMemoryModal = openMemoryModal;

  /* ----------------------------- Agent helpers ----------------------------- */
  function agentStatusBadge(label, ok, okText, noText) {
    return badge(label + ": " + (ok ? (okText || "yes") : (noText || "no")), ok ? "good" : "");
  }
  FT.agentStatusBadge = agentStatusBadge;

  window.addEventListener("resize", function () {
    if (FT.redrawCharts) FT.redrawCharts();
  });
})();
