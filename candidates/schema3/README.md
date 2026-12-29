# Review candidate for revision 5

The nine new recipes have been accepted into their own repositories. The [candidate lock](distributions.toml) pins all 32 recipes and the website. Release approval and signing remain pending. Release commands read the approved files at the registry root. Keep revision 4 verifiable until the release owner approves the entire change. If the channel advances, select a fresh higher revision throughout this procedure. Use a trusted Linux x86-64 build host with Python 3.12+, PyYAML 6, the local verifier and the prerequisites in the [registry guide](../../README.md#register-and-review-changes).

## Review the split

From the registry checkout, while the root registration still describes revision 4, regenerate an unsigned comparison using the previous approved artifact tree and reviewed source checkouts. Use fresh output directories on each run. For migration, use isolated source checkouts for `nuo-ext-scout`, `nuo-ext-preflight` and `nuo-lib` at the exact commits in [registry.toml](registry.toml). Pass their parent directory to `migrate.py` with `--sources` when using a separate workspace. The migration records the current HEAD of each of these repositories.

```sh
python3 -IB ../builder/rebuild.py --registry candidates/schema3/registry.toml --reuse-approved target/clean --out target/clean-r5 --jobs 7
python3 -IB ../builder/migrate.py --out target/r5-review --version 5 --rebuilt target/clean-r5
diff -u candidates/schema3/registry.toml target/r5-review/registry.toml
diff -u candidates/schema3/entries.sha256 target/r5-review/entries.sha256
for dir in target/r5-review/recipes/*; do
  for file in "$dir"/*; do cmp "$file" "../${dir##*/}/${file##*/}" || exit 1; done
done
```

The recipe output contains the nine new distributions plus the existing distributions. Compare each generated recipe with its checkout at the candidate lock revision. Any pending source commit blocks promotion. Verify source availability, ownership, rights, build instructions, file changes, permissions, descriptions and notices independently. New workflow modules are built from the registered commits. The optional reuse flag carries an unchanged executable forward only when the previous registration has identical code provenance, version, digest and file pins and the object itself matches its approved hash. This preserves the bytes of the original release when toolchains have advanced. Omit the flag for a complete rebuild in the original build environment. A binary change requires a separate version bump and review.

| Upstream checkout | New distribution suffixes under io.github.runnuo |
| --- | --- |
| nuo-ext-scout | ArticleScout, Discoverer, Reviewer, ScoutMonitor, ScoutDiscover |
| nuo-ext-preflight | PreflightAuditor, PreflightGate, QuickCheck |
| nuo-lib | ReleaseReview |

## Accepted recipes

Each recipe links back to its original submission. The lock records the immutable commit and file hashes. The [original drafts](https://github.com/runnuo-hub/registry/tree/e7f192ec93c73ec5681d04f0ad15582dc699af26/candidates/schema3/submissions) remain available for comparison.

| Intake | Distribution | Runtime ID | Kind |
| --- | --- | --- | --- |
| [#1](https://github.com/runnuo-hub/hub/pull/1) | [io.github.runnuo.ArticleScout](https://github.com/runnuo-hub/io.github.runnuo.ArticleScout/tree/3af770b989549b9bf2504eec98d0ff118f49346f) | `scout` | agent |
| [#2](https://github.com/runnuo-hub/hub/pull/2) | [io.github.runnuo.Discoverer](https://github.com/runnuo-hub/io.github.runnuo.Discoverer/tree/110549e1bf59045ff0877fa871c19b9ea6bc33a8) | `discoverer` | agent |
| [#3](https://github.com/runnuo-hub/hub/pull/3) | [io.github.runnuo.PreflightAuditor](https://github.com/runnuo-hub/io.github.runnuo.PreflightAuditor/tree/b3b8f58f27486447f3fd2e61d618252c7951037f) | `auditor` | agent |
| [#4](https://github.com/runnuo-hub/hub/pull/4) | [io.github.runnuo.PreflightGate](https://github.com/runnuo-hub/io.github.runnuo.PreflightGate/tree/004262ba283dd7ff1504fd761c63a1975b5153ca) | `preflight` | workflow |
| [#5](https://github.com/runnuo-hub/hub/pull/5) | [io.github.runnuo.QuickCheck](https://github.com/runnuo-hub/io.github.runnuo.QuickCheck/tree/9d0859a0f3228c7e615a11486a7968420c4ef3cf) | `quick-check` | workflow |
| [#6](https://github.com/runnuo-hub/hub/pull/6) | [io.github.runnuo.ReleaseReview](https://github.com/runnuo-hub/io.github.runnuo.ReleaseReview/tree/6b2c04f63e905b79398be7d7ee000845ee103a79) | `release-review` | skill |
| [#7](https://github.com/runnuo-hub/hub/pull/7) | [io.github.runnuo.Reviewer](https://github.com/runnuo-hub/io.github.runnuo.Reviewer/tree/05b4d1e4ffab08c13887129280695f3fb731b4c8) | `reviewer` | agent |
| [#8](https://github.com/runnuo-hub/hub/pull/8) | [io.github.runnuo.ScoutDiscover](https://github.com/runnuo-hub/io.github.runnuo.ScoutDiscover/tree/4ff38fbc4cf5f516435460d30a284a1a16b34eac) | `scout-discover` | workflow |
| [#9](https://github.com/runnuo-hub/hub/pull/9) | [io.github.runnuo.ScoutMonitor](https://github.com/runnuo-hub/io.github.runnuo.ScoutMonitor/tree/411423562fe841bf2ab65033364b38f9a4a34150) | `scout-monitor` | workflow |

The former extension IDs `scout` and `preflight` now refer to an agent and a workflow. Their collections move to `scout-suite` and `preflight-suite`. Retain this mapping as a single coordinated catalog change.

## Promotion

1. For new official recipes, use [direct first-party intake](https://github.com/runnuo-hub/hub#official-first-submissions) after verification. External publishers use individual intake PRs. Keep each accepted recipe in its own repository and record its immutable commit in the candidate lock.
2. Check out all recipes and the website at their pinned commits. Confirm redistribution rights and third-party notices for Scout and Preflight before release. Use the fresh Preflight module built from the pinned source. The prebuilt copy in the source tree differs from the registered object.
3. Review the candidate registration and entry digest. Independently propose the distribution lock from the committed website and recipe files. Inspect every changed pin, package notice, website link and removed ID. The following commands prepare review data without signing.

```sh
python3 -IB distributions.py $(python3 -IB -c 'import json; print(*json.load(open("../website/distributions.json"))["packages"].values())') >target/distributions-candidate.toml
diff -u candidates/schema3/distributions.toml target/distributions-candidate.toml
python3 -IB ../builder/build.py --registry candidates/schema3/registry.toml --artifacts target/clean-r5 --out target/r5 --version 5 --days 89
```

4. Investigate any differing hashes, repeat affected reviews and rebuild until all approved pins match. After owner approval, promote the reviewed `registry.toml`, `entries.sha256`, `distributions.toml` and notices together on the registry's main branch. Confirm supported Desktop clients can consume schema 3. Keep old channel objects available for unexpired clients.
5. The release owner signs on the offline signing host only after approval. Use the externally configured key described in the [signing guide](../../README.md#stage-the-next-release). Never copy signing material into any checkout or deployment.

```sh
python3 -IB release.py prepare --input target/r5 --out target/site-r5 --key "$EXTERNAL_ED25519_KEY"
python3 -IB release.py verify --site target/site-r5 --revision 5 --check-inputs
```

6. Follow [Publish](../../README.md#publish) with revision 5 and `target/site-r5`. Confirm a clean, fast-forwarded Pages worktree. Verify again after copying, inspect only the allowlisted staged paths and obtain owner authorization for the Pages push. After deployment run `python3 -IB release.py verify --online --revision 5 --check-inputs` and smoke-test standalone and bundle installs on a clean Desktop profile. Corrections use a higher revision.
