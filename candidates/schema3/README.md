# Revision 5 release record

Revision 5 promoted 32 reviewed distributions to the stable channel. The [root registration](../../registry.toml), [distribution pins](../../distributions.toml) and [entry digest](../../entries.sha256) are the inputs for subsequent releases. The [frozen candidate](https://github.com/runnuo-hub/registry/tree/2da0ae7e597bbef53822615ea5953f750fad2841/candidates/schema3) records the exact review inputs and migration procedure. Use the [release guide](../../README.md#register-and-review-changes) for new revisions.

The release retains the approved bytes of unchanged packages. Preflight uses a fresh build from the pinned source. Its checked-in module differs from the approved object.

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
