#!/usr/bin/env python3
"""Assemble an unsigned, reviewed Nuo catalog from prebuilt extension artifacts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DEFAULT_SERVER = ROOT.parent / "nuo-server/target/debug/nuo-server"
DEFAULT_SOURCES = ROOT.parent / "extensions"
INDEX_LIMIT = 512 * 1024
PACKAGE_LIMIT = 64 * 1024 * 1024
ID = r"[a-z0-9]+(?:-[a-z0-9]+)*"
MANIFEST = {"provider": "provider.toml", "role": "agent.toml", "tool": "tool.toml",
            "extension": "plugin.toml", "workflow": "plugin.toml"}
FIELDS = ("id", "kind", "version", "publisher", "source", "commit", "digest")


class Invalid(ValueError):
    """The input would produce a catalog that is unsafe or inconsistent."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def directory(path):
    require(stat.S_ISDIR(path.lstat().st_mode), f"Expected a real directory: {path.name}")
    return path


def regular(root, relative, limit):
    require(relative and not Path(relative).is_absolute() and ".." not in Path(relative).parts
            and str(Path(relative)) == relative and "\\" not in relative, "Invalid input path")
    path = directory(root)
    for part in Path(relative).parts[:-1]:
        path = directory(path / part)
    path = path / Path(relative).name
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit,
            f"Expected a bounded regular file: {relative}")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        opened = os.fstat(stream.fileno())
        require(os.path.samestat(info, opened), f"File changed while opening: {relative}")
        data = stream.read(limit + 1)
    require(len(data) == info.st_size, f"File size changed: {relative}")
    return data


def allowed_paths(package):
    """Only support assets the corresponding Desktop installer understands."""
    name, kind = package["id"], package["kind"]
    yield re.escape(MANIFEST[kind])
    if kind == "provider":
        yield r"plugin\.wasm"
    elif kind == "role":
        yield r"prompt\.md"
    elif kind == "tool":
        yield f"bin/nuo-tool-{name}"
    elif kind == "workflow":
        yield r"(?:app\.wasm|example\.toml)"
    else:
        yield rf"agents/{ID}/agent\.toml"
        yield rf"workflows/{ID}/(?:plugin\.toml|app\.wasm|example\.toml)"
    if kind in {"provider", "tool", "role"}:
        yield r"icon\.png"


def validate(registry):
    require(set(registry) == {"schema", "target", "package"} and type(registry["schema"]) is int
            and registry["schema"] == 1,
            "Unsupported registration schema")
    require(registry["target"] == "linux-x86_64", "Unsupported catalog target")
    packages = registry["package"]
    require(isinstance(packages, list) and 0 < len(packages) <= 256, "Invalid package count")
    seen = set()
    for package in packages:
        require(set(package) == {*FIELDS, "files"} and all(
            isinstance(package[k], str) and package[k].strip() == package[k]
            and package[k] and package[k].isprintable() for k in FIELDS),
            "Missing or invalid registration fields")
        name, kind = package["id"], package["kind"]
        require(len(name) <= 64 and re.fullmatch(ID, name) and name not in seen,
                "Invalid or duplicate package ID")
        seen.add(name)
        require(kind in MANIFEST and re.fullmatch("nuo-ext-" + ID, package["source"]),
                f"{name}: invalid kind or source repository")
        require(re.fullmatch("[0-9a-f]{40}", package["commit"])
                and re.fullmatch("[0-9a-f]{64}", package["digest"]), f"{name}: invalid pin")
        files = package["files"]
        require(isinstance(files, dict) and MANIFEST[kind] in files, f"{name}: missing manifest")
        pattern = re.compile("|".join(allowed_paths(package)))
        for path, digest in files.items():
            require(pattern.fullmatch(path) and isinstance(digest, str)
                    and re.fullmatch("[0-9a-f]{64}", digest), f"{name}: invalid file registration")
    return registry


def read_registry(path):
    return validate(tomllib.loads(regular(path.parent, path.name, INDEX_LIMIT).decode()))


def render_registry(registry):
    lines = ["# Reviewed package inputs, with paths relative to the extension workspace.",
             "schema = 1", f'target = {json.dumps(registry["target"])}']
    for p in registry["package"]:
        lines.extend(("", "[[package]]"))
        lines.extend(f"{key} = {json.dumps(p[key])}" for key in FIELDS)
        lines.append("[package.files]")
        lines.extend(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in p["files"].items())
    return "\n".join(lines) + "\n"


def inspect_file(path, data):
    if path.endswith(".toml"):
        require(len(data) <= 1024 * 1024, f"Manifest is too large: {path}")
    if path.endswith("app.wasm"):
        require(len(data) <= 4 * 1024 * 1024, f"Workflow module is too large: {path}")
    # A private build path can be embedded in panic strings even in stripped binaries.
    remapped = data.replace(b"/build/home/.rustup/", b"").replace(b"/build/home/.cargo/", b"")
    require(not re.search(rb"/(?:home|Users)/[^/\x00\s]+/", remapped)
            and b"/data/projects/" not in data
            and not re.search(rb"user_[a-zA-Z0-9]{47,}|sk-[a-zA-Z0-9]{32,}|ghp_[a-zA-Z0-9]{30,}", data)
            and not re.search(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----", data),
            f"Private build data in {path}")
    if path.startswith("bin/"):
        require(data[:6] == b"\x7fELF\x02\x01" and data[18:20] == b"\x3e\x00",
                f"Expected an x86-64 ELF program: {path}")
    if path.endswith(".wasm"):
        require(data.startswith(b"\0asm\x01\0\0\0"), f"Invalid WASM module: {path}")
    if path.endswith(".toml"):
        def public(value):
            if isinstance(value, dict):
                return all(key.lower() not in {"api_key", "client_secret", "access_token",
                                               "refresh_token", "password", "private_key"}
                           and public(v) for key, v in value.items())
            return not isinstance(value, list) or all(public(v) for v in value)
        require(public(tomllib.loads(data.decode())), f"Credential field in {path}")


def expected_files(kind, spec, root):
    files = {MANIFEST[kind]}
    if spec.get("icon"):
        files.add("icon.png")
    if kind == "provider" and "wasm" in spec:
        require(spec["wasm"]["module"] == "plugin.wasm", "Invalid provider module")
        files.add("plugin.wasm")
    elif kind == "role" and "prompt_file" in spec:
        require(spec["prompt_file"] == "prompt.md", "Invalid agent prompt")
        files.add("prompt.md")
    elif kind == "tool":
        binary = "bin/nuo-tool-" + spec["id"]
        require(spec["runtime"] == "stdio" and spec["command"] == [binary],
                "Unsupported native tool")
        files.add(binary)
    elif kind == "workflow":
        if "strategy" not in spec["orchestration"]:
            files.add("app.wasm")
        if spec.get("preset"):
            files.add("example.toml")
    elif kind == "extension":
        provides = spec["provides"]
        require(set(provides) <= {"agents", "workflows"}, "Unsupported extension capability")
        for group, members in provides.items():
            for member in members:
                require(re.fullmatch(ID, member), "Invalid extension member")
                child = root / group / member
                child_kind = "workflow" if group == "workflows" else "role"
                manifest = tomllib.loads((child / MANIFEST[child_kind]).read_text(encoding="utf-8"))
                require(manifest["id"] == member, "Inconsistent member ID")
                files.update(f"{group}/{member}/{f}" for f in expected_files(child_kind, manifest, child))
    return files


def permissions(spec):
    labels = {"exec": "Execute commands", "fs_read": "Read files", "fs_write": "Write files",
              "network": "Network access", "config": "Tool configuration"}
    grants = []
    for key, value in sorted(spec.get("permissions", {}).items()):
        if key == "confined":
            grants.append("Workspace confined" if value else "Outside workspace allowed")
        elif key == "allow_domains":
            grants.extend(f"Network: {domain}" for domain in value)
        elif value:
            require(key in labels, f"Unsupported permission: {key}")
            grants.append(labels[key])
    if hooks := spec.get("wasm", {}).get("hooks"):
        grants.append("WASM: " + ", ".join(hooks))
    if calls := spec.get("capabilities", {}).get("tools"):
        grants.append("Tools: " + ", ".join(calls))
    if spec.get("runtime") == "stdio":
        grants.append("Native program running as the server user")
    return grants


def server_receipt(server, work, *args):
    run = subprocess.run([server, "plugin", *args], cwd=work, capture_output=True,
                         env={"HOME": str(work), "NUO_HOME": str(work)}, timeout=45)
    # Plugin failures may include arbitrary input text. Do not relay it to publication logs.
    require(run.returncode == 0, f"Server rejected {args[1].name} during {args[0]}")
    return json.loads(run.stdout)


def stage(package, source, work, objects, server, propose=False):
    name, kind = package["id"], package["kind"]
    snapshot = work / "packages" / name
    snapshot.mkdir(parents=True)
    files = []
    remaining = PACKAGE_LIMIT
    for path, pin in package["files"].items():
        data = regular(source, path, remaining)
        remaining -= len(data)
        actual = sha(data)
        if propose and (path.endswith("app.wasm") or path.startswith("bin/")):
            package["files"][path] = actual
        else:
            require(actual == pin, f"{name}: changed artifact {path}")
        inspect_file(path, data)
        dest = snapshot / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if path.startswith("bin/"):
            dest.chmod(0o755)
        if not propose:
            (objects / actual).write_bytes(data)
        files.append(dict(path=path, size=len(data), sha256=actual))
    spec = tomllib.loads((snapshot / MANIFEST[kind]).read_text(encoding="utf-8"))
    require(spec["id"] == name and spec["version"] == package["version"],
            f"{name}: registration and manifest disagree")
    require(expected_files(kind, spec, snapshot) == set(package["files"]),
            f"{name}: asset list disagrees with manifest")
    receipt = server_receipt(server, work, "check", snapshot)
    expected_kind = "bundle" if kind == "workflow" else kind
    require(receipt["id"] == name and receipt["kind"] == expected_kind
            and re.fullmatch("[0-9a-f]{64}", receipt["digest"]), f"{name}: invalid receipt")
    if propose and kind in {"tool", "workflow", "extension"}:
        package["digest"] = receipt["digest"]
    require(receipt["digest"] == package["digest"], f"{name}: package digest changed")
    endpoint = spec.get("root_url", "")
    if kind == "provider":
        parsed = urlsplit(endpoint)
        require(parsed.scheme == "https" and parsed.hostname and parsed.username is None
                and not parsed.query and not parsed.fragment, f"{name}: invalid provider URL")
    entry = dict(id=name, kind=kind, name=spec["name"], version=spec["version"],
                 description=spec["description"], publisher=package["publisher"],
                 endpoint=endpoint, static_key=kind == "provider" and "oauth" not in spec.get("auth", {}),
                 permissions=permissions(spec), dependencies=receipt["dependencies"].get("tools", []),
                 files=files, digest=package["digest"])
    if kind in {"workflow", "extension"}:
        entry["required_agents"] = receipt["dependencies"].get("agents", [])
        grants = entry["permissions"]
        for member in receipt["provides"].get("agents", []):
            agent = snapshot / "agents" / member / "agent.toml"
            details = permissions(tomllib.loads(agent.read_text(encoding="utf-8")))
            grants.append(f"Agent: {member} · " + " · ".join(details))
        grants.extend(f"Workflow: {w}" for w in receipt["provides"]["workflows"])
        grants.extend(f"Required agent: {agent}" for agent in entry["required_agents"])
    require(len(entry["permissions"]) <= 64 and all(len(g.encode()) <= 1024 for g in entry["permissions"]),
            f"{name}: permission description too large")
    return entry


def artifact_tree(root, package):
    """Reject surprises in release inputs. Source repositories use a separate path."""
    source = directory(root / package["id"])
    expected = set(package["files"])
    folders = {parent for path in expected for parent in Path(path).parents}
    for item in source.rglob("*"):
        relative = item.relative_to(source)
        valid = (relative in folders and item.is_dir()) or str(relative) in expected
        require(valid and not item.is_symlink(), f"{package['id']}: unexpected release content")
    return source


def git_source(repo, revision, relative, work):
    result = subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{revision}:{relative}"],
                            capture_output=True, timeout=20,
                            env={"HOME": str(work), "GIT_CONFIG_NOSYSTEM": "1",
                                 "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"})
    require(result.returncode == 0, f"{repo.name}: missing reviewed source {relative}")
    return result.stdout


def source_package(package, extensions, work):
    repo = directory(extensions / package["source"])
    for path, digest in package["files"].items():
        if not (path.startswith("bin/") or path.endswith(".wasm")):
            require(sha(git_source(repo, package["commit"], path, work)) == digest,
                    f"{package['id']}: registered files differ from the pinned revision")
    if package["kind"] in {"workflow", "extension"}:
        cases = work / (package["id"] + ".json")
        cases.write_bytes(git_source(repo, package["commit"], "cases.json", work))
        return repo
    return directory(directory(repo / "dist") / package["id"])


def verify_dependencies(entries, server, work):
    kinds = {entry["id"]: entry["kind"] for entry in entries}
    for entry in entries:
        name = entry["id"]
        args = ["verify", work / "packages" / name]
        for dep in entry["dependencies"]:
            require(kinds.get(dep) == "tool", f"{name}: required tool is missing")
            args.extend(["--dependency", work / "packages" / dep])
        require(set(entry.get("required_agents", [])) <= {"explore"},
                f"{name}: only the built-in explore agent is supported")
        cases = work / (name + ".json")
        if cases.exists():
            args.extend(["--cases", cases])
        report = server_receipt(server, work, *args)
        require(report["ok"] and report["package"]["digest"] == entry["digest"],
                f"{name}: package verification did not match review")


def propose_pins(registry, artifacts, server):
    """Print a candidate for code review. Never write or sign release assets."""
    directory(artifacts)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for item in registry["package"]:
            source = artifacts / item["id"]
            if source.exists():
                stage(item, artifact_tree(artifacts, item), work, None, server, propose=True)
    return render_registry(validate(registry))


def build(registry, server, out, version, days, artifacts=None, extensions=DEFAULT_SOURCES):
    require(2 <= version < 2**64 and 1 <= days <= 90, "Invalid revision or expiration")
    require(not out.is_symlink() and (not out.exists() or (out.is_dir() and not any(out.iterdir()))),
            "Choose a new or empty output directory")
    directory(artifacts if artifacts is not None else extensions)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp).resolve()
        objects = work / "release" / "objects"
        objects.mkdir(parents=True)
        entries = []
        for item in registry["package"]:
            source = (artifact_tree(artifacts, item) if artifacts is not None
                      else source_package(item, extensions, work))
            entries.append(stage(item, source, work, objects, server))
        verify_dependencies(entries, server, work)
        data = {"schema": 2, "target": registry["target"], "version": version,
                "expires": int(time.time()) + days * 86400, "entries": entries}
        raw = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
        require(len(raw) <= INDEX_LIMIT, "Catalog exceeds the client limit")
        (objects.parent / "catalog.json").write_bytes(raw)
        os.replace(objects.parent, out)
    return sha(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=ROOT / "registry.toml")
    parser.add_argument("--server", type=Path, default=DEFAULT_SERVER)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--artifacts", type=Path,
                        help="Package tree, one directory per ID (default: target/clean if present)")
    source.add_argument("--extensions", type=Path, help="Extension source repository parent")
    source.add_argument("--propose-pins", type=Path, metavar="DIR",
                        help="Print a proposed registry for review after rebuilding native and WASM files")
    parser.add_argument("--out", type=Path, help="Fresh directory for the unsigned catalog and objects")
    parser.add_argument("--version", type=int, help="Strictly increasing release revision, starting at 2")
    parser.add_argument("--days", type=int, default=14)
    args = parser.parse_args()
    require(platform.system() == "Linux" and platform.machine() == "x86_64",
            "The reviewed artifacts require Linux x86_64")
    registry = read_registry(args.registry)
    server = args.server.resolve(strict=True)
    if args.propose_pins:
        require(args.out is None and args.version is None, "Review changes before building a release")
        sys.stdout.write(propose_pins(registry, args.propose_pins, server))
        return
    if args.out is None or args.version is None:
        parser.error("building a catalog requires --out and --version")
    artifacts = args.artifacts
    if artifacts is None and args.extensions is None and (ROOT / "target/clean").exists():
        artifacts = ROOT / "target/clean"
    digest = build(registry, server, args.out, args.version, args.days, artifacts,
                   args.extensions or DEFAULT_SOURCES)
    print(f"Unsigned revision {args.version} with {len(registry['package'])} packages")
    print(f"Catalog SHA-256 {digest}")


if __name__ == "__main__":
    try:
        main()
    except Invalid as exc:
        sys.exit(str(exc))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Catalog build failed ({type(exc).__name__}). Check registered inputs and server.")
