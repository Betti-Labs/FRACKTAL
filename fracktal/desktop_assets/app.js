/* Fracktal Desktop router and boot. Offline single-page app; all data is rendered as text. */
(function () {
  "use strict";
  var FT = window.FT;
  var $ = FT.$, $$ = FT.$$, el = FT.el, api = FT.api, state = FT.state;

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

  function renderRoute() {
    var route = parseHash();
    var config = FT.views[route.view];
    if (!config) {
      route.view = "dashboard";
      config = FT.views.dashboard;
    }
    var seq = ++state.renderSeq;
    var title = config.title || route.view;
    if (route.view === "projects" && route.id) title = "Project: " + route.id;
    var titleEl = $("#page-title");
    if (titleEl) titleEl.textContent = title;
    var subEl = $("#page-subtitle");
    if (subEl) subEl.textContent = config.subtitle || "";
    var crumbEl = $("#page-crumb");
    if (crumbEl) crumbEl.textContent = config.crumb || "FRACKTAL";
    $$("#nav a").forEach(function (a) {
      a.classList.toggle("active", a.getAttribute("data-view") === route.view);
    });
    try {
      var result = config.render(seq, route);
      if (result && typeof result.then === "function") {
        result.catch(function (err) {
          if (seq === state.renderSeq) {
            FT.setView(FT.errorCard(err));
          }
        });
      }
    } catch (err) {
      FT.setView(FT.errorCard(err));
    }
  }
  FT.renderRoute = renderRoute;

  function showFatal(message) {
    FT.setView(FT.el("div", { class: "card" },
      FT.el("h2", { text: "Cannot connect to Fracktal Desktop" }),
      FT.el("div", { class: "dim", text: message }),
      FT.el("div", { class: "hint mt-8", text: "Re-open the URL printed by `fracktal desktop` (it contains a fresh access token)." })
    ));
  }

  function boot() {
    var refreshBtn = $("#refresh-btn");
    if (refreshBtn) refreshBtn.addEventListener("click", function () { state.projects = null; renderRoute(); });
    window.addEventListener("hashchange", renderRoute);
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") FT.closeModal(); });
    api("/api/session").then(function (session) {
      state.csrf = session.csrf_token;
      state.version = session.version || "";
      if (session.product) state.product = session.product;
      var versionLabel = $("#version-label");
      if (versionLabel) versionLabel.textContent = "Fracktal Desktop v" + state.version;
      var footVersion = $("#foot-version");
      if (footVersion) footVersion.textContent = "v" + state.version;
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
