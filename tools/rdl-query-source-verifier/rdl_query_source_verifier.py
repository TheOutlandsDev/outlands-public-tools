"""Verify a pinned RDL dataset and its extracted SQL from saved files."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
from stat import S_ISREG
import sys
import xml.etree.ElementTree as ET


MAX_SOURCE_BYTES = 1_048_576
MAX_CONTRACT_BYTES = 65_536
DATE_INDICES = (2, 3)
ADAPTER_PREFIX = "DECLARE @StartDate datetime = ?;\nDECLARE @EndDate datetime = ?;\n\n"
EXPECTED_PARAMETERS = [
    ("@StartDate", "=Parameters!StartDate.Value"),
    ("@EndDate", "=Parameters!EndDate.Value"),
]
HASH_KEYS = ("source_rdl_sha256", "source_sql_sha256")


class ValidationError(ValueError):
    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


class _NoDTDTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, public_id, system_id):
        raise ValueError("Doctypes are not accepted")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest().upper()


def _bounded_bytes(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Input must be a regular file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Input exceeds its byte limit")
    return raw


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _contract_fields(contract: dict) -> dict[str, str]:
    if not isinstance(contract, dict) or contract.keys() != {"columns", *HASH_KEYS}:
        raise ValidationError("invalid_contract")
    for key in HASH_KEYS:
        if not isinstance(contract[key], str) or not re.fullmatch(r"[0-9A-F]{64}", contract[key]):
            raise ValidationError("invalid_contract")
    columns = contract["columns"]
    if (not isinstance(columns, list) or len(columns) != 8
            or any(not isinstance(name, str) or not name.strip() for name in columns)
            or len(set(columns)) != 8):
        raise ValidationError("invalid_contract")
    return {name: "System.DateTime" if index in DATE_INDICES else "System.String"
            for index, name in enumerate(columns)}


def _single(parent: ET.Element, child_path: str) -> ET.Element:
    children = parent.findall(child_path)
    if len(children) != 1:
        raise ValueError("Expected one element")
    return children[0]


def _scalar(parent: ET.Element, child_path: str) -> str:
    child = _single(parent, child_path)
    if len(child) or child.text is None:
        raise ValueError("Expected scalar text")
    return child.text


def _reviewed_sources(rdl_path: Path, sql_path: Path, contract: dict, *,
                      generated_copy: Path | None = None) -> tuple[dict[str, str], str]:
    """Verify saved sources, returning their digests and the reviewed command."""
    expected_fields = _contract_fields(contract)
    try:
        rdl_bytes = _bounded_bytes(rdl_path, MAX_SOURCE_BYTES)
        sql_bytes = _bounded_bytes(sql_path, MAX_SOURCE_BYTES)
        pins = dict(zip(HASH_KEYS, (_sha256(rdl_bytes), _sha256(sql_bytes))))
        if any(pins[key] != contract[key] for key in HASH_KEYS):
            raise ValueError()
        parser = ET.XMLParser(target=_NoDTDTreeBuilder())
        root = ET.fromstring(rdl_bytes, parser=parser)
        if root.tag.rsplit("}", 1)[-1] != "Report":
            raise ValueError()
        dataset = _single(_single(root, "./{*}DataSets"), "./{*}DataSet")
        if dataset.get("Name") != "DataSet1":
            raise ValueError()
        query = _single(dataset, "./{*}Query")
        command = _scalar(query, "./{*}CommandText")
        if command.encode("utf-8") != sql_bytes:
            raise ValueError()
        parameters = _single(query, "./{*}QueryParameters")
        actual_parameters = [
            (param.get("Name"), _scalar(param, "{*}Value"))
            for param in parameters.findall("./{*}QueryParameter")
        ]
        if actual_parameters != EXPECTED_PARAMETERS:
            raise ValueError()
        fields = _single(dataset, "./{*}Fields").findall("./{*}Field")
        if len(fields) != len(expected_fields):
            raise ValueError()
        actual_fields = {field.get("Name"): _scalar(field, "{*}TypeName") for field in fields}
        if actual_fields != expected_fields:
            raise ValueError()
        if any(field.get("Name") != _scalar(field, "{*}DataField") for field in fields):
            raise ValueError()
        if generated_copy is not None and _bounded_bytes(generated_copy, MAX_SOURCE_BYTES) != sql_bytes:
            raise ValueError()
    except (OSError, ValueError, ET.ParseError, LookupError, RecursionError):
        raise ValidationError("source_changed") from None

    pins["bound_sql_sha256"] = _sha256((ADAPTER_PREFIX + command).encode("utf-8"))
    return pins, command


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--rdl", type=Path, required=True)
    parser.add_argument("--sql", type=Path, required=True)
    parser.add_argument("--generated-copy", type=Path)
    args = parser.parse_args()

    try:
        raw = _bounded_bytes(args.contract, MAX_CONTRACT_BYTES)
        contract = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
        pins, _ = _reviewed_sources(args.rdl, args.sql, contract, generated_copy=args.generated_copy)
    except ValidationError as error:
        category = error.category
    except (OSError, ValueError, RecursionError):
        category = "invalid_contract"
    else:
        print(json.dumps({"status": "verified", **pins}, indent=2))
        return 0

    print(json.dumps({"status": "rejected", "category": category}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
