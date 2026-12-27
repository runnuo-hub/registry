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
