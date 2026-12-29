# ADR 0001 · Native packages and declarative bundles

Accepted for catalog schema 3. Deployment depends on the independent release review.

## Context

A publisher may release several capabilities from one source repository. A tool program can export several operations. An agent can require programs from another publisher. A portable Skill needs its original directory layout. Treating all these relationships as a single executable extension obscures what an installation changes and duplicates files across releases.

## Decision

The marketplace uses one browsing and review flow. Each package retains its native manifest, installer, identity, target and lifecycle. The registry approves immutable source commits, optional source subdirectories, package file hashes and the resulting digest. A separate distribution recipe supplies the public publisher namespace, reviewed display metadata and optional fallback art. Neither the recipe nor the website defines the runtime permissions or chooses a filesystem destination.

Five package kinds own files. Providers, tools, agents and workflows use the matching host verifier. Skills preserve a root SKILL.md and optional resources. A sixth kind, bundle, declares typed references in bundle.toml. It has no code, hooks, nested bundles or embedded packages. Any nonempty set of up to 64 distinct native member IDs is valid. IDs are unique across the catalog. A bundle can therefore group only tools or only Skills.

Catalog schema 3 declares the per-package target and separates three relationships.

- The builder derives `provides` from the native ID for a single package and the explicit typed member list for a bundle.
- A tool's `exports` lists callable operations from its native manifest. For example, a filesystem package can expose several operations while requiring one package approval.
- `dependencies` and `required_agents` identify prerequisites. A workflow's required agent and that agent's tools enter the installation plan without becoming direct bundle members. The host supplies the built-in explore agent.

The registry verifies the typed graph, detects dangling references and rejects a mismatch between a signed entry and the native surface. A client resolves from one signed catalog revision and records the resulting digests locally. The client owns installation paths, update decisions and shared ownership. Neither approving a package nor installing a bundle grants tool permissions, starts a workflow or executes a Skill script.

## Integrity and evolution

The Skill and bundle content digests use SHA-256 over the UTF-8 domain string `nuo.skill/1` or `nuo.bundle/1`, a zero byte, and one record per path sorted by UTF-8 bytes. A record contains the relative UTF-8 path, a zero byte and the 32 raw bytes of its SHA-256 file digest. The signed catalog also binds each path, size and file hash. The signed icon pack prefers a native PNG, then optional listing artwork. Missing art uses the client's generic symbol.

Registration schema 1 still verifies published catalog schema 2 with its original pins. Registration schema 2 emits only the schema 3 kinds. The migration splits Scout and Preflight into separate packages and reference bundles. Existing approved files stay available while old catalogs are valid. Deploy capable clients before switching the stable channel. A correction after publication requires a higher revision.

## Alternatives and costs

One archive per repository couples unrelated updates and makes a portable Skill dependent on the host extension loader. One package per exported operation duplicates shared executables. Free-form install scripts would defeat deterministic preview. The chosen boundary costs extra recipe reviews and requires clients to track shared dependencies. It permits reuse, separate removal and narrowly scoped updates.
