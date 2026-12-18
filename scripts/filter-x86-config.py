#!/usr/bin/env python3
"""Remove non-x86 package variants that make feed Kconfig recursive."""

import pathlib
import shutil
import sys


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: filter-x86-config.py SOURCE_ROOT SCRATCH_ROOT")
    source_root = pathlib.Path(sys.argv[1]).resolve()
    scratch_root = pathlib.Path(sys.argv[2]).resolve()
    config_path = source_root / ".config"
    config_text = config_path.read_text(encoding="utf-8")
    required = (
        "CONFIG_TARGET_x86_64_DEVICE_generic=y",
        "CONFIG_PACKAGE_mihomo=y",
        "CONFIG_PACKAGE_luci-app-ssr-plus=y",
        "CONFIG_PACKAGE_frpc=y",
        "CONFIG_PACKAGE_luci-app-frpc=y",
    )
    if any(value not in config_text.splitlines() for value in required):
        raise SystemExit("x86 defconfig lost a required selected package")

    package_links = (
        "kiddin9/shadowsocks-rust-next",
        "kiddin9/easytier",
        "kiddin9/easytier-next",
        "kiddin9/luci-app-easytier",
        "kiddin9/luci-app-easytier-next",
        "kiddin9/frpc-next",
        "kiddin9/luci-app-frpc-next",
        "kiddin9/tailscale-next",
        "luci/luci-app-tailscale-community",
        "luci/luci-app-cloudflared",
        "luci/luci-app-frpc",
        "luci/luci-app-ssr-plus",
        "kiddin9/cloudflared-next",
        "kiddin9/luci-app-cloudflared-next",
        "kiddin9/wwand-rsim",
        "kiddin9/luci-app-ssserver-next",
        "packages/squeezelite",
    )
    removed = []
    for relative_path in package_links:
        package_path = source_root / "package/feeds" / relative_path
        if package_path.is_symlink():
            package_path.unlink()
            removed.append(relative_path)

    excluded_core_variants = (
        "package/new/helloworld/luci-app-ssr-plus",
        "feed-sources/kiddin9/mihomo-alpha",
        "feed-sources/kiddin9/mihomo-meta",
    )
    for relative_path in excluded_core_variants:
        package_path = source_root / relative_path
        if package_path.is_dir() and not package_path.is_symlink():
            destination = scratch_root / pathlib.Path(relative_path).name
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise SystemExit(f"scratch destination already exists: {destination}")
            shutil.move(str(package_path), str(destination))
            removed.append(relative_path)

    selected_core = {
        "mihomo": "package/new/helloworld/mihomo",
        "luci-app-ssr-plus": "feed-sources/kiddin9/luci-app-ssr-plus",
    }
    for package_name, relative_path in selected_core.items():
        package_path = source_root / relative_path
        if not package_path.is_dir():
            raise SystemExit(f"required x86 package source is missing: {relative_path}")
        print(f"Preserved selected package: {package_name}")

    conflicts = (
        "feed-sources/kiddin9/shadowsocks-rust-next",
        "feed-sources/kiddin9/easytier",
        "feed-sources/kiddin9/easytier-next",
        "feed-sources/kiddin9/luci-app-easytier",
        "feed-sources/kiddin9/luci-app-easytier-next",
        "feed-sources/kiddin9/luci-app-frpc-next",
        "feed-sources/kiddin9/frpc-next",
        "feed-sources/kiddin9/luci-app-cloudflared-next",
        "feed-sources/kiddin9/luci-app-easytier-next",
        "feed-sources/kiddin9/luci-app-ssserver-next",
        "feed-sources/kiddin9/wwand-rsim",
        "feed-sources/packages/net/cloudflared",
        "feed-sources/packages/net/tailscale",
        "feed-sources/packages/sound/squeezelite",
        "feed-sources/luci/applications/luci-app-cloudflared",
        "feed-sources/luci/applications/luci-app-tailscale-community",
    )
    for relative_path in conflicts:
        path = source_root / relative_path
        if path.is_symlink():
            path.unlink()
            removed.append(relative_path)
        elif path.is_dir():
            destination = scratch_root / pathlib.Path(relative_path).name
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise SystemExit(f"scratch destination already exists: {destination}")
            shutil.move(str(path), str(destination))
            removed.append(relative_path)

    disabled_symbols = (
        "CONFIG_PACKAGE_kmod-phy-aeonsemi-as21xxx",
        "CONFIG_PACKAGE_aeonsemi-as21xxx-firmware",
    )
    config_lines = []
    for line in config_text.splitlines():
        if any(line.startswith(f"{symbol}=") for symbol in disabled_symbols):
            symbol = line.split("=", 1)[0]
            config_lines.append(f"# {symbol} is not set")
        else:
            config_lines.append(line)
    config_path.write_text("\n".join(config_lines) + "\n", encoding="utf-8")
    for symbol in disabled_symbols:
        if f"{symbol}=m" in config_lines or f"{symbol}=y" in config_lines:
            raise SystemExit(f"x86-only package filter did not disable {symbol}")

    print("Temporary x86 package filter removed:")
    for relative_path in removed:
        print(relative_path)
    print("Temporary x86 package filter disabled:")
    for symbol in disabled_symbols:
        print(symbol)
    for relative_path in ("lester/mtk-wpad", "lester/mtwifi-scripts"):
        package_path = source_root / "package/feeds" / relative_path
        if package_path.is_symlink():
            package_path.unlink()
            removed.append(relative_path)


if __name__ == "__main__":
    main()
