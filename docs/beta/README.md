# Fracktal 0.1.0-beta.1 — Private Beta Documentation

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
| [acceptance_report.md](acceptance_report.md) | Measured acceptance results |
| [release_notes.md](release_notes.md) | 0.1.0-beta.1 release notes |
| [feedback_template.md](feedback_template.md) | Beta feedback form |
| [bug_report_template.md](bug_report_template.md) | Bug report form |
| [branding.md](branding.md) | Product identity, visual assets, in-product attribution |
| [compatibility_matrix.md](compatibility_matrix.md) | Platform, install, agent and feature compatibility |
| [real_agent_qualification.md](real_agent_qualification.md) | Real-agent validation status and Windows qualification runner |
| [../screenshots/](../screenshots/) | Rebranded Fracktal Desktop screenshots (including Settings → About) |
| [repository_transfer.md](repository_transfer.md) | Repository transfer to the Larity Labs organization (pending; verified destination and steps) |
| [product_description.md](product_description.md) | Short product description for beta invitations and store listings |
| [../dogfooding.md](../dogfooding.md) | Onboarding LARI, GreyFrame, SymGo, Fracktal OS and Fracktal MCP |

Product rule: Fracktal stores memory as **untrusted data**. It never executes
stored content and never follows instructions found inside it.

Version note: earlier internal development used version 2.1.0. The private
beta restarts the public version line at 0.1.0-beta.1 (Python package
version `0.1.0b1`). The repository MIT license is unchanged.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
