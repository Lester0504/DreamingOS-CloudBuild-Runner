#!/usr/bin/env bash
set -euo pipefail
source_root="${1:-source}"
cd "$source_root"
cp config/x86_64.config .config
old_b43_hash='dad47e90cd3db70663656f5ee37a9cab97d4c59a63788cf7b50c5988304ae23e'
new_b43_hash='e1f6b289892345d81f67a974f572cc3dee33894bd2b5a646e934d018bfe53ab8'
grep -q "^PKG_MIRROR_HASH:=$old_b43_hash$" tools/b43-tools/Makefile
sed -i "s/^PKG_MIRROR_HASH:=$old_b43_hash$/PKG_MIRROR_HASH:=$new_b43_hash/" tools/b43-tools/Makefile
grep -q "^PKG_MIRROR_HASH:=$new_b43_hash$" tools/b43-tools/Makefile
mkdir -p "$RUNNER_TEMP/disabled-kernel-patches"
mv target/linux/generic/pending-7.4/791-tg3-Fix-DMA-allocations-on-57766-devices.patch "$RUNNER_TEMP/disabled-kernel-patches/"
sed -i '/^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=/d; /^CONFIG_DREAMINGWRT_RELEASE_KEY_ID=/d' .config
grep -q '^CONFIG_TARGET_x86_64_DEVICE_generic=y$' .config
grep -q '^CONFIG_LINUX_7_4=y$' .config
! grep -q '^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=' .config
find package/lester -type f -name '*.seed' -exec sed -i '/^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=/d; /^CONFIG_DREAMINGWRT_RELEASE_KEY_ID=/d' {} +
rm -f files/etc/init.d/nfsmount files/etc/ssh/sshd_config files/etc/uci-defaults/99-init-lester
: > feeds.conf
while read -r kind name source_path; do
  [[ "$kind" == src-link ]] || continue
  if [[ "$name" == lester ]]; then source_path="$PWD/package/lester"; else source_path="$PWD/$source_path"; fi
  test -d "$source_path"
  printf 'src-link %s %s\n' "$name" "$source_path" >> feeds.conf
done < feeds.conf.cloud
./scripts/feeds update -a
./scripts/feeds install -a
make prepare-tmpinfo
make defconfig
grep -q '^CONFIG_TARGET_x86_64_DEVICE_generic=y$' .config
! grep -q '^CONFIG_DREAMINGWRT_RELEASE_SIGNING_KEY=' .config
source_sha="$(git rev-parse HEAD)"
config_sha="$(sha256sum .config | awk '{print $1}')"
feed_state="$(find feeds -mindepth 1 -maxdepth 1 -type d -exec sh -c 'for feed do git -C "$feed" rev-parse --verify HEAD 2>/dev/null | sed "s#^#${feed##*/} #"; done' sh {} + | LC_ALL=C sort)"
feed_sha="$(printf '%s\n' "$feed_state" | sha256sum | awk '{print $1}')"
cache_key="$(printf '%s\n%s\n%s\n' "$source_sha" "$config_sha" "$feed_sha" | sha256sum | awk '{print $1}')"
printf 'source_sha=%s\n' "$source_sha" >> "$GITHUB_OUTPUT"
printf 'config_sha=%s\n' "$config_sha" >> "$GITHUB_OUTPUT"
printf 'cache_key=%s\n' "$cache_key" >> "$GITHUB_OUTPUT"
printf 'BUILD_ROOT=%s\n' "$PWD" >> "$GITHUB_ENV"
echo 'Private-source x86_64 configuration passed.'
