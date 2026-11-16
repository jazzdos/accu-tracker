# Ops log

An entry is written here BEFORE editing any unit file, crontab, compose file or .env on a host, per `profiles/ops.md` in the standards repo.

```text
date: 2026-11-03
host: luminosity
what: Install accu-tracker.service and accu-tracker.timer as user units with system/install.sh, publishing on (--upload-bucket jazzdos-accu-tracker-data, --distribution-id E4JUOXE3BTAS2). Timer fires on the 2nd of each month at 04:30 UTC. Data root /mnt/data/accu-tracker. Credentials ~/.config/credstore/accu-tracker-kuma-push-url and ~/.config/credstore/accu-tracker-aws-uploader. Then one manual start of the service to check it.
why: The monthly run was never installed, so the register history and the site data on luminosity would not refresh on their own. Jarrod asked for the install on 2026-11-03.
backup path: none; neither unit existed on the host before this change, checked in ~/.config/systemd/user on 2026-11-03.
```

```text
date: 2026-11-06
host: luminosity
what: Remove " --publish" from ExecStart= in ~/.config/systemd/user/accu-tracker.service, edited in place, then systemctl --user daemon-reload. Every other line stays, including the bucket and distribution Environment= lines and the credentials, so publishing comes back by re-running system/install.sh with --upload-bucket and --distribution-id. The timer is not changed.
why: Jarrod chose no publish on 2026-11-05 and asked for the removal on 2026-11-06. With --publish, the 2 Dec run would export and upload the project_area vegetation trend rows if the register or boundaries changed.
backup path: ~/.config/systemd/user/accu-tracker.service.bak-20261106 on luminosity.
```

```text
date: 2026-11-06
host: luminosity
what: Stop the Milestone 2 full Sentinel-2 run (transient scope m2-full-s2, tmux m2-full) once a project's results and bytes-report row are written (logs/m2-full/stop_at_boundary.sh). Fast-forward ~/projects/geospatial-framework from bbf62e5 to c4ea4d0 and ~/projects/accu-tracker from d537b2b to the commit carrying this entry. Set EXPECTED_HEAD in /mnt/data/accu-tracker/logs/m2-full/guard.sh to the new accu head. Restart the same 190 ids with accu-tracker s2 run --threads 8 in the same scope (MemoryMax=4G, MemorySwapMax=0) with --cap-gb 600 less the GiB measured before the stop. The watcher restarts with the same full-start.marker and full-rx-baseline, so its 450e9 B measured and 500e9 B received limits cover both stretches. No unit file, crontab, compose file or .env changes.
why: The run read serially (odc-stac given no pool) at about 1.7 MB/s, a projected 46 hours. geoframe c4ea4d0 adds a pool parameter to load_ard and accu-tracker st-57e1 adds s2 run --threads. Jarrod approved on 2026-11-06. Fall back to --threads 4 if memory nears 4 GB, or to --threads 1 if the rate does not rise.
backup path: /mnt/data/accu-tracker/logs/m2-full/guard.sh.bak-20261106 and /mnt/data/accu-tracker/logs/m2-full/vegetation_trend.pre-threads.parquet on luminosity.
```

```text
date: 2026-11-06
host: luminosity
what: Switch the Milestone 2 full run from --threads 8 to --threads 16. logs/m2-full/switch.sh stops m2-full-s2 at the next project boundary (stop_at_boundary.sh), waits for the m2-full and m2-full-watch sessions to end, then runs restart.sh 16 with --cap-gb 600 less the GiB measured since full-start.marker. Clones, guard.sh, scope limits (MemoryMax=4G, MemorySwapMax=0) and watcher limits are unchanged. No unit file, crontab, compose file or .env changes.
why: At 8 threads the run held 4 to 7 MB/s at 60 to 69% of one core and 1.85 GiB memory, so it still waits on round trips. Jarrod approved 16 threads on 2026-11-06. Fall back to --threads 8 if memory nears 4 GB or the rate does not rise.
backup path: none needed; restart.sh copies the results file to logs/m2-full/vegetation_trend.pre-threads-16.parquet before the run.
```

```text
date: 2026-11-06
host: luminosity
what: The 16-thread switch in the previous entry did not run: the run had already been OOM-killed at 15:16:12 AEDT (cgroup oom-kill at MemoryMax=4G, exit 137) while loading EOP101137 at --threads 8. Restart with --threads 16 and --cap-gb 555 (600 less the 44.7 GiB measured since full-start.marker) on logs/m2-full/full-ids-185.txt, which is full-ids.txt without ERF204079, EOP101137, EOP101139, EOP101138 and ERF200644. Their largest load units (2.3M to 10.9M px) need more than 4 GiB when loaded unchunked. restart.sh gains optional IDS_FILE and EXPECTED_COUNT arguments. Scope limits, watcher limits, start marker, rx baseline, clones and guard.sh are unchanged. No unit file, crontab, compose file or .env changes.
why: Jarrod approved on 2026-11-06 leaving the five projects out until st-ff39 (dask-chunked loads) lands, as with ERF103442.
backup path: /mnt/data/accu-tracker/logs/m2-full/restart.sh.bak-20261106 on luminosity; full-ids.txt is unchanged.
```

```text
date: 2026-11-06
host: luminosity
what: Switch the Milestone 2 full run back from --threads 16 to --threads 8 at the next project boundary, on full-ids-185.txt with --cap-gb 600 less the GiB measured since full-start.marker. stop_at_boundary.sh now counts project lines only after the last "accu-tracker s2 run" header in 03-full.log, so it compares the current stretch's lines with the current report's rows (counting the whole log, it would never have stopped). switch.sh gains optional IDS_FILE and EXPECTED_COUNT arguments passed to restart.sh. The earlier vegetation_trend.pre-threads-8.parquet is kept as vegetation_trend.pre-threads-8-1358.parquet. Scope limits, watcher limits, start marker, rx baseline, clones and guard.sh are unchanged. No unit file, crontab, compose file or .env changes.
why: Over 30 minutes at 16 threads the host received about 3.4 MB/s (watcher counter, 20 minutes) at 80 to 89% of one core, against about 5.3 MB/s at 60 to 69% at 8 threads, with one 4-minute stall near zero. Memory peaked at 1.94 GB. Jarrod's approval of 16 threads on 2026-11-06 included falling back to 8 if the rate got worse.
backup path: stop_at_boundary.sh.bak-20261106 and switch.sh.bak-20261106 in /mnt/data/accu-tracker/logs/m2-full on luminosity.
```

```text
date: 2026-11-06
host: luminosity
what: The boundary stop in the previous entry worked (17:19:59 AEDT, after ERF101367), but switch.sh exited 5 without restarting: run in a tmux session named m2-full-switch, its `tmux has-session -t m2-full` check matched its own session by prefix (tmux 3.4 tries an exact name, then a prefix) and waited out its 180 s. Restarted by hand at 17:24:21 AEDT with restart.sh 8 548 full-ids-185.txt 185 (600 less the 51.4 GiB measured since full-start.marker). switch.sh now uses exact targets (`-t =m2-full`, `-t =m2-full-watch`). No unit file, crontab, compose file or .env changes.
why: Complete the approved fallback to --threads 8, and keep switch.sh usable for a later boundary stop.
backup path: switch.sh.bak-20261106 in /mnt/data/accu-tracker/logs/m2-full on luminosity (before both switch.sh changes).
```

```text
date: 2026-11-07
host: luminosity
what: The Milestone 2 full run's last stretch (restart.sh 8 548 full-ids-185.txt 185) ended at 01:39:11 AEDT, exit 0: 153 projects, estimated 311.9 GB, measured 176.6 GB, ratio 0.566, failed project-years 2 (APIError: ERF185455, ERF193380). Its scope memory.peak was 4,006,834,176 B under MemoryMax=4G, with no OOM kill. logs/m2-full/retry.sh reran the two with accu-tracker s2 run --only ERF185455 ERF193380 --retry-failed --cap-gb 10 --threads 8 in a transient scope m2-retry-s2 (MemoryMax=4G, MemorySwapMax=0): both ok, estimated 312.5 MB, measured 386.9 MB, ratio 1.238, exit 0 at 02:03:09. curated/vegetation_trend.parquet then held 1850 rows for 185 projects, all ok, with no duplicate project-years. logs/m2-full/after.sh (tmux m2-after) checked guard.sh, copied accu.duckdb, then ran accu-tracker load (vegetation_trend 1850, register_snapshots 37057, boundaries 2557, cea 47), accu-tracker dbt snapshot-all (14 register dates) and accu-tracker dbt build (16 models, 1 snapshot, 63 tests pass, 0 warnings), each exit 0, finished 02:07:50. marts.fct_vegetation_trend has 1850 rows (2017 to 2026) and marts.fct_vegetation_summary 185. Since full-start.marker the watcher counted 244.7 GB measured and 264.8 GB received by the host. No export or upload. The clone stays at 200c06d. No unit file, crontab, compose file or .env changes.
why: Finish Milestone 2 for the 185 projects whose load units fit 4 GiB unchunked, under the after-run plan Jarrod approved on 2026-11-06 (retry the failed rows, then load, snapshot-all and build, with no export or upload). The other six subset projects (ERF103442, ERF204079, EOP101137, EOP101139, EOP101138, ERF200644) need st-ff39 on luminosity and a download decision from Jarrod.
backup path: /mnt/data/accu-tracker/logs/m2-full/vegetation_trend.pre-retry.parquet and /mnt/data/accu-tracker/logs/m2-full/accu.pre-m2-load.duckdb on luminosity.
```

```text
date: 2026-11-12
host: luminosity
what: Run Sentinel-2 for five of the six subset projects left out of the Milestone 2 full run: ERF200644, EOP101138, EOP101139, EOP101137 and ERF204079, in that order, 2017 to 2026. ERF103442 is not run. Scripts are in /mnt/data/accu-tracker/logs/m2-six (run.sh, watch.sh, guard.sh), started in tmux m2-six. run.sh calls accu-tracker s2 run --only <id> --years <year> --threads 2 --memory-gb 2.5 --yes once per project-year, each in a fresh transient scope m2-six-s2 (MemoryMax=4G, MemorySwapMax=0), because s2 run writes results once per project per invocation and a kill would otherwise lose a whole project. Each call gets --cap-gb equal to 125 GB less the bytes measured since start.marker, so the run stops at 125e9 B measured. watch.sh stops it when the host has received 170e9 B since rx-baseline, and logs the scope's anon and file memory. guard.sh expects the clone at c38349b, clean, and the stories-accu session idle. After an abnormal exit (an OOM kill is 137) the rest of that project is skipped; two projects in a row end the run. No load, dbt, export or upload in this step. No unit file, crontab, compose file or .env changes.
why: Jarrod approved the download for the six projects on 2026-11-12. The offline estimate (s2 estimate, 25 observations) is 461.4 GB for the six: ERF103442 358.6 GB with all three units chunked, the other five 102.9 GB. ERF103442 is held for a separate decision because its estimate alone is above the 245 GB the other 185 projects measured, and chunked reads add up to 4x by arithmetic. This is the first real run of the chunked load path (st-ff39). --memory-gb 2.5 under the 4 GiB limit leaves room for the gap seen on 2026-11-07, when the scope peaked at 3.73 GiB against a model figure near 1.3 GiB. --threads 2 gives 1024 px chunks (2.25x extra reads by arithmetic) where 8 would give 512 px (4x).
backup path: /mnt/data/accu-tracker/logs/m2-six/vegetation_trend.pre-six.parquet on luminosity, copied by run.sh before the first call.
```

```text
date: 2026-11-12
host: luminosity
what: The run in the previous entry ended at 18:00:28 AEDT with run.sh exit 2. After 43 project-years the bytes measured since start.marker stood at 120.5e9 B, so the next call got --cap-gb 4 and s2 run refused to start ERF204079 2020 (estimate 5.4 GB in the CLI's binary units). The 43 calls before it all exited 0 with no failed project-years and no OOM kill: ERF200644, EOP101138, EOP101139 and EOP101137 for 2017 to 2026, and ERF204079 for 2017 to 2019. From the byte reports, in decimal GB: estimated 69.6, measured 120.5, ratio 1.731. The host received 132.7 GB since rx-baseline. Per-call scope memory.peak ran from 1.80 to 3.73 GiB under MemoryMax=4G. curated/vegetation_trend.parquet then held 1893 rows for 190 projects, all ok, with no duplicate project-years. logs/m2-six/after.sh (tmux m2-six-after) checked guard.sh, copied accu.duckdb, then ran accu-tracker load (vegetation_trend 1893, register_snapshots 37057, boundaries 2557, cea 47) and accu-tracker dbt build (passed), each exit 0, finished 18:04:07. marts.fct_vegetation_trend has 1893 rows for 190 projects (2017 to 2026) and marts.fct_vegetation_summary 190. No snapshot-all, because no register capture changed. No export or upload. The clone stays at c38349b. No unit file, crontab, compose file or .env changes.
why: Record the outcome of the run Jarrod approved on 2026-11-12. The estimates in the previous entry are in the CLI's binary units; in decimal GB the six are 495.4, ERF103442 385.0 and the other five 110.5. Still open, each waiting on Jarrod: ERF204079 for 2020 to 2026 (estimate 40.6 GB decimal; its first three years measured 17.8 GB against 17.5 estimated), which needs a higher ceiling than the 125e9 B this run was given, and ERF103442.
backup path: /mnt/data/accu-tracker/logs/m2-six/vegetation_trend.pre-six.parquet and /mnt/data/accu-tracker/logs/m2-six/accu.pre-six-load.duckdb on luminosity.
```

```text
date: 2026-11-14
host: luminosity
what: Run ERF204079 for 2020 to 2026 (7 project-years), the years the 2026-11-12 run did not reach. Scripts in /mnt/data/accu-tracker/logs/m2-erf204079 (run.sh, watch.sh, guard.sh, after.sh), derived from those in logs/m2-six: one accu-tracker s2 run per project-year in a transient scope (MemoryMax=4G, MemorySwapMax=0) at --threads 2 --memory-gb 2.5, as before. Ceiling 60e9 B measured, summed from the byte reports written since this run's start.marker; a year starts only while 12e9 B remain under the ceiling, so one more year cannot take the total past it. The watcher stops the run at 75e9 B received by the host. Then after.sh: copy accu.duckdb, accu-tracker load, accu-tracker dbt build. No export or upload. ERF103442 is not run: Jarrod chose on 2026-11-14 to leave it out. No unit file, crontab, compose file or .env changes.
why: Jarrod approved finishing ERF204079 with a 60 GB ceiling on 2026-11-14. The estimate for the seven years is 40.6 GB decimal. In the 2026-11-12 run the other four projects measured 1.31 to 1.40 times as much per year over 2020 to 2026 as over 2017 to 2019, so 54 to 58 GB is expected here and the ceiling may leave 2026 not started.
backup path: /mnt/data/accu-tracker/logs/m2-erf204079/vegetation_trend.pre-erf204079.parquet (written by run.sh at start) and /mnt/data/accu-tracker/logs/m2-erf204079/accu.pre-erf204079-load.duckdb (written by after.sh) on luminosity.
```

```text
date: 2026-11-14
host: luminosity
what: The run in the previous entry ended at 14:44:36 AEDT with run.sh exit 0. All seven calls (ERF204079 for 2020 to 2026) exited 0 with no failed project-years and no OOM kill. From the byte reports, in decimal GB: estimated 40.8, measured 54.8 (54,822,237,278 B), ratio 1.343; per year the ratio ran from 0.842 (2022) to 1.700 (2025). 2026 started with 45.8e9 B measured, 14.2e9 B under the ceiling, and measured 9.1e9 B. The host received 57.8 GB since rx-baseline, under the watcher's 75e9 B stop. Per-call scope memory.peak ran from 2.27 to 3.51 GiB under MemoryMax=4G. curated/vegetation_trend.parquet then held 1900 rows for 190 projects, all ok, with no duplicate project-years. logs/m2-erf204079/after.sh (tmux m2-erf204079-after) checked guard.sh, copied accu.duckdb, then ran accu-tracker load (vegetation_trend 1900, register_snapshots 37057, boundaries 2557, cea 47) and accu-tracker dbt build (passed), each exit 0, finished 14:46:09. marts.fct_vegetation_trend has 1900 rows for 190 projects, ten years each (2017 to 2026), and marts.fct_vegetation_summary 190. No snapshot-all, because no register capture changed. No export or upload. The clone stays at c38349b. No unit file, crontab, compose file or .env changes.
why: Record the outcome of the run Jarrod approved on 2026-11-14. The 40.6 GB estimate in the previous entry came from the CLI's rounded 5.4 a year; the byte reports give 5,832,704,000 B a year, 40.8 GB for the seven. With this run the 2017 to 2026 Sentinel-2 run is finished on luminosity for 190 of the 191 subset projects. ERF103442 is left out at Jarrod's choice (2026-11-14).
backup path: /mnt/data/accu-tracker/logs/m2-erf204079/vegetation_trend.pre-erf204079.parquet and /mnt/data/accu-tracker/logs/m2-erf204079/accu.pre-erf204079-load.duckdb on luminosity.
```

```text
date: 2026-11-14
host: luminosity
what: Publish the site data by hand from ~/projects/accu-tracker at 73d7d2c: accu-tracker export (exit 0), then accu-tracker upload (exit 0) to s3://jazzdos-accu-tracker-data/data/ with the uploader key in ~/.config/credstore/accu-tracker-aws-uploader, as system/README.md describes under Manual export and upload. The export wrote trend.parquet with 1430 rows and trend-by-project.json with 143 projects (EPSG:3577, 10 m), withheld 470 CEA-masked rows (47 projects) and skipped cea.geojson because the CEA source row was still false, and wrote 49 register changes for the register of 2026-10-20. The upload put five new files (changes JSON and Parquet, projects Parquet, both trend files), skipped four already present, wrote data/manifest.json last (generated 2026-11-14T04:19:40Z) and created invalidation I6DJGGMC3KDEXHINZRNFZKPT7T for /data/*. Logs in /mnt/data/accu-tracker/logs/publish-20261114 (01-export.log, 02-upload.log). The site still answers an anonymous request with 401 and a Basic challenge. No unit file was changed.
why: Jarrod approved publishing on 2026-11-14, replacing the no publish assumption of 2026-11-05 (notes of story st-cc44). The site had held the export of 2026-11-03, which had no trend rows. This is the first publish of the Milestone 2 vegetation trend. A second export and upload follows once the CEA rows are set to true.
backup path: /mnt/data/accu-tracker/logs/publish-20261114/manifest.pre-publish.json on luminosity (the export manifest of 2026-11-03). The data bucket is versioned, and the files that manifest names are still in the bucket and in reports/export.
```

```text
date: 2026-11-14
host: luminosity
what: Fast-forward ~/projects/accu-tracker from 73d7d2c to 13de60a, then re-run system/install.sh --upload-bucket jazzdos-accu-tracker-data --distribution-id E4JUOXE3BTAS2 to put " --publish" back on ExecStart= in ~/.config/systemd/user/accu-tracker.service. Checked before the change: the installed service differs from the script's rendering in that one flag only, and the installed timer is identical to its rendering. install.sh rewrites both unit files, then runs systemctl --user daemon-reload and enable --now accu-tracker.timer. It does not start the service.
why: Jarrod approved publishing on 2026-11-14, which replaces the no publish choice of 2026-11-05 that the removal of 2026-11-06 followed. He also chose that a warned mass change still publishes (st-37fb, merged in 13de60a). With --publish back, the timer run of 2026-12-02 15:30 AEDT exports, uploads and invalidates after the dbt build.
backup path: ~/.config/systemd/user/accu-tracker.service.bak-20261114 on luminosity (the unit without --publish), copied before install.sh runs. accu-tracker.service.bak-20261106 (the unit with --publish, as installed on 2026-11-03) stays in place.
```

```text
date: 2026-11-14
host: luminosity
what: Fast-forward ~/projects/accu-tracker from 13de60a to 17f6e3b (st-7eb6: both CEA rows in data/SOURCES.md are redistribute_public true), then publish the site data by hand a second time: accu-tracker export (exit 0), then accu-tracker upload (exit 0) to s3://jazzdos-accu-tracker-data/data/ with the uploader key in ~/.config/credstore/accu-tracker-aws-uploader, as system/README.md describes under Manual export and upload. The export withheld 0 CEA-masked rows and wrote trend.parquet with 1900 rows, trend-by-project.json with 190 projects (EPSG:3577, 10 m) and cea.geojson with 47 features (cea_as_of 2026-10-20), for the register of 2026-10-20. The upload put three new files (cea-49123ecd.geojson, trend-b5b2eb8e.parquet, trend-by-project-795e9f96.json), skipped seven already present, wrote data/manifest.json last (generated 2026-11-14T12:47:15Z) and created invalidation I84D115D60MDP9TFKBJ5FOTXEE for /data/*. The manifest read through the site with the basic-auth login matches the export, and the three new files answer 200 there. Then accu-tracker preflip --site site/ --export /mnt/data/accu-tracker/reports/export ran twice. With the deny terms jarrodbaker, jarrod, luminosity, susanna and lux it exited 1 on two hits for the first name alone, with the sources and attribution checks passing: site/README.md line 63, which names the decision of 2026-11-14 and which the site workflow leaves out of the deploy (--exclude "README.md"); and export/changes-945f0623.json, the superseded changes file of 2026-11-03, where it is the first name of a proponent of project ERF101260 in the public register, another person. With the deny terms jarrodbaker, "jarrod baker", jarrodbaker3779, luminosity, susanna and lux it passed (exit 0). Logs in /mnt/data/accu-tracker/logs/publish-20261114 (03-export.log, 04-upload.log, 05-preflip.log, 06-preflip.log). The site still answers an anonymous request with 401. No unit file was changed.
why: Jarrod chose on 2026-11-14 to publish the CEA-derived rows, accepting the cer.gov.au CC BY 4.0 copyright policy as covering the CEA project files; CER was not asked. This is the second export and upload the previous publish entry said would follow, and the pre-flip check that site/README.md asks for before public = true is applied. The Terraform flip is not applied; it waits for Jarrod's go.
backup path: /mnt/data/accu-tracker/logs/publish-20261114/manifest.pre-publish-2.json on luminosity (the export manifest of the first publish, generated 2026-11-14T04:19:40Z). The data bucket is versioned, and the files that manifest names are still in the bucket and in reports/export.
```

```text
date: 2026-11-16
host: luminosity
what: First real fetch of the WA Offsets Register (story st-7400). Fast-forward ~/projects/accu-tracker from 7b4656b to bf336ba with git pull --ff-only after main is pushed to origin. The environment ~/micromamba/envs/accu-tracker holds an editable install of that checkout, so the 2 Dec timer run uses the new code; the installed unit is not changed and does not pass --offsets. Copy /mnt/data/accu-tracker/curated/accu.duckdb (69 MB) to the backup path below. Then, with ACCU_TRACKER_DATA=/mnt/data/accu-tracker, run in order accu-tracker ingest offsets --yes (estimate 1813 rows, about 3.9 MB uncompressed in 4 pages of 500), accu-tracker curate offsets, accu-tracker load, accu-tracker dbt snapshot-offsets, and dbt build --select tag:offsets with ACCU_TRACKER_DUCKDB=/mnt/data/accu-tracker/curated/accu.duckdb. Logs and a copy of dbt/target/run_results.json go to /mnt/data/accu-tracker/logs/st-7400. Nothing is installed, exported or uploaded. The idle Claude session in tmux stories-accu, whose last activity was 2026-11-05, is left running and untouched. No unit file, crontab, compose file or .env changes.
why: The offsets pipeline (stories st-3013 to st-e8d2) has only run on the made-up fixture. st-7400 profiles the first real snapshot: its shape against the fixture, areas and pixel counts, repairs, and the dbt tests tagged offsets. Jarrod gave the say-so on 2026-11-16 ("approved all") for the push, the pull and these commands.
backup path: /mnt/data/accu-tracker/logs/st-7400/accu.duckdb.pre-offsets-fetch on luminosity. raw/offsets/ on luminosity is empty before the fetch, so the new snapshot folder is the only raw change.
```

```text
date: 2026-11-16
host: luminosity
what: Sentinel-2 NDVI for all 553 current WA offsets, 2017 to 2026 (story st-0c64). Fast-forward ~/projects/accu-tracker from bf336ba to bb6d6b8 with git pull --ff-only after main is pushed to origin. With ACCU_TRACKER_DATA=/mnt/data/accu-tracker, run.sh in /mnt/data/accu-tracker/logs/st-0c64 runs detached in tmux st-0c64-run in three stages, each call as accu-tracker s2 run --subject offsets --only <id> --years <years> --cap-gb <remaining> --threads <n> --memory-gb <gb> --yes. Stage A: 545 offsets, one call per offset over all ten years, --threads 8 --memory-gb 2.5 (estimate 295.4 GB, 728 load units, none chunked). Stage B: 7 offsets (the second to seventh largest, and 7069), one call per offset-year, --threads 2 --memory-gb 2.5 (estimate 106.5 GB, 27 load units, 4 chunked at 1024 px). Stage C: offset 7070 (1,717,012.94 ha), one call per year, --threads 2 --memory-gb 6 (estimate 404.7 GB before chunk overlap; chunked at 1536 px, extra reads about 1.78x, peak estimate 5.2 GiB). Each call runs in a fresh systemd-run --user --scope with MemorySwapMax=0 and MemoryMax=4G (stages A and B) or MemoryMax=8G (stage C). If a stage C call is killed for memory, stage C is rerun once at --threads 1 (2048 px chunks, peak estimate 4.9 GiB). Caps: the measured bytes in the offset_s2_bytes reports written since start.marker are held under 1.5e12 B; each call gets the remainder as --cap-gb (binary GiB) and starts only with 20e9 B (A), 40e9 B (B) or 120e9 B (C) left. watch.sh writes STOP and stops the scope once the host has received 1.65e12 B since rx-baseline. guard.sh stops the run between calls if HEAD is not bb6d6b8, the tree is dirty, or tmux stories-accu no longer shows "done 22:53". No call starts after 2026-12-01T12:00Z, so nothing holds the DuckDB file at the 2 December timer run. When all stages exit 0, after.sh copies curated/accu.duckdb to the backup path below, then runs accu-tracker load, accu-tracker dbt snapshot-offsets and dbt build --project-dir dbt --profiles-dir dbt --select tag:offsets with ACCU_TRACKER_DUCKDB=/mnt/data/accu-tracker/curated/accu.duckdb, and records the sha256 of curated/vegetation_trend.parquet again (before: 588cd850b9e9c6fdf9d57b65ef785c36ee8302b4610eadaefbee430e88bd9bdf). The results go to curated/offset_vegetation_trend.parquet, which does not exist before the run. Nothing is installed, exported or uploaded. The idle tmux sessions stories-accu and review are left untouched. No unit file, crontab, compose file or .env changes.
why: st-0c64 measures NDVI trends inside the WA offsets. Jarrod gave the say-so on 2026-11-16 ("how much room available on luminosity? if over, 1.5tb, push then download all"); /mnt/data had 2,619,646,160,896 B free.
backup path: /mnt/data/accu-tracker/logs/st-0c64/accu.duckdb.pre-offsets-ndvi-load on luminosity, written by after.sh before the load.
```
