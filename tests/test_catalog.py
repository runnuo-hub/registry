"""Cross-check portable package integrity and typed references with no network."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog
import release
import review


class NativeCatalog(unittest.TestCase):
    def test_portable_content_digest_binds_every_name_and_object(self):
        files = {"SKILL.md": "281dd8678bc592d14ecb9cc2beadb46d4047910d368b66783761adafe05f398e"}
        self.assertEqual(catalog.content_digest("skill", files),
                         "e1a5fc97c4517e2e4684358df213a9a1416126752d6b5b0f9dc59ebaae1a27c3")
        files["assets/notes"] = "5e" * 32
        digest = catalog.content_digest("skill", files)
        self.assertEqual(catalog.content_digest("skill", dict(reversed(files.items()))), digest)
        self.assertNotEqual(catalog.content_digest("bundle", files), digest)
        files["assets/extra"] = files.pop("assets/notes")
        self.assertNotEqual(catalog.content_digest("skill", files), digest)

    def test_skill_metadata_has_one_unambiguous_identity(self):
        text = b"---\nname: audit\ndescription: Read the evidence\nmetadata:\n  version: '1.0.0'\n---\nReview."
        self.assertEqual(catalog.manifest("skill", text)["id"], "audit")
        for bad in (text.replace(b"name:", b"name: other\nname:"),
                    text.replace(b"metadata:", b"version: '5.0.0'\nmetadata:"),
                    text.replace(b"Review.", b""), text.replace(b"audit", b"../../audit")):
            with self.assertRaises(ValueError):
                catalog.manifest("skill", bad)

    def test_bundle_has_only_typed_references_and_no_install_hook(self):
        raw = (b'schema_version=1\nid="suite"\nversion="1.0.0"\nname="Suite"\ndescription="Audit"\n'
               b'[members]\ntools=["fs"]\nskills=["code-review"]')
        members = catalog.manifest("bundle", raw)["members"]
        self.assertEqual(members, {"tools": ["fs"], "skills": ["code-review"]})
        for bad in (b'install="run"\n' + raw, raw.replace(b'"fs"', b'"code-review"'),
                    raw.replace(b"skills=", b"bundles="), raw.replace(b'"fs"', b'"../foo"')):
            with self.assertRaises(review.Invalid):
                catalog.manifest("bundle", bad)

    def test_transitive_tools_are_dependencies_and_never_members(self):
        suite = dict(id="suite", kind="bundle", provides={"workflows": ["run"]}, dependencies=[])
        run = dict(id="run", kind="workflow", dependencies=[], required_agents=["a", "explore"])
        agent = dict(id="a", kind="agent", dependencies=["fs"])
        tool = dict(id="fs", kind="tool", dependencies=[])
        self.assertEqual(catalog.resolve([suite, run, agent, tool])["suite"], ["run", "a", "fs"])
        self.assertEqual(suite["provides"], {"workflows": ["run"]})
        for packages in ([suite], [run, agent], [suite, run, agent, dict(tool, kind="provider")],
                         [dict(suite, provides={"skills": ["suite"]})]):
            with self.assertRaises(review.Invalid):
                catalog.resolve(packages)

    def test_native_artwork_comes_from_the_pinned_inventory(self):
        entry = dict(id="test", files=[dict(path="icon.png", sha256="ab" * 32)])
        self.assertEqual(release.native_icons(dict(schema=3, entries=[entry])), {"test": "ab" * 32})
        self.assertFalse(release.native_icons(dict(schema=2, entries=[entry])))
