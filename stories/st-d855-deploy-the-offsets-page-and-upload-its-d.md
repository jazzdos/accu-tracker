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

## Implementation Plan

# st-d855 plan: deploy the offsets page and upload its data from luminosity

Operational story. No source or test changes; the only repo file touched is `docs/ops-log.md`. "Tests" are the acceptance checks, each named below.

## State verified at planning time (2026-11-19, worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-d855`, branch `story/st-d855` at fe38f8f = local main)
- `origin/main` is 5828238; local main fe38f8f is 10 commits ahead and a fast-forward of it. The range includes 4a8699e (st-60a1, the offsets page), a7a9c7c (st-0d50, offsets export) and 503680b (st-0a5f, offsets row `redistribute_public` true). The range changes `site/index.html`, `site/offsets.html`, `site/offsets.js` and `site/style.css`, so `.github/workflows/site.yml` (paths `site/**`) will trigger on the push. The latest site.yml run is 7b4656b of 2026-11-14 (success).
- Luminosity (read-only ssh checks): `~/projects/accu-tracker` is on branch `main` at 3567eef (an ancestor of origin/main and main), the tree is clean, no accu-tracker process is running, and the timer's next run is Wed 2026-12-02 15:30 AEDT (nearly two weeks away). The unit's environment is `ACCU_TRACKER_DATA=/mnt/data/accu-tracker`, `PATH=/home/jarrod/micromamba/envs/accu-tracker/bin:...`, `ACCU_TRACKER_UPLOAD_BUCKET=jazzdos-accu-tracker-data`, `ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=E4JUOXE3BTAS2`, and `AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader`, which loads `~/.config/credstore/accu-tracker-aws-uploader`. For a manual run, point `AWS_SHARED_CREDENTIALS_FILE` at that credstore file, as `system/README.md` "Manual export and upload" does. `/mnt/data/accu-tracker/logs/st-d855` does not exist yet.
- `accu-tracker export` prints `<logical> -> <path>` per file and `manifest -> <path>`; `manifest.json` `files.<logical>` entries carry `file`, `sha256`, `rows`, `as_of`, `generated_at`, and offsets skips go under `skipped.offsets`. `accu-tracker upload` prints `uploaded <key>`, `skipped <key> (already present)`, `manifest -> <key>` and `invalidation <id> for /data/*`.
- Story CLI: `story note <id> --body <text>`, `story park <id> --question <text>`, `story done <id>`. Config merge mode is `self`.
- The story acceptance criterion "commit time precedes the first file in the logs dir" means the step 1 commit must exist before anything is created under `/mnt/data/accu-tracker/logs/st-d855/`, including the backup copy.

## Steps (strictly sequential; each is its own batch)
1. Write the pre-run ops-log entry (date 2026-11-19, host luminosity; what, why, backup path) at the end of `docs/ops-log.md` and commit it alone on `story/st-d855`. Proves: the first acceptance criterion's ordering.
2. `git push origin main` from the worktree, then watch the site.yml run to success. Proves: `git rev-parse origin/main` equals local main (containing 4a8699e), and the site.yml run shows `success` for a commit at or after the merge. Record the run id.
3. On luminosity: re-check no run and the timer is over an hour away, `git pull --ff-only`, confirm HEAD equals origin/main and the tree is clean, back up the current export manifest, then run `accu-tracker export` and `accu-tracker upload` with logs in `/mnt/data/accu-tracker/logs/st-d855/`. Verify `manifest.json` has the three offsets entries and no `skipped.offsets`. Stop and park on any failure or skip.
4. Write the outcome ops-log entry as a second commit, run `story done st-d855`, `git push origin main`, and confirm `git rev-parse origin/main` equals local main.

## Failure rule
If the export manifest names an offsets skip reason, or any step exits non-zero, stop. Record it with `story note st-d855 --body ...`, park with `story park st-d855 --question ...`, and do not retry with changed settings.
Nothing else on luminosity changes: no unit, timer, crontab or `.env` edit, no install, no fetch. Nothing on the Mac downloads data (`gh run list` and `gh run view` are fine).

## Implementation Notes

- 2026-11-18T16:35:59.131Z: Execution deviation from the planner's t4: build-flow runs t1 (pre-run ops-log entry and commit), t2 (push main, wait for site.yml), t3 (luminosity pull, export, upload) and t4 (outcome ops-log entry and commit) in order as one batch, each with a guard that stops if an earlier step did not complete. story done and the final push of main move out of t4 to the orchestrator after the workflow returns, because story done tears down the worktree that build-flow's review and verification still need. Build-flow run wf_32a841d5-8c2.
- 2026-11-18T16:59:46.078Z: Build-flow wf_32a841d5-8c2 done. Pushed main 5828238..fe38f8f; site.yml run 44349100185 success on fe38f8f. Luminosity fast-forwarded 3567eef to fe38f8f, clean. accu-tracker export exit 0: offsets-3e72071a.geojson 729251 B 557 features (fund_only_offsets 0), offset-trend-1ae45c05.json 608919 B 5520 rows, offset-overlap-08158a71.json 1733 B 7 rows, offsets_as_of 2026-11-15, skipped {}. accu-tracker upload exit 0: 3 offsets files uploaded, 10 skipped as present, data/manifest.json written, invalidation I5XQBGPHQW79ZH6UELN598FCXE. Logs /mnt/data/accu-tracker/logs/st-d855. Ops-log commits 128488e (pre-run, 16:35:52Z, before first log mtime 16:37:17Z) and c075f22 (outcome). Final verification: ruff, format, mypy clean; pytest 1417 passed, 1 skipped.
