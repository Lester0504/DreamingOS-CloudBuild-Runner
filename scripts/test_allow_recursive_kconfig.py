#!/usr/bin/env python3
"""Regression coverage for the temporary OpenWrt Kconfig patch."""

from __future__ import annotations

import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).with_name("allow-recursive-kconfig.py")
SPEC = importlib.util.spec_from_file_location("allow_recursive_kconfig", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
PATCHER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PATCHER)


class AllowRecursiveKconfigTests(unittest.TestCase):
    def test_patches_both_supported_indentation_depths(self) -> None:
        for indent in ("\t", "\t\t"):
            with self.subTest(indent=repr(indent)):
                source = f"{indent}if (sym_check_deps(sym))\n{indent}\tyynerrs++;\n"
                patched = PATCHER.patch_parser("fixture", source)
                self.assertIn("OPENWRT_ALLOW_RECURSIVE_DEPS", patched)
                self.assertIn(f"{indent}if (sym_check_deps(sym)) {{", patched)
                self.assertIn(f"{indent}\t\tyynerrs++;\n", patched)
                self.assertEqual(patched.count("sym_check_deps(sym)"), 1)

    def test_rejects_unexpected_block_count(self) -> None:
        with self.assertRaisesRegex(SystemExit, "block count"):
            PATCHER.patch_parser("fixture", "no recursive check here\n")

        duplicate = (
            "\t\tif (sym_check_deps(sym))\n\t\t\tyynerrs++;\n" * 2
        )
        with self.assertRaisesRegex(SystemExit, "block count"):
            PATCHER.patch_parser("fixture", duplicate)

    def test_main_prevalidates_both_parser_files_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = pathlib.Path(temporary_directory)
            parser_directory = root / "scripts/config"
            parser_directory.mkdir(parents=True)
            parser_y = parser_directory / "parser.y"
            parser_tab_c = parser_directory / "parser.tab.c"
            parser_y.write_text("\t\tif (sym_check_deps(sym))\n\t\t\tyynerrs++;\n")
            parser_tab_c.write_text("parser has no dependency check\n")

            original_parser_y = parser_y.read_bytes()
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(root)],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("parser.tab.c", result.stderr)
            self.assertEqual(parser_y.read_bytes(), original_parser_y)

    def test_main_patches_both_real_parser_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = pathlib.Path(temporary_directory)
            parser_directory = root / "scripts/config"
            parser_directory.mkdir(parents=True)
            (parser_directory / "parser.y").write_text(
                "\t\tif (sym_check_deps(sym))\n\t\t\tyynerrs++;\n"
            )
            (parser_directory / "parser.tab.c").write_text(
                "\tif (sym_check_deps(sym))\n\t\tyynerrs++;\n"
            )

            subprocess.run(
                [sys.executable, str(SCRIPT), str(root)], check=True
            )

            for parser_name in ("parser.y", "parser.tab.c"):
                with self.subTest(parser=parser_name):
                    result = (parser_directory / parser_name).read_text()
                    self.assertEqual(result.count("OPENWRT_ALLOW_RECURSIVE_DEPS"), 1)
                    self.assertEqual(result.count("sym_check_deps(sym)"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
