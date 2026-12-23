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

"""Catalog image digest pinning: schema, validation, editing tools and resolver."""

import copy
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
from ansible.module_utils.repo_manager.catalog_resolver import (
    CatalogResolutionError,
    build_global_package_index,
    compute_composite_key_hash,
    load_catalog,
    resolve_catalog_context,
)
from ansible.module_utils.repo_manager.software_utils import remove_duplicates_from_trans

SCHEMA_PATH = REPO_MANAGER_ROOT / "schemas" / "catalog_schema.json"
SAMPLES = REPOSITORY_ROOT / "src" / "main" / "samples"
SHIPPED_CATALOGS = sorted(
    list((SAMPLES / "catalogs").rglob("*.json"))
    + [SAMPLES / "catalog_rhel.json", SAMPLES / "cadence_catalog_rhel.json"]
)
# Every shipped catalog must pin all of its images by digest.
PINNED_CATALOGS = SHIPPED_CATALOGS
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
    """The resolver carries the pinned digest from the catalog to Pulp tasks."""

    def setUp(self):
        self.logger = logging.getLogger(__name__)
        self.catalog = load_catalog(str(SAMPLE), self.logger)
        self.context = resolve_catalog_context([self.catalog], self.logger)

    def test_resolver_forwards_digest_to_pulp_tasks(self):
        """load_catalog() keeps `digest` next to the readable `tag`."""
        images = [p for p in self.catalog["packages"].values()
                  if p["packagetype"] == "image"]
        self.assertTrue(images)
        self.assertTrue(all(p.get("digest") and p.get("tag") for p in images))

    def test_global_index_records_image_digest(self):
        """Index entries keep the tag as version and record the digest."""
        index = build_global_package_index(
            [self.catalog], self.logger, catalog_context=self.context)
        images = [info for arch in index.values() for info in arch.values()
                  if info["type"] == "image"]
        self.assertTrue(images)
        for info in images:
            self.assertEqual(info["digest"], info["definition"]["digest"])
            self.assertEqual(info["version"], info["definition"]["tag"])

    def _other_catalog(self, digest):
        other = copy.deepcopy(self.catalog)
        other["identifier"] = "other-catalog"
        image = next(p for p in other["packages"].values()
                     if p["packagetype"] == "image")
        if digest is None:
            image.pop("digest")
        else:
            image["digest"] = digest
        return other, image

    def test_two_digests_for_one_tag_are_both_mirrored(self):
        """One name:tag pinned to two digests keeps both; the first key is unchanged."""
        first = next(p for p in self.catalog["packages"].values()
                     if p["packagetype"] == "image")
        other, image = self._other_catalog(
            DIGEST_A if first["digest"] != DIGEST_A else DIGEST_B)
        index = build_global_package_index(
            [self.catalog, other], self.logger, catalog_context=self.context)
        entries = [e for e in index["x86_64"].values()
                   if e["type"] == "image" and e["package_name"] == image["name"]
                   and e["version"] == image["tag"]]
        self.assertEqual(sorted(e["digest"] for e in entries),
                         sorted([first["digest"], image["digest"]]))
        self.assertEqual(
            next(e for e in entries if e["digest"] == first["digest"])["hash"],
            compute_composite_key_hash(image["name"], "image", image["tag"], "x86_64"))

    def test_pinned_and_unpinned_entries_for_one_tag_are_rejected(self):
        """A tag that is pinned in one catalog and unpinned in another fails early."""
        other, _image_entry = self._other_catalog(None)
        with self.assertRaises(CatalogResolutionError):
            build_global_package_index(
                [self.catalog, other], self.logger, catalog_context=self.context)

    def test_image_dedup_keeps_tag_and_digest_identity(self):
        """Task dedup collapses exact duplicates only."""
        base = {"type": "image", "package": "registry.k8s.io/pause", "tag": "v1"}
        trans = {"x86_64": {"group": [
            dict(base, digest=DIGEST_A), dict(base, digest=DIGEST_A),
            dict(base, digest=DIGEST_B), dict(base),
        ]}}
        cleaned = remove_duplicates_from_trans(trans)["x86_64"]["group"]
        self.assertEqual([item.get("digest") for item in cleaned],
                         [DIGEST_A, DIGEST_B, None])


if __name__ == "__main__":
    unittest.main()
