#!/usr/bin/env python3
"""Prepare an immutable Nuo Hub release and verify it locally or over HTTPS."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import artwork
import catalog as packages
from distributions import ASSETS, check_inputs, digest, pins
from review import INDEX_LIMIT, PACKAGE_LIMIT, MANIFEST, inspect_file, read_registry, regular, require

CHANNEL = "stable/linux-x86_64"
BASE = "https://runnuo-hub.github.io/registry/"
NOTICES = ("README.md", "MIT.txt", "Apache-2.0.txt", "THIRD-PARTY.md")


def website_assets(read):
    assets = {}
    records = pins(ROOT)
    for name, expected in records["website"]["files"].items():
        data = read(name, INDEX_LIMIT)
        require(digest(data) == expected, f"Unreviewed website asset: {name}")
        assets[name] = data
    expected_map = {key: package["id"] for key, package in records["packages"].items()}
    require(json.loads(assets["distributions.json"]) == {"schema": 1, "packages": expected_map},
            "Website recipe links differ from the approved distributions")
    return assets


def read_key():
    pin = (ROOT / "stable.pub").read_text(encoding="ascii").strip()
    require(re.fullmatch("[a-f0-9]{64}", pin), "Invalid pinned Ed25519 public key")
    # RFC 8410 SubjectPublicKeyInfo for a raw 32-byte Ed25519 public key.
    return bytes.fromhex("302a300506032b6570032100" + pin)


def check_signature(data, signature):
    require(len(signature) == 64, "Invalid signature size")
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch)
        (path / "key.der").write_bytes(read_key())
        (path / "index").write_bytes(data)
        (path / "sig").write_bytes(signature)
        check = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", "key.der",
                                "-keyform", "DER", "-rawin", "-in", "index", "-sigfile", "sig"],
                               cwd=path, capture_output=True, timeout=15)
        require(check.returncode == 0, "Catalog signature verification failed")


def sign(data, key, output):
    require(not key.is_symlink(), "Use a regular private key")
    key = key.resolve(strict=True)
    info = key.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            "Use an owner-only signing key")
    require(not key.is_relative_to(ROOT) and not key.is_relative_to(output.resolve()),
            "Keep the private key outside the repository and output directory")
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "index"
        path.write_bytes(data)
        signed = subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", key, "-in", path],
                                check=True, stdout=subprocess.PIPE, timeout=60).stdout
    check_signature(data, signed)
    return signed


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(name, limit):
    request = urllib.request.Request(BASE + name, headers={"User-Agent": "Nuo-Hub-Verification"})
    with urllib.request.build_opener(NoRedirect).open(request, timeout=40) as reply:
        require(reply.status == 200, f"Unexpected HTTP status for {name}")
        data = reply.read(limit + 1)
        require(0 < len(data) <= limit, f"Bad release file size for {name}")
        return data


def validate(data, read_object, destination=None):
    """Check the complete release against reviewed inputs, including the display metadata."""
    registry = read_registry(ROOT / "registry.toml")
    catalog = json.loads(data)
    require(set(catalog) == {"version", "target", "schema", "expires", "entries"}
            and catalog["schema"] == registry["schema"] + 1 and catalog["target"] == registry["target"]
            and type(catalog["version"]) is int and 1 < catalog["version"] < 2**64,
            "Invalid stable catalog header")
    now = time.time()
    require(type(catalog["expires"]) is int and now < catalog["expires"] <= now + 90 * 86400,
            "Catalog expired or lifetime exceeds 90 days")
    entries = catalog["entries"]
    require(len(entries) == len(registry["package"]), "Registration count mismatch")
    canonical = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    require(digest(canonical) == (ROOT / "entries.sha256").read_text().strip(),
            "Review the generated entries and update entries.sha256 before signing")
    objects = {}
    for entry, package in zip(entries, registry["package"], strict=True):
        for k in ("id", "kind", "publisher", "version", "digest"):
            require(entry[k] == package[k], f"Registration mismatch in {k}")
        if catalog["schema"] == 3:
            require(entry["target"] == package["target"], "Unreviewed package target")
            if entry["kind"] in {"bundle", "skill"}:
                require(entry["digest"] == packages.content_digest(entry["kind"], package["files"]),
                        "Content digest mismatch")
        files = entry["files"]
        require(len(files) == len(package["files"]) and
                {f["path"]: f["sha256"] for f in files} == package["files"],
                f"Unregistered files in {entry['id']}")
        require(sum(f["size"] for f in files) <= PACKAGE_LIMIT, "Package too large")
        for f in files:
            size, sha = f["size"], f["sha256"]
            require(type(size) is int and 0 < size <= PACKAGE_LIMIT, "Invalid object size")
            require(objects.setdefault(sha, size) == size, "Conflicting sizes for a shared file")

    def check(item):
        sha, size = item
        content = read_object("objects/" + sha, size)
        require(len(content) == size and digest(content) == sha, f"Object digest mismatch {sha}")
        if destination:
            (destination / "objects" / sha).write_bytes(content)
        return sha, content

    with ThreadPoolExecutor(max_workers=5) as pool:
        verified = dict(pool.map(check, objects.items()))
    for entry in entries:
        for f in entry["files"]:
            content = verified[f["sha256"]]
            inspect_file(f["path"], content)
            if catalog["schema"] == 3 and f["path"] == artwork.ICON:
                artwork.validate_png(content)
            if f["path"] == MANIFEST[entry["kind"]]:
                spec = packages.manifest(entry["kind"], content)
                if catalog["schema"] == 3:
                    if entry["kind"] != "skill":
                        require(spec.get("icon") == (artwork.ICON if any(
                            file["path"] == artwork.ICON for file in entry["files"]) else None),
                            "The declared package icon differs from the file set")
                    surface = packages.surface(entry["kind"], spec)
                    require(all(entry[k] == v for k, v in surface.items())
                            and spec["description"] == entry["description"],
                            "Catalog capabilities differ from the native declaration")
                require(spec["id"] == entry["id"] and spec["version"] == entry["version"]
                        and spec["name"] == entry["name"]
                        and spec.get("root_url", "") == entry["endpoint"],
                        "Mismatched package manifest")
    if catalog["schema"] == 3:
        packages.resolve(entries)
    print(f"Revision {catalog['version']} · {len(entries)} packages · {len(objects)} verified objects")
    print("Expires", datetime.fromtimestamp(catalog["expires"], tz=timezone.utc).isoformat())
    return catalog


def native_icons(catalog):
    """Schema 3 artwork uses reviewed package icons ahead of recipe artwork."""
    if catalog["schema"] != 3:
        return {}
    return {entry["id"]: f["sha256"] for entry in catalog["entries"]
            for f in entry["files"] if f["path"] == artwork.ICON}


def verified_icons(read, catalog):
    expected = {runtime: item["files"][artwork.ICON]
                for runtime, item in pins(ROOT)["packages"].items() if artwork.ICON in item["files"]}
    expected.update(native_icons(json.loads(catalog)))
    if not expected:
        return {}
    return artwork.decode(catalog, read("icons.pack", artwork.PACK_LIMIT), expected, check_signature)


def renewed_index(data, signature, days):
    """Renew the lifetime of a signed release without rebuilding any plugin."""
    require(1 <= days <= 90, "Choose a lifetime between 1 and 90 days")
    check_signature(data, signature)
    catalog = json.loads(data)
    now = int(time.time())
    expires = now + days * 86400
    require(type(catalog["version"]) is int and 1 < catalog["version"] < 2**64 - 1,
            "Invalid previous revision")
    require(type(catalog["expires"]) is int and now < catalog["expires"] < expires,
            "Renew a current release with a later expiry, or rebuild after expiration")
    catalog.update(version=catalog["version"] + 1, expires=expires)
    encoded = (json.dumps(catalog, sort_keys=True, separators=(",", ":")) + "\n").encode()
    require(len(encoded) <= INDEX_LIMIT, "Catalog exceeds the client limit")
    return encoded


def prepare(source, output, key, renew_days=None):
    require(not output.exists() and not output.is_symlink(), "Use a new output directory")
    require(not source.is_symlink(), "Refusing a symlinked input directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    original = regular(source, "catalog.json", INDEX_LIMIT)
    data = (original if renew_days is None else
            renewed_index(original, regular(source, "catalog.sig", 64), renew_days))
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        site = Path(scratch) / "site"
        channel = site / CHANNEL
        (channel / "objects").mkdir(parents=True)
        catalog = validate(data, lambda name, size: regular(source, name, size), channel)
        if renew_days is None:
            icons = check_inputs(ROOT, catalog)
            for name, pin in native_icons(catalog).items():
                icons[name] = regular(channel, "objects/" + pin, artwork.ICON_LIMIT)
            web = ROOT.parent / "website"
        else:
            # Renew an existing signed release with its already published assets.
            icons = verified_icons(lambda name, size: regular(source, name, size), original)
            web = source.parents[1]
        for name, content in website_assets(lambda name, size: regular(web, name, size)).items():
            (site / name).write_bytes(content)
        (site / "notices").mkdir()
        for name in NOTICES:
            (site / "notices" / name).write_bytes(regular(ROOT / "notices", name, 128 * 1024))
        (site / ".nojekyll").touch()
        (site / "stable.pub").write_bytes(regular(ROOT, "stable.pub", 65))
        if icons:
            payload = artwork.encode(data, icons)
            (channel / "icons.pack").write_bytes(sign(payload, key, output) + payload)
        (channel / "catalog.json").write_bytes(data)
        (channel / "catalog.sig").write_bytes(sign(data, key, output))
        site.rename(output)


def verify(read, revision=None):
    data = read(CHANNEL + "/catalog.json", INDEX_LIMIT)
    check_signature(data, read(CHANNEL + "/catalog.sig", 64))
    if revision is not None:
        require(json.loads(data)["version"] == revision, "Unexpected catalog revision")
    require(read("stable.pub", 65) == (ROOT / "stable.pub").read_bytes(),
            "Website key differs from the local trust root")
    website_assets(read)
    verified_icons(lambda name, size: read(CHANNEL + "/" + name, size), data)
    for name in NOTICES:
        require(read("notices/" + name, 128 * 1024) == regular(ROOT / "notices", name, 128 * 1024),
                f"Package notice is stale: {name}")
    return validate(data, lambda name, size: read(CHANNEL + "/" + name, size))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("prepare", "renew"):
        stage = commands.add_parser(action)
        if action == "renew":
            stage.add_argument("--site", type=Path, required=True)
            stage.add_argument("--days", type=int, required=True)
        else:
            stage.add_argument("--input", type=Path, required=True)
        stage.add_argument("--out", type=Path, required=True)
        stage.add_argument("--key", type=Path, required=True)
    check = commands.add_parser("verify")
    check.add_argument("--revision", type=int)
    check.add_argument("--check-inputs", action="store_true",
                       help="Also verify all sibling distribution recipes against this catalog")
    group = check.add_mutually_exclusive_group(required=True)
    group.add_argument("--site", type=Path)
    group.add_argument("--online", action="store_true")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.input, args.out, args.key)
    elif args.action == "renew":
        prepare(args.site / CHANNEL, args.out, args.key, args.days)
    else:
        read = fetch if args.online else lambda name, size: regular(args.site, name, size)
        catalog = verify(read, args.revision)
        if args.check_inputs:
            check_inputs(ROOT, catalog)
            print("All distribution recipes match the reviewed catalog")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as err:
        sys.exit(f"Release refused: {err}")
