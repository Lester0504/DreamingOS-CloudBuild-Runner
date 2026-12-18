#!/usr/bin/env python3
"""Store OpenWrt build caches as chunked, age-encrypted GitHub Release assets."""

import hashlib
import hmac
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

PART_SIZE = 1700 * 1024 * 1024
CHUNK_SIZE = 8 * 1024 * 1024
CACHE_TAG = "openwrt-x86_64-cache"
KINDS = {
    "downloads": {
        "manifest_prefix": "openwrt-downloads",
        "prefix": "openwrt-downloads",
        "paths": ["dl"],
    },
    "tools": {
        "manifest_prefix": "openwrt-tools",
        "prefix": "openwrt-tools",
        "paths": [
            "staging_dir/host",
            "build_dir/host/stamp",
            "staging_dir/toolchain-x86_64_gcc-16.1.0_glibc",
        ],
        "stamps": [
            "staging_dir/host/stamp/.tools_compile_",
            "staging_dir/toolchain-x86_64_gcc-16.1.0_glibc/stamp/.toolchain_compile",
        ],
    },
    "toolchain": {
        "manifest_prefix": "openwrt-toolchain",
        "prefix": "openwrt-toolchain",
        "paths": [
            "staging_dir/target-x86_64_glibc",
            "staging_dir/toolchain-x86_64_gcc-16.1.0_glibc",
        ],
        "stamps": [
            "staging_dir/toolchain-x86_64_gcc-16.1.0_glibc/stamp/.toolchain_compile",
        ],
    },
}


def require_environment(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name} is missing")
    return value


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def release_exists(repository):
    result = subprocess.run(
        ["gh", "release", "view", CACHE_TAG, "--repo", repository],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def create_release(repository):
    run([
        "gh", "release", "create", CACHE_TAG, "--repo", repository,
        "--title", "Encrypted OpenWrt x86_64 build cache",
        "--notes", (
            "Age-encrypted build cache assets for the DreamingOS x86_64 GitHub Actions runner. "
            "Assets are encrypted before upload and are usable only with the repository cache identity."
        ),
        "--prerelease",
    ])


def save_cache(kind, repository, cache_root, cache_key, identity, work_dir):
    config = KINDS[kind]
    for relative_path in config["paths"]:
        if not (cache_root / relative_path).exists():
            raise RuntimeError(f"Cache input is missing: {relative_path}")
    for relative_path in config["paths"]:
        if (cache_root / relative_path).is_file():
            continue
        if not (cache_root / relative_path).is_dir() or not any((cache_root / relative_path).iterdir()):
            raise RuntimeError(f"Cache input directory is empty: {relative_path}")
    for stamp in config.get("stamps", []):
        if stamp.endswith("_"):
            parent = cache_root / pathlib.PurePosixPath(stamp).parent
            if not any(parent.glob(f"{pathlib.PurePosixPath(stamp).name}*")):
                raise RuntimeError(f"Cache input is missing its OpenWrt install stamp: {stamp}")
        elif not (cache_root / stamp).is_file():
            raise RuntimeError(f"Cache input is missing its OpenWrt install stamp: {stamp}")
    target_stamp = config.get("target_stamp")
    if target_stamp and not (cache_root / target_stamp).is_file():
        raise RuntimeError(f"Cache input is missing its OpenWrt target staging marker: {target_stamp}")
    if kind == "downloads" and os.environ.get("CACHE_COMPLETE", "false").lower() == "true":
        archive = cache_root / "dl/linux-7.4-rc7.tar.gz"
        if not archive.is_file():
            raise RuntimeError("Completed download phase is missing the Linux 7.4-rc7 source archive")
        digest = hashlib.sha256()
        with archive.open("rb") as source:
            for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
                digest.update(chunk)
        expected = "cd2dcf0b09e287d82d400897db820882f87e7a3b4824d8ea58513e0d41a0f0e4"
        if digest.hexdigest() != expected:
            raise RuntimeError("Linux 7.4-rc7 archive does not match the OpenWrt SHA256")

    identity_file = work_dir / "age-identity.txt"
    identity_file.write_text(identity + "\n", encoding="utf-8")
    identity_file.chmod(0o600)
    recipient = subprocess.check_output(
        ["age-keygen", "-y", str(identity_file)], text=True
    ).strip()
    if not re.fullmatch(r"age1[0-9a-z]+", recipient):
        raise RuntimeError("The Actions cache identity did not yield an age recipient")

    run_id = require_environment("GITHUB_RUN_ID")
    attempt = require_environment("GITHUB_RUN_ATTEMPT")
    bundle_id = f"run-{run_id}-{attempt}"
    ciphertext = work_dir / f"{config['prefix']}-{bundle_id}.tar.zst.age"
    with ciphertext.open("wb") as output:
        tar = subprocess.Popen(
            ["tar", "--create", "--file=-", "--directory", str(cache_root),
             "--exclude=*.tmp", "--", *config["paths"]],
            stdout=subprocess.PIPE,
        )
        compressor = subprocess.Popen(
            ["zstd", "--compress", "--threads=4", "-3", "--stdout"],
            stdin=tar.stdout,
            stdout=subprocess.PIPE,
        )
        tar.stdout.close()
        encryptor = subprocess.Popen(
            ["age", "--encrypt", "--recipient", recipient],
            stdin=compressor.stdout,
            stdout=output,
        )
        compressor.stdout.close()
        encrypt_status = encryptor.wait()
        compress_status = compressor.wait()
        tar_status = tar.wait()
    if tar_status or compress_status or encrypt_status:
        raise RuntimeError(
            f"Cache archive failed with tar={tar_status}, zstd={compress_status}, age={encrypt_status}"
        )

    digest = hashlib.sha256()
    with ciphertext.open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    ciphertext_hash = digest.hexdigest()
    hmac_key = require_environment("CACHE_HMAC_KEY").encode("utf-8")
    cache_complete = kind != "downloads" or (
        os.environ.get("CACHE_COMPLETE", "false").lower() == "true"
    )
    part_paths = []
    with ciphertext.open("rb") as source:
        part_number = 0
        while True:
            chunk = source.read(CHUNK_SIZE)
            if not chunk:
                break
            part = work_dir / f"{config['prefix']}-{bundle_id}-part-{part_number:03d}"
            with part.open("wb") as output:
                output.write(chunk)
                remaining = PART_SIZE - len(chunk)
                while remaining > 0:
                    chunk = source.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        break
                    output.write(chunk)
                    remaining -= len(chunk)
            part_paths.append(part)
            part_number += 1
    if not part_paths or len(part_paths) >= 1000:
        raise RuntimeError("Cache ciphertext produced an invalid Release asset count")

    manifest_name = f"{config['manifest_prefix']}-{bundle_id}.manifest"
    manifest = work_dir / manifest_name
    manifest_hmac = hmac.new(
        hmac_key,
        "\n".join([cache_key, bundle_id, str(len(part_paths)), ciphertext_hash, str(cache_complete).lower()]).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    manifest.write_text(
        "\n".join([
            "format=1",
            f"cache_key={cache_key}",
            f"bundle_id={bundle_id}",
            f"parts={len(part_paths)}",
            f"ciphertext_sha256={ciphertext_hash}",
            f"complete={str(cache_complete).lower()}",
            f"manifest_hmac={manifest_hmac}",
            "",
        ]),
        encoding="utf-8",
    )

    if not release_exists(repository):
        create_release(repository)
    run(["gh", "release", "upload", CACHE_TAG, *map(str, part_paths),
         "--repo", repository, "--clobber"])
    run(["gh", "release", "upload", CACHE_TAG, str(manifest),
         "--repo", repository, "--clobber"])

    release = json.loads(subprocess.check_output([
        "gh", "release", "view", CACHE_TAG, "--repo", repository,
        "--json", "assets",
    ], text=True))
    current_prefix = f"{config['prefix']}-{bundle_id}-part-"
    for asset in release["assets"]:
        name = asset["name"]
        if name == manifest_name or (name.startswith(current_prefix) and name[len(current_prefix):].isdigit()):
            continue
        if name.startswith(f"{config['prefix']}-run-") or (
            name.startswith(f"{config['manifest_prefix']}-run-") and name.endswith(".manifest")
        ):
            run(["gh", "release", "delete-asset", CACHE_TAG, name,
                 "--repo", repository, "--yes"])
    print(f"Saved encrypted {kind} cache bundle {bundle_id} with {len(part_paths)} parts.")


def restore_cache(kind, repository, cache_root, cache_key, identity, work_dir):
    config = KINDS[kind]
    if not release_exists(repository):
        print(f"No encrypted cache release exists for {kind}.", file=sys.stderr)
        return 2

    release = json.loads(subprocess.check_output([
        "gh", "release", "view", CACHE_TAG, "--repo", repository,
        "--json", "assets",
    ], text=True))
    manifest_prefix = f"{config['manifest_prefix']}-run-"
    manifests = sorted(
        [asset["name"] for asset in release["assets"]
         if asset["name"].startswith(manifest_prefix) and asset["name"].endswith(".manifest")],
        key=lambda value: tuple(map(int, re.search(r"run-([0-9]+)-([0-9]+)\.manifest$", value).groups())),
        reverse=True,
    )
    manifest_path = None
    fields = {}
    for manifest_name in manifests:
        downloaded = subprocess.run([
            "gh", "release", "download", CACHE_TAG, "--repo", repository,
            "--pattern", manifest_name, "--dir", str(work_dir),
        ])
        if downloaded.returncode:
            continue
        candidate_path = work_dir / manifest_name
        candidate_fields = {}
        for line in candidate_path.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                candidate_fields[key] = value
        allow_incomplete = os.environ.get("CACHE_ALLOW_INCOMPLETE", "false").lower() == "true"
        authenticated = authenticate_manifest(candidate_fields, cache_key)
        complete_is_required = kind != "downloads" or not allow_incomplete
        if authenticated and (candidate_fields.get("complete") == "true" or not complete_is_required):
            manifest_path = candidate_path
            fields = candidate_fields
            break
    if manifest_path is None:
        print(f"No {kind} cache matches this source commit and configuration.", file=sys.stderr)
        return 2
    bundle_id = fields.get("bundle_id", "")
    part_count = fields.get("parts", "")
    ciphertext_hash = fields.get("ciphertext_sha256", "")
    cache_complete = fields.get("complete", "false")
    if not re.fullmatch(r"run-[0-9]+-[0-9]+", bundle_id):
        raise RuntimeError("Cache manifest has an invalid bundle identifier")
    if not re.fullmatch(r"[0-9]{1,3}", part_count) or not 0 < int(part_count) < 1000:
        raise RuntimeError("Cache manifest has an invalid part count")
    if not re.fullmatch(r"[0-9a-f]{64}", ciphertext_hash):
        raise RuntimeError("Cache manifest has an invalid ciphertext checksum")
    if cache_complete not in ("true", "false"):
        raise RuntimeError("Cache manifest has an invalid completeness value")
    if kind != "downloads" and cache_complete != "true":
        raise RuntimeError(f"The {kind} cache is not marked complete")

    pattern = f"{config['prefix']}-{bundle_id}-part-*"
    run(["gh", "release", "download", CACHE_TAG, "--repo", repository,
         "--pattern", pattern, "--dir", str(work_dir)])
    parts = sorted(
        work_dir.glob(f"{config['prefix']}-{bundle_id}-part-*"),
        key=lambda path: path.name,
    )
    expected_names = [
        f"{config['prefix']}-{bundle_id}-part-{index:03d}"
        for index in range(int(part_count))
    ]
    if [part.name for part in parts] != expected_names:
        raise RuntimeError("Encrypted cache parts do not match their manifest")
    ciphertext = work_dir / f"{config['prefix']}-{bundle_id}.tar.zst.age"
    with ciphertext.open("wb") as output:
        for part in parts:
            with part.open("rb") as source:
                shutil.copyfileobj(source, output, length=8 * 1024 * 1024)
    digest = hashlib.sha256()
    with ciphertext.open("rb") as source:
        for chunk in iter(lambda: source.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != ciphertext_hash:
        raise RuntimeError("Encrypted cache ciphertext checksum failed")

    identity_file = work_dir / "age-identity.txt"
    identity_file.write_text(identity + "\n", encoding="utf-8")
    identity_file.chmod(0o600)
    cache_root.mkdir(parents=True, exist_ok=True)
    with ciphertext.open("rb") as encrypted:
        decrypted_archive = work_dir / "cache.tar.zst"
        decryptor = subprocess.Popen(
            ["age", "--decrypt", "--identity", str(identity_file)],
            stdin=encrypted,
            stdout=subprocess.PIPE,
        )
        with decrypted_archive.open("wb") as output:
            shutil.copyfileobj(decryptor.stdout, output, length=CHUNK_SIZE)
        decryptor.stdout.close()
        decrypt_status = decryptor.wait()
    if decrypt_status:
        raise RuntimeError(f"Cache decryption failed with status {decrypt_status}")
    run(["zstd", "--test", str(decrypted_archive)])
    listing = subprocess.check_output([
        "tar", "--use-compress-program=zstd --decompress --threads=4",
        "--list", "--file", str(decrypted_archive),
    ], text=True)
    allowed_paths = [pathlib.PurePosixPath(path) for path in config["paths"]]
    for entry in listing.splitlines():
        entry = entry.rstrip("/")
        if not entry:
            continue
        archive_path = pathlib.PurePosixPath(entry)
        if archive_path.is_absolute() or ".." in archive_path.parts or not archive_path.parts:
            raise RuntimeError("Cache archive contains an unsafe path")
        if not any(archive_path == allowed or allowed in archive_path.parents for allowed in allowed_paths):
            raise RuntimeError("Cache archive contains an unexpected path")
        if kind == "tools" and "stamp" in archive_path.parts and archive_path.name.startswith(".tools_compile_"):
            continue
        if kind == "tools" and "stamp" in archive_path.parts and archive_path.parts[0] == "build_dir":
            continue
        if kind == "toolchain" and archive_path.name in (".toolchain_compile", ".ver_check"):
            continue
    run([
        "tar", "--extract", "--use-compress-program=zstd --decompress --threads=4",
        "--file", str(decrypted_archive), "--directory", str(cache_root),
        "--no-same-owner", "--no-same-permissions",
    ])
    rebase_install_stamps(kind, cache_root)
    print(f"Restored encrypted {kind} cache bundle {bundle_id}.")
    return 0


def authenticate_manifest(fields, cache_key):
    if fields.get("format") != "1" or fields.get("cache_key") != cache_key:
        return False
    bundle_id = fields.get("bundle_id", "")
    part_count = fields.get("parts", "")
    ciphertext_hash = fields.get("ciphertext_sha256", "")
    cache_complete = fields.get("complete", "false")
    if not re.fullmatch(r"run-[0-9]+-[0-9]+", bundle_id):
        return False
    if not re.fullmatch(r"[0-9]{1,3}", part_count) or not 0 < int(part_count) < 1000:
        return False
    if not re.fullmatch(r"[0-9a-f]{64}", ciphertext_hash) or cache_complete not in ("true", "false"):
        return False
    hmac_key = require_environment("CACHE_HMAC_KEY").encode("utf-8")
    expected_hmac = hmac.new(
        hmac_key,
        "\n".join([cache_key, bundle_id, part_count, ciphertext_hash, cache_complete]).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(fields.get("manifest_hmac", ""), expected_hmac)


def rebase_install_stamps(kind, cache_root):
    if not KINDS[kind].get("stamps"):
        return
    stamps = []
    for stamp in KINDS[kind].get("stamps", []):
        if stamp.endswith("_"):
            parent = cache_root / pathlib.PurePosixPath(stamp).parent
            stamps.extend(parent.glob(f"{pathlib.PurePosixPath(stamp).name}*"))
        else:
            stamps.append(cache_root / stamp)
    if not stamps or any(not stamp.is_file() for stamp in stamps):
        raise RuntimeError(f"Installed {kind} cache is missing its OpenWrt install stamp")
    for stamp in stamps:
        stamp.touch()
    if kind == "tools":
        (cache_root / "staging_dir/host/.prepared").touch()
        (cache_root / "staging_dir/toolchain-x86_64_gcc-16.1.0_glibc/stamp/.gcc_final_installed").touch()
    if kind == "toolchain":
        (cache_root / "staging_dir/target-x86_64_glibc/.prepared").touch()


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("save", "restore"):
        raise RuntimeError("Usage: cloud-cache.py save|restore downloads|tools|toolchain")
    operation, kind = sys.argv[1:]
    if kind not in KINDS:
        raise RuntimeError("Unsupported cache kind")
    repository = require_environment("GITHUB_REPOSITORY")
    private_flag = subprocess.check_output([
        "gh", "api", f"repos/{repository}", "--jq", ".private",
    ], text=True).strip()
    if private_flag != "false":
        raise RuntimeError("The encrypted build-cache repository must remain public")
    cache_root = pathlib.Path(require_environment("CACHE_ROOT"))
    cache_key = require_environment("CACHE_KEY")
    identity = require_environment("CACHE_AGE_IDENTITY")
    work_root = pathlib.Path(os.environ.get("CACHE_WORK_ROOT", require_environment("RUNNER_TEMP")))
    work_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dreamingos-cache-", dir=work_root) as temporary:
        work_dir = pathlib.Path(temporary)
        if operation == "save":
            save_cache(kind, repository, cache_root, cache_key, identity, work_dir)
            return 0
        return restore_cache(kind, repository, cache_root, cache_key, identity, work_dir)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print(f"Cache command failed with status {error.returncode}: {error.cmd[0]}", file=sys.stderr)
        raise SystemExit(error.returncode)
    except Exception as error:
        print(f"Cache error: {error}", file=sys.stderr)
        raise SystemExit(1)
