/* Fracktal Diagnostics and Performance Center view.
   All metrics shown here come from real local measurements. Nothing is fabricated. */
(function () {
  "use strict";
  var FT = window.FT;
  var el = FT.el, add = FT.add, clear = FT.clear, api = FT.api, state = FT.state;
  var fmtNum = FT.fmtNum, fmtBytes = FT.fmtBytes, fmtTime = FT.fmtTime, badge = FT.badge;

  (function ensureCss() {
    if (document.querySelector('link[href="/assets/diag.css"]')) return;
    var link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "/assets/diag.css";
    link.setAttribute("data-fracktal-diag", "1");
    document.head.appendChild(link);
  })();

  var pollTimer = null;
  var liveRun = null;
  var pollGeneration = 0;

  function stopPolling() {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    pollGeneration += 1;
  }

  function statusKind(status) {
    if (status === "complete") return "good";
    if (status === "failed") return "bad";
    if (status === "cancelled") return "warn";
    if (status === "running" || status === "queued") return "accent";
    return "";
  }

  function isActive(run) {
    return Boolean(run && (run.status === "queued" || run.status === "running"));
  }

  function hardwareCard(hw) {
    hw = hw || {};
    var disk = hw.disk || {};
    var memText = hw.memory_total_mb != null
      ? (hw.memory_total_mb + " MB total" + (hw.memory_available_mb != null ? " · " + hw.memory_available_mb + " MB available" : ""))
      : "not reported";
    var diskText = disk.total_bytes != null
      ? fmtBytes(disk.free_bytes) + " free of " + fmtBytes(disk.total_bytes)
      : "not reported";
    return el("div", { class: "card accent-edge" },
      el("div", { class: "card-title" }, "Hardware and runtime", badge("read from this machine", "good")),
      el("dl", { class: "kv diag-kv-compact" },
        el("dt", { text: "Operating system" }), el("dd", { text: (hw.os || "—") + " " + (hw.os_release || "") + " (" + (hw.machine || "—") + ")" }),
        el("dt", { text: "CPU" }), el("dd", { text: (hw.cpu_model || "not reported") + " · " + (hw.cpu_count != null ? hw.cpu_count : "—") + " logical core(s)" }),
        el("dt", { text: "Memory" }), el("dd", { text: memText }),
        el("dt", { text: "Disk" }), el("dd", { text: diskText + (disk.path ? " · " + disk.path : "") }),
        el("dt", { text: "Python" }), el("dd", { class: "mono small", text: hw.python_version || "—" }),
        el("dt", { text: "Process peak RSS" }), el("dd", { text: hw.process_rss_mb != null ? hw.process_rss_mb + " MB (desktop server process)" : "not reported" }),
        el("dt", { text: "Host" }), el("dd", { class: "mono small", text: hw.hostname || "—" })
      ),
      el("div", { class: "diag-section-note", text: "Process peak RSS includes the desktop server and any diagnostics run in this process. It is not the benchmark database memory alone." })
    );
  }

  function databaseCard(db) {
    db = db || {};
    var counts = db.row_counts || {};
    var settings = db.settings || {};
    var countRows = Object.keys(counts).map(function (key) {
      return [key, counts[key] != null ? fmtNum(counts[key]) : "—"];
    });
    return el("div", { class: "card" },
      el("div", { class: "card-title" },
        "Local database health",
        badge(db.integrity_ok ? "quick_check: " + (db.quick_check || "ok") : "quick_check: " + (db.quick_check || "failed"), db.integrity_ok ? "good" : "bad")
      ),
      el("dl", { class: "kv diag-kv-compact" },
        el("dt", { text: "Database path" }), el("dd", { class: "diag-code", text: db.path || "—" }),
        el("dt", { text: "Size" }), el("dd", { text: fmtBytes(db.total_bytes || 0) + " (WAL " + fmtBytes(db.wal_bytes || 0) + ")" }),
        el("dt", { text: "Schema version" }), el("dd", { text: db.schema_version != null ? String(db.schema_version) : "—" }),
        el("dt", { text: "Full-text index" }), el("dd", { text: db.fts_available ? ("available · " + (db.fts_rows != null ? fmtNum(db.fts_rows) + " rows" : "row count not reported")) : "not available" }),
        el("dt", { text: "Journal / pages" }), el("dd", { text: (settings.journal_mode || "—") + " · page size " + (settings.page_size || "—") + " · pages " + (settings.page_count != null ? fmtNum(settings.page_count) : "—") })
      ),
      el("div", { class: "diag-section-note", text: db.note || "" }),
      db.error ? el("div", { class: "hint danger mt-8", text: "Database check error: " + db.error }) : null,
      el("div", { class: "card-title mt-12", text: "Stored row counts" }),
      FT.table(["Table", "Rows"], countRows)
    );
  }

  function operationsCard(ops) {
    ops = ops || {};
    var jobs = ops.jobs || [];
    var table = jobs.length
      ? FT.table(["Kind", "Project", "Status", "Progress", "Message", "Created"], jobs.slice(0, 8).map(function (j) {
          return [
            j.kind || "—",
            j.project_id || "—",
            badge(j.status || "unknown", statusKind(j.status === "completed" ? "complete" : j.status)),
            Math.round((Number(j.progress) || 0) * 100) + "%",
            j.message || "",
            fmtTime(j.created_at)
          ];
        }))
      : FT.empty("No background maintenance jobs recorded yet.");
    return el("div", { class: "card" },
      el("div", { class: "card-title" }, "Background maintenance", badge((ops.active_count || 0) + " active", (ops.active_count || 0) ? "accent" : "")),
      table,
      ops.error ? el("div", { class: "hint warn mt-8", text: "Maintenance job query: " + ops.error }) : null,
      el("div", { class: "diag-section-note", text: "Background compaction and maintenance jobs are reported exactly as stored in the maintenance_jobs table. No job is started from this view except through the project pages." })
    );
  }

  function agentsCard(agents) {
    agents = agents || {};
    var list = agents.agents || [];
    var table = list.length
      ? FT.table(["Agent", "Configured", "Connection verified", "Active (7d)", "Limitation"], list.map(function (a) {
          return [
            el("strong", { text: a.label || a.id || "—" }),
            badge(a.configured ? "configured" : "not configured", a.configured ? "good" : ""),
            badge(a.verified ? "verified handshake" : "not verified", a.verified ? "good" : "warn"),
            badge(a.active ? "active" : "no recent activity", a.active ? "good" : ""),
            a.limitation || "—"
          ];
        }))
      : FT.empty("No agent client types reported.");
    return el("div", { class: "card" },
      el("div", { class: "card-title" }, "Agent connection health", badge((agents.connected_configs || 0) + " configured connection(s)", "")),
      table,
      el("div", { class: "diag-section-note", text: agents.note || "" })
    );
  }

  function installationChecks(data) {
    var checks = data.checks || [];
    if (!checks.length) return null;
    return el("div", { class: "card" },
      el("div", { class: "card-title" }, "Installation checks", badge("local environment", "accent")),
      FT.table(["Check", "Result", "Detail"], checks.slice(0, 16).map(function (c) {
        return [c.check, badge(c.ok ? "passed" : "failed", c.ok ? "good" : "bad"), c.detail || ""];
      }))
    );
  }

  function metricBars(metrics, accent) {
    metrics = (metrics || []).filter(function (m) { return m && m.median_ms != null; });
    if (!metrics.length) return FT.empty("No measured metrics yet.");
    var max = 1;
    metrics.forEach(function (m) { max = Math.max(max, Number(m.median_ms) || 0); });
    return el("div", { class: "diag-bar-list" }, metrics.map(function (m) {
      var value = Number(m.median_ms) || 0;
      var pct = Math.max(1.5, Math.min(100, (value / max) * 100));
      return el("div", { class: "diag-bar-row", title: (m.scope || m.label) },
        el("div", { class: "diag-bar-label", text: m.label || m.key }),
        el("div", { class: "diag-bar-track" }, el("div", { class: "diag-bar-fill", style: { width: pct + "%" } })),
        el("div", { class: "diag-bar-value", text: value + " ms" })
      );
    }));
  }

  function resultPanel(result) {
    if (!result) {
      return el("div", { class: "card" },
        el("div", { class: "card-title" }, "Latest benchmark result", badge("not yet measured", "warn")),
        FT.empty("No benchmark result yet. Run the Quick Test to measure this machine on an isolated database.")
      );
    }
    var metrics = result.metrics || [];
    var rows = metrics.map(function (m) {
      return [
        el("strong", { text: m.label || m.key }),
        m.median_ms != null ? m.median_ms + " ms" : "—",
        m.p95_ms != null ? m.p95_ms + " ms" : "—",
        m.p99_ms != null ? m.p99_ms + " ms" : "—",
        m.max_ms != null ? m.max_ms + " ms" : "—",
        m.samples != null ? fmtNum(m.samples) : "—",
        m.scope || "—"
      ];
    });
    var explanation = result.explanation || [];
    var storage = result.storage || {};
    var resources = result.resources || {};
    var atlas = result.atlas || {};
    var health = result.memory_health || {};
    return el("div", {},
      el("div", { class: "card accent-edge" },
        el("div", { class: "card-title" },
          "Latest benchmark result",
          el("div", { class: "diag-chip-row" },
            badge(result.label || result.preset || "run", "accent"),
            badge(result.records + " synthetic records", ""),
            badge(fmtBytes(storage.db_bytes || 0) + " isolated DB", ""),
            badge("peak RSS " + (resources.peak_rss_mb != null ? resources.peak_rss_mb + " MB" : "not reported"), ""),
            badge("CPU " + (resources.cpu_utilization_percent != null ? resources.cpu_utilization_percent + "%" : "not reported"), "")
          )
        ),
        el("div", { class: "diag-bar-list" }, (function () {
          var list = (result.metrics || []).filter(function (m) { return m && m.median_ms != null; });
          if (!list.length) return [FT.empty("No measured metrics yet.")];
          var max = 1;
          list.forEach(function (m) { max = Math.max(max, Number(m.median_ms) || 0); });
          return list.map(function (m) {
            var value = Number(m.median_ms) || 0;
            var pct = Math.max(1.5, Math.min(100, (value / max) * 100));
            return el("div", { class: "diag-bar-row", title: (m.scope || m.label) },
              el("div", { class: "diag-bar-label", text: m.label || m.key }),
              el("div", { class: "diag-bar-track" }, el("div", { class: "diag-bar-fill", style: { width: pct + "%" } })),
              el("div", { class: "diag-bar-value", text: value + " ms" })
            );
          });
        })()),
        el("div", { class: "muted tiny mt-8", text: "Bars show median latency per measured operation (linear scale). p95, p99 and max are in the table below." })
      ),
      el("div", { class: "card mt-16" },
        el("div", { class: "card-title" }, "Measured latency table", badge("wall-clock ms on this machine", "good")),
        FT.table(["Operation", "Median", "p95", "p99", "Max", "Samples", "What was measured"], rows),
        el("div", { class: "row mt-8" },
          badge("Atlas " + (atlas.nodes != null ? atlas.nodes : "—") + " nodes / " + (atlas.edges != null ? atlas.edges : "—") + " edges", ""),
          badge("health score " + (health.health_score != null ? health.health_score : "—"), ""),
          badge("duration " + (result.duration_ms != null ? Math.round(result.duration_ms) + " ms" : "—"), ""),
          badge("CPU time " + (resources.cpu_seconds != null ? resources.cpu_seconds + " s" : "—"), "")
        )
      ),
      el("div", { class: "card mt-16" },
        el("div", { class: "card-title" }, "How to read these results"),
        el("ul", { class: "diag-explanation" }, explanation.map(function (line) { return el("li", { text: line }); })),
        (result.notes || []).length ? el("ul", { class: "diag-explanation" }, result.notes.map(function (line) { return el("li", { text: line }); })) : null
      )
    );
  }

  function historyPanel(runs) {
    runs = runs || [];
    if (!runs.length) {
      return el("div", { class: "card" },
        el("div", { class: "card-title" }, "Performance history", badge("persisted in this database", "")),
        FT.empty("No benchmark history yet. Completed benchmark runs are saved locally.")
      );
    }
    var ordered = runs.slice().reverse();
    var values = ordered.map(function (r) { return Number(r.search_median_ms || 0); });
    var canvas = el("canvas", { class: "diag-history-chart", "aria-label": "Search median latency across recorded runs" });
    setTimeout(function () {
      if (canvas.isConnected && values.length) FT.drawSparkline(canvas, values, "#00FF66");
    }, 30);
    var table = FT.table(["When", "Preset", "Records", "Search median", "Standard context", "Peak RSS", "Duration", "Status"], runs.map(function (r) {
      return [
        fmtTime(r.created_at),
        r.preset,
        fmtNum(r.records || 0),
        r.search_median_ms != null ? r.search_median_ms + " ms" : "—",
        r.context_median_ms != null ? r.context_median_ms + " ms" : "—",
        r.peak_rss_mb != null ? r.peak_rss_mb + " MB" : "—",
        r.duration_ms != null ? Math.round(r.duration_ms) + " ms" : "—",
        badge(r.status || "complete", statusKind(r.status || "complete"))
      ];
    }));
    return el("div", { class: "card" },
      el("div", { class: "card-title" }, "Performance history", badge(runs.length + " recorded run(s)", "good")),
      el("div", { class: "muted tiny", text: "Search median latency over time (oldest to newest, measured values only):" }),
      canvas,
      el("div", { class: "mt-12" }, table),
      el("div", { class: "diag-section-note", text: "History is stored in the local diagnostic_runs table of this database. Different presets use different dataset sizes, so compare runs with the same preset." })
    );
  }

  function cachePanel(cache) {
    cache = cache || {};
    if (!cache.available) {
      return el("div", { class: "card" },
        el("div", { class: "card-title" }, "Retrieval cache", badge("not available", "")),
        el("div", { class: "muted small", text: cache.reason || "This build does not report retrieval cache statistics." })
      );
    }
    var rows = Object.keys(cache).filter(function (k) { return k !== "available" && k !== "note"; }).map(function (k) {
      var v = cache[k];
      return [k, typeof v === "number" ? fmtNum(v) : (v == null ? "—" : String(v))];
    });
    return el("div", { class: "card" },
      el("div", { class: "card-title" }, "Retrieval cache", badge("measured in this process", "good")),
      FT.table(["Statistic", "Value"], rows),
      cache.note ? el("div", { class: "diag-section-note", text: cache.note }) : null
    );
  }

  function drawView(seq, data) {
    var hw = data.hardware || {};
    var db = data.database || {};
    var ops = data.operations || {};
    var agents = data.agents || {};
    var cache = data.cache || {};
    var runs = data.history || [];
    var presets = data.presets || [];
    var latestResult = (runs.length && runs[0].result) ? runs[0].result : null;
    var dbTotal = db.total_bytes || 0;
    var lastDuration = runs.length ? runs[0].duration_ms : null;

    var runPanel = el("div", { class: "diag-run-panel", style: { display: "none" } });
    liveRun = liveRun || data.active_run || null;

    function paintRun() {
      clear(runPanel);
      var run = liveRun;
      if (!run) { runPanel.style.display = "none"; return; }
      runPanel.style.display = "block";
      var pct = Math.max(0, Math.min(100, Math.round((Number(run.progress) || 0) * 100)));
      var head = el("div", { class: "diag-run-head" },
        el("div", { class: "diag-run-title" },
          isActive(run) ? el("span", { class: "diag-heartbeat" }) : null,
          (run.label || run.preset || "Benchmark") + " · " + (run.id || "")
        ),
        el("div", { class: "row", style: { gap: "6px" } },
          badge(run.status || "unknown", statusKind(run.status)),
          isActive(run)
            ? el("button", { class: "btn small danger", type: "button", text: "Cancel run", onclick: function () {
                var id = run.id;
                api("/api/diagnostics/run/" + encodeURIComponent(id) + "/cancel", { method: "POST", body: {} })
                  .then(function (res) { liveRun = res; paintRun(); })
                  .catch(function (err) { FT.toast(err.message, "error"); });
              } })
            : null
        )
      );
      runPanel.appendChild(head);
      runPanel.appendChild(el("div", { class: "diag-progress", role: "progressbar", "aria-valuenow": String(pct), "aria-valuemin": "0", "aria-valuemax": "100" },
        el("div", { class: "diag-progress-fill", style: { width: pct + "%" } })
      ));
      var elapsed = run.started_at ? Math.max(0, Date.now() / 1000 - run.started_at) : 0;
      runPanel.appendChild(el("div", { class: "diag-run-stage", text: (run.stage || "Working") + " · " + pct + "% · " + elapsed.toFixed(1) + " s elapsed" }));
      if (run.error) runPanel.appendChild(el("div", { class: "hint danger mt-8", text: "Benchmark failed: " + run.error }));
      if (run.estimates && isActive(run)) {
        runPanel.appendChild(el("div", { class: "diag-section-note", text: (run.estimates.note || "") + " Estimated duration: " + (run.estimates.estimated_duration || "—") + "." }));
      }
    }

    function schedulePoll(seqAtStart) {
      var gen = ++pollGeneration;
      function poll() {
        if (gen !== pollGeneration) return;
        if (seqAtStart !== state.renderSeq) return;
        if (!liveRun || !liveRun.id) return;
        api("/api/diagnostics/run/" + encodeURIComponent(liveRun.id)).then(function (run) {
          if (gen !== pollGeneration || seqAtStart !== state.renderSeq) return;
          liveRun = run;
          paintRun();
          if (isActive(run)) {
            pollTimer = setTimeout(poll, 500);
          } else {
            pollTimer = null;
            if (run.status === "complete") FT.toast("Benchmark complete. Results saved to local history.", "ok");
            else if (run.status === "cancelled") FT.toast("Benchmark cancelled. The temporary database was removed.", "ok");
            else if (run.status === "failed") FT.toast("Benchmark failed: " + (run.error || "unknown error"), "error");
            var saved = liveRun;
            liveRun = null;
            setTimeout(function () {
              if (seqAtStart !== state.renderSeq) return;
              // Re-render from fresh server data; keep the final panel visible for a moment.
              FT.renderRoute();
            }, 450);
            void saved;
          }
        }).catch(function (err) {
          if (gen !== pollGeneration) return;
          stopPolling();
          liveRun = null;
          paintRun();
          FT.toast("Lost contact with benchmark run: " + err.message, "error");
        });
      }
      pollTimer = setTimeout(poll, 300);
    }

    function startPreset(preset) {
      if (preset.requires_confirmation) {
        var msg = "Start the Advanced Stress Test?\n\n" +
          "Records: " + preset.records + "\n" +
          "Estimated time: " + preset.estimated_duration + "\n" +
          "Estimated peak memory: " + preset.estimated_peak_rss_mb + " MB\n" +
          "Estimated disk: " + fmtBytes(preset.records * 2200 * 3) + " temporary\n\n" +
          "This runs on an isolated temporary database and does not modify project memory. Continue?";
        if (!window.confirm(msg)) return;
      }
      stopPolling();
      api("/api/diagnostics/run", { method: "POST", body: { preset: preset.preset, confirm: Boolean(preset.requires_confirmation) } })
        .then(function (res) {
          liveRun = res;
          paintRun();
          schedulePoll(seq);
        })
        .catch(function (err) {
          FT.toast(err.message, "error");
        });
    }

    function presetCard(p) {
      var btn = el("button", {
        class: "btn small " + (p.preset === "quick" ? "primary" : ""),
        type: "button",
        text: p.preset === "quick" ? "Run Quick Test" : ("Run " + (p.label || p.preset)),
        onclick: function () { startPreset(p); }
      });
      return el("div", { class: "card diag-preset" },
        el("div", { class: "diag-preset-head" },
          el("div", { class: "diag-preset-name", text: p.label || p.preset }),
          badge(p.requires_confirmation ? "confirmation required" : "safe preset", p.requires_confirmation ? "warn" : "good")
        ),
        el("div", { class: "diag-preset-desc", text: p.description || "" }),
        el("div", { class: "diag-preset-meta" },
          el("div", { class: "diag-meta-cell" }, el("div", { class: "diag-meta-label", text: "Synthetic records" }), el("div", { class: "diag-meta-value", text: fmtNum(p.records) })),
          el("div", { class: "diag-meta-cell" }, el("div", { class: "diag-meta-label", text: "Estimated duration" }), el("div", { class: "diag-meta-value", text: p.estimated_duration || "—" })),
          el("div", { class: "diag-meta-cell" }, el("div", { class: "diag-meta-label", text: "Estimated peak RSS" }), el("div", { class: "diag-meta-value", text: (p.estimated_peak_rss_mb || "—") + " MB" })),
          el("div", { class: "diag-meta-cell" }, el("div", { class: "diag-meta-label", text: "Estimated temp disk" }), el("div", { class: "diag-meta-value", text: fmtBytes((p.records || 0) * 2200) }))
        ),
        el("div", { class: "muted tiny", text: p.resource_note || "" }),
        el("div", { class: "row" }, btn)
      );
    }

    var exportBtn = el("button", { class: "btn small", type: "button", text: "Export diagnostic report (JSON)", onclick: function () {
      exportBtn.disabled = true;
      api("/api/diagnostics/report").then(function (report) {
        exportBtn.disabled = false;
        FT.downloadJson("fracktal-diagnostic-report.json", report);
        FT.toast("Diagnostic report exported (no memory content included)", "ok");
      }).catch(function (err) { exportBtn.disabled = false; FT.toast(err.message, "error"); });
    }});

    var lastRunBadge = lastDuration != null ? badge("last run " + Math.round(lastDuration) + " ms", "good") : badge("no runs yet", "");
    var healthBadge = badge(db.integrity_ok ? "integrity ok" : "integrity check failed", db.integrity_ok ? "good" : "bad");

    var view = el("div", {},
      el("div", { class: "hint", text: "Every number in this view is measured on this machine. Benchmark presets use an isolated temporary database and never modify project memory. Extreme workloads are never started automatically." }),
      el("div", { class: "grid cols-4 mt-16" },
        el("div", { class: "card tight hover kpi" },
          el("div", { class: "kpi-top" }, el("div", { class: "kpi-label", text: "Local database" }), el("span", {}, healthBadge)),
          el("div", { class: "kpi-value", text: fmtBytes(dbTotal) }),
          el("div", { class: "kpi-sub", text: fmtNum((db.row_counts || {}).events || 0) + " stored records · WAL " + fmtBytes(db.wal_bytes || 0) })
        ),
        FT.statCard("Process peak RSS", hw.process_rss_mb != null ? hw.process_rss_mb + " MB" : "—", "desktop server process", ""),
        FT.statCard("Available memory", hw.memory_available_mb != null ? hw.memory_available_mb + " MB" : "—", "of " + (hw.memory_total_mb != null ? hw.memory_total_mb + " MB" : "unknown") + " total", ""),
        FT.statCard("Benchmark runs", fmtNum(runs.length), lastDuration != null ? "last run " + Math.round(lastDuration) + " ms · " + runs[0].preset : "no completed runs yet", lastDuration != null ? "good" : "", lastRunBadge)
      ),
      FT.sectionTitle("System health", "hardware, database and local installation"),
      el("div", { class: "two-col" },
        el("div", { class: "stack" }, hardwareCard(hw), installationChecks(data)),
        el("div", { class: "stack" }, databaseCard(db))
      ),
      FT.sectionTitle("Operations and agents", "maintenance jobs and truthful connection status"),
      el("div", { class: "two-col" },
        operationsCard(ops),
        agentsCard(agents)
      ),
      FT.sectionTitle("Benchmarks", "safe presets on an isolated temporary database; explicit confirmation for heavy runs"),
      el("div", { class: "diag-chip-row" },
        badge("hard limit " + fmtNum((data.limits || {}).max_records || 0) + " records", ""),
        badge("isolated dir " + ((data.limits || {}).isolated_database_dir || "—"), ""),
        badge("cancel supported", "good"),
        badge("runs do not touch project memory", "good")
      ),
      el("div", { class: "grid cols-3 mt-12" }, presets.map(presetCard)),
      runPanel,
      el("div", { class: "mt-16" }, resultPanel(latestResult)),
      FT.sectionTitle("Performance history", "measured runs persisted in this database"),
      historyPanel(runs),
      el("div", { class: "grid cols-2 mt-16" },
        cachePanel(cache),
        el("div", { class: "card" },
          el("div", { class: "card-title" }, "Diagnostic report", badge("local JSON export", "accent")),
          el("div", { class: "muted small", text: "The report contains hardware, database health, agent connection status, maintenance jobs and benchmark history. It never includes stored memory content. No data leaves this machine." }),
          el("div", { class: "row mt-12" }, exportBtn),
          el("div", { class: "diag-section-note", text: "Generated " + fmtTime(data.generated_at) + " · Version " + ((data.desktop || {}).version || (state.version || "—")) })
        )
      )
    );
    FT.setView(view);
    paintRun();
    if (isActive(liveRun)) schedulePoll(seq);
  }

  FT.registerView("diag", {
    title: "Diagnostics & Performance",
    subtitle: "Database health, measured benchmarks, maintenance and agent connection status.",
    crumb: "FRACKTAL / OPERATIONS",
    render: function (seq) {
      stopPolling();
      if (!liveRun && state.diagRun && isActive(state.diagRun)) liveRun = state.diagRun;
      return api("/api/diagnostics").then(function (data) {
        if (seq !== state.renderSeq) return;
        if (!liveRun && data.active_run) liveRun = data.active_run;
        drawView(seq, data);
      }).catch(function (err) {
        if (seq === state.renderSeq) FT.setView(FT.errorCard(err));
      });
    }
  });

  FT.diagRedraw = function () {
    // Reserved for future resize-aware charts. History sparkline is redrawn on render.
  };
})();
