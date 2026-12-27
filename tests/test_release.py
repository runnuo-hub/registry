"""Verify release boundaries with temporary keys and synthetic data."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review
import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.repo = root / "registry"
        self.repo.mkdir()
        roots = patch.object(release, "ROOT", self.repo)
        roots.start()
        self.addCleanup(roots.stop)
        self.source = root / "unsigned"
        self.site = root / "site"
        self.channel = self.site / release.CHANNEL
        (self.source / "objects").mkdir(parents=True)
        self.key = root / "test.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", self.key], check=True)
        self.key.chmod(0o600)
        key = subprocess.check_output(["openssl", "pkey", "-in", self.key, "-pubout", "-outform", "DER"])
        (self.repo / "stable.pub").write_text(key[-32:].hex() + "\n")
        self.web = root / "website"
        for folder, names in ((self.web, release.ASSETS), (self.repo / "notices", release.NOTICES)):
            folder.mkdir()
            for name in names:
                (folder / name).write_text("sample")
        data = b'id="test"\nname="Test"\nversion="1.0.0"\n'
        self.obj = release.digest(data)
        (self.source / "objects" / self.obj).write_bytes(data)
        self.entry = dict(id="test", name="Test", kind="role", version="1.0.0", publisher="Demo",
                          endpoint="", digest="1"*64, files=[
                              dict(path="agent.toml", sha256=self.obj, size=len(data))])
        item = dict(self.entry, source="nuo-ext-test", commit="a"*40, files={"agent.toml": self.obj})
        (self.repo / "registry.toml").write_text(review.render_registry({"target":"linux-x86_64", "package": [item]}))
        encoded = json.dumps([self.entry], sort_keys=True, separators=(",", ":")).encode()
        (self.repo / "entries.sha256").write_text(release.digest(encoded))
        self.header = dict(entries=[self.entry], version=2, target="linux-x86_64", schema=2,
                           expires=int(time.time()) + 3600)

        (self.web / "distributions.json").write_text(json.dumps(
            {"schema": 1, "packages": {"test": "org.example.Test"}}))
        self.recipe = root / "org.example.Test"
        self.recipe.mkdir()
        (self.recipe / "package.toml").write_text(
            'schema = 1\nid = "org.example.Test"\nruntime_id = "test"\nkind = "role"\n'
            'version = "1.0.0"\ntarget = "linux-x86_64"\n'
            f'digest = "{"1" * 64}"\n[files]\n"agent.toml" = "{self.obj}"\n')
        (self.recipe / "metainfo.toml").write_text(
            'schema = 1\nid = "org.example.Test"\nname = "Test"\nsummary = ""\ndeveloper = "org.example"\n')
        self.pin_inputs()

    def pin_inputs(self):
        def record(path):
            values = [f'"{p.name}" = "{release.digest(p.read_bytes())}"' for p in path.iterdir()]
            return 'revision = "' + 'a'*40 + '"\nfiles = { ' + ', '.join(values) + ' }\n'
        (self.repo / "distributions.toml").write_text(
            'schema = 1\n[website]\n' + record(self.web)
            + '[packages.test]\nid = "org.example.Test"\n' + record(self.recipe))

    def test_unrelated_recipe_links_block_signing_even_when_pinned(self):
        (self.web / "distributions.json").write_text(
            '{"schema":1,"packages":{"test":"org.example.Another"}}')
        self.pin_inputs()
        with self.assertRaisesRegex(ValueError, "recipe links"):
            self.prepare()
        self.assertFalse(self.site.exists())

    def test_site_or_recipe_changes_block_signing(self):
        file = self.web / "style.css"
        file.write_text("changed")
        with self.assertRaisesRegex(ValueError, "website asset"):
            self.prepare()
        file.write_text("sample")
        meta = self.recipe / "metainfo.toml"
        meta.write_text(meta.read_text().replace('name = "Test"', 'name = "Unexpected"'))
        with self.assertRaisesRegex(ValueError, "Unreviewed changes"):
            self.prepare()
        self.pin_inputs()
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            self.prepare()
        self.assertFalse(self.site.exists())

    def test_verification_and_renewal_need_no_sibling_repositories(self):
        self.prepare()
        self.web.rename(self.web.with_name("hidden-website"))
        self.recipe.rename(self.recipe.with_name("hidden-recipe"))
        self.assertEqual(self.verify(), self.header)
        release.prepare(self.channel, self.repo.parent / "new", self.key, renew_days=15)

    def prepare(self):
        (self.source / "catalog.json").write_text(json.dumps(self.header))
        release.prepare(self.source, self.site, self.key)

    def verify(self):
        return release.verify(lambda name, size: review.regular(self.site, name, size))

    def test_publish_only_reviewed_assets(self):
        (self.source / ".env").write_text("do not publish")
        (self.web / "secret").write_text("do not publish")
        self.prepare()
        self.assertEqual(self.verify(), self.header)
        self.assertEqual({p.name for p in self.site.iterdir()},
                         {*release.ASSETS, ".nojekyll", "notices", "stable.pub", "stable"})

    def test_tampered_object_fails(self):
        self.prepare()
        p = self.channel / "objects" / self.obj
        p.write_bytes(b"a" * p.stat().st_size)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.verify()

    def test_tampered_index_fails(self):
        self.prepare()
        with (self.channel / "catalog.json").open("ab") as f:
            f.write(b" ")
        with self.assertRaisesRegex(ValueError, "signature"):
            self.verify()

    def test_renewal_keeps_reviewed_packages_and_advances_revision(self):
        self.prepare()
        new = self.repo.parent / "next"
        release.prepare(self.channel, new, self.key, renew_days=30)
        def read(name, size):
            return review.regular(new, name, size)
        catalog = release.verify(read, revision=3)
        self.assertEqual(catalog["entries"], self.header["entries"])
        self.assertGreater(catalog["expires"], self.header["expires"])
        with self.assertRaisesRegex(ValueError, "revision"):
            release.verify(read, revision=2)
        self.assertEqual(self.verify(), self.header)

    def test_renewal_rejects_tampering_and_shorter_lifetime(self):
        self.header["expires"] += 2 * 86400
        self.prepare()
        new = self.repo.parent / "next"
        with self.assertRaisesRegex(ValueError, "later expiry"):
            release.prepare(self.channel, new, self.key, renew_days=1)
        data = self.channel / "catalog.json"
        data.write_bytes(data.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "signature"):
            release.prepare(self.channel, new, self.key, renew_days=14)
        self.assertFalse(new.exists())

    def test_expired_or_altered_catalog_cannot_be_signed(self):
        self.header["expires"] = 1
        with self.assertRaisesRegex(ValueError, "expired"):
            self.prepare()
        self.header["expires"] = int(time.time()) + 3600
        self.entry["name"] = "Deceptive"
        with self.assertRaisesRegex(ValueError, "entries"):
            self.prepare()
        self.assertFalse(self.site.exists())

    def test_insecure_key_and_wrong_signer_fail(self):
        self.key.chmod(0o640)
        with self.assertRaisesRegex(ValueError, "owner-only"):
            self.prepare()
        self.key.chmod(0o600)
        (self.repo / "stable.pub").write_text("1"*64)
        with self.assertRaisesRegex(ValueError, "signature"):
            self.prepare()
        self.assertFalse(self.site.exists())


if __name__ == "__main__":
    unittest.main()
