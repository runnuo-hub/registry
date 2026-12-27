# Nuo Hub

[Browse the plugin directory](https://runnuo.github.io/nuo-registry/) · [Linux x86-64 catalog](https://runnuo.github.io/nuo-registry/stable/linux-x86_64/catalog.json) · [Detached signature](https://runnuo.github.io/nuo-registry/stable/linux-x86_64/catalog.sig) · [Package notices](notices/README.md)

The Nuo registry distributes reviewed provider, tool, agent and workflow packages. This repository contains release inputs and tooling. Extension source stays in separate repositories. The `gh-pages` branch holds only static website assets, notices, the public key, a signed catalog and content-addressed package objects.

## Install from Desktop

Use a Nuo Desktop build with Discover catalog schema 2 and the Nuo Hub trust root on Linux x86-64. Open **Plugins → Discover** and choose **Refresh**. Check the signed source, version, publisher, permissions and package digest before approving an installation.

- For Command Code GOAT, select **Connect provider → Command Code GOAT**, approve the package, enter the key in Desktop and choose a model. The website never needs a key.
- For software development, open **Scenarios → Development** and review the developer agent and its required tools together.
- For workflows, use **Workflows** in Discover. Installing a revision leaves activation and scheduling to the owner. Review dependencies and grant access explicitly in the local application.

Installation requires Desktop's private plugin runtime or an owner connection to a compatible local server. A native tool can run with the account's privileges. Catalog signing authenticates the registry's release. It does not isolate the program or verify an upstream service's endorsement.

## Release trust

The stable public key is stored in [stable.pub](stable.pub) as 32 Ed25519 bytes encoded in lowercase hexadecimal. Desktop pins it independently. Verify the exact catalog bytes, expiration and increasing revision before trusting a download. Each package binds individual SHA-256 file hashes and a server package digest. A stale signature, unexpected digest, redirect or incompatible target must fail closed.

The stable channel is `https://runnuo.github.io/nuo-registry/stable/linux-x86_64/`. Use only the matching platform directory. The directory, the signed index and package objects are public. Credentials, signing keys, source trees, build caches and local profiles stay out of deployments.

## Check a release

Use Python 3.12 or newer and OpenSSL 3. Run from a trusted checkout of this repository. Check the public key against the one pinned in Desktop before the first verification. Change the expected revision after reviewing the next release.

```sh
python3 -IB -m unittest discover -s tests
python3 -IB release.py verify --online --revision 2
```

The verifier rejects redirects, checks the signature and lifetime, compares the registration and display metadata, and downloads every object to verify its size and SHA-256. It also compares the published site and notices with the local files. A fresh public checkout can run this check without extension sources, server binaries or credentials.

## Register and review changes

[registry.toml](registry.toml) records the package ID, kind, version, publisher, source checkout, Git commit, server digest and approved file hashes. The private source checkouts live at the same level under the extension workspace. Only registration metadata and package assets are distributed. Agent prompts and runtime manifests are visible to anyone who downloads a package.

1. Review the source commit, publishing rights, runtime permissions, endpoints and dependencies. Record the registration and change the package version when replacing released bytes. Review the rendered descriptions and update the notices.
2. On a trusted Linux x86-64 build host, prepare the pinned source checkouts, provider and agent distributions, matching `nuo-server`, Rust toolchain, native build dependencies, `wasm32-unknown-unknown` target and offline Cargo cache. Run the build without signing credentials. The default paths are `../extensions` and `../nuo-server/target/debug/nuo-server`. Use `--extensions` and `--server` to select another prepared workspace.
3. Inspect candidate pins and the package tree. The proposal command prints candidate binary hashes and package digests. It never edits the registration. Review any changed pins before accepting them. The release build checks files against the approved registration and verifies each package and its dependencies with the server.

```sh
python3 -IB rebuild.py --out target/clean --jobs 7
python3 -IB build.py --propose-pins target/clean >target/candidate.toml
diff -u registry.toml target/candidate.toml
```

After review, choose an unused revision greater than the current one. The following examples use revision 3. Build into a fresh directory. A separate signing host can use the unsigned output and this reviewed repository.

```sh
python3 -IB build.py --artifacts target/clean --out target/r3 --version 3 --days 89
python3 -m json.tool target/r3/catalog.json
python3 -IB - <<'PY'
import hashlib, json, pathlib
entries = json.loads(pathlib.Path("target/r3/catalog.json").read_bytes())["entries"]
print(hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
PY
```

[entries.sha256](entries.sha256) binds all reviewed entry fields including the display text and permissions. Change it to the printed digest only after reviewing the entries. A lifetime renewal leaves this digest unchanged.

## Stage the next release

Keep the owner-only Ed25519 PEM key outside every checkout, CI workspace and output directory. Set `EXTERNAL_ED25519_KEY` to the file path. Protect a separate offline backup. Keep the reviewed registration, notices, public key, entry digest, website and scripts together on `main`.

For a new package release, sign the reviewed catalog and stage the allowlisted files.

```sh
python3 -IB release.py prepare --input target/r3 --out target/site-r3 \
  --key "$EXTERNAL_ED25519_KEY"
```

For a lifetime renewal with the same packages, use a clean and up-to-date checkout of `gh-pages` at `target/pages`. Run the following command before the previous catalog expires. It checks the previous signature, increases the revision by one, verifies each entry and object, and signs a new catalog with a later expiry. Expired releases require a full build. The maximum lifetime is 90 days.

```sh
python3 -IB release.py renew --site target/pages --days 89 --out target/site-r3 \
  --key "$EXTERNAL_ED25519_KEY"
```

## Publish

GitHub Pages serves the root of `gh-pages` with HTTPS enforced. Use a clean worktree and a fast-forward push. Keep objects required by older unexpired catalogs. Never publish the working directory or place credentials in the Pages branch.

```sh
python3 -IB release.py verify --site target/site-r3 --revision 3
git -C target/pages pull --ff-only
git -C target/pages status --short --branch
cp -a target/site-r3/. target/pages/
python3 -IB release.py verify --site target/pages --revision 3
git -C target/pages add -- .nojekyll index.html hub.js style.css mark.svg observatory.svg \
  notices stable.pub stable/linux-x86_64
git -C target/pages diff --cached --stat
```

Check the staged paths and compare the revision with the latest published one. Commit the reviewed Pages changes and push `gh-pages` to `origin`. Wait for deployment, then run `python3 -IB release.py verify --online --revision 3` and the Desktop clean-profile installation test. To correct a release, publish a higher revision. Desktop refuses a rollback or conflicting catalog bytes at an accepted revision.
