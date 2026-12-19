#!/usr/bin/env python3
"""Make the Linux 7.4 kernel rule derive vermagic from its final config."""

import pathlib
import sys


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: prepare-kernel-vermagic.py KERNEL_DEFAULTS_MK")

    path = pathlib.Path(sys.argv[1])
    text = path.read_text(encoding="utf-8")
    old = "\tcp $(TOPDIR)/.vermagic $(LINUX_DIR)/.vermagic\n"
    new = "\tgrep '=[ym]' $(LINUX_DIR)/.config.set | LC_ALL=C sort | $(MKHASH) md5 > $(LINUX_DIR)/.vermagic\n"
    if text.count(old) != 1:
        raise SystemExit("OpenWrt kernel defaults did not contain the expected vermagic copy rule")
    path.write_text(text.replace(old, new), encoding="utf-8")


if __name__ == "__main__":
    main()
