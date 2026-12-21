#!/usr/bin/env python3
"""Allow OpenWrt Kconfig to write a config while retaining recursive diagnostics."""

import pathlib
import re
import sys


RECURSIVE_DEPENDENCY = re.compile(
    r"(?m)^(?P<indent>\t*)if \(sym_check_deps\(sym\)\)\n"
    r"(?P=indent)\tyynerrs\+\+;\n"
)


def patch_parser(relative_path, content):
    matches = list(RECURSIVE_DEPENDENCY.finditer(content))
    if len(matches) != 1:
        raise SystemExit(f"Unexpected recursive dependency block count in {relative_path}")

    def replace(match):
        indent = match.group("indent")
        return (
            f"{indent}if (sym_check_deps(sym)) {{\n"
            f"{indent}\tif (!getenv(\"OPENWRT_ALLOW_RECURSIVE_DEPS\"))\n"
            f"{indent}\t\tyynerrs++;\n"
            f"{indent}}}\n"
        )

    return RECURSIVE_DEPENDENCY.sub(replace, content, count=1)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: allow-recursive-kconfig.py SOURCE_ROOT")
    root = pathlib.Path(sys.argv[1]).resolve()
    patched = {}
    for relative_path in ("scripts/config/parser.y", "scripts/config/parser.tab.c"):
        path = root / relative_path
        content = path.read_text(encoding="utf-8")
        patched[path] = patch_parser(relative_path, content)
    for path, content in patched.items():
        path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
