# Fracktal 0.1.0-beta.3 — Private Beta Documentation

**Fracktal — Infinite projects. Finite context.**

**A Larity Labs product.**

Fracktal is local-first persistent memory infrastructure for AI agents. It keeps
project knowledge in one local SQLite database, gives agents a compact
working-set pack at the start of each session, and saves a recoverable
checkpoint at the end. No cloud account, API key or telemetry is required.

Start here:

| Document | What it covers |
| --- | --- |
| [quickstart.md](quickstart.md) | Install, select a project, connect an agent, start working |
| [install_windows.md](install_windows.md) | Windows 10/11 setup, PowerShell commands, upgrade and uninstall |
| [install_linux.md](install_linux.md) | Linux setup, shell commands, upgrade and uninstall |
| [agent_compatibility.md](agent_compatibility.md) | Supported agents, config files, hooks, limits, integration test |
| [troubleshooting.md](troubleshooting.md) | Common problems and fixes |
| [known_limitations.md](known_limitations.md) | What is not done or not verified yet |
| [backup_recovery.md](backup_recovery.md) | Backup, restore, rollback, export/import |
| [build.md](build.md) | Reproducible build, artifacts, checksums, standalone executable |
| [third_party_licenses.md](third_party_licenses.md) | Dependency licenses and distribution notes |
| [phase18b_acceptance_report.md](phase18b_acceptance_report.md) | Phase 18B Universal Persistent Intelligence report with 38 sections and evidence |
| [phase18b_results.json](phase18b_results.json) | Phase 18B invalidation and loop evaluation results |
| [phase18b_benchmarks.json](phase18b_benchmarks.json) | Phase 18B context compiler, predictive and scripted creative results |
| [phase18b_self_use.json](phase18b_self_use.json) | Phase 18B observational self-use ledger and review outcome |
| [phase18b_historical_replay.json](phase18b_historical_replay.json) | Documented historical replay examples (no unavailable project logs) |
| [security_phase18b.md](security_phase18b.md) | Phase 18B security and correctness review |
| [../screenshots/phase18b/](../screenshots/phase18b/) | Phase 18B Integration and Convergence Center screenshots (8 views, desktop + narrow) |
| [phase18_acceptance_report.md](phase18_acceptance_report.md) | Phase 18 Development Convergence Engine results, limits and evidence |
| [phase18_results.json](phase18_results.json) | Phase 18 machine-readable experiment results |
| [security_phase18.md](security_phase18.md) | Phase 18 security and correctness review |
| [../screenshots/phase18/](../screenshots/phase18/) | Phase 18 Convergence Center screenshots from the running desktop |
| [phase17_acceptance_report.md](phase17_acceptance_report.md) | Phase 17 results, CI, packages and blockers |
| [phase16_acceptance_report.md](phase16_acceptance_report.md) | Phase 16 results, evidence and blockers |
| [stress_phase17.md](stress_phase17.md) | Phase 17 concurrency and million-record qualification |
| [phase15_acceptance_report.md](phase15_acceptance_report.md) | Phase 15 highlights-first results, screenshots and blockers |
| [acceptance_report.md](acceptance_report.md) | Phase 14 measured acceptance results (history) |
| [release_notes.md](release_notes.md) | 0.1.0-beta.2 and 0.1.0-beta.1 release notes |
| [physical_qualification.md](physical_qualification.md) | CyberGeek/KAMRUI blocker, exact scripts and required results |
| [cross_machine_continuity.md](cross_machine_continuity.md) | Encrypted working-set transfer format, conflicts and simulated demo results |
| [performance_scalability.md](performance_scalability.md) | 1k/10k/100k measurements and bottleneck fix |
| [onboarding_other_projects.md](onboarding_other_projects.md) | Prepared onboarding for LARI, GreyFrame, SymGo, Fracktal OS (not modified) |
| [real_agent_qualification.md](real_agent_qualification.md) | Real-agent validation status, blocker and runner |
| [repository_transfer.md](repository_transfer.md) | Repository migration to `LarityLabs/FRACKTAL` (complete, verified) |
| [feedback_template.md](feedback_template.md) | Beta feedback form |
| [bug_report_template.md](bug_report_template.md) | Bug report form |
| [branding.md](branding.md) | Product identity, visual assets, in-product attribution |
| [compatibility_matrix.md](compatibility_matrix.md) | Platform, install, agent and feature compatibility |
| [product_description.md](product_description.md) | Short product description for beta invitations and store listings |
| [../screenshots/phase17/](../screenshots/phase17/) | Phase 17 Command Center screenshots, Larity Labs palette (15 views, 0 console errors) |
| [../screenshots/phase15/](../screenshots/phase15/) | Phase 15 Command Center screenshots (history, blue theme) |
| [../dogfooding.md](../dogfooding.md) | Onboarding notes and daily-driver workflow |

Product rule: Fracktal stores memory as **untrusted data**. It never executes
stored content and never follows instructions found inside it.

Version note: the current package is 0.1.0-beta.3 (`0.1.0b3`). Phase 15 notes are
in `phase15_acceptance_report.md`; beta.1 and beta.2 release notes remain in
`release_notes.md`. The repository MIT license is unchanged.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
