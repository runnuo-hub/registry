# Nuo Hub

[Browse the marketplace](https://runnuo-hub.github.io/registry/) · [Linux x86-64 catalog](https://runnuo-hub.github.io/registry/stable/linux-x86_64/catalog.json) · [Detached signature](https://runnuo-hub.github.io/registry/stable/linux-x86_64/catalog.sig) · [Package notices](notices/README.md)

The registry distributes independently installable providers, tools, agents, skills and workflows. Bundles group them by reference. This repository contains the release inputs and verification tools. The `gh-pages` branch serves static assets, notices, the public key, a signed catalog, a signed icon pack and content-addressed package objects.

## Stable revision 5

The Linux x86-64 channel contains 32 packages in catalog schema 3. The revision counts signed releases of this channel. The schema describes how clients interpret a catalog. Each package has its own version. See the [architecture decision](docs/adr/0001-native-packages-and-bundles.md) and the [release record](candidates/schema3/README.md).

## Install from Desktop

Use Nuo Desktop 0.0.3 with its matching private server on Linux x86-64. Open **Marketplace** with Ctrl+Shift+X or type `/marketplace` in a thread. Choose **Refresh catalog** to check the signed channel. An incompatible cached catalog triggers a refresh automatically. Keep the existing profile and its signed revision record.

- Open **Skills → release-review** to inspect the instructions, files and installation path before installing.
- Open **Bundles** and search for `scout-suite` or `preflight-suite` to review the members and their dependencies together. Each member can also be installed separately.
- Open **Providers** to review a provider, then set up an account in **Connections**. Keep keys in the application.
- Open **Workflows** to install a revision. Configure activation, permissions and scheduling separately.

The CLI uses the same signed channel. Run `nuo package list --refresh` to browse. With a matching local server running, `nuo package install release-review` previews the plan. To accept it, rerun the command with `--apply PLAN` using the returned plan digest.

Installation requires Desktop's private runtime or an owner connection to a compatible local server. A native tool can run with the account's privileges. Catalog signing authenticates the registry's release. It does not isolate the program or verify an upstream service's endorsement.

## Release trust

The stable public key is stored in [stable.pub](stable.pub) as 32 Ed25519 bytes encoded in lowercase hexadecimal. Desktop and the CLI pin it through their shared client. Verify the exact catalog bytes, expiration and increasing revision before trusting a download. Each package binds individual SHA-256 file hashes and a server package digest. A stale signature, unexpected digest, redirect or incompatible target must fail closed.

The stable channel is `https://runnuo-hub.github.io/registry/stable/linux-x86_64/`. Use only the matching platform directory. The directory, the signed index and package objects are public. Credentials, signing keys, source trees, build caches and local profiles stay out of deployments.

## Check a release

Use Python 3.12 or newer, PyYAML 6 and OpenSSL 3. Run from a trusted checkout of this repository. Check the public key against the one pinned in Desktop before the first verification. Change the expected revision after reviewing the next release.

```sh
python3 -IB -m unittest discover -s tests
python3 -IB release.py verify --online --revision 5
```

The verifier rejects redirects, checks the signature and lifetime, compares the registration and display metadata, and downloads every object to verify its size and SHA-256. It also checks the website asset hashes and package notices. A fresh public checkout can run this check without extension sources, server binaries or credentials.

## Repository layout

The [submission guide](https://github.com/runnuo-hub/hub) covers initial review. Each approved distribution has its own public repository, such as [io.github.runnuo.CommandCodeGoat](https://github.com/runnuo-hub/io.github.runnuo.CommandCodeGoat). Its package manifest and display metadata are independent of the upstream source repository. A namespace by itself does not prove domain control.

[distributions.toml](distributions.toml) maps runtime IDs to these repositories. It pins a Git revision and the exact SHA-256 of each reviewed declaration and optional listing PNG. It also pins the public files from [website](https://github.com/runnuo-hub/website). Only approved website assets are staged alongside the signed catalog. The [builder](https://github.com/runnuo-hub/builder) produces unsigned artifacts. The registry contains the checks shared between building and release.

All commands below run from this registry checkout. Put the builder, website and distribution checkouts in sibling directories named after their GitHub repositories. On a fresh checkout, run `git worktree add target/pages gh-pages` to inspect the published branch. A single registry checkout suffices for online verification and lifetime renewals.

## Listing icons

Each distribution owns its optional [listing icon](https://github.com/runnuo-hub/hub#listing-icon). Check the source and redistribution terms before approving an image. Review the `metainfo.toml` and `icon.png` pins together. The proposal and release checks reject URLs, arbitrary paths, metadata, animation and oversized images.

For an artwork change, review the distribution pins and prepare a **new catalog revision** even when all executable packages stay the same. The package digests and the catalog schema are independent of listing images. A lifetime renewal reuses and verifies the previous pack, then signs it for the renewed catalog.

The optional `icons.pack` beside `catalog.json` has a 2 MiB limit. Its first 64 bytes are the Ed25519 signature of the remaining UTF-8 JSON, using the catalog key. The payload has `schema = 1`, `catalog_sha256` over the exact signed catalog bytes and an `icons` map from runtime IDs to base64 PNGs. The release verifier checks the signature, catalog binding, expected IDs and reviewed PNG hashes. Clients can browse and install without a pack. Publish the catalog and pack together, removing a stale pack if the new release has no icons.

## Register and review changes

[registry.toml](registry.toml) records the package ID, kind, version, publisher, source checkout, Git commit, server digest and approved file hashes. The private source checkouts live at the same level under the extension workspace. Only registration metadata and package assets are distributed. Agent prompts and runtime manifests are visible to anyone who downloads a package.

1. Review the source commit, publishing rights, runtime permissions, endpoints and dependencies. Record the registration and change the package version when replacing released bytes. Review the rendered descriptions and update the notices.
2. On a trusted Linux x86-64 build host, prepare the pinned source checkouts, provider and agent distributions, matching `nuo-server`, Rust toolchain, native build dependencies, `wasm32-unknown-unknown` target and offline Cargo cache. Run the build without signing credentials. The [builder](https://github.com/runnuo-hub/builder#workspace) defaults to `../../runnuo/workspace/` and its `nuo-server-local/target/debug/nuo-server` verifier. It also supports the original flat layout when `workspace/` is absent. Use `--extensions` and `--server` to select another prepared workspace.
3. Inspect candidate pins and the package tree. The proposal command prints candidate binary hashes and package digests. It never edits the registration. Review any changed pins before accepting them. The release build checks files against the approved registration and verifies each package and its dependencies with the server.

```sh
python3 -IB ../builder/rebuild.py --out target/clean --jobs 7
python3 -IB ../builder/build.py --propose-pins target/clean >target/candidate.toml
diff -u registry.toml target/candidate.toml
```

Inspect the changed recipe and website commits before updating their pins. The proposal script reads committed files from local checkouts of the registered repositories. To change the set, pass the entire intended list of distribution IDs as arguments. Confirm each Git revision and the exact changed file hashes before updating the tracked lock. To check an existing release with all distribution checkouts present, add `--check-inputs` to the verify command.

```sh
python3 -IB distributions.py >target/distributions-candidate.toml
diff -u distributions.toml target/distributions-candidate.toml
```

After review, choose an unused revision greater than the current one. The following examples use revision 6. Build into a fresh directory. A separate signing host needs the unsigned output, the trusted registry and copies of the reviewed recipe and website files. Signing checks those files against their pins and the proposed catalog.

```sh
python3 -IB ../builder/build.py --artifacts target/clean --out target/r6 --version 6 --days 89
python3 -m json.tool target/r6/catalog.json
python3 -IB - <<'PY'
import hashlib, json, pathlib
entries = json.loads(pathlib.Path("target/r6/catalog.json").read_bytes())["entries"]
print(hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
PY
```

[entries.sha256](entries.sha256) binds all reviewed entry fields including the display text and permissions. Change it to the printed digest only after reviewing the entries. A lifetime renewal leaves this digest unchanged.

## Stage the next release

The catalog signature is **not** stored in GitHub Actions or GitHub Secrets, and it is separate from Git/SSH credentials. Signing uses a dedicated offline Ed25519 private key whose public key is pinned in [stable.pub](stable.pub) and compiled into the [shared marketplace client](https://github.com/runnuo/nuo-lib/blob/v0.0.3/crates/nuo-host/src/marketplace/online.rs) as `OFFICIAL_KEY`.

### Signing key convention & checks

Keep the owner-only Ed25519 PEM key outside every checkout, CI workspace and output directory. Use the following location on Linux workstations.

```sh
export EXTERNAL_ED25519_KEY="${XDG_CONFIG_HOME:-$HOME/.config}/nuo-registry/stable.pem"
```

- Permissions must be owner-only (`chmod 700` on the directory and `chmod 600` on `stable.pem`); `release.py` rejects symlinks, group/world-readable keys, or keys inside the repository or output directory.
- Verify that a local key matches [stable.pub](stable.pub) without printing private key bytes:

```sh
diff -u stable.pub <(openssl pkey -in "$EXTERNAL_ED25519_KEY" -pubout -outform DER | tail -c 32 | od -An -tx1 | tr -d ' \n'; echo)
```

- **Backup & rotation:** Keep a separate encrypted offline backup (password manager or offline storage). If the private key is lost, generate a new Ed25519 key (`openssl genpkey -algorithm ED25519 -out "$EXTERNAL_ED25519_KEY"`), update [stable.pub](stable.pub) and the shared client's pinned `OFFICIAL_KEY`, and ship updated Desktop and CLI builds before signing new catalogs.

Keep the reviewed registration, notices, public key, entry digest, distribution pins and scripts together on `main`.

For a new package release, sign the reviewed catalog and stage the allowlisted files.

```sh
python3 -IB release.py prepare --input target/r6 --out target/site-r6 \
  --key "$EXTERNAL_ED25519_KEY"
```

For a lifetime renewal with the same packages, use a clean and up-to-date checkout of `gh-pages` at `target/pages`. Run the following command before the previous catalog expires. It checks the previous signature, increases the revision by one, verifies each entry and object, and signs a new catalog with a later expiry. Expired releases require a full build. The maximum lifetime is 90 days.

```sh
python3 -IB release.py renew --site target/pages --days 89 --out target/site-r6 \
  --key "$EXTERNAL_ED25519_KEY"
```

## Publish

GitHub Pages serves the root of `gh-pages` with HTTPS enforced. Use a clean worktree and a fast-forward push. Keep objects required by older unexpired catalogs. Never publish the working directory or place credentials in the Pages branch.

```sh
python3 -IB release.py verify --site target/site-r6 --revision 6
git -C target/pages pull --ff-only
git -C target/pages status --short --branch
cp -a target/site-r6/. target/pages/
if [ ! -f target/site-r6/stable/linux-x86_64/icons.pack ]; then
  rm -f target/pages/stable/linux-x86_64/icons.pack
fi
python3 -IB release.py verify --site target/pages --revision 6
git -C target/pages add -- .nojekyll index.html hub.js distributions.json style.css mark.svg observatory.svg \
  notices stable.pub stable/linux-x86_64
git -C target/pages diff --cached --stat
```

Check the staged paths and compare the revision with the latest published one. Commit the reviewed Pages changes and push `gh-pages` to `origin`. Wait for deployment, then run `python3 -IB release.py verify --online --revision 6` and the Desktop clean-profile installation test. To correct a release, publish a higher revision. Desktop refuses a rollback or conflicting catalog bytes at an accepted revision.
