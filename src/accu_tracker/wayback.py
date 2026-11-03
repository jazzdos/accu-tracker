"""Backfill register snapshots from Internet Archive (Wayback) captures.

This module only stores bytes: it lists captures from a CDX response, fetches the raw
``id_`` capture of each, and hands the bytes to ``store_snapshot``. It does not parse
registers, and header differences between old and current registers are a later story
(``validate_register_bytes`` rejects captures whose header is not the canonical one, and
those are reported as skipped). A capture rejected for its header is kept under
``interim/wayback/<timestamp>/`` (bytes plus ``wayback.json``), a folder ``load`` does not
read, so the header-mapping story can learn the older layouts without a second download.
The network is reached only through the injected ``fetch`` callable, so tests run offline
and the CLI decides when a real download is allowed.
Raw snapshots stay append-only: a date already taken by different bytes is skipped.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from accu_tracker.config import REGISTER_FILENAME, Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.ingest import (
    REGISTER_ATTRIBUTION,
    REGISTER_LICENCE,
    REGISTER_URL,
    Fetch,
    Snapshot,
    store_snapshot,
    validate_register_bytes,
)
from accu_tracker.schema import parse_header
from accu_tracker.sources import SourceRow

CDX_URL = (
    "https://web.archive.org/cdx/search/cdx?url=cer.gov.au/document/accu-scheme-project-register-0"
    "&output=json&fl=timestamp,original,mimetype,statuscode,digest,length"
    "&filter=statuscode:200&collapse=digest"
)
CAPTURE_URL = "https://web.archive.org/web/{timestamp}id_/{original}"
WAYBACK_SOURCE = "CER ACCU Scheme project register (Wayback captures)"
WAYBACK_ROW_URL = "https://web.archive.org/web/*/" + REGISTER_URL
SIDECAR = "wayback.json"
REJECTED_DIR = ("interim", "wayback")

_CSV_LIKE_EXACT = {"application/vnd.ms-excel", "application/octet-stream"}


@dataclass(frozen=True)
class Capture:
    timestamp: str
    original: str
    mimetype: str
    statuscode: str
    digest: str
    length: str

    @property
    def as_of(self) -> str:
        t = self.timestamp
        return f"{t[:4]}-{t[4:6]}-{t[6:8]}"

    @property
    def url(self) -> str:
        return CAPTURE_URL.format(timestamp=self.timestamp, original=self.original)


@dataclass
class WaybackResult:
    created: list[Snapshot] = field(default_factory=list)
    duplicates: list[Snapshot] = field(default_factory=list)
    skipped: list[tuple[Capture, str]] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"created {len(self.created)}, duplicate {len(self.duplicates)}, "
            f"skipped {len(self.skipped)}"
        )


def parse_cdx(body: bytes) -> list[Capture]:
    """Captures from a CDX ``output=json`` body (header row first), oldest first."""
    if not body.strip():
        return []
    rows = json.loads(body)
    if not rows:
        return []
    header = rows[0]
    index = {name: header.index(name) for name in Capture.__dataclass_fields__}
    captures = [Capture(**{name: row[i] for name, i in index.items()}) for row in rows[1:]]
    return sorted(captures, key=lambda capture: capture.timestamp)


def is_csv_like(mimetype: str) -> bool:
    lowered = mimetype.lower()
    return "csv" in lowered or lowered in _CSV_LIKE_EXACT


def _provenance(capture: Capture) -> str:
    return json.dumps(
        {"timestamp": capture.timestamp, "original": capture.original, "digest": capture.digest},
        indent=2,
        sort_keys=True,
    )


def keep_rejected(paths: Paths, capture: Capture, data: bytes) -> Path | None:
    """Keep a CSV-like capture whose header was rejected, outside ``raw/`` and ``load``'s reach.

    Returns the folder, or None when the bytes are not a multi-column text header (an HTML
    error page or binary), which carries no header evidence.
    """
    try:
        header = parse_header(data)
    except ValueError:
        return None
    if len(header) < 2:
        return None
    folder = paths.root.joinpath(*REJECTED_DIR, capture.timestamp)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / REGISTER_FILENAME).write_bytes(data)
    (folder / SIDECAR).write_text(_provenance(capture))
    return folder


def ingest_wayback(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch,
    today: str | None = None,
) -> WaybackResult:
    """Store each distinct dated CSV capture as a register snapshot."""
    fetched_on = today or datetime.now(UTC).date().isoformat()
    body, _ = fetch(CDX_URL)
    result = WaybackResult()
    latest: dict[str, Capture] = {}
    for capture in parse_cdx(body):
        if not is_csv_like(capture.mimetype):
            result.skipped.append((capture, f"mimetype {capture.mimetype}"))
            continue
        earlier = latest.get(capture.as_of)
        if earlier is not None:
            result.skipped.append((earlier, f"superseded by {capture.timestamp}"))
        latest[capture.as_of] = capture
    for capture in sorted(latest.values(), key=lambda c: c.timestamp):
        data, _ = fetch(capture.url)
        try:
            validate_register_bytes(data)
        except ValueError as error:
            reason = f"invalid register: {error}"
            kept = keep_rejected(paths, capture, data)
            if kept is not None:
                reason += f"; kept at {kept}"
            result.skipped.append((capture, reason))
            continue
        provenance = _provenance(capture)
        try:
            snapshot = store_snapshot(
                paths, "register", capture.as_of, data, REGISTER_FILENAME, {SIDECAR: provenance}
            )
        except FileExistsError:
            result.skipped.append((capture, "date taken by different bytes"))
            continue
        record_fetch(
            paths,
            sources_md=sources_md,
            dataset="register",
            as_of=snapshot.as_of,
            path=snapshot.path,
            created=snapshot.created,
            url=capture.url,
            row=SourceRow(
                source=WAYBACK_SOURCE,
                url=WAYBACK_ROW_URL,
                licence=REGISTER_LICENCE,
                fetch_date=fetched_on,
                checksum=snapshot.checksum,
                crs="n/a (tabular; Project location is a state name)",
                redistribute_public="true",
                notes=(
                    "Internet Archive id_ captures; provenance in each snapshot's "
                    f"{SIDECAR}; {REGISTER_ATTRIBUTION}"
                ),
            ),
        )
        (result.created if snapshot.created else result.duplicates).append(snapshot)
    return result
