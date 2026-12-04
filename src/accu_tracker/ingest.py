"""Fetch or register raw snapshots of the register, the project areas and CEA zips.

Snapshots are append-only under ``raw/<dataset>/<as_of>/``. The register and the
project areas are one file per snapshot folder; Carbon Estimation Area zips are
one file per project (``raw/cea/<as_of>/<project_id>.zip``), deduplicated per
project by SHA-256. Offsets register pages are stored by ``accu_tracker.offsets``, not here;
only the ``Dataset`` name is shared. The ABS WA boundary (``accu_tracker.abs_states``) is one
file per snapshot folder stored through ``store_snapshot``. Nothing here
reaches the network unless the caller passes a ``fetch`` callable; the CLI
only passes ``http_fetch`` after ``--yes``. Every fetch
is logged to ``manifest/fetches.jsonl`` in the data root. The ``data/SOURCES.md``
row is written only for a new dataset or changed terms (URL, licence, CRS or
redistribute_public), so its fetch date and checksum record the first fetch or
the last change of terms.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal

from geoframe.data import sha256sum

from accu_tracker.config import BOUNDARIES_FILENAME, REGISTER_FILENAME, Paths
from accu_tracker.fetchlog import record_fetch
from accu_tracker.schema import check_complete, check_header, parse_header
from accu_tracker.sources import SourceRow

REGISTER_URL = "https://cer.gov.au/document/accu-scheme-project-register-0"
REGISTER_LICENCE = "CC BY 4.0 (cer.gov.au copyright policy)"
REGISTER_ATTRIBUTION = (
    "Based on Clean Energy Regulator material licensed under a "
    "Creative Commons Attribution 4.0 licence"
)
CKAN_PACKAGE_ID = "4eac1209-869f-466f-b583-70ffded90a56"
CKAN_PACKAGE_URL = f"https://data.gov.au/data/api/3/action/package_show?id={CKAN_PACKAGE_ID}"
BOUNDARIES_LICENCE = "CC BY 4.0 (CKAN license_id cc-by-4.0)"
BOUNDARIES_CRS = "EPSG:7844"
BOUNDARIES_MEMBER = "ACCU_ProjectAreas.shp"

Dataset = Literal["register", "boundaries", "cea", "offsets", "abs-states"]
PROJECT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
Fetch = Callable[[str], tuple[bytes, dict[str, str]]]


def http_fetch(
    url: str,
    *,
    opener: Callable[..., Any] = urllib.request.urlopen,  # noqa: S310 - fixed URLs above
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = 3,
    backoff: float = 1.0,
) -> tuple[bytes, dict[str, str]]:
    """GET ``url`` and return the body with lower-cased headers. Only the CLI calls this.

    Retries up to ``attempts`` times, sleeping ``backoff * 2 ** (attempt - 1)`` seconds
    between tries, on HTTP 5xx and timeouts. HTTP 4xx and other URL errors fail at once.
    A body whose length differs from a numeric Content-Length header, or that ends early
    (``http.client.IncompleteRead``), raises ``OSError`` naming the URL and is not retried.
    ``opener`` and ``sleep`` are injectable so tests open no sockets.
    """
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with opener(url, timeout=600) as response:
                body = response.read()
                headers = {key.lower(): value for key, value in response.headers.items()}
        except http.client.IncompleteRead as error:
            expected = len(error.partial) + (error.expected or 0)
            raise OSError(
                f"{url}: body is {len(error.partial)} bytes but Content-Length is {expected}"
            ) from error
        except urllib.error.HTTPError as error:
            if error.code < 500:
                raise
            last_error = error
        except TimeoutError as error:
            last_error = error
        except urllib.error.URLError as error:
            if not isinstance(error.reason, TimeoutError):
                raise
            last_error = error
        else:
            length = headers.get("content-length", "")
            if length.isdecimal() and int(length) != len(body):
                raise OSError(
                    f"{url}: body is {len(body)} bytes but Content-Length is {int(length)}"
                )
            return body, headers
        if attempt < attempts:
            sleep(backoff * 2 ** (attempt - 1))
    raise OSError(
        f"download of {url} failed after {attempts} attempts: {last_error}"
    ) from last_error


@dataclass(frozen=True)
class Snapshot:
    dataset: Dataset
    as_of: str
    path: Path
    checksum: str
    created: bool
    """False when the bytes matched a snapshot already on disk (nothing written)."""


def as_of_from_headers(headers: dict[str, str], fallback: str) -> str:
    """ISO date of the HTTP ``Last-Modified`` header, or ``fallback`` when absent."""
    value = headers.get("last-modified")
    if not value:
        return fallback
    return parsedate_to_datetime(value).date().isoformat()


def validate_as_of(as_of: str) -> str:
    """Return ``as_of`` when it is a plain ISO date (it becomes a folder name under raw/)."""
    try:
        valid = date.fromisoformat(as_of).isoformat() == as_of
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError(f"as-of {as_of!r} is not an ISO date (YYYY-MM-DD)")
    return as_of


def validate_register_bytes(data: bytes) -> None:
    """Raise unless ``data`` is a complete CSV with a known register header."""
    check_header(parse_header(data))
    check_complete(data)


def validate_boundaries_bytes(data: bytes) -> None:
    """Raise unless ``data`` is a zip holding the ``ACCU_ProjectAreas`` shapefile."""
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError("project areas download is not a zip archive")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [name.rsplit("/", 1)[-1] for name in archive.namelist()]
    if BOUNDARIES_MEMBER not in names:
        raise ValueError(f"project areas zip has no {BOUNDARIES_MEMBER} member")


def _download_file_name(url: object) -> str:
    """Last path segment of ``url``, lower-cased; empty when ``url`` is not a string."""
    if not isinstance(url, str):
        return ""
    return urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1].lower()


def boundaries_resource(package: dict[str, object]) -> dict[str, str | None]:
    """The project-areas zip resource from a CKAN ``package_show`` response.

    The resource is the one whose download url ends in ``accu_projectareas.zip``. data.gov.au
    replaced it in November 2026 with a new id, name and format; only that file name stayed.
    Raises ValueError unless exactly one resource matches.
    """
    result = package.get("result")
    resources = result.get("resources", []) if isinstance(result, dict) else []
    matches = [
        resource
        for resource in resources
        if isinstance(resource, dict)
        and _download_file_name(resource.get("url")) == BOUNDARIES_FILENAME.lower()
    ]
    if not matches:
        raise ValueError(
            f"CKAN package {CKAN_PACKAGE_ID} has no resource whose download file is "
            f"{BOUNDARIES_FILENAME}; the dataset layout changed"
        )
    if len(matches) > 1:
        raise ValueError(
            f"CKAN package {CKAN_PACKAGE_ID} has {len(matches)} resources whose download file "
            f"is {BOUNDARIES_FILENAME}; expected one"
        )
    return {str(key): None if value is None else str(value) for key, value in matches[0].items()}


def existing_checksums(paths: Paths, dataset: Dataset) -> dict[str, str]:
    if dataset == "cea":
        raise ValueError("cea snapshots are per project; use store_project_snapshot")
    if dataset == "offsets":
        raise ValueError("offsets snapshots are not single files; use its own store function")
    if dataset == "register":
        snapshots = paths.register_snapshots()
    elif dataset == "abs-states":
        snapshots = paths.abs_states_snapshots()
    else:
        snapshots = paths.boundary_snapshots()
    return {sha256sum(path): as_of for as_of, path in snapshots}


def store_snapshot(
    paths: Paths,
    dataset: Dataset,
    as_of: str,
    data: bytes,
    filename: str,
    sidecars: dict[str, str] | None = None,
) -> Snapshot:
    """Write ``data`` under ``raw/<dataset>/<as_of>/`` unless an identical snapshot exists."""
    validate_as_of(as_of)
    checksum = hashlib.sha256(data).hexdigest()
    known = existing_checksums(paths, dataset)
    if checksum in known:
        folder = paths.raw / dataset / known[checksum]
        return Snapshot(dataset, known[checksum], folder / filename, checksum, created=False)
    folder = paths.raw / dataset / as_of
    if folder.exists():
        raise FileExistsError(f"{folder} exists with different content; snapshots are append-only")
    folder.mkdir(parents=True)
    target = folder / filename
    target.write_bytes(data)
    for name, text in (sidecars or {}).items():
        (folder / name).write_text(text, encoding="utf-8")
    if sha256sum(target) != checksum:
        raise OSError(f"checksum mismatch after writing {target}")
    return Snapshot(dataset, as_of, target, checksum, created=True)


def store_project_snapshot(
    paths: Paths,
    dataset: Dataset,
    as_of: str,
    project_id: str,
    data: bytes,
    filename: str,
) -> Snapshot:
    """Write one project's file under ``raw/<dataset>/<as_of>/`` unless its bytes are known.

    Other projects may already use the ``as_of`` folder. Only the ``cea`` dataset is
    supported. Identical bytes for the project in any earlier snapshot write nothing.
    """
    if dataset != "cea":
        raise ValueError(f"per-project snapshots support only cea, not {dataset}")
    validate_as_of(as_of)
    if not PROJECT_ID_PATTERN.fullmatch(project_id):
        raise ValueError(f"project_id {project_id!r} must match [A-Za-z0-9_-]+")
    checksum = hashlib.sha256(data).hexdigest()
    for known_as_of, known_path in paths.cea_snapshots(project_id):
        if sha256sum(known_path) == checksum:
            return Snapshot(dataset, known_as_of, known_path, checksum, created=False)
    target = paths.raw / dataset / as_of / filename
    if target.exists():
        raise FileExistsError(f"{target} exists with different content; snapshots are append-only")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{filename}.")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(temp_name, target)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    if sha256sum(target) != checksum:
        raise OSError(f"checksum mismatch after writing {target}")
    return Snapshot(dataset, as_of, target, checksum, created=True)


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _require_as_of(as_of: str | None) -> str:
    if as_of is None:
        raise ValueError("--as-of YYYY-MM-DD is required with --from-file")
    return as_of


def _require_fetch(fetch: Fetch | None) -> Fetch:
    if fetch is None:
        raise ValueError("downloading needs --yes (no fetch function)")
    return fetch


def ingest_register(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch | None = None,
    from_file: Path | None = None,
    as_of: str | None = None,
    today: str | None = None,
) -> Snapshot:
    """Snapshot the register CSV from the CER site, or register a local copy."""
    fetched_on = today or _today()
    sidecars: dict[str, str] = {}
    if from_file is not None:
        data, snapshot_as_of = from_file.read_bytes(), _require_as_of(as_of)
        mode = f"registered from {from_file.name}"
    else:
        data, headers = _require_fetch(fetch)(REGISTER_URL)
        snapshot_as_of = as_of or as_of_from_headers(headers, fetched_on)
        sidecars["headers.json"] = json.dumps(headers, indent=2, sort_keys=True)
        mode = "downloaded"
    validate_register_bytes(data)
    snapshot = store_snapshot(paths, "register", snapshot_as_of, data, REGISTER_FILENAME, sidecars)
    record_fetch(
        paths,
        sources_md=sources_md,
        dataset="register",
        as_of=snapshot.as_of,
        path=snapshot.path,
        created=snapshot.created,
        row=SourceRow(
            source="CER ACCU Scheme project register",
            url=REGISTER_URL,
            licence=REGISTER_LICENCE,
            fetch_date=fetched_on,
            checksum=snapshot.checksum,
            crs="n/a (tabular; Project location is a state name)",
            redistribute_public="true",
            notes=(
                f"snapshot as_of {snapshot.as_of}, {mode}; "
                f"raw/register/{snapshot.as_of}/{REGISTER_FILENAME}; {REGISTER_ATTRIBUTION}"
            ),
        ),
    )
    return snapshot


def ingest_boundaries(
    paths: Paths,
    *,
    sources_md: Path,
    fetch: Fetch | None = None,
    from_file: Path | None = None,
    as_of: str | None = None,
    today: str | None = None,
) -> Snapshot:
    """Snapshot the project-areas zip via the data.gov.au CKAN API, or register a local copy."""
    fetched_on = today or _today()
    sidecars: dict[str, str] = {}
    page_url = f"https://data.gov.au/data/dataset/{CKAN_PACKAGE_ID}"
    url = page_url
    if from_file is not None:
        data, snapshot_as_of = from_file.read_bytes(), _require_as_of(as_of)
        mode = f"registered from {from_file.name}"
    else:
        get = _require_fetch(fetch)
        package_bytes, _ = get(CKAN_PACKAGE_URL)
        package: dict[str, object] = json.loads(package_bytes)
        resource = boundaries_resource(package)
        resource_url = resource.get("url")
        if not resource_url:
            raise ValueError("CKAN project areas resource has no url")
        url = resource_url
        modified = resource.get("last_modified") or resource.get("metadata_modified")
        snapshot_as_of = as_of or (modified or fetched_on)[:10]
        data, _ = get(url)
        sidecars["ckan-package-show.json"] = package_bytes.decode("utf-8")
        mode = "downloaded"
    validate_boundaries_bytes(data)
    snapshot = store_snapshot(
        paths, "boundaries", snapshot_as_of, data, BOUNDARIES_FILENAME, sidecars
    )
    record_fetch(
        paths,
        sources_md=sources_md,
        dataset="boundaries",
        as_of=snapshot.as_of,
        path=snapshot.path,
        created=snapshot.created,
        url=url,
        row=SourceRow(
            source="ACCU Scheme project areas (data.gov.au)",
            url=page_url,
            licence=BOUNDARIES_LICENCE,
            fetch_date=fetched_on,
            checksum=snapshot.checksum,
            crs=BOUNDARIES_CRS,
            redistribute_public="true",
            notes=(
                f"snapshot as_of {snapshot.as_of}, {mode}; "
                f"raw/boundaries/{snapshot.as_of}/{BOUNDARIES_FILENAME}; "
                "layer ACCU_ProjectAreas; whole cadastral parcels, not CEAs"
            ),
        ),
    )
    return snapshot
