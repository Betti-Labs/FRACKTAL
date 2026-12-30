/* Phase 18B Universal Integration Center: discover clients, show real capability
   level, connect/disconnect/repair and diagnostics without guessing formats. */
(function () {
  "use strict";
  var FT = window.FT;
  var el = FT.el, api = FT.api, qs = FT.qs, badge = FT.badge, fmtTime = FT.fmtTime;

  var state = { projectId: "", projectDir: "" };

  function card(title, content) {
    return el("div", { class: "card" }, el("div", { class: "card-title" }, el("span", { text: title })), content);
  }

  function stateKind(s) {
    if (s === "configured") return "ok";
    if (s === "verified" || s === "actively_used") return "ok";
    if (s === "supported") return "";
    if (s === "partial" || s === "attention") return "warn";
    return "";
  }

  function clientCard(c, data) {
    var actions = el("div", { class: "row mt-8" });
    if (c.auto_configurable) {
      actions.appendChild(el("button", { class: "btn small primary", type: "button", text: "Connect", onclick: function () { act("connect", c.client, data); } }));
      actions.appendChild(el("button", { class: "btn small ghost", type: "button", text: "Repair", onclick: function () { act("repair", c.client, data); } }));
      actions.appendChild(el("button", { class: "btn small ghost", type: "button", text: "Disconnect", onclick: function () { act("disconnect", c.client, data); } }));
    }
    actions.appendChild(el("button", { class: "btn small ghost", type: "button", text: "Diagnostics", onclick: function () { doctor(c.client, data); } }));
    return card(c.label, el("div", {},
      el("div", { class: "row" },
        badge(c.state_label || c.state, stateKind(c.state)),
        c.version ? badge("v" + c.version, "") : badge("version unknown", "warn"),
        c.configured ? badge("config present", "ok") : badge("no project config", "")
      ),
      el("div", { class: "muted small mt-8", text: "Capabilities: " + ((c.capabilities || []).join(", ") || "none automated") }),
      el("div", { class: "muted tiny", text: "Hooks: " + (c.hooks || "none claimed") }),
      el("div", { class: "muted tiny", text: "Last observed agent interaction: " + (c.last_observed_interaction ? fmtTime(c.last_observed_interaction) : "none recorded") }),
      c.status_note ? el("div", { class: "muted small mt-8", text: c.status_note }) : null,
      c.limitation ? el("div", { class: "hint warn mt-8", text: c.limitation }) : null,
      actions
    ));
  }

  function act(action, client, data) {
    var body = { client: client, project_id: data.project_id, project_dir: data.project_dir };
    if (action === "connect" || action === "repair") body.confirm = true;
    api("/api/integrations/" + action, { method: "POST", body: body }).then(function (result) {
      if (result.requires_confirmation) {
        FT.toast("Confirmation required for configuration writes", "warn");
        return;
      }
      FT.toast(action + " " + client + ": " + (result.ok === false ? (result.error || "not completed") : "request completed"), result.ok === false ? "warn" : "ok");
      FT.renderRoute();
    }).catch(function (err) { FT.toast(err.message, "error"); });
  }

  function doctor(client, data) {
    api("/api/integrations/doctor", { method: "POST", body: { client: client, project_id: data.project_id, project_dir: data.project_dir, probe: false } })
      .then(function (result) {
        var row = (result.clients || {})[client] || {};
        var checks = (row.checks || []).map(function (c) {
          return el("div", { class: "brief-item" },
            badge(c.ok ? "pass" : "not verified", c.ok ? "ok" : "warn"),
            el("span", { class: "brief-text", text: " " + c.name + " — " + (c.detail || "") })
          );
        });
        FT.openModal("Diagnostics: " + client, el("div", {}, checks));
      }).catch(function (err) { FT.toast(err.message, "error"); });
  }

  FT.registerView("integrations", {
    title: "Integration Center",
    subtitle: "Discover supported AI applications, see real capability levels and connect safely.",
    crumb: "FRACKTAL / INTEGRATIONS",
    render: function (seq, ctx) {
      state.projectId = (ctx.params && ctx.params.project_id) || state.projectId || "";
      return FT.getProjects().then(function (projects) {
        if (seq !== FT.state.renderSeq) return;
        var pid = state.projectId;
        if (!pid && projects.length) pid = FT.defaultProject(projects, pid);
        var projectSel = projects.length ? FT.projectSelect(projects, pid) : null;
        if (projectSel) projectSel.addEventListener("change", function () { state.projectId = projectSel.value; FT.renderRoute(); });
        var output = el("div", { class: "mt-12" }, FT.loading("Discovering installed applications (read-only)…"));
        FT.setView(el("div", {},
          el("div", { class: "card tight" }, el("div", { class: "toolbar" }, projectSel ? el("label", { class: "field" }, "Project", projectSel) : el("span", { class: "muted small", text: "No projects yet; showing current directory." }))),
          output
        ));
        api("/api/integrations" + qs({ project_id: pid || undefined })).then(function (data) {
          if (seq !== FT.state.renderSeq) return;
          state.projectId = data.project_id;
          var identity = data.identity || {};
          var clients = data.clients || {};
          var order = ["codex", "claude_code", "freebuff", "muse", "aiwg", "cursor", "gemini_cli", "opencode", "cline", "roo_code", "continue", "github_copilot", "generic"];
          var names = order.filter(function (k) { return clients[k]; }).concat(Object.keys(clients).filter(function (k) { return order.indexOf(k) < 0; }));
          var ids = identity.stable_id || "not Git";
          output.innerHTML = "";
          output.appendChild(el("div", { class: "hint good",
            text: "Project " + data.project_id + " · identity " + ids + " · branch " + (identity.branch || "none") + ". Discovery is read-only. Configured does not mean reachable or verified." }));
          output.appendChild(el("div", { class: "grid cols-2 mt-12" }, names.map(function (k) { return clientCard(clients[k], data); })));
          var scope = data.resource_scope || data.contract || {};
          output.appendChild(el("div", { class: "mt-12" }, card("Contract and evidence scope", el("div", {},
            el("div", { class: "muted small", text: "Capability levels: " + ((scope.capability_levels || []).join(", ") || "see documentation") }),
            el("div", { class: "muted small mt-8", text: "Configured: " + ((data.configured || []).join(", ") || "none") + " · Installed/detected: " + ((data.installed || []).join(", ") || "none") }),
            el("div", { class: "muted tiny mt-8", text: "Client skills: not installed in this release. Live reachability needs a diagnostics probe." })
          ))));
        }).catch(function (err) { output.innerHTML = ""; output.appendChild(FT.errorCard(err)); });
      });
    }
  });
})();
