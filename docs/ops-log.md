# Ops log

An entry is written here BEFORE editing any unit file, crontab, compose file or .env on a host, per `profiles/ops.md` in the standards repo.

```text
date: 2026-11-03
host: luminosity
what: Install accu-tracker.service and accu-tracker.timer as user units with system/install.sh, publishing on (--upload-bucket jazzdos-accu-tracker-data, --distribution-id E4JUOXE3BTAS2). Timer fires on the 2nd of each month at 04:30 UTC. Data root /mnt/data/accu-tracker. Credentials ~/.config/credstore/accu-tracker-kuma-push-url and ~/.config/credstore/accu-tracker-aws-uploader. Then one manual start of the service to check it.
why: The monthly run was never installed, so the register history and the site data on luminosity would not refresh on their own. Jarrod asked for the install on 2026-11-03.
backup path: none; neither unit existed on the host before this change, checked in ~/.config/systemd/user on 2026-11-03.
```
