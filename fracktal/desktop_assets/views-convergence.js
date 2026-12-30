/* Phase 18 Development Convergence Center: mission control, verified capabilities,
   loop inspector, change impact, completion readiness, AIWG integration, efficiency. */
(function () {
  "use strict";
  var FT = window.FT;
  var el = FT.el, add = FT.add, clear = FT.clear, api = FT.api, qs = FT.qs, badge = FT.badge;
  var fmtNum = FT.fmtNum, fmtTime = FT.fmtTime;

  var cgState = { projectId: "", tab: "mission", data: null };

  var TABS = [
    ["mission", "Mission Control"],
    ["capabilities", "Verified Capabilities"],
    ["loops", "Loop Inspector"],
    ["impact", "Change Impact"],
    ["completion", "Completion Readiness"],
    ["aiwg", "AIWG Integration"],
    ["efficiency", "Development Efficiency"]
  ];

  function card(title, sub, content) {
    return el("div", { class: "card" },
      el("div", { class: "card-title" }, el("span", { text: title }), sub ? badge(sub, "") : null),
      content
    );
  }

  function list(items, emptyText, render) {
    if (!items || !items.length) return el("div", { class: "muted small", text: emptyText });
    return el("div", { class: "brief-list" }, items.map(function (item) { return render(item); }));
  }

  function renderMission(data) {
    var m = data.mission || {};
    var c = data.completion || {};
    var identity = data.identity || {};
    var active = data.active_task || {};
    var timeline = data.activity_timeline || [];
    return el("div", {},
      el("div", { class: "grid cols-2" },
        card("Active task and agent", active.summary ? "checkpoint" : "no checkpoint", el("div", {},
          el("div", { class: "brief-text", text: active.summary || "No active checkpoint recorded." }),
          el("div", { class: "muted small", text: "Agent: " + (active.agent_id || "not recorded") + " · " + (active.created_at ? fmtTime(active.created_at) : "") }),
          active.next_action ? el("div", { class: "muted small mt-8", text: "Next action: " + active.next_action }) : null,
          el("div", { class: "muted tiny mt-8", text: "Identity: " + (identity.project_id || data.project_id) + " · stable " + (identity.stable_id || "not Git") + " · branch " + (identity.branch || "none") })
        )),
        card("Recent agent / AIWG / Fracktal activity", fmtNum(timeline.length) + " stored event(s)",
          list(timeline.slice(0, 8), "No stored activity yet.", function (e) {
            return el("div", { class: "brief-item", style: { flexWrap: "wrap", minWidth: "0" } },
              badge(e.kind || "event", ""),
              el("span", { class: "brief-text", style: { overflowWrap: "anywhere", wordBreak: "break-word", minWidth: "0" }, text: " " + (e.agent_id || "system") + " · " + (e.detail || "") + " · " + fmtTime(e.created_at) })
            );
          })
        )
      ),
      el("div", { class: "muted tiny mt-8", text: data.timeline_source || "Stored records only." }),
      el("div", { class: "grid cols-2 mt-12" },
      card("Mission", m.exists ? "recorded" : "not set",
        el("div", {},
          el("div", { class: "brief-text", text: "Objective: " + (m.objective || "(not set)") }),
          el("div", { class: "brief-text", text: "Milestone: " + (m.milestone || "(not set)") }),
          el("div", { class: "muted small mt-8", text: "Acceptance criteria: " + ((m.acceptance_criteria || []).length) }),
          list((m.acceptance_criteria || []), "No acceptance criteria recorded.", function (criterion) {
            var text = typeof criterion === "string" ? criterion : (criterion.text || criterion.id || JSON.stringify(criterion));
            var row = (c.criteria || []).find(function (r) { return (r.text || "") === text; });
            return el("div", { class: "brief-item" },
              badge(row && row.satisfied ? "satisfied" : "open", row && row.satisfied ? "ok" : "warn"),
              el("span", { class: "brief-text", text: " " + text })
            );
          })
        )
      ),
      card("Blockers and deferred work", fmtNum((m.blockers || []).length) + " blockers",
        el("div", {},
          list(m.blockers || [], "No blockers recorded.", function (b) {
            return el("div", { class: "brief-item" }, badge("blocker", "error"),
              el("span", { class: "brief-text", text: " " + (typeof b === "string" ? b : (b.text || JSON.stringify(b))) }));
          }),
          el("div", { class: "muted small mt-8", text: "Explicitly deferred: " + ((m.deferred || []).length) }),
          list(m.deferred || [], "No deferred items.", function (d) {
            return el("div", { class: "brief-item" }, el("span", { class: "brief-text", text: typeof d === "string" ? d : (d.text || JSON.stringify(d)) }));
          })
        )
      )
      )
    );
  }

  function renderCapabilities(data) {
    var caps = data.capabilities || [];
    if (!caps.length) return FT.empty("No capabilities recorded yet. Use `fracktal convergence capability-add`.");
    return el("div", { class: "grid cols-2" }, caps.map(function (cap) {
      var valid = cap.current_validity || "none";
      var kind = valid === "valid" ? "ok" : (valid === "none" ? "" : "warn");
      return card(cap.name, cap.state, el("div", {},
        el("div", { class: "row" }, badge("evidence: " + valid, kind), badge(fmtNum((cap.evidence || []).length) + " record(s)", "")),
        cap.description ? el("p", { class: "small", text: cap.description }) : null,
        list((cap.limitations || []), "", function (l) { return el("div", { class: "muted tiny", text: "Limit: " + l }); }),
        list((cap.evidence || []).slice(0, 4), "", function (ev) {
          return el("div", { class: "brief-item" },
            badge(ev.result + " / " + ev.current_validity, ev.current_validity === "valid" ? "ok" : "warn"),
            el("span", { class: "brief-text", text: " " + (ev.test_name || ev.kind) + " — " + (ev.summary || "") + " (" + (ev.validity_reason || "") + ")" })
          );
        })
      ));
    }));
  }

  function renderLoops(data, seq) {
    var loops = data.loops || [];
    if (!loops.length) return FT.empty("No repeated-work signals detected from stored evidence.");
    return el("div", { class: "grid cols-2" }, loops.map(function (l) {
      var actions = el("div", { class: "row mt-8" });
      if (l.status === "open") {
        actions.appendChild(el("button", { class: "btn small", type: "button", text: "Accept recommendation", onclick: function () {
          api("/api/convergence/override", { method: "POST", body: { intervention_id: l.id, accepted: true, note: "Accepted in desktop" } })
            .then(function () { FT.toast("Recorded as accepted", "ok"); FT.renderRoute(); })
            .catch(function (err) { FT.toast(err.message, "error"); });
        }}));
        actions.appendChild(el("button", { class: "btn ghost small", type: "button", text: "Override (continue)", onclick: function () {
          api("/api/convergence/override", { method: "POST", body: { intervention_id: l.id, accepted: false, note: "Overridden by user in desktop" } })
            .then(function () { FT.toast("Override recorded. Work is never blocked.", "ok"); FT.renderRoute(); })
            .catch(function (err) { FT.toast(err.message, "error"); });
        }}));
      }
      return card(l.kind + " · " + l.subject, l.status, el("div", {},
        el("div", { class: "row" }, badge(l.severity || "informational", "warn")),
        el("div", { class: "brief-text", text: l.diagnosis }),
        el("div", { class: "muted small mt-8", text: "Recommendation: " + l.recommendation }),
        el("div", { class: "muted tiny", text: "What changed: " + (l.what_changed || "not recorded") }),
        el("div", { class: "muted tiny", text: "Confidence: " + l.confidence + " · advisory only · never blocks work" }),
        actions
      ));
    }));
  }

  function renderImpact(data) {
    var plan = data.verification_plan || {};
    var impact = data.change_impact || {};
    return el("div", { class: "grid cols-2" },
      card("Changed inputs", fmtNum((impact.changed_paths || []).length) + " path(s)", el("div", {},
        list(impact.changed_paths || [], "No changed paths recorded in snapshot history.", function (p) {
          return el("div", { class: "brief-item" }, el("span", { class: "brief-text", text: p }));
        }),
        (impact.conservative_fallback_required ? el("div", { class: "hint warn mt-8", text: "Conservative fallback required: changed files are unmapped (" + (impact.unknown_changed_paths || []).join(", ") + ")." }) : null)
      )),
      card("Recommended verification", fmtNum((plan.recommended_tests || []).length) + " test(s)",
        el("div", {},
          list(plan.recommended_tests || [], "No tests recommended. Existing valid evidence still applies.", function (r) {
            return el("div", { class: "brief-item" },
              badge(r.priority, r.priority === "required" ? "warn" : ""),
              el("span", { class: "brief-text", text: " " + r.test + " — " + r.reason })
            );
          }),
          el("div", { class: "muted small mt-8", text: "Tests not recommended: " + fmtNum((plan.verification_work || {}).tests_not_recommended || 0) }),
          (plan.full_verification_campaign_required ? el("div", { class: "hint warn mt-8", text: "Full verification campaign required: " + (plan.full_campaign_reasons || []).join("; ") }) : null)
        )
      ),
      card("Affected capabilities", fmtNum((impact.affected_capabilities || []).length), list(impact.affected_capabilities || [], "No affected capabilities.", function (a) {
        return el("div", { class: "brief-item" }, badge(a.current_validity, "warn"),
          el("span", { class: "brief-text", text: " " + a.name + " — " + (a.evidence || []).map(function (e) { return e.reason; }).join("; ") }));
      }))
    );
  }

  function renderCompletion(data) {
    var c = data.completion || {};
    var stages = c.stages || {};
    var stageNames = ["development_complete", "internal_testing", "private_beta", "public_beta", "production"];
    return el("div", {},
      el("div", { class: c.recommend_completion ? "hint good" : "hint warn", text: c.recommendation || "" }),
      el("div", { class: "grid cols-2 mt-12" },
        card("Release readiness", c.satisfied_count + "/" + c.required_count + " criteria",
          el("div", {}, stageNames.map(function (name) {
            var s = stages[name] || {};
            return el("div", { class: "brief-item" },
              badge(s.ready ? "ready" : "not ready", s.ready ? "ok" : "warn"),
              el("span", { class: "brief-text", text: " " + name.replace(/_/g, " ") + " — " + (s.reason || "") })
            );
          }))
        ),
        card("Smallest remaining work set", fmtNum((c.remaining_tasks || []).length),
          list(c.remaining_tasks || [], "No remaining required tasks.", function (t) {
            return el("div", { class: "brief-item" }, badge(t.type || "task", "warn"),
              el("span", { class: "brief-text", text: " " + t.task + " — " + t.reason }));
          })
        )
      )
    );
  }

  function renderAiwg(data) {
    var a = data.aiwg || {};
    var inst = a.aiwg_installation || {};
    var art = a.artifacts || {};
    return el("div", { class: "grid cols-2" },
      card("AIWG installation", inst.installed ? "found" : "not found", el("div", {},
        el("div", { class: "brief-text", text: "Version: " + (inst.version || "unknown") + " (" + (inst.compatibility || "unknown") + ")" }),
        el("div", { class: "muted small", text: "Executable: " + (inst.executable || "not on PATH") }),
        el("div", { class: "muted small", text: inst.troubleshooting || "" })
      )),
      card("Project connection", a.connected ? "connected" : "not connected", el("div", {},
        el("div", { class: "brief-text", text: ".aiwg: " + (a.aiwg_dir || "not found") }),
        el("div", { class: "muted small", text: "Manifest: " + (a.manifest_path || "none") }),
        el("div", { class: "muted small", text: "Artifacts: " + (art.files || 0) + " file(s), " + ((art.changed || []).length) + " changed, " + ((art.new || []).length) + " new, " + ((art.missing || []).length) + " missing, " + ((art.renamed || []).length) + " renamed" }),
        el("div", { class: "muted tiny", text: "Root instructions tracked: " + ((art.root_instructions_tracked || []).join(", ") || "none present") }),
        el("div", { class: "muted tiny", text: art.ownership || "AIWG owns its artifacts; Fracktal writes only .aiwg/fracktal/." }),
        el("div", { class: "muted tiny mt-8", text: "Run `fracktal integrate aiwg` to connect. AIWG stays the owner of workflow documents." })
      ))
    );
  }

  function renderEfficiency(data) {
    var e = data.efficiency || {};
    var v = e.verification || {};
    var l = e.loop_interventions || {};
    var t = e.agent_tokens || {};
    return el("div", { class: "grid cols-3" },
      FT.statCard("Tests not recommended", fmtNum(v.tests_not_recommended || 0), "measured by current plan"),
      FT.statCard("Known tests", fmtNum(v.known_tests || 0), "recorded evidence"),
      FT.statCard("Open loop interventions", fmtNum(l.open || 0), "accepted " + (l.accepted || 0) + " · overridden " + (l.overridden || 0)),
      FT.statCard("Agent input tokens", t.input_tokens == null ? "unavailable" : fmtNum(t.input_tokens), t.source || "unavailable"),
      FT.statCard("Agent output tokens", t.output_tokens == null ? "unavailable" : fmtNum(t.output_tokens), t.source || "unavailable"),
      FT.statCard("Completion", (e.completion || {}).satisfied + "/" + (e.completion || {}).required, "required criteria")
    );
  }

  FT.registerView("convergence", {
    title: "Development Convergence Center",
    subtitle: "Mission, verified capabilities, evidence invalidation, loop detection and completion readiness.",
    crumb: "FRACKTAL / CONVERGENCE",
    render: function (seq, ctx) {
      cgState.projectId = ctx.params.project_id || cgState.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        if (!projects.length) { FT.setView(FT.empty("No projects yet. Record mission and verification evidence first.")); return; }
        if (!cgState.projectId || !projects.some(function (p) { return p.project_id === cgState.projectId; })) {
          cgState.projectId = FT.defaultProject(projects, cgState.projectId);
        }
        var projectSel = FT.projectSelect(projects, cgState.projectId);
        projectSel.addEventListener("change", function () { cgState.projectId = projectSel.value; FT.renderRoute(); });
        var tabBar = el("div", { class: "toolbar", role: "tablist" });
        TABS.forEach(function (spec) {
          tabBar.appendChild(el("button", {
            class: "btn small" + (cgState.tab === spec[0] ? " primary" : " ghost"),
            type: "button", role: "tab", text: spec[1],
            "aria-selected": cgState.tab === spec[0] ? "true" : "false",
            onclick: function () { cgState.tab = spec[0]; FT.renderRoute(); }
          }));
        });
        var output = el("div", { class: "mt-16" }, FT.loading("Building convergence view from stored evidence…"));
        FT.setView(el("div", {},
          el("div", { class: "card tight mt-12" }, el("div", { class: "toolbar" },
            el("label", { class: "field" }, "Project", projectSel)
          ), tabBar),
          output
        ));
        api("/api/convergence" + qs({ project_id: cgState.projectId })).then(function (data) {
          if (seq !== FT.state.renderSeq) return;
          cgState.data = data;
          clear(output);
          output.appendChild(el("div", { class: "hint good",
            text: "Evidence-backed and deterministic. Generated " + fmtTime(data.generated_at) + ". Recommendations are advisory." }));
          var content;
          if (cgState.tab === "mission") content = renderMission(data);
          else if (cgState.tab === "capabilities") content = renderCapabilities(data);
          else if (cgState.tab === "loops") content = renderLoops(data, seq);
          else if (cgState.tab === "impact") content = renderImpact(data);
          else if (cgState.tab === "completion") content = renderCompletion(data);
          else if (cgState.tab === "aiwg") content = renderAiwg(data);
          else content = renderEfficiency(data);
          output.appendChild(el("div", { class: "mt-12" }, content));
        }).catch(function (err) { clear(output); output.appendChild(FT.errorCard(err)); });
      });
    }
  });
})();
