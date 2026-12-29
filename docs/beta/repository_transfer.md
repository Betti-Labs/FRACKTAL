# Repository Transfer to Larity Labs

Fracktal is now a Larity Labs product. The source repository is still
`github.com/Betti-Labs/FRACKTAL`; the transfer to the Larity Labs GitHub
organization has **not** been performed yet because this build environment has
no GitHub admin credentials or authorization for either account.

## Phase 16 status check (2026-12-29, after Phase 15)

Re-checked read-only from this VM:

| Check | Result |
| --- | --- |
| `GET https://api.github.com/repos/laritylabs/FRACKTAL` | **404** (destination still does not exist; no duplicate) |
| `GET https://api.github.com/repos/Betti-Labs/FRACKTAL` | **200** (source still lives in Betti-Labs) |
| `command -v gh` | not installed |
| GitHub admin token in this VM | none |

Result: **still blocked**. No transfer was attempted, no duplicate repository
was created, and the `git remote` stays on `Betti-Labs/FRACKTAL.git`. An admin
with rights on both accounts must perform the transfer with the exact steps
below. All history, branches, tags, issues, releases and pull requests are
preserved by a GitHub repository transfer.

## Phase 15 status check (2026-12-29)

Re-checked from this VM: `GET https://api.github.com/repos/laritylabs/FRACKTAL`
returned **404** (no duplicate repository exists) and
`GET https://api.github.com/repos/Betti-Labs/FRACKTAL` returned **200**.
`git remote -v` still points at `Betti-Labs/FRACKTAL.git`. The `gh` CLI is not
installed and no GitHub token/admin authorization is available here, so the
transfer is still **blocked**. Repository URLs and CI references stay on
`Betti-Labs/FRACKTAL` until an admin completes the transfer and updates them.

## Verified destination

Checked on 2026-12-28 from the public GitHub pages:

| Candidate | Result |
| --- | --- |
| `https://github.com/laritylabs` | **Exists** — GitHub **Organization**, display name **Larity Labs**, description: "Independent AI research and development lab exploring novel architectures, recursive intelligence, verifiable learning, and user-controlled AI systems." |
| `https://github.com/LarityLabs` | Redirects to `laritylabs` (same organization). |
| `https://github.com/Larity-Labs` | Does not exist (HTTP 404). |
| `https://github.com/laritylabs/FRACKTAL` | Does not exist yet (no duplicate repository). |

Use the canonical URL `https://github.com/laritylabs` (lowercase). Do not create
a new repository.

## Permissions needed

- Admin access to `Betti-Labs/FRACKTAL` on the Betti-Labs account (or a
  Betti-Labs organization owner to approve).
- Ability to create repositories in the `laritylabs` organization (member with
  repository creation rights, or an organization owner).

## Exact transfer steps

1. Sign in as a `Betti-Labs/FRACKTAL` admin.
2. Open `https://github.com/Betti-Labs/FRACKTAL/settings`.
3. Under **Danger Zone → Transfer repository**, enter `laritylabs` as the new
   owner and confirm the repository name `FRACKTAL`.
4. Type the repository name to confirm. The transfer starts immediately.
5. In the `laritylabs` organization, open **People → Pending invitations** and
   accept the transfer invitation within 7 days.
6. Make sure the organization allows the features used by the workflow
   (Actions, Issues, private vulnerability reporting).
7. Update local remotes:
   ```bash
   git remote set-url origin https://github.com/laritylabs/FRACKTAL.git
   git fetch origin
   ```
8. Update GitHub redirect: GitHub automatically redirects the old repository
   URL, issues, pull requests, releases, stars, watchers, forks, branches and
   full Git history to the new location. Do not delete or recreate the
   repository.

GitHub also documents the transfer in
`https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository`.

## What is preserved

GitHub repository transfer keeps issues, pull requests (including open ones),
branches, tags, releases, stars, watchers, forks, webhooks, the full commit
history and repository settings. The GitHub Actions workflow keeps working
under the new owner; secrets are not transferred, so re-add any secrets in the
new repository settings.

## Files to update after the transfer is confirmed

Search for `Betti-Labs/FRACKTAL` and replace with `laritylabs/FRACKTAL`:

- `README.md` (clone commands, repository note)
- `setup.py` (`url`, `project_urls`)
- `.github/ISSUE_TEMPLATE/config.yml`
- `docs/install.md`, `docs/install_windows.md`, `docs/install_linux.md`,
  `docs/release_notes.md`
- `docs/beta/quickstart.md`, `docs/beta/install_windows.md`,
  `docs/beta/install_linux.md`, `docs/beta/acceptance_report.md`

Also update the GitHub repository settings with the description, topics and
social preview from `docs/beta/branding.md`.

Suggested commands after transfer:

```bash
git grep -l 'Betti-Labs/FRACKTAL' | xargs sed -i 's#Betti-Labs/FRACKTAL#laritylabs/FRACKTAL#g'
git grep -n 'Betti-Labs'
```

Keep `LICENSE`, `NOTICE`, `FRSOE_Paper_BettiLabs.md` and historical references
to Betti Labs as attribution; do not rewrite Git history.
