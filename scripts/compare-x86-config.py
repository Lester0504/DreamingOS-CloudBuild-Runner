#!/usr/bin/env python3
"""Compare resolved x86 config with the pinned unsigned 31.6 profile."""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys


SIGNING_SYMBOL = "CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY"


def read_config(path: pathlib.Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        assignment = re.fullmatch(r"(CONFIG_[^=\s]+)=(.*)", line)
        if assignment:
            values[assignment.group(1)] = assignment.group(2)
            continue
        disabled = re.fullmatch(r"# (CONFIG_[^\s]+) is not set", line)
        if disabled:
            values[disabled.group(1)] = "n"
    return values


def normalized(value: str | None) -> str | None:
    return None if value is None or value == "n" else value


def config_digest(values: dict[str, str]) -> str:
    records = [
        f"{key}={values[key]}"
        for key in sorted(values)
        if key != SIGNING_SYMBOL and normalized(values[key]) is not None
    ]
    return hashlib.sha256(("\n".join(records) + "\n").encode()).hexdigest()


def main() -> int:
    if len(sys.argv) not in (4, 5):
        raise SystemExit("Usage: compare-x86-config.py EXPECTED ACTUAL REPORT_PREFIX")

    expected_path = pathlib.Path(sys.argv[1])
    actual_path = pathlib.Path(sys.argv[2])
    report_prefix = pathlib.Path(sys.argv[3])
    mode = sys.argv[4] if len(sys.argv) > 4 else "exact"
    if mode not in {"exact", "report"}:
        raise SystemExit("mode must be exact or report")

    expected = read_config(expected_path)
    actual = read_config(actual_path)
    expected.pop(SIGNING_SYMBOL, None)
    actual.pop(SIGNING_SYMBOL, None)

    differences: list[tuple[str, str | None, str | None]] = []
    for symbol in sorted(set(expected) | set(actual)):
        wanted = normalized(expected.get(symbol))
        resolved = normalized(actual.get(symbol))
        if wanted != resolved:
            differences.append((symbol, wanted, resolved))

    with report_prefix.with_suffix(".tsv").open("w", encoding="utf-8") as report:
        report.write("symbol\texpected\tresolved\n")
        for symbol, wanted, resolved in differences:
            report.write(
                f"{symbol}\t{wanted if wanted is not None else '<unset>'}"
                f"\t{resolved if resolved is not None else '<unset>'}\n"
            )

    metadata = {
        "format": 1,
        "status": "pass" if not differences else "fail",
        "difference_count": len(differences),
        "package_difference_count": sum(
            symbol.startswith("CONFIG_PACKAGE_") for symbol, _, _ in differences
        ),
        "expected_config_sha256": config_digest(expected),
        "resolved_config_sha256": config_digest(actual),
    }
    report_prefix.with_suffix(".json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    print(json.dumps(metadata, sort_keys=True))
    mode = sys.argv[4] if len(sys.argv) == 5 else "exact"
    if mode == "report":
        for symbol, wanted, resolved in differences:
            print(
                f"{symbol}\t{wanted if wanted is not None else '<unset>'}"
                f"\t{resolved if resolved is not None else '<unset>'}"
            )
        return 0
    if mode != "exact":
        raise SystemExit("mode must be exact or report")
    if differences:
        print(
            f"Resolved config differs from the canonical unsigned profile "
            f"({len(differences)} symbols, "
            f"{metadata['package_difference_count']} package symbols).",
            file=sys.stderr,
        )
        return 1
    print("Resolved config matches the canonical unsigned 31.6 x86 profile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
