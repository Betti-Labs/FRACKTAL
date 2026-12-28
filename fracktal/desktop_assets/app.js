/* Fracktal Desktop - offline single-page UI. All data is rendered as text. */
(function () {
  "use strict";

  var state = {
    csrf: null,
    version: "",
    product: { name: "Fracktal", publisher: "Larity Labs", tagline: "Infinite projects. Finite context.", category: "Local-first persistent memory infrastructure for AI agents." },
    renderSeq: 0,
    agentResult: null,
    memFilters: { query: "", project_id: "", agent_id: "", memory_type: "", status: "", date_from: "", date_to: "" }
  };

  var VIEW_TITLES = {
    dashboard: "Dashboard",
    projects: "Projects",
    memories: "Memories",
    agents: "Agent connections",
    analytics: "Analytics",
    settings: "Settings"
  };

  var MEMORY_TYPES = [
    "verified_fact", "discovery", "decision", "failed_approach", "assumption",
    "idea", "question", "plan", "error_resolution", "constraint", "note", "checkpoint"
  ];

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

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
    for (var i = 2; i < arguments.length; i++) {
      add(node, arguments[i]);
    }
    return node;
  }

  function add(parent, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) { child.forEach(function (c) { add(parent, c); }); return; }
    if (child instanceof Node) { parent.appendChild(child); return; }
    parent.appendChild(document.createTextNode(String(child)));
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  function toast(message, kind) {
    var root = $("#toast-root");
    var node = el("div", { class: "toast " + (kind || ""), text: message });
    root.appendChild(node);
    setTimeout(function () {
      if (node.parentNode) node.parentNode.removeChild(node);
    }, 4200);
  }

  function fmtBytes(n) {
    n = Number(n || 0);
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    if (n < 1024 * 1024 * 1024) return (n / (1024 * 1024)).toFixed(2) + " MB";
    return (n / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  }

  function fmtNum(n) {
    n = Number(n || 0);
    return n.toLocaleString();
  }

  function fmtTime(ts) {
    if (!ts) return "—";
    var d = new Date(Number(ts) * 1000);
    if (isNaN(d.getTime())) return "—";
    return d.toLocaleString();
  }

  function fmtShort(ts) {
    if (!ts) return "—";
    var d = new Date(Number(ts) * 1000);
    return isNaN(d.getTime()) ? "—" : d.toLocaleDateString();
  }

  function badge(text, kind) {
    return el("span", { class: "badge " + (kind || ""), text: text });
  }

  function statusKind(status) {
    if (status === "accepted" || status === "completed" || status === "active" || status === "ok") return "good";
    if (status === "rejected" || status === "failed" || status === "open") return "warn";
    if (status === "superseded" || status === "archived") return "";
    if (status === "running" || status === "queued") return "accent";
    return "";
  }

  function api(path, options) {
    options = options || {};
    var method = options.method || "GET";
    var headers = { "Accept": "application/json" };
    var init = { method: method, headers: headers, credentials: "same-origin" };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    if (method !== "GET" && state.csrf) {
      headers["X-Fracktal-Token"] = state.csrf;
    }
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

  function setView(content) {
    var view = $("#view");
    clear(view);
    add(view, content);
  }

  function loading() { return el("div", { class: "loading", text: "Loading…" }); }

  function errorCard(err) {
    return el("div", { class: "card" },
      el("h2", { text: "Something went wrong" }),
      el("div", { class: "dim", text: err && err.message ? err.message : String(err) })
    );
  }

  function empty(text) { return el("div", { class: "empty", text: text }); }

  function statCard(label, value, sub, accent) {
    return el("div", { class: "card tight" },
      el("div", { class: "stat-label", text: label }),
      el("div", { class: "stat-value", style: accent ? { color: accent } : null, text: value }),
      sub ? el("div", { class: "stat-sub", text: sub }) : null
    );
  }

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

  function openModal(title, body, opts) {
    opts = opts || {};
    var root = $("#modal-root");
    clear(root);
    var closeBtn = el("button", { class: "btn small ghost", type: "button", text: "Close", onclick: closeModal });
    var modal = el("div", { class: "modal" },
      el("div", { class: "modal-head" },
        el("h2", { text: title }),
        closeBtn
      ),
      body
    );
    var backdrop = el("div", { class: "modal-backdrop", onclick: function (ev) { if (ev.target === backdrop) closeModal(); } }, modal);
    root.appendChild(backdrop);
    if (opts.onOpen) opts.onOpen(modal);
  }

  function closeModal() { clear($("#modal-root")); }

  /* ------------------------------------------------------------------ */
  /* Shared renderers                                                    */
  /* ------------------------------------------------------------------ */

  function memoryItem(item, onOpen) {
    var meta = el("div", { class: "row", style: { marginTop: "6px" } },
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

  /* ------------------------------------------------------------------ */
  /* Memory modal                                                        */
  /* ------------------------------------------------------------------ */

  function openMemoryModal(memoryId, onChanged) {
    openModal("Memory", loading());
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
          el("span", { class: "muted small", text: "id: " + record.id }),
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
          el("h3", { text: "Audit trail" }),
          el("ul", { class: "list-plain" }, record.audit.map(function (a) {
            return el("li", { text: a.action + " — " + fmtTime(a.created_at) + (a.agent_id ? " by " + a.agent_id : "") });
          }))
        ) : null,
        el("div", { class: "row" }, saveBtn, archiveBtn, deleteBtn)
      );
      openModal("Memory", body);
    }).catch(function (err) {
      openModal("Memory", errorCard(err));
    });
  }

  /* ------------------------------------------------------------------ */
  /* Dashboard                                                           */
  /* ------------------------------------------------------------------ */

  function renderDashboard(seq) {
    return api("/api/overview").then(function (data) {
      if (seq !== state.renderSeq) return;
      var health = data.health || {};
      var ctx = data.context_stats || {};
      var projects = data.projects || [];
      var cards = el("div", { class: "grid cols-4" },
        statCard("Active projects", fmtNum(projects.length), "isolated by project_id"),
        statCard("Connected agents", fmtNum((data.connected_agents || []).length), "configured in project directories"),
        statCard("Stored memories", fmtNum(data.total_memories), fmtNum(data.fractal_events) + " in fractal archives"),
        statCard("Physical storage", fmtBytes(data.db_bytes), "raw content " + fmtBytes(data.raw_bytes)),
        statCard("Compression ratio", Number(data.compression_ratio || 1).toFixed(2) + "×", "raw content ÷ stored bytes"),
        statCard("Memory health", health.health_score != null ? health.health_score + " / 100" : "—", "heuristic; review items below"),
        statCard("Context builds", fmtNum(ctx.total_builds || 0), "avg " + fmtNum(ctx.avg_tokens || 0) + " tokens/build"),
        statCard("Retrieval latency", (ctx.median_latency_ms || 0) + " ms", "p95 " + (ctx.p95_latency_ms || 0) + " ms (context build)")
      );

      var projectRows = projects.map(function (p) {
        return [
          el("strong", { text: p.project_id }),
          fmtNum(p.records), fmtNum(p.active), fmtNum(p.decisions), fmtNum(p.checkpoints),
          Number(p.compression_ratio || 1).toFixed(2) + "×",
          fmtTime(p.last_activity)
        ];
      });

      var agentList = (data.connected_agents || []).length
        ? el("ul", { class: "list-plain" }, data.connected_agents.map(function (a) {
            return el("li", {},
              el("div", { class: "row" },
                el("strong", { text: a.label }),
                badge(a.auto_session_start ? "auto start" : "manual start", a.auto_session_start ? "good" : "warn"),
                badge(a.auto_session_end ? "auto end" : "manual end", a.auto_session_end ? "good" : "warn")
              ),
              el("div", { class: "muted small", text: a.project_dir })
            );
          }))
        : empty("No agents configured yet. Open Agent connections to connect one.");

      var jobs = data.jobs || [];
      var jobList = jobs.length
        ? table(["Project", "Status", "Progress", "Message", "Created"], jobs.map(function (j) {
            return [j.project_id || "—", badge(j.status, statusKind(j.status)), Math.round((j.progress || 0) * 100) + "%", j.message || "", fmtTime(j.created_at)];
          }))
        : empty("No background maintenance jobs yet.");

      var activity = data.recent_activity || [];
      var activityList = activity.length
        ? table(["Action", "Project", "Target", "When"], activity.map(function (a) {
            return [a.action, a.project_id || "—", a.target_id ? String(a.target_id).slice(0, 12) : "—", fmtTime(a.created_at)];
          }))
        : empty("No activity recorded yet.");

      var healthNotes = el("div", { class: "stack" },
        el("div", { class: "row" },
          badge("exact duplicate groups: " + (health.duplicates ? health.duplicates.exact_group_count : 0), (health.duplicates && health.duplicates.exact_group_count) ? "warn" : "good"),
          badge("near duplicates: " + (health.duplicates ? health.duplicates.near_pair_count : 0), (health.duplicates && health.duplicates.near_pair_count) ? "warn" : "good"),
          badge("contradiction candidates: " + (health.contradiction_candidates || 0), (health.contradiction_candidates || 0) ? "warn" : "good"),
          badge("stale candidates: " + (health.stale_candidates || 0), (health.stale_candidates || 0) ? "warn" : "good")
        ),
        el("div", { class: "muted small", text: health.health_score_note || "" })
      );

      setView(el("div", {},
        cards,
        el("div", { class: "section-title", text: "Projects" }),
        projectRows.length
          ? table(["Project", "Records", "Active", "Decisions", "Checkpoints", "Compression", "Last activity"], projectRows, {
              onRow: function (row) { location.hash = "#/projects/" + encodeURIComponent(String(row[0].textContent)); }
            })
          : empty("No projects yet. Run `fracktal setup` or store a memory with a project_id."),
        el("div", { class: "two-col", style: { marginTop: "18px" } },
          el("div", {},
            el("div", { class: "section-title", text: "Connected agents" }),
            el("div", { class: "card" }, agentList),
            el("div", { class: "section-title", text: "Memory health" }),
            el("div", { class: "card" }, healthNotes)
          ),
          el("div", {},
            el("div", { class: "section-title", text: "Context retrieval" }),
            el("div", { class: "card" },
              el("dl", { class: "kv" },
                el("dt", { text: "Total builds" }), el("dd", { text: fmtNum(ctx.total_builds || 0) }),
                el("dt", { text: "Tokens generated" }), el("dd", { text: fmtNum(ctx.total_tokens || 0) + " (estimate)" }),
                el("dt", { text: "Average per build" }), el("dd", { text: fmtNum(ctx.avg_tokens || 0) }),
                el("dt", { text: "Median latency" }), el("dd", { text: (ctx.median_latency_ms || 0) + " ms" }),
                el("dt", { text: "p95 latency" }), el("dd", { text: (ctx.p95_latency_ms || 0) + " ms" }),
                el("dt", { text: "By builder" }), el("dd", { text: Object.keys(ctx.by_builder || {}).map(function (k) { return k + ": " + ctx.by_builder[k]; }).join(", ") || "—" })
              )
            )
          )
        ),
        el("div", { class: "section-title", text: "Background maintenance" }),
        el("div", { class: "card" }, jobList),
        el("div", { class: "section-title", text: "Recent activity" }),
        el("div", { class: "card" }, activityList)
      ));
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  /* ------------------------------------------------------------------ */
  /* Projects                                                            */
  /* ------------------------------------------------------------------ */

  function renderProjects(seq, projectId) {
    if (projectId) return renderProjectDetail(seq, projectId);
    return api("/api/projects").then(function (data) {
      if (seq !== state.renderSeq) return;
      var projects = data.projects || [];
      if (!projects.length) {
        setView(empty("No projects found. Run `fracktal setup` in a project directory to get started."));
        return;
      }
      setView(el("div", {},
        el("div", { class: "hint", text: "Each project is isolated by project_id. Click a project to inspect tasks, decisions, checkpoints and evidence." }),
        el("div", { class: "mt-16" }, table(
          ["Project", "Records", "Active", "Archived", "Decisions", "Checkpoints", "Raw / stored", "Last activity"],
          projects.map(function (p) {
            return [
              el("strong", { text: p.project_id }),
              fmtNum(p.records), fmtNum(p.active), fmtNum(p.archived), fmtNum(p.decisions), fmtNum(p.checkpoints),
              fmtBytes(p.raw_bytes) + " / " + fmtBytes(p.stored_bytes),
              fmtTime(p.last_activity)
            ];
          }),
          { onRow: function (row) { location.hash = "#/projects/" + encodeURIComponent(String(row[0].textContent)); } }
        ))
      ));
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  function renderProjectDetail(seq, projectId) {
    return api("/api/projects/" + encodeURIComponent(projectId)).then(function (p) {
      if (seq !== state.renderSeq) return;
      var compactBtn = el("button", { class: "btn primary", type: "button", text: "Start background compaction", onclick: function () {
        compactBtn.disabled = true;
        api("/api/jobs/compact", { method: "POST", body: { project_id: projectId } }).then(function (job) {
          toast("Compaction job queued: " + String(job.id).slice(0, 8), "ok");
          compactBtn.disabled = false;
        }).catch(function (err) { toast(err.message, "error"); compactBtn.disabled = false; });
      }});

      var decisions = p.decisions || [];
      var decisionList = decisions.length
        ? el("ul", { class: "list-plain" }, decisions.map(function (d) {
            return el("li", {},
              el("div", { class: "row" }, el("strong", { text: d.title }), badge(d.status, statusKind(d.status))),
              d.rationale ? el("div", { class: "dim small", text: d.rationale }) : null,
              el("div", { class: "muted small", text: fmtTime(d.created_at) })
            );
          }))
        : empty("No decisions recorded.");

      var checkpoints = p.checkpoints || [];
      var checkpointList = checkpoints.length
        ? el("ul", { class: "list-plain" }, checkpoints.map(function (c) {
            var restoreBtn = el("button", { class: "btn small", type: "button", text: "Restore", onclick: function (ev) {
              ev.stopPropagation();
              api("/api/checkpoints/" + encodeURIComponent(c.id) + "/restore", { method: "POST", body: { mode: "restore" } })
                .then(function () { toast("Checkpoint restored (logged in history)", "ok"); })
                .catch(function (err) { toast(err.message, "error"); });
            }});
            var rollbackBtn = el("button", { class: "btn small", type: "button", text: "Rollback", onclick: function (ev) {
              ev.stopPropagation();
              if (!window.confirm("Create a new checkpoint that reverts the working set to this checkpoint?")) return;
              api("/api/checkpoints/" + encodeURIComponent(c.id) + "/restore", { method: "POST", body: { mode: "rollback" } })
                .then(function () { toast("Rolled back with a new checkpoint (history kept)", "ok"); refreshCurrent(); })
                .catch(function (err) { toast(err.message, "error"); });
            }});
            return el("li", {},
              el("div", { class: "row-between" },
                el("div", {},
                  el("strong", { text: c.summary || "Checkpoint" }),
                  el("div", { class: "muted small", text: fmtTime(c.created_at) + " · " + c.id }),
                  c.plan ? el("div", { class: "dim small", text: "Plan: " + c.plan }) : null
                ),
                el("div", { class: "row" }, restoreBtn, rollbackBtn)
              )
            );
          }))
        : empty("No checkpoints saved yet.");

      function evidenceList(items) {
        if (!items || !items.length) return empty("None recorded.");
        return el("div", { class: "stack" }, items.map(function (item) {
          return memoryItem(item, function () { openMemoryModal(item.id, function () { refreshCurrent(); }); });
        }));
      }

      setView(el("div", {},
        el("div", { class: "row-between" },
          el("div", { class: "row" },
            el("a", { href: "#/projects", text: "← All projects" }),
            el("h2", { style: { margin: "0" }, text: projectId })
          ),
          el("div", { class: "row" },
            compactBtn,
            el("button", { class: "btn", type: "button", text: "Search evidence", onclick: function () {
              state.memFilters = { query: "", project_id: projectId, agent_id: "", memory_type: "", status: "", date_from: "", date_to: "" };
              location.hash = "#/memories";
              var hash = "#/memories?project_id=" + encodeURIComponent(projectId);
              if (location.hash === hash) renderRoute(); else location.hash = hash;
            }})
          )
        ),
        el("div", { class: "grid cols-4 mt-16" },
          statCard("Records", fmtNum(p.records), fmtNum(p.active) + " active · " + fmtNum(p.archived) + " archived"),
          statCard("Storage", fmtBytes(p.stored_bytes), "raw " + fmtBytes(p.raw_bytes) + " · " + Number(p.compression_ratio || 1).toFixed(2) + "×"),
          statCard("Decisions", fmtNum(p.decision_count), fmtNum(p.checkpoint_count) + (p.checkpoint_count === 1 ? " checkpoint" : " checkpoints")),
          statCard("Health", (p.health && p.health.health_score != null) ? p.health.health_score + " / 100" : "—", "heuristic review score")
        ),
        el("div", { class: "two-col mt-16" },
          el("div", {},
            el("div", { class: "section-title", text: "Architectural decisions" }),
            el("div", { class: "card" }, decisionList),
            el("div", { class: "section-title", text: "Checkpoints" }),
            el("div", { class: "card" }, checkpointList),
            el("div", { class: "section-title", text: "Recent evidence" }),
            evidenceList(p.recent_evidence)
          ),
          el("div", {},
            el("div", { class: "section-title", text: "Active tasks and questions" }),
            evidenceList(p.open_tasks),
            el("div", { class: "section-title", text: "Failed approaches" }),
            evidenceList(p.failed_approaches),
            el("div", { class: "section-title", text: "Constraints" }),
            evidenceList(p.constraints)
          )
        )
      ));
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  /* ------------------------------------------------------------------ */
  /* Memories                                                            */
  /* ------------------------------------------------------------------ */

  function renderMemories(seq, params) {
    ["query", "project_id", "agent_id", "memory_type", "status", "date_from", "date_to"].forEach(function (key) {
      if (params[key] !== undefined) state.memFilters[key] = params[key];
    });
    var filters = state.memFilters;
    var offset = parseInt(params.offset || "0", 10) || 0;
    var limit = 25;

    var projectSelect = el("select", {}, el("option", { value: "", text: "All projects" }));
    var typeSelect = el("select", {}, el("option", { value: "", text: "All types" }), MEMORY_TYPES.map(function (t) {
      return el("option", { value: t, text: t, selected: filters.memory_type === t });
    }));
    var statusSelect = el("select", {},
      el("option", { value: "", text: "Any status" }),
      el("option", { value: "active", text: "Active", selected: filters.status === "active" }),
      el("option", { value: "archived", text: "Archived", selected: filters.status === "archived" })
    );
    var queryInput = el("input", { type: "search", placeholder: "Search summaries and content…", value: filters.query });
    var agentInput = el("input", { type: "text", placeholder: "agent_id", value: filters.agent_id });
    var fromInput = el("input", { type: "date", value: filters.date_from });
    var toInput = el("input", { type: "date", value: filters.date_to });

    function applyFilters(nextOffset) {
      var next = {
        query: queryInput.value,
        project_id: projectSelect.value,
        agent_id: agentInput.value,
        memory_type: typeSelect.value,
        status: statusSelect.value,
        date_from: fromInput.value,
        date_to: toInput.value,
        offset: String(nextOffset || 0)
      };
      state.memFilters = {
        query: next.query, project_id: next.project_id, agent_id: next.agent_id,
        memory_type: next.memory_type, status: next.status, date_from: next.date_from, date_to: next.date_to
      };
      var parts = [];
      Object.keys(next).forEach(function (k) { if (next[k]) parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(next[k])); });
      var hash = "#/memories" + (parts.length ? "?" + parts.join("&") : "");
      if (location.hash === hash) renderRoute(); else location.hash = hash;
    }

    var exportBtn = el("button", { class: "btn", type: "button", text: "Export JSON", onclick: function () {
      var url = "/api/memories/export" + (projectSelect.value ? "?project_id=" + encodeURIComponent(projectSelect.value) : "");
      fetch(url, { credentials: "same-origin" }).then(function (res) {
        if (!res.ok) throw new Error("Export failed (" + res.status + ")");
        return res.blob();
      }).then(function (blob) {
        var link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = "fracktal-export-" + (projectSelect.value || "all") + ".json";
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
        toast("Export downloaded", "ok");
      }).catch(function (err) { toast(err.message, "error"); });
    }});

    var importBtn = el("button", { class: "btn", type: "button", text: "Import JSON", onclick: function () {
      var paste = el("textarea", { placeholder: "Paste a Fracktal export JSON payload…", style: { minHeight: "180px" } });
      var projectInput = el("input", { type: "text", placeholder: "Override target project_id (optional)" });
      var dedupe = el("input", { type: "checkbox", checked: true });
      var fileInput = el("input", { type: "file", accept: ".json,application/json" });
      fileInput.addEventListener("change", function () {
        var file = fileInput.files && fileInput.files[0];
        if (!file) return;
        var reader = new FileReader();
        reader.onload = function () { paste.value = String(reader.result || ""); };
        reader.readAsText(file);
      });
      var runBtn = el("button", { class: "btn primary", type: "button", text: "Import", onclick: function () {
        var payload;
        try { payload = JSON.parse(paste.value); } catch (e) { toast("Invalid JSON: " + e.message, "error"); return; }
        runBtn.disabled = true;
        api("/api/memories/import", {
          method: "POST",
          body: { payload: payload, project_id: projectInput.value.trim() || null, dedupe: dedupe.checked }
        }).then(function (res) {
          closeModal();
          toast("Imported " + res.imported + " records (" + res.duplicates_skipped + " duplicates skipped, " + res.rejected_count + " rejected)", "ok");
          refreshCurrent();
        }).catch(function (err) { toast(err.message, "error"); runBtn.disabled = false; });
      }});
      openModal("Import memories", el("div", { class: "stack" },
        el("div", { class: "hint", text: "Imported text is stored as untrusted data. Existing records with the same content are skipped when dedupe is on." }),
        el("label", { class: "field" }, "Upload export file", fileInput),
        el("label", { class: "field" }, "Or paste export JSON", paste),
        el("label", { class: "field" }, "Target project", projectInput),
        el("label", { class: "check-row" }, dedupe, "Skip duplicates"),
        el("div", { class: "row" }, runBtn)
      ));
    }});

    var filterBar = el("div", { class: "card tight" },
      el("div", { class: "filters" },
        el("label", { class: "field", style: { gridColumn: "span 2" } }, "Search", queryInput),
        el("label", { class: "field" }, "Project", projectSelect),
        el("label", { class: "field" }, "Type", typeSelect),
        el("label", { class: "field" }, "Status", statusSelect),
        el("label", { class: "field" }, "Agent", agentInput),
        el("label", { class: "field" }, "From / To", el("div", { class: "row", style: { gap: "6px", flexWrap: "nowrap" } }, fromInput, toInput)),
        el("div", { class: "row", style: { gridColumn: "1 / -1" } },
          el("button", { class: "btn primary", type: "button", text: "Search", onclick: function () { applyFilters(0); } }),
          el("button", { class: "btn ghost", type: "button", text: "Reset", onclick: function () {
            state.memFilters = { query: "", project_id: "", agent_id: "", memory_type: "", status: "", date_from: "", date_to: "" };
            location.hash = "#/memories";
            if (location.hash === "#/memories") renderRoute();
          }})
        )
      )
    );

    var results = el("div", { class: "stack mt-16" }, el("div", { class: "loading", text: "Loading memories…" }));
    setView(el("div", {},
      el("div", { class: "row-between mb-8" },
        el("div", { class: "dim small", text: "Full-text search and filters across stored memories." }),
        el("div", { class: "row" }, exportBtn, importBtn)
      ),
      filterBar,
      results
    ));

    var queryParts = [];
    Object.keys(filters).forEach(function (k) { if (filters[k]) queryParts.push(encodeURIComponent(k) + "=" + encodeURIComponent(filters[k])); });
    queryParts.push("limit=" + limit, "offset=" + offset);
    Promise.all([
      api("/api/memories?" + queryParts.join("&")),
      api("/api/projects")
    ]).then(function (all) {
      if (seq !== state.renderSeq) return;
      var data = all[0];
      var projects = (all[1].projects || []);
      projects.forEach(function (p) {
        projectSelect.appendChild(el("option", { value: p.project_id, text: p.project_id + " (" + p.records + ")", selected: filters.project_id === p.project_id }));
      });
      clear(results);
      var items = data.items || [];
      if (!items.length) {
        results.appendChild(empty("No memories match these filters."));
      } else {
        results.appendChild(el("div", { class: "muted small", text: "Showing " + items.length + " record(s) from offset " + offset + "." }));
        items.forEach(function (item) {
          results.appendChild(memoryItem(item, function () { openMemoryModal(item.id, function () { renderRoute(); }); }));
        });
      }
      var pager = el("div", { class: "row mt-8" },
        el("button", { class: "btn small", type: "button", text: "← Previous", disabled: offset <= 0, onclick: function () { applyFilters(Math.max(0, offset - limit)); } }),
        el("button", { class: "btn small", type: "button", text: "Next →", disabled: items.length < limit, onclick: function () { applyFilters(offset + limit); } })
      );
      results.appendChild(pager);
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  /* ------------------------------------------------------------------ */
  /* Agents                                                              */
  /* ------------------------------------------------------------------ */

  function renderAgents(seq) {
    return api("/api/agents").then(function (data) {
      if (seq !== state.renderSeq) return;
      var agents = data.agents || [];
      var projects = data.projects || [];
      var agentMap = {};
      agents.forEach(function (a) { agentMap[a.id] = a; });

      var agentSelect = el("select", {}, agents.map(function (a) { return el("option", { value: a.id, text: a.label + (a.auto_session_start ? "" : " (manual session hooks)") }); }));
      var defaultDir = projects.length ? projects[0].project_dir : "";
      var defaultProject = projects.length ? projects[0].project_id : "";
      var dirInput = el("input", { type: "text", value: defaultDir, placeholder: "C:\\path\\to\\project or /home/you/project" });
      var projectInput = el("input", { type: "text", value: defaultProject, placeholder: "Project id" });
      var hooksBox = el("input", { type: "checkbox", checked: true });
      var instructionsBox = el("input", { type: "checkbox", checked: true });
      var resultBox = el("div", { class: "stack", style: { marginTop: "12px" } });

      var limitationBox = el("div", { class: "hint mt-8", text: "" });
      function updateLimitation() {
        var spec = agentMap[agentSelect.value];
        if (!spec) return;
        var parts = [];
        parts.push("MCP config: " + spec.mcp_path + " · instructions: " + spec.instructions);
        parts.push(spec.hooks_path ? ("Lifecycle hooks: " + spec.hooks_path) : "Lifecycle hooks: not supported by this client.");
        if (spec.limitation) parts.push(spec.limitation);
        limitationBox.textContent = parts.join("  ");
      }
      agentSelect.addEventListener("change", updateLimitation);
      updateLimitation();

      var connectBtn = el("button", { class: "btn primary", type: "button", text: "Connect agent", onclick: function () {
        connectBtn.disabled = true;
        api("/api/agents/connect", {
          method: "POST",
          body: {
            agent: agentSelect.value,
            project_dir: dirInput.value.trim(),
            project_id: projectInput.value.trim() || null,
            hooks: hooksBox.checked,
            instructions: instructionsBox.checked
          }
        }).then(function (res) {
          toast("Agent configured. Restart the agent to load the MCP server.", "ok");
          state.agentResult = res;
          refreshCurrent();
        }).catch(function (err) { toast(err.message, "error"); connectBtn.disabled = false; });
      }});

      function agentSideResult(res) {
        clear(resultBox);
        resultBox.appendChild(el("div", { class: "card tight" },
          el("h3", { text: "Configuration written" }),
          el("dl", { class: "kv" },
            el("dt", { text: "Agent" }), el("dd", { text: res.label || res.agent }),
            el("dt", { text: "Project" }), el("dd", { text: res.project_id || "—" }),
            el("dt", { text: "Hooks" }), el("dd", { text: res.hooks ? ("configured (auto start: " + res.auto_session_start + ", auto end: " + res.auto_session_end + ")") : "not configured" }),
            el("dt", { text: "Files" }), el("dd", { class: "mono", text: (res.files || []).join("\n") }),
            el("dt", { text: "Backups" }), el("dd", { class: "mono", text: (res.backups || []).join("\n") || "none (no previous file)" }),
            el("dt", { text: "Limitation" }), el("dd", { text: res.limitation || "none" })
          )
        ));
      }

      var testBtn = el("button", { class: "btn", type: "button", text: "Test connection", onclick: function () {
        testBtn.disabled = true;
        testBtn.textContent = "Testing…";
        api("/api/agents/test", { method: "POST", body: {} }).then(function (res) {
          testBtn.disabled = false;
          testBtn.textContent = "Test connection";
          clear(resultBox);
          resultBox.appendChild(el("div", { class: "card tight" },
            el("h3", { text: res.connected ? "Connection test passed" : "Connection test failed" }),
            res.connected
              ? el("dl", { class: "kv" },
                  el("dt", { text: "Server" }), el("dd", { text: (res.server_name || "Fracktal") + " " + (res.server_version || "") }),
                  el("dt", { text: "Protocol" }), el("dd", { text: res.protocol_version || "—" }),
                  el("dt", { text: "Tools" }), el("dd", { text: res.tool_count + ": " + (res.tools || []).join(", ") }),
                  el("dt", { text: "Memories" }), el("dd", { text: fmtNum(res.memory_count) }),
                  el("dt", { text: "Latency" }), el("dd", { text: res.latency_ms + " ms" })
                )
              : el("div", { class: "dim", text: res.error || "Unknown error" })
          ));
        }).catch(function (err) {
          testBtn.disabled = false;
          testBtn.textContent = "Test connection";
          toast(err.message, "error");
        });
      }});

      if (state.agentResult) {
        agentSideResult(state.agentResult);
        state.agentResult = null;
      }

      var connected = data.connected || [];
      var connectedCard = connected.length
        ? table(["Agent", "Project", "Directory", "Auto start", "Auto end"], connected.map(function (c) {
            return [
              c.label,
              c.project_id || "—",
              el("span", { class: "mono small", text: c.project_dir }),
              badge(c.auto_session_start ? "yes" : "no", c.auto_session_start ? "good" : "warn"),
              badge(c.auto_session_end ? "yes" : "no", c.auto_session_end ? "good" : "warn")
            ];
          }))
        : empty("No agent configs found in configured project directories yet.");

      var matrix = table(["Client", "MCP config", "Session start", "Session end", "Notes"], agents.map(function (a) {
        return [
          el("strong", { text: a.label }),
          el("span", { class: "mono small", text: a.mcp_path || "manual" }),
          badge(a.auto_session_start ? "hook supported" : "manual only", a.auto_session_start ? "good" : "warn"),
          badge(a.auto_session_end ? "hook supported" : "manual only", a.auto_session_end ? "good" : "warn"),
          a.limitation || (a.auto_session_start ? "Hooks inject context at session start and save a recovery checkpoint at session end." : "MCP tools + instruction file; call session_start and session_end manually.")
        ];
      }));

      setView(el("div", {},
        el("div", { class: "hint", text: "Fracktal Desktop writes agent config with a backup and preserves unrelated settings. MCP alone does not give an agent automatic session hooks; the matrix shows what each client actually supports." }),
        el("div", { class: "section-title", text: "Connect a client" }),
        el("div", { class: "card" },
          el("div", { class: "form-grid" },
            el("label", { class: "field" }, "Client", agentSelect),
            el("label", { class: "field" }, "Project directory", dirInput),
            el("label", { class: "field" }, "Project id", projectInput),
            el("div", { class: "stack" },
              el("label", { class: "check-row" }, hooksBox, "Install session lifecycle hooks where supported"),
              el("label", { class: "check-row" }, instructionsBox, "Write agent instructions (CLAUDE.md / AGENTS.md / rules)")
            )
          ),
          limitationBox,
          el("div", { class: "row mt-16" }, connectBtn, testBtn),
          resultBox
        ),
        el("div", { class: "section-title", text: "Connected agents" }),
        el("div", { class: "card" }, connectedCard),
        el("div", { class: "section-title", text: "Compatibility matrix" }),
        el("div", { class: "card" }, matrix),
        el("div", { class: "section-title", text: "Troubleshooting" }),
        el("div", { class: "card" }, el("ul", { class: "list-plain" }, (data.troubleshooting || []).map(function (t) { return el("li", { text: t }); })))
      ));
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  /* ------------------------------------------------------------------ */
  /* Analytics                                                           */
  /* ------------------------------------------------------------------ */

  function renderAnalytics(seq) {
    return api("/api/analytics").then(function (a) {
      if (seq !== state.renderSeq) return;
      var ctx = a.context || {};
      var hist = a.history_comparison || {};
      var store = a.storage || {};
      var reuse = a.memory_reuse || {};
      var recovery = a.session_recovery || {};
      var actual = hist.actual_agent_token_usage || {};

      var growth = store.growth || [];
      var growthTable = growth.length
        ? table(["Date (UTC)", "Records", "Raw bytes"], growth.slice(-30).reverse().map(function (g) {
            return [g.date, fmtNum(g.records), fmtBytes(g.raw_bytes)];
          }))
        : empty("No storage growth data yet.");

      var builders = ctx.by_builder || {};
      var builderRows = Object.keys(builders).map(function (k) { return [k, fmtNum(builders[k])]; });

      setView(el("div", {},
        el("div", { class: "hint", text: "Only measured values are shown. Context token figures are estimates from Fracktal's token estimator, not measured end-to-end agent token savings." }),
        el("div", { class: "grid cols-4 mt-16" },
          statCard("Context builds", fmtNum(ctx.total_builds || 0), "recorded calls"),
          statCard("Context tokens generated", fmtNum(ctx.total_tokens || 0), "sum of recorded builds (estimate)"),
          statCard("Avg tokens per build", fmtNum(ctx.avg_tokens || 0), "selected context size (estimate)"),
          statCard("Retrieval latency", (ctx.median_latency_ms || 0) + " ms", "median · p95 " + (ctx.p95_latency_ms || 0) + " ms")
        ),
        el("div", { class: "section-title", text: "Context size: full history vs selected context" }),
        el("div", { class: "card" },
          el("dl", { class: "kv" },
            el("dt", { text: "Stored records" }), el("dd", { text: fmtNum(hist.full_history_records || 0) }),
            el("dt", { text: "Full-history estimate" }), el("dd", { text: fmtNum(hist.full_history_token_estimate || 0) + " tokens (all stored content, estimated)" }),
            el("dt", { text: "Selected context" }), el("dd", { text: fmtNum(hist.selected_context_tokens_measured || 0) + " tokens total across " + fmtNum(hist.context_builds || 0) + " builds (estimated per build)" }),
            el("dt", { text: "Per build average" }), el("dd", { text: fmtNum(hist.selected_tokens_per_build || 0) + " tokens (estimate)" }),
            el("dt", { text: "Actual agent token usage" }), el("dd", { text: actual.measured ? "measured" : ("not measured — " + (actual.reason || "no provider usage collected")) })
          ),
          el("div", { class: "hint mt-8", text: hist.note || "" }),
          builderRows.length ? el("div", { class: "mt-16" }, table(["Builder", "Calls"], builderRows)) : null
        ),
        el("div", { class: "two-col mt-16" },
          el("div", {},
            el("div", { class: "section-title", text: "Storage and compression" }),
            el("div", { class: "card" },
              el("dl", { class: "kv" },
                el("dt", { text: "Raw content" }), el("dd", { text: fmtBytes(store.raw_bytes) }),
                el("dt", { text: "Stored bytes" }), el("dd", { text: fmtBytes(store.stored_bytes) }),
                el("dt", { text: "Saved bytes" }), el("dd", { text: fmtBytes(store.saved_bytes) }),
                el("dt", { text: "Compression ratio" }), el("dd", { text: Number(store.compression_ratio || 1).toFixed(2) + "×" }),
                el("dt", { text: "Database size" }), el("dd", { text: fmtBytes(store.db_bytes) }),
                el("dt", { text: "Fractal archive bytes" }), el("dd", { text: fmtBytes(store.archive_bytes) + " (" + fmtNum(store.fractal_events) + " records)" })
              )
            ),
            el("div", { class: "section-title", text: "Memory reuse and session recovery" }),
            el("div", { class: "card" },
              el("dl", { class: "kv" },
                el("dt", { text: "Context builds" }), el("dd", { text: fmtNum(reuse.context_builds || 0) }),
                el("dt", { text: "Projects using context" }), el("dd", { text: fmtNum(reuse.unique_projects_using_context || 0) }),
                el("dt", { text: "session_start calls" }), el("dd", { text: fmtNum(recovery.session_start_calls || 0) }),
                el("dt", { text: "session_end calls" }), el("dd", { text: fmtNum(recovery.session_end_calls || 0) }),
                el("dt", { text: "Auto-saved hooks" }), el("dd", { text: fmtNum(recovery.auto_saved_hooks || 0) }),
                el("dt", { text: "Checkpoints available" }), el("dd", { text: fmtNum(recovery.checkpoints_available || 0) })
              )
            )
          ),
          el("div", {},
            el("div", { class: "section-title", text: "Background maintenance" }),
            el("div", { class: "card" },
              Object.keys(a.jobs || {}).length
                ? table(["Status", "Jobs"], Object.keys(a.jobs).map(function (k) { return [badge(k, statusKind(k)), fmtNum(a.jobs[k])]; }))
                : empty("No maintenance jobs recorded.")
            ),
            el("div", { class: "section-title", text: "Storage growth (last 30 days)" }),
            el("div", { class: "card" }, growthTable)
          )
        )
      ));
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  /* ------------------------------------------------------------------ */
  /* Settings                                                            */
  /* ------------------------------------------------------------------ */

  function renderSettings(seq) {
    return Promise.all([api("/api/settings"), api("/api/projects")]).then(function (all) {
      if (seq !== state.renderSeq) return;
      var data = all[0];
      var projects = (all[1].projects || []);
      var cfg = data.config || {};
      var storage = cfg.storage || {};
      var compression = cfg.compression || {};
      var retention = cfg.retention || {};
      var context = cfg.context || {};
      var perms = cfg.agent_permissions || {};

      function field(label, input) { return el("label", { class: "field" }, label, input); }

      var backupKeep = el("input", { type: "number", min: "1", max: "100", value: storage.backup_keep != null ? storage.backup_keep : 7 });
      var level = el("input", { type: "number", min: "1", max: "22", value: compression.level != null ? compression.level : 3 });
      var autoCompact = el("input", { type: "checkbox", checked: Boolean(compression.auto_compact) });
      var noiseDays = el("input", { type: "number", min: "0", value: retention.archive_noise_days != null ? retention.archive_noise_days : 90 });
      var lowDays = el("input", { type: "number", min: "0", value: retention.archive_low_importance_days != null ? retention.archive_low_importance_days : 180 });
      var minKeep = el("input", { type: "number", min: "0", max: "1", step: "0.05", value: retention.min_importance_keep != null ? retention.min_importance_keep : 0.35 });
      var staleDec = el("input", { type: "number", min: "0", value: retention.stale_decision_days != null ? retention.stale_decision_days : 90 });
      var staleQ = el("input", { type: "number", min: "0", value: retention.stale_question_days != null ? retention.stale_question_days : 30 });
      var tokenBudget = el("input", { type: "number", min: "100", max: "100000", value: context.token_budget != null ? context.token_budget : 1500 });
      var builder = el("select", {},
        el("option", { value: "fractal", text: "fractal context", selected: context.builder === "fractal" }),
        el("option", { value: "standard", text: "standard context", selected: context.builder !== "fractal" })
      );
      var allowedProjects = el("input", { type: "text", value: (perms.allowed_projects || ["*"]).join(", "), placeholder: "* or comma separated project ids" });
      var readOnly = el("input", { type: "checkbox", checked: Boolean(perms.read_only) });
      var allowDelete = el("input", { type: "checkbox", checked: Boolean(perms.allow_delete) });

      var saveBtn = el("button", { class: "btn primary", type: "button", text: "Save settings", onclick: function () {
        var patch = {
          storage: { backup_keep: parseInt(backupKeep.value, 10) || 7 },
          compression: { level: parseInt(level.value, 10) || 3, auto_compact: autoCompact.checked },
          retention: {
            archive_noise_days: parseFloat(noiseDays.value) || 0,
            archive_low_importance_days: parseFloat(lowDays.value) || 0,
            min_importance_keep: parseFloat(minKeep.value),
            stale_decision_days: parseFloat(staleDec.value) || 0,
            stale_question_days: parseFloat(staleQ.value) || 0
          },
          context: { token_budget: parseInt(tokenBudget.value, 10) || 1500, builder: builder.value },
          agent_permissions: {
            allowed_projects: allowedProjects.value.split(",").map(function (s) { return s.trim(); }).filter(Boolean),
            read_only: readOnly.checked,
            allow_delete: allowDelete.checked
          }
        };
        saveBtn.disabled = true;
        api("/api/settings", { method: "PUT", body: patch }).then(function () {
          toast("Settings saved", "ok");
          saveBtn.disabled = false;
          refreshCurrent();
        }).catch(function (err) { toast(err.message, "error"); saveBtn.disabled = false; });
      }});

      var backupResult = el("div", { class: "muted small" });
      var backupBtn = el("button", { class: "btn", type: "button", text: "Backup now", onclick: function () {
        backupBtn.disabled = true;
        api("/api/backup", { method: "POST", body: {} }).then(function (res) {
          backupResult.textContent = "Backup created: " + res.backup + " (" + fmtBytes(res.bytes) + ")";
          toast("Backup created", "ok");
          backupBtn.disabled = false;
        }).catch(function (err) { toast(err.message, "error"); backupBtn.disabled = false; });
      }});

      var retentionProject = el("select", {}, el("option", { value: "", text: "All projects" }), projects.map(function (p) {
        return el("option", { value: p.project_id, text: p.project_id });
      }));
      var retentionOut = el("div", { class: "code-block", style: { display: "none" } });
      function runRetention(dry) {
        api("/api/retention", { method: "POST", body: { project_id: retentionProject.value || null, dry_run: dry } }).then(function (res) {
          retentionOut.style.display = "block";
          retentionOut.textContent = dry
            ? "Dry run: " + res.candidate_count + " record(s) would be archived (no deletions)."
            : "Archived " + res.archived_count + " record(s) (reversible; no deletions).";
          toast(dry ? "Retention dry run complete" : "Retention applied (archived only)", "ok");
        }).catch(function (err) { toast(err.message, "error"); });
      }

      var diagOut = el("div", { class: "stack mt-8" });
      var diagBtn = el("button", { class: "btn", type: "button", text: "Run diagnostics", onclick: function () {
        diagBtn.disabled = true;
        api("/api/diagnostics").then(function (res) {
          diagBtn.disabled = false;
          clear(diagOut);
          diagOut.appendChild(table(["Check", "OK", "Detail"], (res.checks || []).map(function (c) {
            return [c.check, badge(c.ok ? "ok" : "failed", c.ok ? "good" : "bad"), c.detail];
          })));
        }).catch(function (err) { diagBtn.disabled = false; toast(err.message, "error"); });
      }});

      var backups = data.backups || [];
      var backupTable = backups.length
        ? table(["File", "Size", "Modified"], backups.map(function (b) { return [b.name, fmtBytes(b.bytes), fmtTime(b.modified)]; }))
        : empty("No backups yet. Use “Backup now” or configure backup_keep.");

      setView(el("div", {},
        (data.problems && data.problems.length) ? el("div", { class: "card", style: { borderColor: "rgba(255,116,116,.5)" } },
          el("h3", { text: "Configuration problems" }),
          el("ul", { class: "list-plain" }, data.problems.map(function (p) { return el("li", { text: p }); }))
        ) : null,
        el("div", { class: "two-col" },
          el("div", {},
            el("div", { class: "section-title", text: "Storage and backup" }),
            el("div", { class: "card" },
              el("dl", { class: "kv" },
                el("dt", { text: "Database" }), el("dd", { class: "mono", text: data.db_path }),
                el("dt", { text: "Backup directory" }), el("dd", { class: "mono", text: data.backup_dir }),
                el("dt", { text: "Config file" }), el("dd", { class: "mono", text: data.config_path })
              ),
              el("div", { class: "form-grid mt-16" }, field("Backups to keep", backupKeep)),
              el("div", { class: "row mt-8" }, backupBtn, backupResult)
            ),
            el("div", { class: "section-title", text: "Compression and contexts" }),
            el("div", { class: "card" },
              el("div", { class: "form-grid" },
                field("Fractal compression level (1–22)", level),
                el("label", { class: "check-row" }, autoCompact, "Enable automatic background compaction"),
                field("Default context token budget", tokenBudget),
                field("Default context builder", builder)
              ),
              el("div", { class: "hint mt-8", text: "Compaction runs in a separate process and never blocks normal writes. Skipped when the archive would not be smaller." })
            ),
            el("div", { class: "section-title", text: "Agent permissions and project isolation" }),
            el("div", { class: "card" },
              el("div", { class: "form-grid" },
                field("Allowed projects (* for all)", allowedProjects),
                el("div", { class: "stack" },
                  el("label", { class: "check-row" }, readOnly, "Read-only mode (block agent writes)"),
                  el("label", { class: "check-row" }, allowDelete, "Allow permanent deletion")
                )
              ),
              el("div", { class: "hint mt-8", text: "Records are isolated by project_id. Private memories are visible only to the agent that wrote them. Deletion is disabled by default and always audited." })
            )
          ),
          el("div", {},
            el("div", { class: "section-title", text: "Retention policy" }),
            el("div", { class: "card" },
              el("div", { class: "form-grid" },
                field("Archive noise after (days)", noiseDays),
                field("Archive low importance after (days)", lowDays),
                field("Minimum importance to keep", minKeep),
                field("Stale decision threshold (days)", staleDec),
                field("Open question threshold (days)", staleQ)
              ),
              el("div", { class: "hint mt-8", text: "Retention only archives records and never deletes project knowledge. Protected types (decisions, checkpoints, constraints, verified facts, failed approaches, plans, error resolutions) are kept active." }),
              el("div", { class: "row mt-8" },
                field("Project", retentionProject),
                el("button", { class: "btn", type: "button", text: "Dry run", onclick: function () { runRetention(true); } }),
                el("button", { class: "btn", type: "button", text: "Apply (archive only)", onclick: function () { if (window.confirm("Archive matching low-value/noise records? This is reversible.")) runRetention(false); } })
              ),
              retentionOut
            ),
            el("div", { class: "section-title", text: "Diagnostics" }),
            el("div", { class: "card" },
              el("div", { class: "row" }, diagBtn),
              diagOut
            ),
            el("div", { class: "section-title", text: "Backups" }),
            el("div", { class: "card" }, backupTable),
            el("div", { class: "section-title", text: "About" }),
            el("div", { class: "card", id: "about-card" },
              el("div", { class: "about-head" },
                el("img", { src: "/assets/logo.svg", alt: "Fracktal logo", class: "about-logo" }),
                el("div", {},
                  el("div", { class: "brand-name", text: "FRACKTAL" }),
                  el("div", { class: "muted small", text: state.product.tagline }),
                  el("div", { class: "brand-org", text: "A Larity Labs product" })
                )
              ),
              el("dl", { class: "kv" },
                el("dt", { text: "Product" }), el("dd", { text: "Fracktal" }),
                el("dt", { text: "Developer and publisher" }), el("dd", { text: state.product.publisher }),
                el("dt", { text: "Category" }), el("dd", { text: state.product.category }),
                el("dt", { text: "Desktop version" }), el("dd", { text: state.version || "unknown" }),
                el("dt", { text: "Package" }), el("dd", { text: "fracktal-mcp (technical and MCP integration name)" }),
                el("dt", { text: "Research foundation" }), el("dd", { text: "Recursive fractal information representation and efficient context retrieval" }),
                el("dt", { text: "Privacy" }), el("dd", { text: "Local only: no telemetry, no cloud account, no external network calls" }),
                el("dt", { text: "License" }), el("dd", { text: "MIT (repository license unchanged)" })
              )
            )
          )
        ),
        el("div", { class: "row mt-24" }, saveBtn)
      ));
    }).catch(function (err) { if (seq === state.renderSeq) setView(errorCard(err)); });
  }

  /* ------------------------------------------------------------------ */
  /* Router                                                              */
  /* ------------------------------------------------------------------ */

  function parseHash() {
    var hash = location.hash || "#/dashboard";
    if (hash.charAt(0) === "#") hash = hash.slice(1);
    if (hash.charAt(0) === "/") hash = hash.slice(1);
    var qIndex = hash.indexOf("?");
    var pathPart = qIndex >= 0 ? hash.slice(0, qIndex) : hash;
    var queryPart = qIndex >= 0 ? hash.slice(qIndex + 1) : "";
    var parts = pathPart.split("/").filter(Boolean);
    var params = {};
    queryPart.split("&").forEach(function (pair) {
      if (!pair) return;
      var kv = pair.split("=");
      params[decodeURIComponent(kv[0])] = decodeURIComponent((kv[1] || "").replace(/\+/g, " "));
    });
    return { view: parts[0] || "dashboard", id: parts[1] ? decodeURIComponent(parts[1]) : null, params: params };
  }

  function refreshCurrent() { renderRoute(); }

  function renderRoute() {
    var route = parseHash();
    if (!VIEW_TITLES[route.view]) route.view = "dashboard";
    var seq = ++state.renderSeq;
    $("#page-title").textContent = route.view === "projects" && route.id ? "Project: " + route.id : VIEW_TITLES[route.view];
    $$("#nav a").forEach(function (a) {
      a.classList.toggle("active", a.getAttribute("data-view") === route.view);
    });
    if (route.view === "dashboard") renderDashboard(seq);
    else if (route.view === "projects") renderProjects(seq, route.id);
    else if (route.view === "memories") renderMemories(seq, route.params);
    else if (route.view === "agents") renderAgents(seq);
    else if (route.view === "analytics") renderAnalytics(seq);
    else if (route.view === "settings") renderSettings(seq);
  }

  function showFatal(message) {
    setView(el("div", { class: "card" },
      el("h2", { text: "Cannot connect to Fracktal Desktop" }),
      el("div", { class: "dim", text: message }),
      el("div", { class: "hint mt-8", text: "Re-open the URL printed by `fracktal desktop` (it contains a fresh access token)." })
    ));
  }

  function boot() {
    $("#refresh-btn").addEventListener("click", refreshCurrent);
    window.addEventListener("hashchange", renderRoute);
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") closeModal(); });
    api("/api/session").then(function (session) {
      state.csrf = session.csrf_token;
      state.version = session.version || "";
      if (session.product) state.product = session.product;
      $("#version-label").textContent = "Fracktal Desktop v" + state.version;
      if (!location.hash) location.hash = "#/dashboard";
      renderRoute();
      api("/api/overview").then(function (data) {
        var pill = $("#db-pill");
        if (pill && data.db_path) pill.textContent = data.db_path;
      }).catch(function () {});
    }).catch(function (err) {
      showFatal(err && err.message ? err.message : "Authentication failed");
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
