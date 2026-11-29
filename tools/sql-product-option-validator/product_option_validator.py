"""Archive saved SQL product options and check requested selections offline."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
from stat import S_ISREG


MAX_INPUT_BYTES = 1024 * 1024
MAX_OPTION_ROWS = 1000
OPTIONS_NAME = "product_options.csv"
MANIFEST_NAME = "manifest.json"


class ValidationError(Exception):
    """An allowlisted validation category; never contains source row data."""

    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


def _validate_options(rows: Sequence[tuple[object, ...]], products: Sequence[str]) -> tuple[str, ...]:
    values = tuple(row[0] for row in rows)
    if not values or any(not isinstance(value, str) or not value.strip() for value in values) or len(set(values)) != len(values):
        raise ValidationError("product_options")
    if any(product not in values for product in products):
        raise ValidationError("product_membership")
    return values


def _persist_evidence(output_dir: Path, rows: tuple[tuple[object, ...], ...]) -> None:
    with io.StringIO(newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Product",))
        writer.writerows(rows)
        csv_bytes = stream.getvalue().encode("utf-8")
    manifest = {
        "raw_artifacts": {
            "product_options": {
                "path": OPTIONS_NAME,
                "sha256": sha256(csv_bytes).hexdigest(),
                "row_count": len(rows),
                "columns": ["Product"],
                "null_cells_index_base": 0,
                "null_cells_data_rows_exclude_header": True,
                "null_cells": [[index, 0] for index, (value,) in enumerate(rows) if value is None],
            },
        },
    }
    payloads = {
        OPTIONS_NAME: csv_bytes,
        MANIFEST_NAME: (json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
    }
    output_dir.mkdir()
    created = []
    try:
        for name, payload in payloads.items():
            path = output_dir / name
            with path.open("xb") as stream:
                created.append(path)
                stream.write(payload)
    except OSError:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        output_dir.rmdir()
        raise


def archive_and_validate_options(
    options: Sequence[str | None],
    requested_products: Sequence[str],
    output_dir: Path,
) -> tuple[str, ...]:
    """Save the option evidence before validating it against the selection."""
    if isinstance(options, (str, bytes)) or not isinstance(options, Sequence):
        raise ValueError("Supply a sequence of captured options")
    if len(options) > MAX_OPTION_ROWS or any(value is not None and not isinstance(value, str) for value in options):
        raise ValueError("Expect up to 1000 captured strings or nulls")
    if isinstance(requested_products, (str, bytes)) or not isinstance(requested_products, Sequence):
        raise ValueError("Supply a sequence of product names")
    selected = tuple(requested_products)
    if not selected or len(selected) > MAX_OPTION_ROWS:
        raise ValueError("Select between 1 and 1000 products")
    if any(not isinstance(item, str) or not item.strip() for item in selected):
        raise ValueError("Selected products must be nonempty strings")
    if len(set(selected)) != len(selected):
        raise ValueError("Selected products must be unique")
    rows = tuple((value,) for value in options)
    _persist_evidence(output_dir, rows)
    return _validate_options(rows, selected)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return value


def _read_fixture(path: Path) -> dict:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Expected a regular fixture file")
    with path.open("rb") as source:
        raw = source.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Fixture exceeds the byte limit")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(value, dict) or value.keys() != {"options", "requested_products"}:
        raise ValueError("Expected captured options and requested products")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="JSON with saved options and requested products")
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for the option evidence")
    args = parser.parse_args()
    try:
        fixture = _read_fixture(args.fixture)
        values = archive_and_validate_options(fixture["options"], fixture["requested_products"], args.output_dir)
    except ValidationError as exc:
        print(json.dumps({"status": "rejected", "category": exc.category, "detail_allowed": False}))
        return 1
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "invalid_input_or_output\n")
    print(json.dumps({"status": "accepted", "option_count": len(values), "detail_allowed": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
