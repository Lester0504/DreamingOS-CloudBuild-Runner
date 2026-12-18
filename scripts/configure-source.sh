#!/usr/bin/env bash
set -euo pipefail
source_root="${1:-source}"
cd "$source_root"
cp config/x86_64.config .config
old_b43_hash='dad47e90cd3db70663656f5ee37a9cab97d4c59a63788cf7b50c5988304ae23e'
new_b43_hash='e1f6b289892345d81f67a974f572cc3dee33894bd2b5a646e934d018bfe53ab8'
grep -q "^PKG_MIRROR_HASH:=$old_b43_hash$" tools/b43-tools/Makefile
sed -i "s/^PKG_MIRROR_HASH:=$old_b43_hash$/$new_b43_hash/" tools/b43-tools/Makefile
grep -q "^PKG_MIRROR_HASH:=$new_b43_hash$" tools/b43-tools/Makefile
mkdir -p "$RUNNER_TEMP/disabled-kernel-patches"
python3 "$RUNNER_TEMP/filter-x86-config.py" "$PWD" "$RUNNER_TEMP/disabled-x86-packages"
python3 "$RUNNER_TEMP/allow-recursive-kconfig.py" "$PWD"
mv target/linux/generic/pending-7.4/791-tg3-Fix-DMA-allocations-on-57766-devices.patch "$RUNNER_TEMP/disabled-kernel-patches/"
sed -i '/^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=/d; /^CONFIG_DREAMINGWRT_RELEASE_KEY_ID=/d' .config
grep -q '^CONFIG_TARGET_x86_64_DEVICE_generic=y$' .config
grep -q '^CONFIG_LINUX_7_4=y$' .config
grep -q '^CONFIG_PACKAGE_luci-app-ssr-plus=y$' .config
grep -q '^CONFIG_PACKAGE_mihomo=y$' .config
grep -q '^CONFIG_PACKAGE_frpc=y$' .config
grep -q '^CONFIG_PACKAGE_luci-app-frpc=y$' .config
! grep -q '^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=' .config
find package/lester -type f -name '*.seed' -exec sed -i '/^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=/d; /^CONFIG_DREAMINGWRT_RELEASE_KEY_ID=/d' {} +
rm -f files/etc/init.d/nfsmount files/etc/ssh/sshd_config files/etc/uci-defaults/99-init-lester
: > feeds.conf
while read -r kind name source_path; do
  [[ "$kind" == src-link ]] || continue
  if [[ "$name" == lester ]]; then source_path="$PWD/package/lester"; else source_path="$PWD/$source_path"; fi
  test -d "$source_path"
  printf 'src-link %s %s\\n' "$name" "$source_path" >> feeds.conf
done < feeds.conf.cloud
./scripts/feeds update -a
./scripts/feeds install -a
make prepare-tmpinfo RECURSIVE_DEP_IS_ERROR=0 OPENWRT_ALLOW_RECURSIVE_DEPS=1
KCONFIG_RECURSIVE_IS_ERROR=0 OPENWRT_ALLOW_RECURSIVE_DEPS=1 make defconfig RECURSIVE_DEP_IS_ERROR=0

grep -q '^CONFIG_TARGET_x86_64_DEVICE_generic=y$' .config
! grep -q '^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=' .config
source_sha="$(git rev-parse HEAD)"
config_sha="$(sha256sum .config | awk '{print $1}')"
feed_sha="$(for feed in feeds/*; do
  [[ -e "$feed/.git" ]] || continue
  printf '%s:%s\\n' "${feed##*/}" "$(git -C "$feed" rev-parse HEAD)"
done | LC_ALL=C sort | sha256sum | awk '{print $1}')"
host_fingerprint="$(cat /etc/os-release; ldd --version | head -1; gcc --version | head -1; make --version | head -1)"
cache_key="$(printf '%s\\n%s\\n%s\\n%s\\n%s\\n' "$source_sha" "$config_sha" "$feed_sha" "$host_fingerprint" "${GITHUB_SHA:-local}" | openssl dgst -sha256 -hmac "${CACHE_HMAC_KEY:-local}" | awk '{print $NF}')"
printf 'cache_key=%s\\n' "$cache_key" >> "$GITHUB_OUTPUT"
printf 'BUILD_ROOT=%s\\n' "$PWD" >> "$GITHUB_ENV"
echo 'Private-source x86_64 configuration passed.'
