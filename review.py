"""Shared registration, path and package file checks for Nuo Hub."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tomllib

INDEX_LIMIT = 512 * 1024
PACKAGE_LIMIT = 64 * 1024 * 1024
ID = r"[a-z0-9]+(?:-[a-z0-9]+)*"
MANIFEST = {"provider": "provider.toml", "role": "agent.toml", "tool": "tool.toml",
            "extension": "plugin.toml", "workflow": "plugin.toml",
            "skill": "SKILL.md", "bundle": "bundle.toml", "agent": "agent.toml"}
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
    elif kind in {"role", "agent"}:
        yield r"prompt\.md"
    elif kind == "tool":
        yield f"bin/nuo-tool-{name}"
    elif kind == "workflow":
        yield r"(?:app\.wasm|example\.toml)"
    elif kind == "skill":
        yield r"(?:assets|references|scripts)/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*"
    elif kind == "extension":
        yield rf"agents/{ID}/agent\.toml"
        yield rf"workflows/{ID}/(?:plugin\.toml|app\.wasm|example\.toml)"
    if kind != "extension":
        yield r"icon\.png"


def validate_paths(name, kind, files):
    require(len(files) <= 256, "Too many package assets")
    pattern = re.compile("|".join(allowed_paths(dict(id=name, kind=kind))))
    for path in files:
        require(len(path) <= 256 and not any(p.endswith(".") for p in path.split("/"))
                and pattern.fullmatch(path), f"{name}: invalid file registration")
    if kind == "skill":
        require(all(path == "SKILL.md" or Path(path).name.lower() != "skill.md"
                    for path in files), "Nested skill entry points are forbidden")
        require(len(set(path.lower() for path in files)) == len(files),
                "Case-insensitive skill path collision")


def validate(registry):
    require(set(registry) == {"schema", "target", "package"} and type(registry["schema"]) is int
            and registry["schema"] in (1, 2),
            "Unsupported registration schema")
    require(registry["target"] == "linux-x86_64", "Unsupported catalog target")
    packages = registry["package"]
    require(isinstance(packages, list) and 0 < len(packages) <= 256, "Invalid package count")
    seen = set()
    for package in packages:
        fields = {*FIELDS, "files"}
        if registry["schema"] == 2:
            fields.add("target")
            if "subdir" in package:
                fields.add("subdir")
                require(isinstance(package["subdir"], str) and
                        re.fullmatch(r"[a-z0-9-]+(?:/[a-z0-9-]+)*", package["subdir"]),
                        "Invalid package source directory")
        require(set(package) == fields and all(
            isinstance(package[k], str) and package[k].strip() == package[k]
            and package[k] and package[k].isprintable() for k in FIELDS),
            "Missing or invalid registration fields")
        name, kind = package["id"], package["kind"]
        require(len(name) <= 64 and re.fullmatch(ID, name) and name not in seen,
                "Invalid or duplicate package ID")
        seen.add(name)
        if registry["schema"] == 2:
            require(kind not in {"extension", "role"} and (package["target"] == registry["target"]
                    or package["target"] == "any" and kind in {"skill", "agent", "bundle"}),
                    f"{name}: invalid package kind or platform")
        else:
            require(kind not in {"agent", "skill", "bundle"}, "Use registry schema 2")
        require(kind in MANIFEST and (re.fullmatch("nuo-ext-" + ID, package["source"])
                or (kind == "skill" and package["source"] == "nuo-lib")),
                f"{name}: invalid kind or source repository")
        require(re.fullmatch("[0-9a-f]{40}", package["commit"])
                and re.fullmatch("[0-9a-f]{64}", package["digest"]), f"{name}: invalid pin")
        files = package["files"]
        require(isinstance(files, dict) and MANIFEST[kind] in files, f"{name}: missing manifest")
        validate_paths(name, kind, files)
        require(all(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
                    for value in files.values()), f"{name}: invalid file registration")
    return registry


def read_registry(path):
    return validate(tomllib.loads(regular(path.parent, path.name, INDEX_LIMIT).decode()))


def render_registry(registry):
    lines = ["# Reviewed package inputs, with paths relative to the extension workspace.",
             f"schema = {registry.get('schema', 1)}", f'target = {json.dumps(registry["target"])}']
    for p in registry["package"]:
        lines.extend(("", "[[package]]"))
        lines.extend(f"{key} = {json.dumps(p[key])}" for key in (*FIELDS, "target", "subdir") if key in p)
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
