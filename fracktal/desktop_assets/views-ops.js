/* Fracktal operations views: Command Center, Agent Command Center, Projects,
   Memories, Analytics, Settings and Continuity. */
(function () {
  "use strict";
  var FT = window.FT;
  var el = FT.el, add = FT.add, clear = FT.clear, api = FT.api, qs = FT.qs;
  var fmtNum = FT.fmtNum, fmtBytes = FT.fmtBytes, fmtTime = FT.fmtTime, badge = FT.badge;
  var $ = FT.$, $$ = FT.$$;
  var state = FT.state;

  /* ================================================================== */
  /* Command Center                                                      */
  /* ================================================================== */
  FT.registerView("dashboard", {
    title: "Command Center",
    subtitle: "Live overview of projects, agents, context retrieval and local storage.",
    crumb: "FRACKTAL / OVERVIEW",
    render: function (seq) {
      return api("/api/overview").then(function (data) {
        if (seq !== state.renderSeq) return;
        var health = data.health || {};
        var ctx = data.context_stats || {};
        var projects = data.projects || [];
        var agents = data.connected_agents || [];
        var healthScore = health.health_score;

        function quickBtn(label, href) { return el("a", { class: "btn", href: href, text: label }); }

        var hero = el("div", { class: "hero" },
          el("div", {},
            el("div", { class: "eyebrow", text: "Intelligence Command Center" }),
            el("h2", { text: "Everything your agents know, on one local surface." }),
            el("p", { text: (data.total_memories || 0) + " records across " + projects.length + " project(s), " + agents.length + " connected agent config(s), retrieved locally in " + (ctx.median_latency_ms || 0) + " ms median. No cloud account, no telemetry." })
          ),
          el("div", { class: "hero-actions" },
            quickBtn("Memory Atlas", "#/atlas"),
            quickBtn("Context Inspector", "#/context"),
            quickBtn("Project Briefing", "#/briefing"),
            el("a", { class: "btn primary", href: "#/agents", text: "Agent Center" })
          )
        );

        var ringCanvas = el("canvas", { style: { width: "150px", height: "150px", flex: "0 0 150px" } });
        var healthCard = el("div", { class: "card accent-edge" },
          el("div", { class: "card-title" }, "Memory health", badge(healthScore != null ? healthScore + " / 100" : "—", healthScore != null && healthScore >= 75 ? "good" : "warn")),
          el("div", { class: "ring-wrap" },
            ringCanvas,
            el("div", { class: "stack", style: { gap: "6px" } },
              el("div", { class: "row", style: { gap: "6px" } },
                badge("exact duplicates: " + ((health.duplicates && health.duplicates.exact_group_count) || 0), (health.duplicates && health.duplicates.exact_group_count) ? "warn" : "good"),
                badge("near duplicates: " + ((health.duplicates && health.duplicates.near_pair_count) || 0), (health.duplicates && health.duplicates.near_pair_count) ? "warn" : "good")
              ),
              el("div", { class: "row", style: { gap: "6px" } },
                badge("contradictions: " + (health.contradiction_candidates || 0), (health.contradiction_candidates || 0) ? "warn" : "good"),
                badge("stale: " + (health.stale_candidates || 0), (health.stale_candidates || 0) ? "warn" : "good")
              ),
              el("div", { class: "muted tiny", text: health.health_score_note || "Heuristic review score from stored records." })
            )
          )
        );
        setTimeout(function () { if (ringCanvas.isConnected) FT.drawRing(ringCanvas, healthScore || 0); }, 30);

        var ctxCard = el("div", { class: "card" },
          el("div", { class: "card-title" }, "Context retrieval", badge("measured on this machine", "good")),
          el("div", { class: "grid cols-2", style: { gap: "8px" } },
            el("div", { class: "metric" }, el("div", { class: "v", text: fmtNum(ctx.total_builds || 0) }), el("div", { class: "l", text: "context builds" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: fmtNum(ctx.avg_tokens || 0) }), el("div", { class: "l", text: "avg estimated tokens" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: (ctx.median_latency_ms || 0) + " ms" }), el("div", { class: "l", text: "median latency" })),
            el("div", { class: "metric" }, el("div", { class: "v", text: (ctx.p95_latency_ms || 0) + " ms" }), el("div", { class: "l", text: "p95 latency" }))
          ),
          el("div", { class: "muted tiny mt-8", text: "Token values are estimates from Fracktal's estimator, recorded per context build. Provider token usage is not collected." })
        );

        var agentList = agents.length
          ? el("div", { class: "stack" }, agents.map(function (a) {
              return el("div", { class: "row-between", style: { padding: "6px 0", borderBottom: "1px solid rgba(28,38,50,0.55)" } },
                el("div", {},
                  el("div", { style: { fontWeight: "600", fontSize: "12.8px" }, text: a.label }),
                  el("div", { class: "muted tiny mono", text: a.project_dir })
                ),
                el("div", { class: "row", style: { gap: "5px" } },
                  badge(a.auto_session_start ? "auto start" : "manual start", a.auto_session_start ? "good" : "warn"),
                  badge(a.auto_session_end ? "auto end" : "manual end", a.auto_session_end ? "good" : "warn")
                )
              );
            }))
          : FT.empty("No agents configured yet. Open Agent Center to connect one.");
        var agentsCard = el("div", { class: "card" },
          el("div", { class: "card-title" }, "Connected agent configs", el("a", { class: "tiny", href: "#/agents", text: "Open Agent Center →" })),
          agentList
        );

        var projectRows = projects.map(function (p) {
          return [
            el("strong", { text: p.project_id }),
            fmtNum(p.records), fmtNum(p.active), fmtNum(p.decisions), fmtNum(p.checkpoints),
            Number(p.compression_ratio || 1).toFixed(2) + "×",
            ftTimeShort(p.last_activity),
            el("button", { class: "btn tiny", type: "button", text: "Atlas", onclick: function (ev) { ev.stopPropagation(); location.hash = "#/atlas?project_id=" + encodeURIComponent(p.project_id); } })
          ];
        });
        function ftTimeShort(ts) { return ts ? FT.timeAgo(ts) : "—"; }

        var storageBarPct = data.raw_bytes ? Math.max(2, Math.min(100, Math.round((data.stored_bytes || 0) / data.raw_bytes * 100))) : 0;
        var storageCard = el("div", { class: "card tight" },
          el("div", { class: "card-title" }, "Local storage", badge(fmtBytes(data.db_bytes), "accent")),
          el("div", { class: "row-between small" },
            el("span", { class: "muted", text: "Stored physical bytes" }), el("span", { text: fmtBytes(data.stored_bytes) }),
            el("span", { class: "muted", text: "Raw content" }), el("span", { text: fmtBytes(data.raw_bytes) })
          ),
          el("div", { class: "bar-track mt-8" }, el("div", { class: "bar-fill", style: { width: storageBarPct + "%" } })),
          el("div", { class: "row mt-8" },
            badge("ratio " + Number(data.compression_ratio || 1).toFixed(2) + "×", "good"),
            badge(fmtNum(data.fractal_events || 0) + " fractal-coded", ""),
            badge(fmtBytes(data.archive_bytes || 0) + " archives", "")
          )
        );

        var jobs = data.jobs || [];
        var jobList = jobs.length
          ? FT.table(["Project", "Status", "Progress", "Message", "Created"], jobs.map(function (j) {
              return [j.project_id || "—", badge(j.status, FT.statusKind(j.status)), Math.round((j.progress || 0) * 100) + "%", j.message || "", fmtTime(j.created_at)];
            }))
          : FT.empty("No background maintenance jobs yet.");
        var activity = data.recent_activity || [];
        var activityList = activity.length
          ? FT.table(["Action", "Project", "Agent", "Target", "When"], activity.map(function (a) {
              return [a.action, a.project_id || "—", a.agent_id || "—", a.target_id ? String(a.target_id).slice(0, 12) : "—", fmtTime(a.created_at)];
            }))
          : FT.empty("No activity recorded yet.");

        FT.setView(el("div", {},
          hero,
          el("div", { class: "grid cols-4 mt-16" },
            FT.statCard("Stored memories", fmtNum(data.total_memories), fmtNum(projects.length) + " project(s) · " + fmtNum(data.fractal_events) + " in archives", "blue"),
            FT.statCard("Connected agents", fmtNum(agents.length), "configured in project directories", ""),
            FT.statCard("Physical storage", fmtBytes(data.db_bytes), "raw content " + fmtBytes(data.raw_bytes) + " · " + Number(data.compression_ratio || 1).toFixed(2) + "×", ""),
            FT.statCard("Retrieval latency", (ctx.median_latency_ms || 0) + " ms", "median context build · p95 " + (ctx.p95_latency_ms || 0) + " ms", "good")
          ),
          el("div", { class: "two-col mt-16" },
            el("div", { class: "stack" }, healthCard, ctxCard),
            el("div", { class: "stack" }, agentsCard, storageCard)
          ),
          FT.sectionTitle("Projects", "isolated by project_id"),
          projectRows.length
            ? FT.table(["Project", "Records", "Active", "Decisions", "Checkpoints", "Compression", "Last activity", ""], projectRows, {
                onRow: function (row) { location.hash = "#/projects/" + encodeURIComponent(String(row[0].textContent)); }
              })
            : FT.empty("No projects yet. Run `fracktal onboard` or store a memory with a project_id."),
          el("div", { class: "two-col mt-16" },
            el("div", {}, FT.sectionTitle("Background maintenance"), el("div", { class: "card" }, jobList)),
            el("div", {}, FT.sectionTitle("Recent activity"), el("div", { class: "card" }, activityList))
          )
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });

  /* ================================================================== */
  /* Agent Command Center                                                */
  /* ================================================================== */
  FT.registerView("agents", {
    title: "Agent Command Center",
    subtitle: "Configure, verify and monitor connected agents. Configured is not the same as verified or active.",
    crumb: "FRACKTAL / OPERATIONS",
    render: function (seq) {
      return api("/api/agents").then(function (data) {
        if (seq !== state.renderSeq) return;
        var agents = data.agents || [];
        var reports = agents.filter(function (a) { return a.status; });
        var connected = data.connected || [];
        var projects = data.projects || [];
        var agentMap = {};
        agents.forEach(function (a) { agentMap[a.id] = a; });
        var configuredCount = reports.filter(function (a) { return a.status.configured; }).length;
        var verifiedCount = reports.filter(function (a) { return a.status.verified; }).length;
        var activeCount = reports.filter(function (a) { return a.status.active; }).length;
        var reportedCount = reports.filter(function (a) { return a.status.reported_ever; }).length;

        var lastTest = data.last_connection_test;
        var testResultBox = el("div", { class: "stack mt-8" });
        var testBtn = el("button", { class: "btn", type: "button", text: "Run MCP connection test", onclick: function () {
          testBtn.disabled = true; testBtn.textContent = "Testing MCP handshake…";
          api("/api/agents/test", { method: "POST", body: {} }).then(function (res) {
            testBtn.disabled = false; testBtn.textContent = "Run MCP connection test";
            clear(testResultBox);
            testResultBox.appendChild(el("div", { class: "hint " + (res.connected ? "good" : "danger") },
              res.connected
                ? "Connection verified: " + (res.server_name || "Fracktal") + " " + (res.server_version || "") + " · " + res.tool_count + " MCP tools · " + fmtNum(res.memory_count) + " memories · " + res.latency_ms + " ms. Test time is recorded in the activity log."
                : "Connection test failed: " + (res.error || "unknown error")
            ));
            if (res.connected) {
              testResultBox.appendChild(el("div", { class: "row mt-8" }, (res.tools || []).slice(0, 12).map(function (t) { return badge(t, ""); }), (res.tools || []).length > 12 ? badge("+" + (res.tools.length - 12) + " more", "") : null));
            }
            data.last_connection_test = { connected: res.connected, tested_at: res.tested_at, error: res.error, tool_count: res.tool_count, latency_ms: res.latency_ms };
          }).catch(function (err) { testBtn.disabled = false; testBtn.textContent = "Run MCP connection test"; FT.toast(err.message, "error"); });
        }});

        // One-click configuration form (backs up existing settings first).
        var agentSelect = el("select", {}, agents.map(function (a) { return el("option", { value: a.id, text: a.label + (a.auto_session_start ? "" : " (manual session hooks)") }); }));
        var defaultDir = projects.length ? projects[0].project_dir : "";
        var defaultProject = FT.defaultProject(projects, state.lastProject || "");
        var dirInput = el("input", { type: "text", value: defaultDir, placeholder: "Project directory path" });
        var projectInput = el("input", { type: "text", value: defaultProject, placeholder: "Project id" });
        var hooksBox = el("input", { type: "checkbox", checked: true });
        var instructionsBox = el("input", { type: "checkbox", checked: true });
        var configResult = el("div", { class: "stack mt-8" });
        var limitationBox = el("div", { class: "hint mt-8" });
        function updateLimitation() {
          var spec = agentMap[agentSelect.value];
          if (!spec) return;
          var parts = ["MCP config: " + spec.mcp_path + " · instructions: " + spec.instructions];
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
              agent: agentSelect.value, project_dir: dirInput.value.trim(),
              project_id: projectInput.value.trim() || null, hooks: hooksBox.checked, instructions: instructionsBox.checked
            }
          }).then(function (res) {
            connectBtn.disabled = false;
            clear(configResult);
            configResult.appendChild(el("div", { class: "card tight" },
              el("div", { class: "card-title" }, "Configuration written", badge(res.project_id || "", "accent")),
              el("dl", { class: "kv" },
                el("dt", { text: "Agent" }), el("dd", { text: res.label || res.agent }),
                el("dt", { text: "Hooks" }), el("dd", { text: res.hooks ? ("configured (auto start: " + res.auto_session_start + ", auto end: " + res.auto_session_end + ")") : "not configured (manual session tools)" }),
                el("dt", { text: "Files" }), el("dd", { class: "mono", text: (res.files || []).join("  ") }),
                el("dt", { text: "Backups created" }), el("dd", { class: "mono", text: (res.backups || []).join("  ") || "none (no previous file)" }),
                el("dt", { text: "Limitation" }), el("dd", { text: res.limitation || "none" })
              )
            ));
            FT.toast("Agent configured with backup of existing settings. Restart the agent to load the MCP server.", "ok");
            setTimeout(function () { FT.renderRoute(); }, 900);
          }).catch(function (err) { connectBtn.disabled = false; FT.toast(err.message, "error"); });
        }});
        if (state.agentResult) {
          var res = state.agentResult; state.agentResult = null;
          configResult.appendChild(el("div", { class: "card tight" }, el("div", { class: "dim small", text: "Last configuration: " + (res.label || res.agent) + " · " + ((res.files || []).join(", ")) })));
        }

        function agentCard(a) {
          var st = a.status || {};
          var sa = a.session_activity || {};
          var ctxr = a.context_requests || {};
          var active = Boolean(st.active);
          var ops = a.recent_memory_operations || [];
          var card = el("div", { class: "agent-card " + (active ? "" : "inactive") },
            el("div", { class: "agent-head" },
              el("div", {},
                el("div", { class: "agent-name", text: a.label }),
                el("div", { class: "muted tiny", text: a.mcp_path || "manual MCP client" })
              ),
              el("div", { class: "row", style: { gap: "5px", flexWrap: "wrap", justifyContent: "flex-end" } },
                badge(st.configured ? "configured" : "not configured", st.configured ? "good" : ""),
                badge(st.verified ? "connection verified" : "connection not verified", st.verified ? "good" : "warn"),
                badge(st.active ? "active · 7d" : "no recent activity", st.active ? "good" : ""),
                a.detected ? badge("app detected", "accent") : null
              )
            ),
            el("div", { class: "muted small", text: st.configured
              ? (st.active ? "Reporting activity in the last 7 days." : (st.reported_ever ? "Has reported activity before, but not in the last 7 days." : "Configured in a project. No agent activity has been reported yet."))
              : "Not configured in any registered project directory." }),
            el("div", { class: "agent-metrics" },
              el("div", { class: "agent-metric" }, el("div", { class: "v", text: fmtNum(sa.memory_writes || 0) }), el("div", { class: "l", text: "memory writes" })),
              el("div", { class: "agent-metric" }, el("div", { class: "v", text: fmtNum(sa.sessions_reported || 0) }), el("div", { class: "l", text: "sessions" })),
              el("div", { class: "agent-metric" }, el("div", { class: "v", text: fmtNum(ctxr.count || 0) }), el("div", { class: "l", text: "context requests" }))
            ),
            el("dl", { class: "kv", style: { fontSize: "11.8px" } },
              el("dt", { text: "Assigned projects" }), el("dd", { text: (a.assigned_projects || []).join(", ") || "—" }),
              el("dt", { text: "Configured in" }), el("dd", { class: "mono", text: (a.configured_projects || []).map(function (c) { return c.project_dir; }).join("  ") || "—" }),
              el("dt", { text: "Last activity" }), el("dd", { text: sa.last_activity ? fmtTime(sa.last_activity) : "not reported" }),
              el("dt", { text: "Last checkpoint" }), el("dd", { text: a.last_checkpoint ? (a.last_checkpoint.summary + " · " + fmtTime(a.last_checkpoint.created_at)) : "none" }),
              el("dt", { text: "Agent-specific memory" }), el("dd", { text: fmtNum((a.agent_specific_memory || {}).private_records || 0) + " private record(s)" }),
              el("dt", { text: "Shared knowledge" }), el("dd", { text: fmtNum((a.shared_project_knowledge || {}).shared_records_in_store || 0) + " shared record(s) in assigned projects" }),
              el("dt", { text: "Context tokens" }), el("dd", { text: ctxr.count ? (fmtNum(ctxr.avg_tokens || 0) + " avg estimate · " + (ctxr.median_latency_ms != null ? ctxr.median_latency_ms + " ms median" : "no latency")) : "—" })
            )
          );
          if (a.limitation) card.appendChild(el("div", { class: "hint mt-8", text: a.limitation }));
          if ((a.connection_errors || []).length) {
            card.appendChild(el("div", { class: "hint danger mt-8" },
              "Reported errors / failed connection tests: " + a.connection_errors.slice(0, 3).map(function (e) { return (e.kind === "connection_test" ? "connection test" : "reported") + " — " + (e.summary || e.kind); }).join(" · ")
            ));
          }
          if (ops.length) {
            card.appendChild(el("div", { class: "card-title mt-12", text: "Recent memory operations (" + ops.length + ")" }));
            var opList = el("div", { class: "stack" });
            ops.slice(0, 5).forEach(function (op) {
              opList.appendChild(el("div", { class: "row-between", style: { fontSize: "11.8px", padding: "3px 0" } },
                el("button", { class: "link-btn", type: "button", text: "[" + (op.memory_type || op.event_type) + "] " + String(op.summary || op.id).slice(0, 64), onclick: function () { FT.openMemoryModal(op.id, function () { FT.renderRoute(); }); } }),
                el("span", { class: "muted tiny", text: FT.timeAgo(op.created_at) })
              ));
            });
            card.appendChild(opList);
          }
          return card;
        }

        var matrix = FT.table(["Client", "MCP config", "Session start", "Session end", "Notes"], agents.map(function (a) {
          return [
            el("strong", { text: a.label }),
            el("span", { class: "mono small", text: a.mcp_path || "manual" }),
            badge(a.auto_session_start ? "hook supported" : "manual only", a.auto_session_start ? "good" : "warn"),
            badge(a.auto_session_end ? "hook supported" : "manual only", a.auto_session_end ? "good" : "warn"),
            a.limitation || (a.auto_session_start ? "Hooks inject context at session start and save a recovery checkpoint at session end." : "MCP tools + instruction file; call session_start and session_end manually.")
          ];
        }));

        FT.setView(el("div", {},
          el("div", { class: "hint", text: "Configured means an agent config file contains Fracktal. Verified means the last MCP stdio handshake passed. Active means the agent reported activity in the last 7 days. Fracktal does not invent activity it did not receive." }),
          el("div", { class: "grid cols-4 mt-16" },
            FT.statCard("Configured agents", fmtNum(configuredCount), fmtNum(connected.length) + " project connection(s)", ""),
            FT.statCard("Verified connection", verifiedCount ? "Yes" : "Not yet", lastTest ? ("last test " + FT.timeAgo(lastTest.tested_at) + (lastTest.connected ? " · passed" : " · failed")) : "run the MCP connection test", verifiedCount ? "good" : "warn"),
            FT.statCard("Agents reporting activity", fmtNum(activeCount), "reported activity in last 7 days", activeCount ? "good" : ""),
            FT.statCard("Agents with reported history", fmtNum(reportedCount), fmtNum(agents.length) + " client types supported", "")
          ),
          el("div", { class: "two-col mt-16" },
            el("div", { class: "card accent-edge" },
              el("div", { class: "card-title" }, "Connection diagnostics", badge("real MCP stdio handshake", "accent")),
              el("div", { class: "row" }, testBtn),
              el("div", { class: "muted small mt-8", text: lastTest ? ("Last recorded test: " + fmtTime(lastTest.tested_at) + " · " + (lastTest.connected ? "connected, " + (lastTest.tool_count || 0) + " tools, " + (lastTest.latency_ms || 0) + " ms" : "failed: " + (lastTest.error || "unknown error"))) : "No connection test recorded yet." }),
              testResultBox
            ),
            el("div", { class: "card" },
              el("div", { class: "card-title" }, "One-click agent setup", badge("backs up existing config", "good")),
              el("div", { class: "form-grid" },
                el("label", { class: "field" }, "Client", agentSelect),
                el("label", { class: "field" }, "Project directory", dirInput),
                el("label", { class: "field" }, "Project id", projectInput),
                el("div", { class: "stack" },
                  el("label", { class: "check-row" }, hooksBox, "Install session hooks where supported"),
                  el("label", { class: "check-row" }, instructionsBox, "Write agent instructions")
                )
              ),
              limitationBox,
              el("div", { class: "row mt-12" }, connectBtn),
              configResult
            )
          ),
          FT.sectionTitle("Agents", "configured, verified and reported activity"),
          reports.length ? el("div", { class: "grid cols-3" }, reports.map(agentCard)) : FT.empty("No agent client types found."),
          FT.sectionTitle("Compatibility matrix", "what each client actually supports"),
          el("div", { class: "card" }, matrix),
          FT.sectionTitle("Troubleshooting"),
          el("div", { class: "card" }, el("ul", { class: "list-plain" }, (data.troubleshooting || []).map(function (t) { return el("li", { text: t }); })))
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });

  /* ================================================================== */
  /* Projects                                                            */
  /* ================================================================== */
  FT.registerView("projects", {
    title: "Projects",
    subtitle: "Isolated persistent memory per project with decisions, checkpoints and evidence.",
    crumb: "FRACKTAL / OPERATIONS",
    render: function (seq, ctx) {
      if (ctx.id) return renderProjectDetail(seq, ctx.id);
      return api("/api/projects").then(function (data) {
        if (seq !== state.renderSeq) return;
        var projects = data.projects || [];
        if (!projects.length) { FT.setView(FT.empty("No projects found. Run `fracktal onboard` in a project directory to get started.")); return; }
        FT.setView(el("div", {},
          el("div", { class: "hint", text: "Each project is isolated by project_id. Open a project to inspect tasks, decisions, checkpoints and evidence. Use the Memory Atlas for a visual map." }),
          el("div", { class: "mt-16" }, FT.table(
            ["Project", "Records", "Active", "Archived", "Decisions", "Checkpoints", "Raw / stored", "Last activity"],
            projects.map(function (p) {
              return [
                el("strong", { text: p.project_id }), fmtNum(p.records), fmtNum(p.active), fmtNum(p.archived), fmtNum(p.decisions), fmtNum(p.checkpoints),
                fmtBytes(p.raw_bytes) + " / " + fmtBytes(p.stored_bytes), FT.timeAgo(p.last_activity)
              ];
            }),
            { onRow: function (row) { location.hash = "#/projects/" + encodeURIComponent(String(row[0].textContent)); } }
          ))
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });

  function renderProjectDetail(seq, projectId) {
    return api("/api/projects/" + encodeURIComponent(projectId)).then(function (p) {
      if (seq !== state.renderSeq) return;
      var compactBtn = el("button", { class: "btn primary", type: "button", text: "Start background compaction", onclick: function () {
        compactBtn.disabled = true;
        api("/api/jobs/compact", { method: "POST", body: { project_id: projectId } }).then(function (job) {
          FT.toast("Compaction job queued: " + String(job.id).slice(0, 8), "ok"); compactBtn.disabled = false;
        }).catch(function (err) { FT.toast(err.message, "error"); compactBtn.disabled = false; });
      }});
      function evidenceList(items) {
        if (!items || !items.length) return FT.empty("None recorded.");
        return el("div", { class: "stack" }, items.map(function (item) {
          return FT.memoryItem(item, function () { FT.openMemoryModal(item.id, function () { FT.renderRoute(); }); });
        }));
      }
      var decisions = p.decisions || [];
      var decisionList = decisions.length
        ? el("ul", { class: "list-plain" }, decisions.map(function (d) {
            return el("li", {},
              el("div", { class: "row" }, el("strong", { text: d.title }), badge(d.status, d.status === "superseded" ? "superseded" : FT.statusKind(d.status)), d.event_id ? FT.evidenceButton(d.event_id, { label: "evidence" }) : null, d.supersedes ? badge("supersedes " + String(d.supersedes).slice(0, 8), "") : null),
              d.rationale ? el("div", { class: "dim small", text: d.rationale }) : null,
              el("div", { class: "muted small", text: fmtTime(d.created_at) })
            );
          }))
        : FT.empty("No decisions recorded.");
      var checkpoints = p.checkpoints || [];
      var checkpointList = checkpoints.length
        ? el("ul", { class: "list-plain" }, checkpoints.map(function (c) {
            var restoreBtn = el("button", { class: "btn small", type: "button", text: "Restore", onclick: function (ev) {
              ev.stopPropagation();
              if (!window.confirm("Restore this checkpoint? A database backup is made first; history is kept.")) return;
              api("/api/checkpoints/" + encodeURIComponent(c.id) + "/restore", { method: "POST", body: { mode: "restore" } })
                .then(function (res) { FT.toast("Checkpoint restored (backup created; logged in history)", "ok"); })
                .catch(function (err) { FT.toast(err.message, "error"); });
            }});
            var rollbackBtn = el("button", { class: "btn small", type: "button", text: "Rollback", onclick: function (ev) {
              ev.stopPropagation();
              if (!window.confirm("Create a new checkpoint that reverts the working set to this checkpoint? A backup is made first.")) return;
              api("/api/checkpoints/" + encodeURIComponent(c.id) + "/restore", { method: "POST", body: { mode: "rollback" } })
                .then(function () { FT.toast("Rolled back with a new checkpoint (history kept)", "ok"); FT.renderRoute(); })
                .catch(function (err) { FT.toast(err.message, "error"); });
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
        : FT.empty("No checkpoints saved yet.");
      FT.setView(el("div", {},
        el("div", { class: "row-between" },
          el("div", { class: "row" },
            el("a", { href: "#/projects", text: "← All projects" }),
            el("h2", { style: { margin: "0" }, text: projectId })
          ),
          el("div", { class: "row" },
            el("a", { class: "btn", href: "#/atlas?project_id=" + encodeURIComponent(projectId), text: "Open in Atlas" }),
            el("a", { class: "btn", href: "#/briefing?project_id=" + encodeURIComponent(projectId), text: "Briefing" }),
            compactBtn,
            el("button", { class: "btn", type: "button", text: "Search evidence", onclick: function () {
              state.memFilters = { query: "", project_id: projectId, agent_id: "", memory_type: "", status: "", date_from: "", date_to: "" };
              location.hash = "#/memories?project_id=" + encodeURIComponent(projectId);
            }})
          )
        ),
        el("div", { class: "grid cols-4 mt-16" },
          FT.statCard("Records", fmtNum(p.records), fmtNum(p.active) + " active · " + fmtNum(p.archived) + " archived", "blue"),
          FT.statCard("Storage", fmtBytes(p.stored_bytes), "raw " + fmtBytes(p.raw_bytes) + " · " + Number(p.compression_ratio || 1).toFixed(2) + "×", ""),
          FT.statCard("Decisions", fmtNum(p.decision_count), fmtNum(p.checkpoint_count) + (p.checkpoint_count === 1 ? " checkpoint" : " checkpoints"), ""),
          FT.statCard("Health", (p.health && p.health.health_score != null) ? p.health.health_score + " / 100" : "—", "heuristic review score", "good")
        ),
        el("div", { class: "two-col mt-16" },
          el("div", {},
            FT.sectionTitle("Architectural decisions"), el("div", { class: "card" }, decisionList),
            FT.sectionTitle("Checkpoints"), el("div", { class: "card" }, checkpointList),
            FT.sectionTitle("Recent evidence"), evidenceList(p.recent_evidence)
          ),
          el("div", {},
            FT.sectionTitle("Active tasks and questions"), evidenceList(p.open_tasks),
            FT.sectionTitle("Failed approaches"), evidenceList(p.failed_approaches),
            FT.sectionTitle("Constraints"), evidenceList(p.constraints)
          )
        )
      ));
    }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
  }

  /* ================================================================== */
  /* Memories                                                            */
  /* ================================================================== */
  FT.registerView("memories", {
    title: "Memories",
    subtitle: "Full-text search and filters across stored evidence. Every record is preserved and auditable.",
    crumb: "FRACKTAL / OPERATIONS",
    render: function (seq, ctx) {
      var params = ctx.params || {};
      if (params.project_id !== undefined || params.query !== undefined || params.memory_type !== undefined || params.status !== undefined) {
        ["query", "project_id", "agent_id", "memory_type", "status", "date_from", "date_to"].forEach(function (key) {
          if (params[key] !== undefined) state.memFilters[key] = params[key];
        });
      }
      var filters = state.memFilters;
      var offset = parseInt(params.offset || "0", 10) || 0;
      var limit = 25;
      var queryInput = el("input", { type: "search", placeholder: "Search summaries and content…", value: filters.query });
      var projectSelect = el("select", {}, el("option", { value: "", text: "All projects" }));
      var typeSelect = el("select", {}, el("option", { value: "", text: "All types" }), FT.MEMORY_TYPES.map(function (t) { return el("option", { value: t, text: t, selected: filters.memory_type === t }); }));
      var statusSelect = el("select", {}, el("option", { value: "", text: "Any status" }), el("option", { value: "active", text: "Active", selected: filters.status === "active" }), el("option", { value: "archived", text: "Archived", selected: filters.status === "archived" }));
      var agentInput = el("input", { type: "text", placeholder: "agent_id", value: filters.agent_id });
      var fromInput = el("input", { type: "date", value: filters.date_from });
      var toInput = el("input", { type: "date", value: filters.date_to });
      function applyFilters(nextOffset) {
        var next = { query: queryInput.value, project_id: projectSelect.value, agent_id: agentInput.value, memory_type: typeSelect.value, status: statusSelect.value, date_from: fromInput.value, date_to: toInput.value, offset: String(nextOffset || 0) };
        state.memFilters = { query: next.query, project_id: next.project_id, agent_id: next.agent_id, memory_type: next.memory_type, status: next.status, date_from: next.date_from, date_to: next.date_to };
        location.hash = "#/memories" + qs(next);
      }
      var exportBtn = el("button", { class: "btn", type: "button", text: "Export JSON", onclick: function () {
        var url = "/api/memories/export" + qs({ project_id: projectSelect.value });
        fetch(url, { credentials: "same-origin" }).then(function (res) { if (!res.ok) throw new Error("Export failed (" + res.status + ")"); return res.blob(); })
          .then(function (blob) {
            var link = document.createElement("a"); link.href = URL.createObjectURL(blob); link.download = "fracktal-export-" + (projectSelect.value || "all") + ".json"; document.body.appendChild(link); link.click(); link.remove();
            setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000); FT.toast("Export downloaded", "ok");
          }).catch(function (err) { FT.toast(err.message, "error"); });
      }});
      var importBtn = el("button", { class: "btn", type: "button", text: "Import JSON", onclick: function () {
        var paste = el("textarea", { placeholder: "Paste a Fracktal export JSON payload…", style: { minHeight: "180px" } });
        var projectInput = el("input", { type: "text", placeholder: "Override target project_id (optional)" });
        var dedupe = el("input", { type: "checkbox", checked: true });
        var fileInput = el("input", { type: "file", accept: ".json,application/json" });
        fileInput.addEventListener("change", function () { var file = fileInput.files && fileInput.files[0]; if (!file) return; var reader = new FileReader(); reader.onload = function () { paste.value = String(reader.result || ""); }; reader.readAsText(file); });
        var runBtn = el("button", { class: "btn primary", type: "button", text: "Import", onclick: function () {
          var payload; try { payload = JSON.parse(paste.value); } catch (e) { FT.toast("Invalid JSON: " + e.message, "error"); return; }
          runBtn.disabled = true;
          api("/api/memories/import", { method: "POST", body: { payload: payload, project_id: projectInput.value.trim() || null, dedupe: dedupe.checked } }).then(function (res) {
            FT.closeModal(); FT.toast("Imported " + res.imported + " records (" + res.duplicates_skipped + " duplicates skipped, " + res.rejected_count + " rejected)", "ok"); FT.renderRoute();
          }).catch(function (err) { FT.toast(err.message, "error"); runBtn.disabled = false; });
        }});
        FT.openModal("Import memories", el("div", { class: "stack" },
          el("div", { class: "hint", text: "Imported text is stored as untrusted data. Existing records with the same content are skipped when dedupe is on. For cross-machine transfer with conflict detection, use Continuity." }),
          el("label", { class: "field" }, "Upload export file", fileInput), el("label", { class: "field" }, "Or paste export JSON", paste),
          el("label", { class: "field" }, "Target project", projectInput), el("label", { class: "check-row" }, dedupe, "Skip duplicates"),
          el("div", { class: "row" }, runBtn)
        ));
      }});
      var results = el("div", { class: "stack mt-16" }, FT.loading("Loading memories…"));
      FT.setView(el("div", {},
        el("div", { class: "row-between mb-8" },
          el("div", { class: "hint grow", text: "Search stored memory content. Click any record to inspect, edit, archive or delete it (deletion is disabled by default)." }),
          el("div", { class: "row" }, exportBtn, importBtn)
        ),
        el("div", { class: "card tight" },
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
                location.hash = "#/memories"; if (location.hash === "#/memories") FT.renderRoute();
              }})
            )
          )
        ),
        results
      ));
      var queryParts = {};
      Object.keys(filters).forEach(function (k) { if (filters[k]) queryParts[k] = filters[k]; });
      queryParts.limit = limit; queryParts.offset = offset;
      Promise.all([api("/api/memories" + qs(queryParts)), FT.getProjects()]).then(function (all) {
        if (seq !== state.renderSeq) return;
        var data = all[0];
        (all[1] || []).forEach(function (p) { projectSelect.appendChild(el("option", { value: p.project_id, text: p.project_id + " (" + p.records + ")", selected: filters.project_id === p.project_id })); });
        clear(results);
        var items = data.items || [];
        if (!items.length) results.appendChild(FT.empty("No memories match these filters."));
        else {
          results.appendChild(el("div", { class: "muted small", text: "Showing " + items.length + " record(s) from offset " + offset + "." }));
          items.forEach(function (item) { results.appendChild(FT.memoryItem(item, function () { FT.openMemoryModal(item.id, function () { FT.renderRoute(); }); })); });
        }
        results.appendChild(el("div", { class: "row mt-8" },
          el("button", { class: "btn small", type: "button", text: "← Previous", disabled: offset <= 0, onclick: function () { applyFilters(Math.max(0, offset - limit)); } }),
          el("button", { class: "btn small", type: "button", text: "Next →", disabled: items.length < limit, onclick: function () { applyFilters(offset + limit); } })
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });

  /* ================================================================== */
  /* Analytics                                                           */
  /* ================================================================== */
  FT.registerView("analytics", {
    title: "Analytics",
    subtitle: "Measured storage, retrieval and usage values. Context-size estimates are labelled clearly.",
    crumb: "FRACKTAL / OPERATIONS",
    render: function (seq) {
      return api("/api/analytics").then(function (a) {
        if (seq !== state.renderSeq) return;
        var ctx = a.context || {};
        var hist = a.history_comparison || {};
        var store = a.storage || {};
        var reuse = a.memory_reuse || {};
        var recovery = a.session_recovery || {};
        var actual = hist.actual_agent_token_usage || {};
        var builders = ctx.by_builder || {};
        var growth = store.growth || [];
        var builderCanvas = el("canvas", { style: { width: "100%", height: "150px" } });
        var builderPoints = Object.keys(builders).map(function (k, i) {
          return { label: k.replace("build_", "").slice(0, 8), value: builders[k], color: i === 0 ? "#7cc0ff" : "#55d6a0" };
        });
        var growthCanvas = el("canvas", { style: { width: "100%", height: "110px" } });
        var growthValues = growth.slice(-30).map(function (g) { return g.records; });
        setTimeout(function () { if (builderCanvas.isConnected) FT.drawBars(builderCanvas, builderPoints); if (growthCanvas.isConnected) FT.drawSparkline(growthCanvas, growthValues, "#7cc0ff"); }, 30);
        var builderRows = Object.keys(builders).map(function (k) { return [k, fmtNum(builders[k])]; });
        var growthTable = growth.length ? FT.table(["Date (UTC)", "Records", "Raw bytes"], growth.slice(-30).reverse().map(function (g) { return [g.date, fmtNum(g.records), fmtBytes(g.raw_bytes)]; })) : FT.empty("No storage growth data yet.");
        FT.setView(el("div", {},
          el("div", { class: "hint", text: "Only measured values are shown. Context token figures are estimates from Fracktal's token estimator, not measured end-to-end agent token savings." }),
          el("div", { class: "grid cols-4 mt-16" },
            FT.statCard("Context builds", fmtNum(ctx.total_builds || 0), "recorded calls", "blue"),
            FT.statCard("Context tokens generated", fmtNum(ctx.total_tokens || 0), "sum of recorded builds (estimate)", ""),
            FT.statCard("Avg tokens per build", fmtNum(ctx.avg_tokens || 0), "selected context size (estimate)", ""),
            FT.statCard("Retrieval latency", (ctx.median_latency_ms || 0) + " ms", "median · p95 " + (ctx.p95_latency_ms || 0) + " ms", "good")
          ),
          el("div", { class: "two-col mt-16" },
            el("div", {},
              FT.sectionTitle("Context size: full history vs selected context"),
              el("div", { class: "card" },
                el("dl", { class: "kv" },
                  el("dt", { text: "Stored records" }), el("dd", { text: fmtNum(hist.full_history_records || 0) }),
                  el("dt", { text: "Full-history estimate" }), el("dd", { text: fmtNum(hist.full_history_token_estimate || 0) + " tokens (all stored content, estimated)" }),
                  el("dt", { text: "Selected context" }), el("dd", { text: fmtNum(hist.selected_context_tokens_measured || 0) + " tokens total across " + fmtNum(hist.context_builds || 0) + " builds (estimated per build)" }),
                  el("dt", { text: "Per build average" }), el("dd", { text: fmtNum(hist.selected_tokens_per_build || 0) + " tokens (estimate)" }),
                  el("dt", { text: "Actual agent token usage" }), el("dd", { text: actual.measured ? "measured" : ("not measured — " + (actual.reason || "no provider usage collected")) })
                ),
                el("div", { class: "hint mt-8", text: hist.note || "" })
              ),
              FT.sectionTitle("Context builds by builder"),
              el("div", { class: "card" }, builderCanvas, builderRows.length ? el("div", { class: "mt-8" }, FT.table(["Builder", "Calls"], builderRows)) : FT.empty("No context builds recorded yet."))
            ),
            el("div", {},
              FT.sectionTitle("Storage and compression"),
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
              FT.sectionTitle("Memory reuse and session recovery"),
              el("div", { class: "card" },
                el("dl", { class: "kv" },
                  el("dt", { text: "Context builds" }), el("dd", { text: fmtNum(reuse.context_builds || 0) }),
                  el("dt", { text: "Projects using context" }), el("dd", { text: fmtNum(reuse.unique_projects_using_context || 0) }),
                  el("dt", { text: "session_start calls" }), el("dd", { text: fmtNum(recovery.session_start_calls || 0) }),
                  el("dt", { text: "session_end calls" }), el("dd", { text: fmtNum(recovery.session_end_calls || 0) }),
                  el("dt", { text: "Auto-saved hooks" }), el("dd", { text: fmtNum(recovery.auto_saved_hooks || 0) }),
                  el("dt", { text: "Checkpoints available" }), el("dd", { text: fmtNum(recovery.checkpoints_available || 0) })
                )
              ),
              FT.sectionTitle("Background maintenance"),
              el("div", { class: "card" }, Object.keys(a.jobs || {}).length ? FT.table(["Status", "Jobs"], Object.keys(a.jobs).map(function (k) { return [badge(k, FT.statusKind(k)), fmtNum(a.jobs[k])]; })) : FT.empty("No maintenance jobs recorded."))
            )
          ),
          FT.sectionTitle("Storage growth", "last 30 days"),
          el("div", { class: "card" }, growthCanvas, el("div", { class: "mt-8" }, growthTable))
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });

  /* ================================================================== */
  /* Settings                                                            */
  /* ================================================================== */
  FT.registerView("settings", {
    title: "Settings",
    subtitle: "Local storage, compression, context budget, retention, permissions and backups.",
    crumb: "FRACKTAL / OPERATIONS",
    render: function (seq) {
      return Promise.all([api("/api/settings"), FT.getProjects(true)]).then(function (all) {
        if (seq !== state.renderSeq) return;
        var data = all[0];
        var projects = all[1] || [];
        var cfg = data.config || {};
        var storage = cfg.storage || {}, compression = cfg.compression || {}, retention = cfg.retention || {};
        var contextCfg = cfg.context || {}, perms = cfg.agent_permissions || {};
        function field(label, input) { return el("label", { class: "field" }, label, input); }
        var backupKeep = el("input", { type: "number", min: "1", max: "100", value: storage.backup_keep != null ? storage.backup_keep : 7 });
        var level = el("input", { type: "number", min: "1", max: "22", value: compression.level != null ? compression.level : 3 });
        var autoCompact = el("input", { type: "checkbox", checked: Boolean(compression.auto_compact) });
        var noiseDays = el("input", { type: "number", min: "0", value: retention.archive_noise_days != null ? retention.archive_noise_days : 90 });
        var lowDays = el("input", { type: "number", min: "0", value: retention.archive_low_importance_days != null ? retention.archive_low_importance_days : 180 });
        var minKeep = el("input", { type: "number", min: "0", max: "1", step: "0.05", value: retention.min_importance_keep != null ? retention.min_importance_keep : 0.35 });
        var staleDec = el("input", { type: "number", min: "0", value: retention.stale_decision_days != null ? retention.stale_decision_days : 90 });
        var staleQ = el("input", { type: "number", min: "0", value: retention.stale_question_days != null ? retention.stale_question_days : 30 });
        var tokenBudget = el("input", { type: "number", min: "100", max: "100000", value: contextCfg.token_budget != null ? contextCfg.token_budget : 1500 });
        var builder = el("select", {}, el("option", { value: "fractal", text: "fractal context", selected: contextCfg.builder === "fractal" }), el("option", { value: "standard", text: "standard context", selected: contextCfg.builder !== "fractal" }));
        var allowedProjects = el("input", { type: "text", value: (perms.allowed_projects || ["*"]).join(", "), placeholder: "* or comma separated project ids" });
        var readOnly = el("input", { type: "checkbox", checked: Boolean(perms.read_only) });
        var allowDelete = el("input", { type: "checkbox", checked: Boolean(perms.allow_delete) });
        var saveBtn = el("button", { class: "btn primary", type: "button", text: "Save settings", onclick: function () {
          var patch = {
            storage: { backup_keep: parseInt(backupKeep.value, 10) || 7 },
            compression: { level: parseInt(level.value, 10) || 3, auto_compact: autoCompact.checked },
            retention: { archive_noise_days: parseFloat(noiseDays.value) || 0, archive_low_importance_days: parseFloat(lowDays.value) || 0, min_importance_keep: parseFloat(minKeep.value), stale_decision_days: parseFloat(staleDec.value) || 0, stale_question_days: parseFloat(staleQ.value) || 0 },
            context: { token_budget: parseInt(tokenBudget.value, 10) || 1500, builder: builder.value },
            agent_permissions: { allowed_projects: allowedProjects.value.split(",").map(function (s) { return s.trim(); }).filter(Boolean), read_only: readOnly.checked, allow_delete: allowDelete.checked }
          };
          saveBtn.disabled = true;
          api("/api/settings", { method: "PUT", body: patch }).then(function () { FT.toast("Settings saved", "ok"); saveBtn.disabled = false; FT.renderRoute(); })
            .catch(function (err) { FT.toast(err.message, "error"); saveBtn.disabled = false; });
        }});
        var backupResult = el("div", { class: "muted small" });
        var backupBtn = el("button", { class: "btn", type: "button", text: "Backup now", onclick: function () {
          backupBtn.disabled = true;
          api("/api/backup", { method: "POST", body: {} }).then(function (res) { backupResult.textContent = "Backup created: " + res.backup + " (" + fmtBytes(res.bytes) + ")"; FT.toast("Backup created", "ok"); backupBtn.disabled = false; })
            .catch(function (err) { FT.toast(err.message, "error"); backupBtn.disabled = false; });
        }});
        var retentionProject = el("select", {}, el("option", { value: "", text: "All projects" }), projects.map(function (p) { return el("option", { value: p.project_id, text: p.project_id }); }));
        var retentionOut = el("div", { class: "code-block", style: { display: "none" } });
        function runRetention(dry) {
          api("/api/retention", { method: "POST", body: { project_id: retentionProject.value || null, dry_run: dry } }).then(function (res) {
            retentionOut.style.display = "block";
            retentionOut.textContent = dry ? "Dry run: " + res.candidate_count + " record(s) would be archived (no deletions)." : "Archived " + res.archived_count + " record(s) (reversible; no deletions).";
            FT.toast(dry ? "Retention dry run complete" : "Retention applied (archived only)", "ok");
          }).catch(function (err) { FT.toast(err.message, "error"); });
        }
        var diagOut = el("div", { class: "stack mt-8" });
        var diagBtn = el("button", { class: "btn", type: "button", text: "Run diagnostics", onclick: function () {
          diagBtn.disabled = true;
          api("/api/diagnostics").then(function (res) {
            diagBtn.disabled = false; clear(diagOut);
            diagOut.appendChild(FT.table(["Check", "OK", "Detail"], (res.checks || []).map(function (c) { return [c.check, badge(c.ok ? "ok" : "failed", c.ok ? "good" : "bad"), c.detail]; })));
          }).catch(function (err) { diagBtn.disabled = false; FT.toast(err.message, "error"); });
        }});
        var backups = data.backups || [];
        var backupTable = backups.length ? FT.table(["File", "Size", "Modified"], backups.map(function (b) { return [b.name, fmtBytes(b.bytes), fmtTime(b.modified)]; })) : FT.empty("No backups yet. Use Backup now or configure backup_keep.");
        FT.setView(el("div", {},
          (data.problems && data.problems.length) ? el("div", { class: "hint danger" }, "Configuration problems: " + data.problems.join(" · ")) : null,
          el("div", { class: "two-col" },
            el("div", {},
              FT.sectionTitle("Storage and backup"),
              el("div", { class: "card" },
                el("dl", { class: "kv" }, el("dt", { text: "Database" }), el("dd", { class: "mono", text: data.db_path }), el("dt", { text: "Backup directory" }), el("dd", { class: "mono", text: data.backup_dir }), el("dt", { text: "Config file" }), el("dd", { class: "mono", text: data.config_path })),
                el("div", { class: "form-grid mt-16" }, field("Backups to keep", backupKeep)),
                el("div", { class: "row mt-8" }, backupBtn, backupResult)
              ),
              FT.sectionTitle("Compression and contexts"),
              el("div", { class: "card" },
                el("div", { class: "form-grid" }, field("Fractal compression level (1–22)", level), el("label", { class: "check-row" }, autoCompact, "Enable automatic background compaction"), field("Default context token budget", tokenBudget), field("Default context builder", builder)),
                el("div", { class: "hint mt-8", text: "Compaction runs in a separate process and never blocks normal writes. Skipped when the archive would not be smaller." })
              ),
              FT.sectionTitle("Agent permissions and project isolation"),
              el("div", { class: "card" },
                el("div", { class: "form-grid" }, field("Allowed projects (* for all)", allowedProjects), el("div", { class: "stack" }, el("label", { class: "check-row" }, readOnly, "Read-only mode (block agent writes)"), el("label", { class: "check-row" }, allowDelete, "Allow permanent deletion"))),
                el("div", { class: "hint mt-8", text: "Records are isolated by project_id. Private memories are visible only to the agent that wrote them. Deletion is disabled by default and always audited." })
              )
            ),
            el("div", {},
              FT.sectionTitle("Retention policy"),
              el("div", { class: "card" },
                el("div", { class: "form-grid" }, field("Archive noise after (days)", noiseDays), field("Archive low importance after (days)", lowDays), field("Minimum importance to keep", minKeep), field("Stale decision threshold (days)", staleDec), field("Stale question threshold (days)", staleQ)),
                el("div", { class: "hint mt-8", text: "Retention only archives records and never deletes project knowledge. Protected types are kept active." }),
                el("div", { class: "row mt-8" }, field("Project", retentionProject), el("button", { class: "btn", type: "button", text: "Dry run", onclick: function () { runRetention(true); } }), el("button", { class: "btn", type: "button", text: "Apply (archive only)", onclick: function () { if (window.confirm("Archive matching low-value/noise records? This is reversible.")) runRetention(false); } })),
                retentionOut
              ),
              FT.sectionTitle("Diagnostics"),
              el("div", { class: "card" }, el("div", { class: "row" }, diagBtn), diagOut),
              FT.sectionTitle("Backups"),
              el("div", { class: "card" }, backupTable),
              FT.sectionTitle("About"),
              el("div", { class: "card", id: "about-card" },
                el("div", { class: "about-head", style: { display: "flex", alignItems: "center", gap: "14px", marginBottom: "12px" } },
                  el("img", { src: "/assets/logo.svg", alt: "Fracktal logo", style: { width: "52px", height: "52px" } }),
                  el("div", {}, el("div", { class: "brand-name", text: "FRACKTAL" }), el("div", { class: "muted small", text: state.product.tagline }), el("div", { class: "brand-org", text: "A Larity Labs product" }))
                ),
                el("dl", { class: "kv" },
                  el("dt", { text: "Product" }), el("dd", { text: "Fracktal" }),
                  el("dt", { text: "Developer and publisher" }), el("dd", { text: state.product.publisher }),
                  el("dt", { text: "Category" }), el("dd", { text: state.product.category }),
                  el("dt", { text: "Desktop version" }), el("dd", { text: state.version || "unknown" }),
                  el("dt", { text: "Package" }), el("dd", { text: "fracktal-mcp (technical and MCP integration name)" }),
                  el("dt", { text: "Foundation" }), el("dd", { text: "Recursive fractal information representation and efficient context retrieval" }),
                  el("dt", { text: "Privacy" }), el("dd", { text: "Local only: no telemetry, no cloud account, no external network calls" }),
                  el("dt", { text: "License" }), el("dd", { text: "MIT (repository license unchanged)" })
                )
              )
            )
          ),
          el("div", { class: "row mt-16" }, saveBtn)
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });

  /* ================================================================== */
  /* Continuity (user-controlled cross-machine transfer)                 */
  /* ================================================================== */
  var continuityState = { projectId: "", envelope: null, passphrase: "" };

  FT.registerView("continuity", {
    title: "Continuity",
    subtitle: "User-controlled project transfer between machines with integrity checks and conflict detection.",
    crumb: "FRACKTAL / HISTORY",
    render: function (seq, ctx) {
      continuityState.projectId = ctx.params.project_id || continuityState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Create project memory before exporting a working set.")); return; }
        if (!continuityState.projectId || !projects.some(function (p) { return p.project_id === continuityState.projectId; })) {
          continuityState.projectId = FT.defaultProject(projects, continuityState.projectId);
        }
        var projectSel = FT.projectSelect(projects, continuityState.projectId);
        projectSel.addEventListener("change", function () { continuityState.projectId = projectSel.value; });
        var exportPass = el("input", { type: "password", placeholder: "Optional passphrase to encrypt and authenticate", autocomplete: "new-password" });
        var exportOut = el("div", { class: "stack mt-8" });
        var exportBtn = el("button", { class: "btn primary", type: "button", text: "Export working set", onclick: function () {
          var pass = exportPass.value;
          if (pass && pass.length < 8) { FT.toast("Use at least 8 characters for a passphrase, or leave it empty for checksum-only transfer.", "error"); return; }
          exportBtn.disabled = true; exportBtn.textContent = "Exporting…";
          api("/api/continuity/export", { method: "POST", body: { project_id: projectSel.value, passphrase: pass || null } }).then(function (env) {
            exportBtn.disabled = false; exportBtn.textContent = "Export working set";
            continuityState.envelope = env;
            var filename = "fracktal-transfer-" + projectSel.value + "-" + new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-") + ".json";
            FT.downloadJson(filename, env);
            clear(exportOut);
            exportOut.appendChild(el("div", { class: "hint good" }, "Working set exported: " + filename + (env.encrypted ? " · encrypted and authenticated with passphrase" : " · checksum only (move it through a trusted channel)") + ". Move this file to the other machine with a channel you control (USB, scp/SSH, shared folder)."));
            exportOut.appendChild(el("div", { class: "muted tiny mono", text: "payload sha256: " + ((env.integrity || {}).plaintext_sha256 || (env.integrity || {}).payload_sha256 || "—") }));
          }).catch(function (err) { exportBtn.disabled = false; exportBtn.textContent = "Export working set"; FT.toast(err.message, "error"); });
        }});

        var fileInput = el("input", { type: "file", accept: ".json,application/json" });
        var importPass = el("input", { type: "password", placeholder: "Passphrase if the archive is encrypted", autocomplete: "off" });
        var conflictSel = el("select", {},
          el("option", { value: "skip", text: "skip — keep local record, report conflict" }),
          el("option", { value: "keep-both", text: "keep-both — import incoming as a new record" }),
          el("option", { value: "fail", text: "fail — stop before writing anything if conflicts exist" })
        );
        var importOut = el("div", { class: "stack mt-8" });
        var inspectOut = el("div", { class: "mt-8" });
        var loaded = { envelope: null };
        function readArchive() {
          return new Promise(function (resolve, reject) {
            var file = fileInput.files && fileInput.files[0];
            if (!file) { reject(new Error("Choose a transfer archive file first.")); return; }
            var reader = new FileReader();
            reader.onload = function () {
              try { resolve(JSON.parse(String(reader.result || ""))); } catch (e) { reject(new Error("Archive is not valid JSON: " + e.message)); }
            };
            reader.onerror = function () { reject(new Error("Could not read the archive file.")); };
            reader.readAsText(file);
          });
        }
        var inspectBtn = el("button", { class: "btn", type: "button", text: "Inspect archive", onclick: function () {
          inspectBtn.disabled = true;
          readArchive().then(function (env) {
            loaded.envelope = env; continuityState.envelope = env;
            return api("/api/continuity/inspect", { method: "POST", body: { envelope: env, passphrase: importPass.value || null } });
          }).then(function (info) {
            inspectBtn.disabled = false; clear(inspectOut);
            inspectOut.appendChild(el("div", { class: "card tight" },
              el("div", { class: "card-title" }, "Archive verified", badge(info.encrypted ? "encrypted" : "checksum only", info.encrypted ? "good" : "warn")),
              el("dl", { class: "kv" },
                el("dt", { text: "Project" }), el("dd", { text: info.project_id || "—" }),
                el("dt", { text: "Source machine" }), el("dd", { text: (info.source || {}).machine || "unknown" }),
                el("dt", { text: "Created" }), el("dd", { text: fmtTime(info.created_at) + " · manifest verified" }),
                el("dt", { text: "Contents" }), el("dd", { text: info.counts.records + " records · " + info.counts.decisions + " decisions · " + info.counts.checkpoints + " checkpoints" }),
                el("dt", { text: "Records" }), el("dd", { text: (info.sample_records || []).map(function (r) { return (r.summary || r.id) + " [" + r.memory_type + "]"; }).join(" · ") || "—" })
              )
            ));
          }).catch(function (err) { inspectBtn.disabled = false; clear(inspectOut); inspectOut.appendChild(el("div", { class: "hint danger", text: err.message })); });
        }});
        var importBtn = el("button", { class: "btn primary", type: "button", text: "Import working set", onclick: function () {
          importBtn.disabled = true; importBtn.textContent = "Importing…";
          readArchive().then(function (env) {
            loaded.envelope = env;
            return api("/api/continuity/import", { method: "POST", body: { envelope: env, passphrase: importPass.value || null, on_conflict: conflictSel.value } });
          }).then(function (rep) {
            importBtn.disabled = false; importBtn.textContent = "Import working set";
            clear(importOut);
            importOut.appendChild(el("div", { class: "hint good" }, "Import complete: " + rep.imported + " new record(s), " + rep.fast_forwarded + " safe update(s), " + rep.duplicates_skipped + " duplicate(s) skipped, " + rep.conflict_count + " conflict(s). Decisions imported: " + rep.decisions_imported + ". Checkpoints imported: " + rep.checkpoints_imported + ". Integrity verified."));
            if ((rep.conflicts || []).length) {
              importOut.appendChild(el("div", { class: "hint warn" },
                "Conflicts (local record kept unchanged under skip policy): " + rep.conflicts.slice(0, 5).map(function (c) { return c.kind + " " + String(c.id).slice(0, 8) + " — " + c.reason; }).join(" · ")
              ));
            }
            if (rep.rejected_count) importOut.appendChild(el("div", { class: "hint danger", text: rep.rejected_count + " record(s) rejected: " + JSON.stringify((rep.rejected || []).slice(0, 3)) }));
            FT.toast("Working set imported with integrity verification", "ok");
          }).catch(function (err) { importBtn.disabled = false; importBtn.textContent = "Import working set"; clear(importOut); importOut.appendChild(el("div", { class: "hint danger", text: err.message })); });
        }});

        FT.setView(el("div", {},
          el("div", { class: "hero" },
            el("div", {},
              el("div", { class: "eyebrow", text: "Cross-machine continuity" }),
              el("h2", { text: "Move a project working set with explicit control." }),
              el("p", { text: "Export a versioned working set (records, decisions, checkpoints) to a signed file. Move it through a channel you control. Import it on the other machine with integrity verification and conflict detection. No memory server is exposed to the network and there is no automatic database sync." })
            )
          ),
          el("div", { class: "two-col mt-16" },
            el("div", { class: "card accent-edge" },
              el("div", { class: "card-title" }, "1 · Export working set"),
              el("div", { class: "toolbar" },
                el("label", { class: "field" }, "Project", projectSel),
                el("label", { class: "field grow" }, "Passphrase (recommended)", exportPass)
              ),
              el("div", { class: "row mt-12" }, exportBtn),
              exportOut,
              el("div", { class: "hint mt-12", text: "With a passphrase the file is encrypted and authenticated (PBKDF2-HMAC-SHA256 key derivation, HMAC-SHA256 stream, HMAC tag). Without one, a SHA-256 manifest detects corruption but the file is readable. Transport security is your responsibility: use a trusted local channel." })
            ),
            el("div", { class: "card" },
              el("div", { class: "card-title" }, "2 · Import on the other machine"),
              el("div", { class: "stack" },
                el("label", { class: "field" }, "Transfer archive (.json)", fileInput),
                el("label", { class: "field" }, "Passphrase (if encrypted)", importPass),
                el("label", { class: "field" }, "Conflict policy", conflictSel)
              ),
              el("div", { class: "row mt-12" }, inspectBtn, importBtn),
              inspectOut, importOut,
              el("div", { class: "hint mt-12", text: "Fast-forward: if only the other machine changed a record since it was imported, the update is applied safely. Conflict: if both machines changed the same record, nothing is overwritten silently — choose skip, keep-both or fail. Corrupted, truncated or tampered archives are rejected. Make a local backup before large imports (Settings → Backup now)." })
            )
          ),
          FT.sectionTitle("Recommended workflow"),
          el("div", { class: "card" }, el("ol", { class: "list-plain", style: { fontSize: "12.6px" } },
            el("li", { text: "Record tasks, decisions, failures and a checkpoint on machine A." }),
            el("li", { text: "Export the working set with a passphrase above (or `fracktal transfer export --project-id <id> --output file.json`)." }),
            el("li", { text: "Move the file with a channel you control (USB, scp over SSH, shared folder)." }),
            el("li", { text: "Inspect the archive on machine B, then import it into the same project_id or a new project." }),
            el("li", { text: "Verify evidence hashes (import verifies every record SHA-256) and continue work on machine B." }),
            el("li", { text: "Export back to machine A. Unchanged records are skipped as duplicates; changed records fast-forward when safe; concurrent edits are reported as conflicts." })
          ))
        ));
      }).catch(function (err) { if (seq === state.renderSeq) FT.setView(FT.errorCard(err)); });
    }
  });
})();
