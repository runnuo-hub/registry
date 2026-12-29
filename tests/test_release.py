"""Verify release boundaries with temporary keys and synthetic data."""
from pathlib import Path
import json
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import artwork
import distributions
import review
import release


PIXELS = (b"\x00" + b"\x37\x68\xba\xff" * 128) * 128


def chunk(kind, value=b""):
    return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))


def tile(*, width=128, height=128, depth=8, color=6, interlace=0, extra=b"", stream=None):
    header = struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, interlace)
    if stream is None:
        stream = zlib.compress(PIXELS)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + extra
            + chunk(b"IDAT", stream[:8]) + chunk(b"IDAT", stream[8:]) + chunk(b"IEND"))


class ArtworkTests(unittest.TestCase):
    def test_static_rgba_png_with_split_data_chunks(self):
        artwork.validate_png(tile())
        for change in (dict(width=127), dict(height=129), dict(depth=16), dict(color=2),
                       dict(interlace=1)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "128"):
                artwork.validate_png(tile(**change))

    def test_rejects_metadata_animation_and_invalid_framing(self):
        for kind, value in ((b"tEXt", b"author\0test"), (b"eXIf", b"test"),
                            (b"iCCP", b"profile\0\0" + zlib.compress(b"test")),
                            (b"acTL", struct.pack(">II", 2, 0))):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "chunk"):
                artwork.validate_png(tile(extra=chunk(kind, value)))
        data = tile()
        oversized = tile(stream=zlib.compress(PIXELS, level=0))
        self.assertGreater(len(oversized), artwork.ICON_LIMIT)
        for name, bad in (("oversized", oversized), ("trailing", data + b"extra"),
                          ("incomplete", data[:-12]), ("checksum", data[:-1] + b"\x00")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                artwork.validate_png(bad)

    def test_valid_chunk_checksums_cannot_hide_bad_pixel_data(self):
        stream = zlib.compress(PIXELS)
        for name, bad in (("invalid deflate", b"broken"), ("truncated", stream[:-1]),
                          ("extra stream", stream + stream), ("short row", zlib.compress(PIXELS[:-1])),
                          ("extra byte", zlib.compress(PIXELS + b"x")),
                          ("invalid filter", zlib.compress(b"\x05" + PIXELS[1:]))):
            with self.subTest(name=name), self.assertRaises(ValueError):
                artwork.validate_png(tile(stream=bad))

    def test_pack_budget_includes_signature(self):
        icons = {"test": tile()}
        body = artwork.encode(b"catalog", icons)
        with patch.object(artwork, "PACK_LIMIT", len(body) + 63):
            with self.assertRaisesRegex(ValueError, "exceeds"):
                artwork.encode(b"catalog", icons)
            with self.assertRaisesRegex(ValueError, "size"):
                artwork.decode(b"catalog", bytes(64) + body, {}, self.fail)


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

    def add_icon(self, data=None):
        with (self.recipe / "metainfo.toml").open("a") as metadata:
            metadata.write('icon = "icon.png"\n')
        (self.recipe / "icon.png").write_bytes(tile() if data is None else data)
        self.pin_inputs()

    def test_signed_skill_and_native_art_take_precedence_over_listing(self):
        self.add_icon()
        image = tile(stream=zlib.compress(PIXELS, level=1))
        self.assertNotEqual(image, tile())
        document = (b"---\nname: test\ndescription: Example\nmetadata:\n"
                    b"  version: '1.0.0'\n---\nFollow these instructions.")
        files = {"SKILL.md": document, "icon.png": image}
        pins = {name: release.digest(data) for name, data in files.items()}
        for name, data in files.items():
            (self.source / "objects" / pins[name]).write_bytes(data)
        digest = release.packages.content_digest("skill", pins)
        self.header.update(schema=3)
        self.entry.update(kind="skill", target="any", name="test", description="Example",
                          provides={"skills": ["test"]}, dependencies=[], exports=[], digest=digest,
                          files=[dict(path=k, sha256=pins[k], size=len(v)) for k, v in files.items()])
        item = dict(self.entry, source="nuo-ext-test", commit="a" * 40, files=pins)
        registration = dict(schema=2, target="linux-x86_64", package=[item])
        (self.repo / "registry.toml").write_text(review.render_registry(registration))
        encoded = json.dumps([self.entry], sort_keys=True, separators=(",", ":")).encode()
        (self.repo / "entries.sha256").write_text(release.digest(encoded))
        (self.recipe / "package.toml").write_text(
            'schema=1\nid="org.example.Test"\nruntime_id="test"\nkind="skill"\n'
            f'version="1.0.0"\ntarget="any"\ndigest="{digest}"\n[files]\n'
            + "".join(f'"{path}" = "{pin}"\n' for path, pin in pins.items()))
        (self.recipe / "metainfo.toml").write_text(
            'schema=1\nid="org.example.Test"\nname="test"\nsummary="Example"\n'
            'developer="org.example"\nicon="icon.png"\n')
        self.pin_inputs()
        self.prepare()
        self.assertEqual(self.verify(), self.header)
        icons = release.verified_icons(lambda name, limit: review.regular(self.channel, name, limit),
                                      (self.channel / "catalog.json").read_bytes())
        self.assertEqual(icons, {"test": image})
        (self.channel / "objects" / pins["SKILL.md"]).write_bytes(b"Tampered")
        with self.assertRaisesRegex(ValueError, "Object digest mismatch"):
            self.verify()

    def test_listing_icon_requires_matching_metadata_and_reviewed_bytes(self):
        self.assertEqual(distributions.check_inputs(self.repo, self.header), {})
        icon = self.recipe / "icon.png"
        icon.write_bytes(tile())
        self.pin_inputs()
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            distributions.check_inputs(self.repo, self.header)
        self.add_icon()
        self.assertEqual(distributions.check_inputs(self.repo, self.header), {"test": tile()})
        icon.write_bytes(tile(stream=zlib.compress(bytes(len(PIXELS)))))
        with self.assertRaisesRegex(ValueError, "Unreviewed changes"):
            self.prepare()
        self.assertFalse(self.site.exists())
        icon.unlink()
        self.pin_inputs()
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            distributions.check_inputs(self.repo, self.header)

    def test_invalid_artwork_cannot_be_approved_by_updating_the_hash(self):
        self.add_icon(tile(extra=chunk(b"tEXt", b"author\0test")))
        with self.assertRaisesRegex(ValueError, "chunk"):
            self.prepare()
        self.assertFalse(self.site.exists())

    def test_proposal_records_only_an_explicit_local_png(self):
        with patch.object(distributions, "record", return_value=[]) as record:
            def propose():
                distributions.propose(self.repo.parent, [self.recipe.name])

            propose()
            record.assert_called_with(self.recipe, distributions.RECIPE_FILES)
            self.add_icon()
            (self.recipe / "icon.svg").write_text("<svg/>")
            propose()
            record.assert_called_with(self.recipe, (*distributions.RECIPE_FILES, "icon.png"))
            icon = self.recipe / "icon.png"
            original = icon.rename(self.repo.parent / "outside.png")
            icon.symlink_to(original)
            with self.assertRaises((ValueError, OSError)):
                propose()
            meta = self.recipe / "metainfo.toml"
            meta.write_text(meta.read_text().replace('"icon.png"', '"../outside.png"'))
            with self.assertRaisesRegex(ValueError, "icon path"):
                propose()

    def test_verified_icons_survive_renewal_without_siblings_and_rebind_to_new_bytes(self):
        self.add_icon()
        self.prepare()
        self.web.rename(self.web.with_name("hidden-website"))
        self.recipe.rename(self.recipe.with_name("hidden-recipe"))
        self.assertEqual(self.verify(), self.header)
        self.assertEqual([p.name for p in (self.channel / "objects").iterdir()], [self.obj])
        old_pack = (self.channel / "icons.pack").read_bytes()
        old_index = (self.channel / "catalog.json").read_bytes()
        pins = {"test": release.digest(tile())}
        self.assertEqual(artwork.decode(old_index, old_pack, pins, release.check_signature),
                         {"test": tile()})
        with self.assertRaisesRegex(ValueError, "does not match"):
            artwork.decode(old_index + b"\n", old_pack, pins, release.check_signature)

        new = self.repo.parent / "renewed"
        release.prepare(self.channel, new, self.key, renew_days=15)

        def read(name, size):
            return review.regular(new, name, size)

        self.assertEqual(release.verify(read, revision=3)["entries"], self.header["entries"])
        pack = new / release.CHANNEL / "icons.pack"
        self.assertNotEqual(pack.read_bytes(), old_pack)
        pack.write_bytes(old_pack)
        with self.assertRaisesRegex(ValueError, "does not match"):
            release.verify(read)

    def test_damaged_or_missing_pack_blocks_verification_and_renewal(self):
        self.add_icon()
        self.prepare()
        pack = self.channel / "icons.pack"
        data = pack.read_bytes()
        new = self.repo.parent / "renewed"
        for offset in (0, 64):
            changed = bytearray(data)
            changed[offset] ^= 1
            pack.write_bytes(changed)
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "signature"):
                self.verify()
            with self.assertRaisesRegex(ValueError, "signature"):
                release.prepare(self.channel, new, self.key, renew_days=15)
            self.assertFalse(new.exists())
        pack.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()

    def test_signed_pack_still_requires_the_reviewed_icons(self):
        self.add_icon()
        self.prepare()
        index = (self.channel / "catalog.json").read_bytes()
        changed = tile(stream=zlib.compress(bytes(len(PIXELS))))
        for icons, reason in (({"different": tile()}, "icon set"), ({"test": changed}, "hash mismatch")):
            body = artwork.encode(index, icons)
            (self.channel / "icons.pack").write_bytes(release.sign(body, self.key, self.site) + body)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.verify()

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
        self.assertFalse((self.channel / "icons.pack").exists())
        self.web.rename(self.web.with_name("hidden-website"))
        self.recipe.rename(self.recipe.with_name("hidden-recipe"))
        self.assertEqual(self.verify(), self.header)
        new = self.repo.parent / "new"
        release.prepare(self.channel, new, self.key, renew_days=15)
        self.assertFalse((new / release.CHANNEL / "icons.pack").exists())
        self.assertEqual(release.verify(lambda n, size: review.regular(new, n, size))["version"], 3)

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
