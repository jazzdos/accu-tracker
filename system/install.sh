#!/usr/bin/env bash
# Render the accu-tracker user systemd units into ~/.config/systemd/user and enable the timer.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
ENV_PREFIX="$HOME/micromamba/envs/accu-tracker"
DATA_ROOT="/mnt/data/accu-tracker"
UPLOAD_BUCKET=""
DISTRIBUTION_ID=""
DRY_RUN=0
TARGET_DIR="$HOME/.config/systemd/user"
PATH_PATTERN='^/[A-Za-z0-9._/+-]+$'
BUCKET_PATTERN='^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$'
DISTRIBUTION_PATTERN='^[A-Z0-9]{8,32}$'
UNITS=(accu-tracker.service accu-tracker.timer)

usage() {
    cat <<'USAGE'
Usage: system/install.sh [--dry-run] [--env-prefix DIR] [--data-root DIR]
                         [--upload-bucket NAME] [--distribution-id ID] [-h|--help]

Writes accu-tracker.service and accu-tracker.timer to ~/.config/systemd/user, then runs
systemctl --user daemon-reload and enable --now accu-tracker.timer.

  --dry-run          print the actions without writing or running anything
  --env-prefix DIR   conda/micromamba env prefix (default: $HOME/micromamba/envs/accu-tracker)
  --data-root DIR    data root (default: /mnt/data/accu-tracker)
  --upload-bucket NAME   S3 bucket the monthly run publishes to (the Terraform outputs)
  --distribution-id ID   CloudFront distribution id to invalidate (the Terraform outputs)
                     Without both, --publish is left out of the installed ExecStart=.
  -h, --help         show this help

The SYSTEMCTL environment variable names the systemctl binary (default: systemctl).
USAGE
}

fail_usage() {
    echo "install.sh: $1" >&2
    usage >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --env-prefix | --data-root)
            [ $# -ge 2 ] || fail_usage "$1 needs a value"
            if [ "$1" = "--env-prefix" ]; then ENV_PREFIX="$2"; else DATA_ROOT="$2"; fi
            shift 2
            ;;
        --upload-bucket | --distribution-id)
            [ $# -ge 2 ] || fail_usage "$1 needs a value"
            if [ "$1" = "--upload-bucket" ]; then UPLOAD_BUCKET="$2"; else DISTRIBUTION_ID="$2"; fi
            shift 2
            ;;
        -h | --help)
            usage
            exit 0
            ;;
        *)
            fail_usage "unknown option: $1"
            ;;
    esac
done

for pair in "env prefix:$ENV_PREFIX" "data root:$DATA_ROOT"; do
    if ! [[ ${pair#*:} =~ $PATH_PATTERN ]]; then
        echo "install.sh: ${pair%%:*} must be an absolute path of [A-Za-z0-9._/+-]: ${pair#*:}" >&2
        exit 2
    fi
done

if [ -n "$UPLOAD_BUCKET" ] && ! [[ $UPLOAD_BUCKET =~ $BUCKET_PATTERN ]]; then
    echo "install.sh: upload bucket must match $BUCKET_PATTERN: $UPLOAD_BUCKET" >&2
    exit 2
fi
if [ -n "$DISTRIBUTION_ID" ] && ! [[ $DISTRIBUTION_ID =~ $DISTRIBUTION_PATTERN ]]; then
    echo "install.sh: distribution id must match $DISTRIBUTION_PATTERN: $DISTRIBUTION_ID" >&2
    exit 2
fi
PUBLISH=1
if [ -z "$UPLOAD_BUCKET" ] || [ -z "$DISTRIBUTION_ID" ]; then
    PUBLISH=0
    echo "warning: upload bucket or distribution id is empty; publishing is disabled (--publish is left out of ExecStart=) until both are set (--upload-bucket, --distribution-id)" >&2
fi

render() {
    local content
    content="$(cat "$1")"
    content=${content//@ENV_PREFIX@/$ENV_PREFIX}
    content=${content//@DATA_ROOT@/$DATA_ROOT}
    content=${content//@UPLOAD_BUCKET@/$UPLOAD_BUCKET}
    content=${content//@DISTRIBUTION_ID@/$DISTRIBUTION_ID}
    if [ "$PUBLISH" -eq 0 ]; then
        content=${content// --publish/}
    fi
    if [[ $content =~ @[A-Z_]+@ ]]; then
        echo "install.sh: unresolved placeholder ${BASH_REMATCH[0]} in $1" >&2
        exit 1
    fi
    printf '%s\n' "$content"
}

RENDERED=()
for unit in "${UNITS[@]}"; do
    template="$SCRIPT_DIR/$unit"
    if [ ! -f "$template" ]; then
        echo "install.sh: missing template $template" >&2
        exit 1
    fi
    RENDERED+=("$(render "$template")")
done

if [ "$DRY_RUN" -eq 1 ]; then
    echo "would mkdir -p $TARGET_DIR"
    for unit in "${UNITS[@]}"; do
        echo "would write $TARGET_DIR/$unit (env prefix $ENV_PREFIX, data root $DATA_ROOT, bucket ${UPLOAD_BUCKET:-unset}, distribution id ${DISTRIBUTION_ID:-unset}, publish $([ "$PUBLISH" -eq 1 ] && echo on || echo off))"
    done
    echo "would run $SYSTEMCTL --user daemon-reload"
    echo "would run $SYSTEMCTL --user enable --now accu-tracker.timer"
    exit 0
fi

mkdir -p "$TARGET_DIR"
i=0
for unit in "${UNITS[@]}"; do
    printf '%s\n' "${RENDERED[$i]}" >"$TARGET_DIR/$unit"
    chmod 0644 "$TARGET_DIR/$unit"
    echo "wrote $TARGET_DIR/$unit"
    i=$((i + 1))
done

if [ ! -x "$ENV_PREFIX/bin/accu-tracker" ]; then
    echo "warning: $ENV_PREFIX/bin/accu-tracker is not executable; install the package before the first run" >&2
fi

"$SYSTEMCTL" --user daemon-reload
"$SYSTEMCTL" --user enable --now accu-tracker.timer
