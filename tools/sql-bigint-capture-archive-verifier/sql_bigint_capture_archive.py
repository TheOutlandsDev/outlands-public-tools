"""Verify a saved SQL BIGINT capture against an independently reviewed contract."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import csv
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys

COLUMNS = ("Name", "TargetEntityId", "MaterialName", "Value")
MAX_ROWS = 10_000
MAX_MANIFEST_BYTES = 5 * 1024 * 1024
MAX_CSV_BYTES = 50 * 1024 * 1024
MAX_CONTRACT_BYTES = 64 * 1024
MAX_SOURCE_BYTES = 1024 * 1024
MIN_INT64, MAX_INT64 = -(1 << 63), (1 << 63) - 1
PREVIOUS_RUN = "prior_capture"
SCHEMA = "sql_bigint_capture.validation.v1"
SOURCE_FIELDS = ("source_rdl", "source_sql", "bound_sql")
DIGEST = re.compile(r"[0-9A-F]{64}")
SOURCE_PATH = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*")


class ValidationError(Exception):
    """An allowlisted validation category; never contains source row data."""

    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _pair_multiset_sha256(rows: Sequence[tuple[object, ...]]) -> str:
    """Digest the displayed pair multiset without recording either raw value."""

    pairs = sorted(
        ((row[2], row[3]) for row in rows),
        key=lambda pair: tuple((0, "") if value is None else (1, value) for value in pair),
    )
    canonical = json.dumps(pairs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _sha256(canonical)


def _bounded_bytes(path: Path, limit: int) -> bytes:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError()
    with path.open("rb") as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        raise ValueError()
    return value


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _archive_path(path: Path) -> Path:
    requested = path.absolute()
    if ".." in requested.parts:
        raise ValueError()
    for component in reversed((requested, *requested.parents)):
        info = component.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError()
    return requested


def read_contract(path: Path) -> dict[str, object]:
    """Verify independently reviewed pins and source bytes without running SQL."""
    path = _archive_path(path)
    contract = json.loads(_bounded_bytes(path, MAX_CONTRACT_BYTES).decode("utf-8"),
                          object_pairs_hook=_unique_object)
    if not isinstance(contract, dict) or type(contract.get("schema")) is not int or contract["schema"] != 1:
        raise ValueError()
    if any(not isinstance(contract.get(field), str) or not contract[field].strip()
           for field in ("report", "server_instance", "database")):
        raise ValueError()
    count = contract.get("expected_count")
    pair_digest = contract.get("expected_pair_multiset_sha256")
    if (type(count) is not int or not 0 <= count <= MAX_ROWS
            or not isinstance(pair_digest, str) or not DIGEST.fullmatch(pair_digest)):
        raise ValueError()

    parameters = contract.get("parameters")
    if not isinstance(parameters, dict) or set(parameters) != {"startdate", "enddate"}:
        raise ValueError()
    values = (parameters["startdate"], parameters["enddate"])
    if any(not isinstance(value, str) for value in values):
        raise ValueError()
    start, end = (datetime.fromisoformat(value) for value in values)
    if start.tzinfo is not None or end.tzinfo is not None or end < start:
        raise ValueError()
    if (start.isoformat(), end.isoformat()) != values:
        raise ValueError()

    hashes = contract.get("source_hashes")
    if not isinstance(hashes, dict) or set(hashes) != {f"{field}_sha256" for field in SOURCE_FIELDS}:
        raise ValueError()
    sources = {}
    for field in SOURCE_FIELDS:
        relative = contract.get(field)
        expected = hashes[f"{field}_sha256"]
        if (not isinstance(relative, str) or not SOURCE_PATH.fullmatch(relative)
                or not isinstance(expected, str) or not DIGEST.fullmatch(expected)):
            raise ValueError()
        source = _archive_path(path.parent / relative)
        contents = _bounded_bytes(source, MAX_SOURCE_BYTES)
        if not contents or _sha256(contents) != expected:
            raise ValueError()
        sources[field] = contents
    if not sources["bound_sql"].endswith(sources["source_sql"]) or sources["bound_sql"].count(b"?") != 2:
        raise ValueError()
    return contract


def validate_rows(rows: Sequence[Sequence[object]]) -> list[tuple[object, ...]]:
    """Keep SQL NULL separate from empty text and enforce signed Int64."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or len(rows) > MAX_ROWS:
        raise ValidationError("result_shape")
    validated = []
    for raw in rows:
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) != len(COLUMNS):
            raise ValidationError("result_shape")
        row = tuple(raw)
        for index, value in enumerate(row):
            if value is None:
                continue
            if index == 1:
                if type(value) is not int or not MIN_INT64 <= value <= MAX_INT64:
                    raise ValidationError("result_shape")
            elif type(value) is not str:
                raise ValidationError("result_shape")
        validated.append(row)
    return validated


def load_previous(
    manifest_path: Path, contract: dict[str, object], *, expected_run_name: str = PREVIOUS_RUN,
) -> tuple[list[tuple[object, ...]], dict[str, object]]:
    """Read either the pinned archive or this worker's fresh adapter capture."""
    stage = "manifest_read"
    try:
        if expected_run_name not in (PREVIOUS_RUN, "adapter_capture"):
            raise ValueError()
        path = _archive_path(Path(manifest_path))
        if path.name != "manifest.json" or path.parent.name != expected_run_name:
            raise ValueError()
        manifest_bytes = _bounded_bytes(path, MAX_MANIFEST_BYTES)
        stage = "manifest_schema"
        manifest = json.loads(manifest_bytes.decode("utf-8"), object_pairs_hook=_unique_object)
        if (not isinstance(manifest, dict) or
                manifest.get("schema_version") != SCHEMA or
                manifest.get("report") != contract["report"] or
                manifest.get("status") != "captured_not_validated" or
                manifest.get("parity_status") != "not_established"):
            raise ValueError()
        stage = "source_hashes"
        expected_hashes = contract["source_hashes"]
        if any(manifest.get(key) != value for key, value in expected_hashes.items()):
            raise ValueError()
        if manifest.get("source_rdl") != contract["source_rdl"]:
            raise ValueError()
        if manifest.get("source_sql") != contract["source_sql"]:
            raise ValueError()
        stage = "parameters"
        if manifest.get("parameters") != contract["parameters"]:
            raise ValueError()
        stage = "identity"
        identity = manifest.get("actual_connection")
        if (not isinstance(identity, dict) or
                identity.get("server_instance", "").casefold() != contract["server_instance"].casefold() or
                identity.get("database", "").casefold() != contract["database"].casefold()):
            raise ValueError()
        stage = "fixture"
        if (type(manifest.get("row_cap")) is not int or manifest["row_cap"] != MAX_ROWS or
                type(manifest.get("expected_count")) is not int or manifest["expected_count"] != contract["expected_count"] or
                type(manifest.get("row_count")) is not int or manifest["row_count"] != contract["expected_count"] or
                manifest.get("fixture_count_match") is not True or manifest.get("fixture_pair_match") is not True or
                manifest.get("expected_pair_multiset_sha256") != contract["expected_pair_multiset_sha256"] or
                manifest.get("pair_multiset_sha256") != contract["expected_pair_multiset_sha256"] or
                manifest.get("columns") != list(COLUMNS)):
            raise ValueError()
        stage = "raw_path"
        raw_path = path.parent / "raw.csv"
        if (raw_path.resolve() != raw_path or
                manifest.get("raw_csv_path") != "raw.csv"):
            raise ValueError()
        stage = "raw_read"
        raw_bytes = _bounded_bytes(raw_path, MAX_CSV_BYTES)
        stage = "raw_hash"
        digest = _sha256(raw_bytes)
        if manifest.get("raw_csv_sha256") != digest:
            raise ValueError()
        stage = "csv"
        reader = csv.reader(io.StringIO(raw_bytes.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != list(COLUMNS):
            raise ValueError()
        text_rows = []
        for row in reader:
            if len(row) != len(COLUMNS) or len(text_rows) >= MAX_ROWS:
                raise ValueError()
            text_rows.append(row)
        if len(text_rows) != contract["expected_count"]:
            raise ValueError()
        stage = "nulls"
        if (type(manifest.get("null_cells_index_base")) is not int or manifest["null_cells_index_base"] != 0 or
                manifest.get("null_cells_data_rows_exclude_header") is not True):
            raise ValueError()
        null_cells = manifest.get("null_cells")
        if not isinstance(null_cells, list) or len(null_cells) > len(text_rows) * len(COLUMNS):
            raise ValueError()
        seen = set()
        for coordinate in null_cells:
            if (not isinstance(coordinate, list) or len(coordinate) != 2 or
                    any(type(value) is not int for value in coordinate)):
                raise ValueError()
            ri, ci = coordinate
            if ((ri, ci) in seen or not 0 <= ri < len(text_rows) or not 0 <= ci < len(COLUMNS) or
                    text_rows[ri][ci] != ""):
                raise ValueError()
            seen.add((ri, ci))
            text_rows[ri][ci] = None
        stage = "typed_rows"
        for row in text_rows:
            value = row[1]
            if value is not None:
                if not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", value):
                    raise ValueError()
                parsed = int(value)
                if not MIN_INT64 <= parsed <= MAX_INT64 or str(parsed) != value:
                    raise ValueError()
                row[1] = parsed
        rows = validate_rows(text_rows)
        stage = "fixture_digest"
        if _pair_multiset_sha256(rows) != contract["expected_pair_multiset_sha256"]:
            raise ValueError()
        provenance = {
            "manifest_path": str(path), "manifest_sha256": _sha256(manifest_bytes),
            "raw_csv_path": str(raw_path), "raw_csv_sha256": digest,
            "row_count": len(rows), "columns": list(COLUMNS), "null_cell_count": len(seen),
            "previous_type_metadata_available": False,
            "comparison_scope": "Saved capture verified against a separately reviewed contract.",
        }
        return rows, provenance
    except Exception as error:
        # These fixed labels support local diagnosis without exposing driver
        # text, credentials, manifest contents, or raw row values.
        if isinstance(error, PermissionError) or (isinstance(error, OSError) and getattr(error, "winerror", None) in (5, 32)):
            failure_kind = "access_denied"
        elif isinstance(error, FileNotFoundError):
            failure_kind = "missing"
        else:
            failure_kind = "invalid"
        failure = ValidationError("previous_evidence")
        failure.evidence_stage = stage
        failure.evidence_failure = failure_kind
        raise failure from None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--mode", choices=("prior", "adapter"), default="prior")
    args = parser.parse_args()
    try:
        contract = read_contract(args.contract)
    except (OSError, ValueError, RecursionError):
        print(json.dumps({"status": "invalid_contract"}))
        return 2
    try:
        _, evidence = load_previous(
            args.manifest, contract,
            expected_run_name=PREVIOUS_RUN if args.mode == "prior" else "adapter_capture",
        )
    except ValidationError as error:
        print(json.dumps({"status": "rejected", "category": error.category,
                          "stage": error.evidence_stage, "reason": error.evidence_failure}))
        return 1
    summary_fields = (
        "manifest_sha256", "raw_csv_sha256", "row_count", "columns",
        "null_cell_count", "previous_type_metadata_available",
    )
    print(json.dumps({"status": "verified", **{field: evidence[field] for field in summary_fields}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
