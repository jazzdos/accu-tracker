#!/bin/sh
# Build the dbt model documentation as one static HTML page (st-542c).
# Usage: scripts/build_dbt_docs.sh OUT [PROJECT_DIR]
# Run from the repository root (or the folder holding PROJECT_DIR) so the page holds only
# relative paths. The catalog is empty: no warehouse is read and no data rows are written.
# Usage tracking is off, so the page starts no tracking in a reader's browser.
set -eu
out="$1"
project_dir="${2:-dbt}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
DBT_SEND_ANONYMOUS_USAGE_STATS=false ACCU_TRACKER_DUCKDB="$work/accu.duckdb" \
  dbt docs generate --static --empty-catalog \
  --project-dir "$project_dir" --profiles-dir "$project_dir" --log-path "$work/logs"
mkdir -p "$(dirname "$out")"
cp "$project_dir/target/static_index.html" "$out"
