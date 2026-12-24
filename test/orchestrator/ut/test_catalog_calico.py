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

"""Calico 3.33 ships as three images plus one manifest; every sample catalog must say so."""

import glob
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = sorted(glob.glob(str(REPO_ROOT / "src" / "main" / "samples" / "**" / "*.json"), recursive=True))
VERSION = "v3.33.1"
IMAGES = {"docker.io/calico/calico", "docker.io/calico/node", "docker.io/calico/third-party-cni-plugins"}
MANIFEST = "calico_v3_33_1"


def test_every_sample_catalog_ships_calico_as_the_published_images():
    """ORCH_UT_447: calico, node and third-party-cni-plugins at one version, no cni or kube-controllers."""
    checked = 0
    for path in SAMPLES:
        text = Path(path).read_text(encoding="utf-8")
        if MANIFEST not in text:
            continue
        catalog = json.loads(text)["catalog"]
        calico = {key: value for key, value in catalog["packages"].items() if "calico" in key.lower()}
        assert set(calico) == IMAGES | {MANIFEST}, path
        assert {value["tag"] for key, value in calico.items() if key in IMAGES} == {VERSION}, path
        manifest = calico[MANIFEST]
        assert manifest["name"] == "calico-v3.33.1" and manifest["packagetype"] == "manifest"
        assert manifest["sources"][0]["url"] == (
            "https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/calico.yaml")
        common = set(catalog["groups"]["service_k8s_common_group"]["components"])
        assert IMAGES <= common and MANIFEST in catalog["groups"]["service_kube_control_plane_group"]["components"]
        assert not common & {"docker.io/calico/cni", "docker.io/calico/kube-controllers"}
        checked += 1
    assert checked == 15
