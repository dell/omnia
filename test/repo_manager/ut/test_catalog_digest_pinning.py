# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Catalog image digest pinning: schema, validation, editing tools and resolver boundary."""

import json
import logging
from pathlib import Path
import tempfile
import unittest

import jsonschema

from source_loader import REPO_MANAGER_ROOT, REPOSITORY_ROOT
from ansible.module_utils.catalog.mutator import merge_package_entry
from ansible.module_utils.catalog.parser import parse_input_file
from ansible.module_utils.catalog.validator import validate_catalog
from ansible.module_utils.repo_manager.catalog_resolver import load_catalog

SCHEMA_PATH = REPO_MANAGER_ROOT / "schemas" / "catalog_schema.json"
SAMPLES = REPOSITORY_ROOT / "src" / "main" / "samples"
SHIPPED_CATALOGS = sorted(
    list((SAMPLES / "catalogs").rglob("*.json"))
    + [SAMPLES / "catalog_rhel.json", SAMPLES / "cadence_catalog_rhel.json"]
)
# Catalogs whose images must all carry a digest; extend as each set is pinned.
PINNED_CATALOGS = sorted(
    list((SAMPLES / "catalogs" / "hybrid").glob("*.json"))
    + list((SAMPLES / "catalogs" / "rhel" / "10.2").glob("*.json"))
    + list((SAMPLES / "catalogs" / "rhel" / "10.0").glob("*.json"))
)
SAMPLE = SAMPLES / "catalogs" / "rhel" / "10.2" / "slurm_service_k8s_x86_64.json"
DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64


def _image(tag="v1", digest=None):
    entry = {"name": "registry.k8s.io/pause", "packagetype": "image", "tag": tag,
             "sources": [{"architecture": "x86_64", "registry": "registry.k8s.io"}]}
    if digest:
        entry["digest"] = digest
    return entry


class DigestSchemaTests(unittest.TestCase):
    """The schema accepts an optional, well-formed digest on images only."""

    @classmethod
    def setUpClass(cls):
        cls.validator = jsonschema.Draft7Validator(
            json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))

    def setUp(self):
        self.catalog = json.loads(SAMPLE.read_text(encoding="utf-8"))
        self.packages = self.catalog["catalog"]["packages"]

    def test_shipped_catalogs_pin_every_image_consistently(self):
        """Pinned catalogs pin every image and one name:tag has one digest."""
        seen = {}
        for path in SHIPPED_CATALOGS:
            catalog = json.loads(path.read_text(encoding="utf-8"))
            required = path in PINNED_CATALOGS
            for key, pkg in catalog["catalog"]["packages"].items():
                if pkg.get("packagetype") != "image" or not (required or "digest" in pkg):
                    continue
                with self.subTest(catalog=path.name, package=key):
                    self.assertRegex(pkg.get("digest", ""), r"^sha256:[a-f0-9]{64}$")
                ref = f"{pkg['name']}:{pkg['tag']}"
                seen.setdefault(ref, set()).add(pkg.get("digest"))
        self.assertEqual({ref: d for ref, d in seen.items() if len(d) > 1}, {})

    def test_schema_accepts_pinned_and_unpinned_images(self):
        """A pinned image and a tag-only image are both valid."""
        image = next(p for p in self.packages.values() if p["packagetype"] == "image")
        self.assertEqual(list(self.validator.iter_errors(self.catalog)), [])
        image.pop("digest", None)
        self.assertEqual(list(self.validator.iter_errors(self.catalog)), [])

    def test_schema_rejects_malformed_digest(self):
        """Wrong algorithm, upper case or short hex never validate."""
        image = next(p for p in self.packages.values() if p["packagetype"] == "image")
        for bad in ("sha512:" + "a" * 64, "sha256:" + "A" * 64, "sha256:abc", "latest"):
            with self.subTest(digest=bad):
                image["digest"] = bad
                self.assertTrue(list(self.validator.iter_errors(self.catalog)))

    def test_schema_rejects_digest_on_non_image(self):
        """A digest has no meaning on an rpm entry."""
        rpm = next(p for p in self.packages.values() if p["packagetype"] == "rpm")
        rpm["digest"] = DIGEST_A
        self.assertTrue(list(self.validator.iter_errors(self.catalog)))


class DigestValidatorTests(unittest.TestCase):
    """Business-rule validation: missing digest warns, malformed digest fails."""

    def setUp(self):
        self.catalog = json.loads(SAMPLE.read_text(encoding="utf-8"))
        self.image_key, self.image = next(
            (k, p) for k, p in self.catalog["catalog"]["packages"].items()
            if p["packagetype"] == "image")

    def _issues(self, needle):
        return [i for i in validate_catalog(self.catalog) if needle in i["message"]
                and self.image_key in i["message"]]

    def test_missing_digest_is_only_a_warning(self):
        """Customer catalogs without digests stay valid."""
        self.image.pop("digest", None)
        issues = self._issues("not pinned by 'digest'")
        self.assertEqual([i["severity"] for i in issues], ["warning"])

    def test_malformed_digest_is_an_error(self):
        """A digest that can never be pulled is rejected."""
        self.image["digest"] = "sha256:XYZ"
        issues = self._issues("invalid 'digest'")
        self.assertEqual([i["severity"] for i in issues], ["error"])


class DigestMergeTests(unittest.TestCase):
    """`catalog_manager.py add` never keeps a digest that belongs to another tag."""

    def test_tag_change_without_digest_drops_stale_digest(self):
        """Bumping the tag removes the old tag's digest."""
        merged = merge_package_entry(_image("v1", DIGEST_A), _image("v2"))
        self.assertEqual(merged["tag"], "v2")
        self.assertNotIn("digest", merged)

    def test_same_tag_keeps_digest(self):
        """Re-adding the same tag keeps the pinned digest."""
        merged = merge_package_entry(_image("v1", DIGEST_A), _image("v1"))
        self.assertEqual(merged["digest"], DIGEST_A)

    def test_incoming_digest_wins(self):
        """A digest supplied with the update replaces the old one."""
        merged = merge_package_entry(_image("v1", DIGEST_A), _image("v2", DIGEST_B))
        self.assertEqual((merged["tag"], merged["digest"]), ("v2", DIGEST_B))


class DigestParserTests(unittest.TestCase):
    """The input format accepts an optional `digest=` override on image lines."""

    def _parse(self, line):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.txt"
            path.write_text(f"[images_group]\n{line}\n", encoding="utf-8")
            return parse_input_file(str(path))["packages"]["pause"]

    def test_digest_override_is_parsed(self):
        """digest= sets the digest; other overrides keep working."""
        pkg = self._parse(f"pause, image, registry.k8s.io/pause, registry.k8s.io, 3.10.1, "
                          f"digest={DIGEST_A}, arch=aarch64")
        self.assertEqual(pkg["digest"], DIGEST_A)
        self.assertEqual(pkg["tag"], "3.10.1")
        self.assertEqual(pkg["sources"][0]["architecture"], "aarch64")

    def test_line_without_digest_is_unchanged(self):
        """Existing five-field lines produce exactly the previous entry."""
        pkg = self._parse("pause, image, registry.k8s.io/pause, registry.k8s.io, 3.10.1")
        self.assertNotIn("digest", pkg)
        self.assertEqual(pkg["tag"], "3.10.1")


class ResolverDigestBoundaryTests(unittest.TestCase):
    """Until Pulp verifies digests, the resolver must keep syncing by tag."""

    def test_resolver_does_not_forward_digest_to_pulp_tasks(self):
        """load_catalog() drops `digest`, so download_image keeps its tag path."""
        catalog = load_catalog(str(SAMPLE), logging.getLogger(__name__))
        images = [p for p in catalog["packages"].values() if p["packagetype"] == "image"]
        self.assertTrue(images)
        self.assertTrue(all("digest" not in p and p.get("tag") for p in images))


if __name__ == "__main__":
    unittest.main()
