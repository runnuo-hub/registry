"""Derive the public schema 3 package surface from verified native files."""

import hashlib
import re
import tomllib

from review import ID, MANIFEST, require

GROUPS = {"agents": "agent", "tools": "tool", "providers": "provider",
          "skills": "skill", "workflows": "workflow"}
NATIVE = frozenset(GROUPS.values()) | {"bundle"}


def skill_manifest(raw):
    # Import only when a Skill is present. Reject aliases and duplicate keys
    # so a second parser cannot reinterpret the release metadata.
    import yaml

    class Metadata(yaml.SafeLoader):
        def compose_node(self, parent, index):
            require(not self.check_event(yaml.AliasEvent), "YAML aliases are not allowed")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            value = super().construct_mapping(node, deep)
            require(len(value) == len(node.value), "Duplicate skill field")
            return value

    require(len(raw) <= 1024 * 1024 and b"\0" not in raw, "Invalid skill document")
    document = raw.decode().replace("\r\n", "\n")
    header, divider, body = document[4:].partition("\n---\n")
    require(document.startswith("---\n") and divider and body.strip()
            and len(header) <= 64 * 1024, "Missing skill metadata or instructions")
    try:
        info = yaml.load(header, Loader=Metadata)
    except (RecursionError, yaml.YAMLError) as error:
        raise ValueError("Invalid skill metadata") from error
    require(isinstance(info, dict) and isinstance(info.get("metadata", {}), dict),
            "Expected skill metadata")
    version = info.get("metadata", {}).get("version", info.get("version"))
    require(isinstance(info.get("name"), str) and re.fullmatch(ID, info["name"])
            and isinstance(version, str) and info.get("version", version) == version
            and isinstance(info.get("description"), str) and info["description"].strip(),
            "Expected skill name, version and description")
    return dict(name=info["name"], id=info["name"], version=version,
                description=info["description"])


def manifest(kind, raw):
    if kind == "skill":
        return skill_manifest(raw)
    spec = tomllib.loads(raw.decode())
    if kind == "bundle":
        require(set(spec) <= {"schema_version", "id", "name", "description", "version",
                              "members", "icon"} and type(spec.get("schema_version")) is int
                and spec["schema_version"] == 1 and isinstance(spec.get("members"), dict),
                "Invalid bundle declaration")
        validate_members(spec["members"])
    return spec


def validate_members(members):
    require(isinstance(members, dict) and members.keys() <= GROUPS.keys(),
            "Unknown bundle member group")
    ids = []
    for values in members.values():
        require(isinstance(values, list) and values and all(
            isinstance(v, str) and len(v) <= 64 and re.fullmatch(ID, v) for v in values),
            "Invalid bundle member IDs")
        ids.extend(values)
    require(0 < len(ids) <= 64 and len(set(ids)) == len(ids),
            "Expected 1 to 64 unique bundle members")


def surface(kind, spec):
    if kind == "bundle":
        return dict(provides=spec["members"], exports=[])
    group = next(key for key, value in GROUPS.items() if value == kind)
    exports = spec["provides"]["tools"] if kind == "tool" else []
    require(isinstance(exports, list) and (kind != "tool" or exports)
            and all(isinstance(s, str) and s.isprintable() and 0 < len(s) <= 128 for s in exports)
            and len(exports) == len(set(exports)), "Invalid tool exports")
    return dict(provides={group: [spec["id"]]}, exports=exports)


def content_digest(kind, files):
    require(kind in {"bundle", "skill"}, "Expected a content package")
    digest = hashlib.sha256(f"nuo.{kind}/1\0".encode())
    for path in sorted(files):
        digest.update(path.encode() + b"\0")
        digest.update(bytes.fromhex(files[path]))
    return digest.hexdigest()


def resolve(entries):
    """Check typed references and return each package's transitive dependency IDs."""
    index = {entry["id"]: entry for entry in entries}
    require(len(index) == len(entries), "Duplicate package ID")
    edges = {}
    for entry in entries:
        name = entry["id"]
        edges[name] = []
        if entry["kind"] == "bundle":
            declared = entry["provides"]
            validate_members(declared)
        else:
            declared = {"tools": entry["dependencies"],
                        "agents": entry.get("required_agents", [])}
        for group, members in declared.items():
            for member in members:
                if group == "agents" and member == "explore" and entry["kind"] in {"workflow", "extension"}:
                    continue
                require(member in index and index[member]["kind"] == GROUPS[group],
                        f"{name}: required {GROUPS[group]} is missing or has a different kind")
                edges[name].append(member)

    def collect(name, path):
        require(name not in path, "Circular package dependencies")
        if name not in closure:
            deps = {}
            for member in edges[name]:
                deps[member] = None
                deps.update(dict.fromkeys(collect(member, path | {name})))
            closure[name] = list(deps)
        return closure[name]

    closure = {}
    for name in edges:
        collect(name, set())
    return closure
