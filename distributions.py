"""Pin the public packaging repositories independently of the upstream sources."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from artwork import ICON, validate_png
from review import INDEX_LIMIT, directory, regular, require

ASSETS = ("index.html", "hub.js", "style.css", "mark.svg", "observatory.svg", "distributions.json")
RECIPE_FILES = ("package.toml", "metainfo.toml")
PUBLIC_ID = re.compile(r"(?:[a-z0-9]+(?:-[a-z0-9]+)*\.){2,}[A-Za-z][A-Za-z0-9]*")
LIMIT = 64 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pins(root):
    data = tomllib.loads(regular(root, "distributions.toml", INDEX_LIMIT).decode())
    require(data["schema"] == 1 and set(data) == {"schema", "website", "packages"},
            "Invalid distribution schema")
    seen = set()
    for label, record in [("website", data["website"]), *data["packages"].items()]:
        site = record is data["website"]
        keys = {"revision", "files"} if site else {"id", "revision", "files"}
        require(set(record) == keys and re.fullmatch("[a-f0-9]{40}", record["revision"]),
                f"Invalid distribution revision for {label}")
        files = set(ASSETS if site else RECIPE_FILES)
        if not site and ICON in record["files"]:
            files.add(ICON)
        require(set(record["files"]) == files
                and all(re.fullmatch("[a-f0-9]{64}", pin) for pin in record["files"].values()),
                f"Invalid distribution file hashes for {label}")
        if not site:
            name = record["id"]
            require(len(name) <= 100 and PUBLIC_ID.fullmatch(name)
                    and name.lower() not in seen, f"Invalid or duplicate distribution ID for {label}")
            seen.add(name.lower())
    return data


def check_inputs(root, catalog):
    """Check exact recipe contents before signing a new set of packages."""
    packages = pins(root)["packages"]
    entries = catalog["entries"]
    require(len(packages) == len(entries) and set(packages) == {e["id"] for e in entries},
            "Catalog and registered distribution IDs differ")
    icons = {}
    for entry in entries:
        record = packages[entry["id"]]
        name = record["id"]
        documents = []
        for file, pin in record["files"].items():
            data = regular(root.parent / name, file, LIMIT)
            require(digest(data) == pin, f"Unreviewed changes in {name}/{file}")
            if file == ICON:
                validate_png(data)
                icons[entry["id"]] = data
            else:
                documents.append((file, tomllib.loads(data.decode())))
        expected = {
            "package.toml": dict(schema=1, id=name, runtime_id=entry["id"], kind=entry["kind"],
                                 version=entry["version"], target=entry.get("target", catalog["target"]),
                                 digest=entry["digest"],
                                 files={f["path"]: f["sha256"] for f in entry["files"]}),
            "metainfo.toml": dict(schema=1, id=name, name=entry["name"],
                                  summary=entry.get("description", ""),
                                  developer=name.rsplit(".", 1)[0]),
        }
        if ICON in record["files"]:
            expected["metainfo.toml"]["icon"] = ICON
        require(dict(documents) == expected, f"Distribution metadata differs for {name}")
    return icons


def record(repo, files):
    """Propose pins from a trusted local checkout, including only committed input bytes."""
    directory(repo)
    git = ["git", "-C", repo]
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    require(re.fullmatch("[a-f0-9]{40}", head), "Invalid revision")
    result = [f'revision = "{head}"', "files = { "]
    hashes = []
    for name in files:
        data = regular(repo, name, INDEX_LIMIT if files == ASSETS else LIMIT)
        obj = subprocess.check_output([*git, "rev-parse", f"{head}:{name}"], text=True).strip()
        actual = subprocess.check_output([*git, "hash-object", "--stdin"], input=data).decode().strip()
        require(obj == actual, f"Commit and review changes to {repo.name}/{name} first")
        hashes.append(f'"{name}" = "{digest(data)}"')
    result[-1] += ", ".join(hashes) + " }"
    return result


def propose(root, names):
    lines = ["# Public distribution repositories under github.com/runnuo-hub.",
             "schema = 1", "", "[website]", *record(root / "website", ASSETS)]
    for name in names:
        require(PUBLIC_ID.fullmatch(name), "Invalid distribution repository name")
        repo = root / name
        pkg = tomllib.loads(regular(repo, "package.toml", LIMIT).decode())
        require(pkg["id"] == name, "The package ID must match its repository")
        meta = tomllib.loads(regular(repo, "metainfo.toml", LIMIT).decode())
        files = RECIPE_FILES
        if "icon" in meta:
            require(meta["icon"] == ICON, "Unexpected listing icon path")
            validate_png(regular(repo, ICON, LIMIT))
            files += (ICON,)
        lines.extend(["", f'[packages.{json.dumps(pkg["runtime_id"])}]',
                      f'id = "{name}"', *record(repo, files)])
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        names = sys.argv[1:] or [p["id"] for p in pins(ROOT)["packages"].values()]
        print(propose(ROOT.parent, names))
    except (ValueError, OSError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"Could not prepare distribution pins: {exc}")
