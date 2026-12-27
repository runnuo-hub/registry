#!/usr/bin/env python3
"""Rebuild the reviewed native tools and workflow modules in a trusted local workspace.

This invokes Cargo on the maintainer's prepared extension sources. No registry
signing credentials are needed. Providers and standalone agents must have their
reviewed dist/ assets available before this command runs.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from build import (DEFAULT_SERVER, DEFAULT_SOURCES, PACKAGE_LIMIT, Invalid, directory,
                   git_source, read_registry, regular, require, sha, stage, verify_dependencies)

WASM = "wasm32-unknown-unknown"
# The pinned web sources predate the prepared SDK's SemVer and SPDX dependencies.
# Allow only this exact offline lock transition, and only in the disposable copy.
WEB_LOCK = "92fe66c7e70421fc4dd9523761372bf6c0c84026424d75e8ba9c644cabe9f680"
WEB_SDK_LOCK = "6275b61d4d3cbd8f0fee4141ef363ef33e3369a7ecb5971854efdf522274ed58"


def web_source(repo, revision, work, env):
    archive = work / "web.tar"
    subprocess.run(["git", "-C", repo, "archive", "--format=tar", "--output", archive, revision],
                   check=True, env=env)
    copy = work / "web"
    with tarfile.open(archive) as files:
        require(all(f.isfile() or f.isdir() for f in files), "Unexpected web source link")
        files.extractall(copy, filter="data")
    config = regular(repo, ".cargo/config.toml", 256 * 1024)
    (copy / ".cargo").mkdir(exist_ok=True)
    (copy / ".cargo/config.toml").write_bytes(config)
    lock = copy / "Cargo.lock"
    require(sha(lock.read_bytes()) == WEB_LOCK, "Unexpected web source lock")
    subprocess.run(["cargo", "metadata", "--offline", "--format-version", "1"], cwd=copy,
                   env=env, check=True, stdout=subprocess.DEVNULL)
    require(sha(lock.read_bytes()) == WEB_SDK_LOCK, "Review the changed web dependency lock")
    return copy


def compile_package(item, repo, work, jobs):
    name = item["id"]
    wasm = item["kind"] in {"workflow", "extension"}
    cache = ROOT / "target" / ("workflows" if wasm else "tools-web" if name == "web" else "tools")
    projects = repo.parents[2]
    require(projects != Path(projects.anchor), "Provide the prepared project workspace")
    flags = (f"--remap-path-prefix={Path.home()}=/build/home "
             f"--remap-path-prefix={projects}=/build/projects")
    env = dict(os.environ, RUSTFLAGS=flags, CARGO_TARGET_DIR=str(cache), GIT_NO_LAZY_FETCH="1")
    env.pop("CARGO_ENCODED_RUSTFLAGS", None)
    # The tree-sitter grammars also embed C and C++ source paths.
    if name == "code-query":
        native = flags.replace("--remap-path-prefix=", "-ffile-prefix-map=")
        env.update(CFLAGS=native, CXXFLAGS=native)
    if name == "web":
        repo = web_source(repo, item["commit"], work, env)
    else:
        head = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
        require(head == item["commit"], f"{name}: expected the registered commit")
        status = subprocess.check_output(["git", "-C", repo, "status", "--porcelain", "--", ".",
                                          ":(exclude)README.md", ":(exclude)README.zh.md"])
        require(not status, f"{name}: source checkout has unreviewed changes")
    command = ["cargo", "build", "--release", "--locked", "--offline", "-j", str(jobs)]
    if wasm:
        command.extend(["--target", WASM])
    subprocess.run(command, cwd=repo, env=env, check=True)
    artifact = f"{WASM}/release/nuo_app_{name.replace('-', '_')}.wasm" if wasm else f"release/nuo-tool-{name}"
    return regular(directory(cache), artifact, PACKAGE_LIMIT)


def rebuild(extensions, out, jobs, server):
    require(1 <= jobs <= 256, "Invalid parallel job count")
    require(not out.is_symlink() and (not out.exists() or (out.is_dir() and not any(out.iterdir()))),
            "Use a new or empty output directory")
    sources = directory(extensions).resolve()
    packages = read_registry(ROOT / "registry.toml")["package"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp, \
            tempfile.TemporaryDirectory(dir=out.parent) as stage_dir:
        work = Path(temp)
        tree = Path(stage_dir) / "artifacts"
        entries = []
        for item in packages:
            name = item["id"]
            repo = directory(sources / item["source"])
            dest = tree / name
            rebuild_code = item["kind"] in {"tool", "workflow", "extension"}
            binary = compile_package(item, repo, work, jobs) if rebuild_code else None
            if item["kind"] in {"extension", "workflow"}:
                case = git_source(repo, item["commit"], "cases.json", work)
                (work / f"{name}.json").write_bytes(case)
            for path in item["files"]:
                if not rebuild_code:
                    data = regular(directory(directory(repo / "dist") / name), path, PACKAGE_LIMIT)
                elif path.startswith("bin/") or path.endswith("app.wasm"):
                    data = binary
                else:
                    data = git_source(repo, item["commit"], path, work)
                file = dest / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
                if path.startswith("bin/"):
                    file.chmod(0o755)
            # A changed executable needs explicit digest review before it may be published.
            entries.append(stage(item, dest, work, None, server, propose=True))
        verify_dependencies(entries, server, work)
        os.replace(tree, out)
    print(f"Prepared {len(entries)} packages. Verify against the reviewed pins with build.py.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extensions", type=Path, default=DEFAULT_SOURCES)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=7)
    parser.add_argument("--server", type=Path, default=DEFAULT_SERVER)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    rebuild(args.extensions, args.out, args.jobs, args.server.resolve(strict=True))


if __name__ == "__main__":
    try:
        main()
    except Invalid as exc:
        sys.exit(str(exc))
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
        sys.exit(f"Rebuild failed ({type(exc).__name__}). Check the offline workspace and toolchain.")
