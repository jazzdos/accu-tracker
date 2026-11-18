---
id: st-d855
title: Deploy the offsets page and upload its data from luminosity
type: chore
epic: st-94ef
priority: P1
depends_on: [st-0a5f, st-0d50, st-60a1]
touches: [docs/ops-log.md]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---
## Description

Put the offsets page and its data on the site now rather than at the 2 December timer run (epic; design `docs/plans/2026-11-18-offsets-page-design.md`, section "Data flow and going live"). Jarrod approved on 2026-11-18 the push of main, the fast-forward of the luminosity checkout and a manual `accu-tracker export` and `accu-tracker upload` there. Nothing else on luminosity changes: no unit file, timer, crontab or `.env` edit, no install, no fetch.

Order:

1. Write the ops-log entry in `docs/ops-log.md` first (format of the 2026-11-18 luminosity entries at the end of the file: what, why, backup path) and commit it alone on the story branch.
2. Push main to origin (`git push origin main`); main already holds the three code stories. The push deploys the page through `.github/workflows/site.yml` (runs on changes under `site/**`). Wait for that run to succeed (`gh run watch` or `gh run list`).
3. On luminosity (`ssh luminosity`; `luminosity.local` if Tailscale is down): first check that no accu-tracker run is in progress with `ps -eo pid,args | grep "[a]ccu-tracker"` (a plain `pgrep -f` matches the ssh command itself) and that the timer's next run (`systemctl --user list-timers accu-tracker.timer`) is more than an hour away. Never interrupt a run in progress. Then `git -C ~/projects/accu-tracker pull --ff-only` to the pushed main.
4. Export and upload with the environment the unit uses (read `~/.config/systemd/user/accu-tracker.service` for `Environment=`/`EnvironmentFile=`; `system/README.md` "Publishing" covers the variables; data root `ACCU_TRACKER_DATA=/mnt/data/accu-tracker`, bucket `jazzdos-accu-tracker-data`, distribution `E4JUOXE3BTAS2`). Run `accu-tracker export` and then `accu-tracker upload`, saving their output to `/mnt/data/accu-tracker/logs/<story id>/`.
5. Add an outcome entry to `docs/ops-log.md` (commands, exit codes, file names and sizes, the deploy run id, the log path) as a second commit on the story branch, then `story done`, then push main again so origin carries both entries.

The Mac is on a metered connection: run nothing on the Mac that downloads data. `gh run list` / `gh run view` are fine.

If the export skips the offsets files (the manifest names a skip reason) or any step fails, stop, record what happened with `story note`, and park the story with the question of how to proceed; do not retry with changed settings.

## Acceptance Criteria

- [ ] `docs/ops-log.md` has a new luminosity entry naming this story, the pull, `accu-tracker export` and `accu-tracker upload`, in a commit whose time precedes the first file in `/mnt/data/accu-tracker/logs/<story id>/`.
- [ ] Before the luminosity steps, `git rev-parse origin/main` equals a local main that contains the offsets page story's merge.
- [ ] `gh run list --workflow site.yml --limit 1 --json conclusion,headSha` shows `success` for a commit at or after that merge.
- [ ] On luminosity, `git -C ~/projects/accu-tracker rev-parse HEAD` equals that origin/main, and `git status --porcelain` there is empty.
- [ ] The export's `manifest.json` on luminosity has `offsets`, `offset-trend` and `offset-overlap` entries with no offsets skip reason; the outcome entry records each file name, its byte size and the feature or row count (557 offsets less the fund-only ones, 7 overlap rows for as_of 2026-11-15, unless the data has changed).
- [ ] `accu-tracker upload` exits 0, and its saved output lists the three offsets files and `manifest.json` and a CloudFront invalidation id.
- [ ] A second `docs/ops-log.md` entry records the outcome (commands, exit codes, file names and sizes, deploy run id, log path), and after `story done` `git rev-parse origin/main` equals local main.
