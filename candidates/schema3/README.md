# Review candidate for revision 5

These are proposed inputs. Release commands read the approved files at the registry root. Keep revision 4 verifiable until the release owner approves the entire change. If the channel advances, select a fresh higher revision throughout this procedure. Use a trusted Linux x86-64 build host with Python 3.12+, PyYAML 6, the local verifier and the prerequisites in the [registry guide](../../README.md#register-and-review-changes).

## Review the split

From the registry checkout, while the root registration still describes revision 4, regenerate an unsigned comparison using the previous approved artifact tree and reviewed source checkouts. Use fresh output directories on each run.

```sh
python3 -IB ../builder/rebuild.py --registry candidates/schema3/registry.toml --reuse-approved target/clean --out target/clean-r5 --jobs 7
python3 -IB ../builder/migrate.py --out target/r5-review --version 5 --rebuilt target/clean-r5
diff -u candidates/schema3/registry.toml target/r5-review/registry.toml
diff -u candidates/schema3/entries.sha256 target/r5-review/entries.sha256
for dir in candidates/schema3/submissions/*; do diff -ru "$dir" "target/r5-review/recipes/${dir##*/}"; done
```

The recipe output contains the nine new distributions plus the existing distributions. Compare each proposed submission with its matching directory. Any pending source commit blocks promotion. Verify source availability, ownership, rights, build instructions, file changes, permissions, descriptions and notices independently. New workflow modules are built from the registered commits. The optional reuse flag carries an unchanged executable forward only when the previous registration has identical code provenance, version, digest and file pins and the object itself matches its approved hash. This preserves the bytes of the original release when toolchains have advanced. Omit the flag for a complete rebuild in the original build environment. A binary change requires a separate version bump and review.

| Upstream checkout | New distribution suffixes under io.github.runnuo |
| --- | --- |
| nuo-ext-scout | ArticleScout, Discoverer, Reviewer, ScoutMonitor, ScoutDiscover |
| nuo-ext-preflight | PreflightAuditor, PreflightGate, QuickCheck |
| nuo-lib | ReleaseReview |

## Intake and promotion

1. For each directory under `submissions/`, create a separate branch from the current base of [Hub](https://github.com/runnuo-hub/hub). Copy only that directory to `submissions/<public-id>/`. Run `python3 -IB check.py submissions/<public-id>` there. Open one PR per ID using the Hub review template. Provide the pinned source revision and subdirectory from this candidate. Keep source and artifacts out of the submission.
2. After each acceptance, maintainers provision the corresponding public recipe repository, commit the approved files at its root and close the intake request. Check out the approved repositories next to the registry. Review the existing Developer, Designer, Operator and Philosophist agent recipe updates, and the Scout and Preflight suite recipe updates in their own repositories. Confirm the website release commit and all recipe commits are available remotely.
3. Review the candidate registration and entry digest. Independently propose the distribution lock from the committed website and recipe files. Inspect every changed pin, package notice, website link and removed ID. The following commands prepare review data without signing.

```sh
python3 -IB distributions.py $(python3 -IB -c 'import json; print(*json.load(open("../website/distributions.json"))["packages"].values())') >target/distributions-candidate.toml
diff -u distributions.toml target/distributions-candidate.toml
python3 -IB ../builder/build.py --registry candidates/schema3/registry.toml --artifacts target/clean-r5 --out target/r5 --version 5 --days 89
```

4. Investigate any differing hashes, repeat affected reviews and rebuild until all approved pins match. After owner approval, promote the reviewed `registry.toml`, `entries.sha256`, `distributions.toml` and notices together on the registry's main branch. Confirm supported Desktop clients can consume schema 3. Keep old channel objects available for unexpired clients.
5. The release owner signs on the offline signing host only after approval. Use the externally configured key described in the [signing guide](../../README.md#stage-the-next-release). Never copy signing material into any checkout or deployment.

```sh
python3 -IB release.py prepare --input target/r5 --out target/site-r5 --key "$EXTERNAL_ED25519_KEY"
python3 -IB release.py verify --site target/site-r5 --revision 5 --check-inputs
```

6. Follow [Publish](../../README.md#publish) with revision 5 and `target/site-r5`. Confirm a clean, fast-forwarded Pages worktree. Verify again after copying, inspect only the allowlisted staged paths and obtain owner authorization for the Pages push. After deployment run `python3 -IB release.py verify --online --revision 5 --check-inputs` and smoke-test standalone and bundle installs on a clean Desktop profile. Corrections use a higher revision.
