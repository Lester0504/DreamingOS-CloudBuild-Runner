#!/usr/bin/env python3
"""Allow OpenWrt Kconfig to write a config while retaining recursive diagnostics."""

import pathlib
import sys


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: allow-recursive-kconfig.py SOURCE_ROOT")
    root = pathlib.Path(sys.argv[1]).resolve()
    old = "if (sym_check_deps(sym))\n\t\tyynerrs++;"
    new = (
        "if (sym_check_deps(sym)) {\n"
        "\t\t\tif (!getenv(\"OPENWRT_ALLOW_RECURSIVE_DEPS\"))\n"
        "\t\t\t\tyynerrs++;\n"
        "\t\t}"
    )
    for relative_path in ("scripts/config/parser.y", "scripts/config/parser.tab.c"):
        path = root / relative_path
        content = path.read_text(encoding="utf-8")
        if content.count(old) != 1:
            raise SystemExit(f"Unexpected recursive dependency block count in {relative_path}")
        path.write_text(content.replace(old, new), encoding="utf-8")


if __name__ == "__main__":
    main()
