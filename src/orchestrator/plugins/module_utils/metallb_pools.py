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

"""MetalLB external address pools for flat and multi-subnet Kubernetes clusters.

``pod_external_ip_ranges`` is a list of named pools; the legacy ``pod_external_ip_range`` string
stays accepted and becomes the pool ``first-pool`` that existing flat clusters already hold. This
module normalizes both forms, applies the pool list to the published BGP resources and derives the
BGP session plan that a speaker node checks during cloud-init.
"""

import ipaddress
from collections.abc import Iterable, Mapping
from typing import Any

import yaml

LEGACY_POOL_NAME = "first-pool"
NAMESPACE = "metallb-system"
SUBNET_LABEL = "omnia.dell.com/subnet"
SPEAKER_IP_LABEL = "omnia.dell.com/bgp-speaker-ip"
KIND_POOL = "IPAddressPool"
KIND_ADVERTISEMENT = "BGPAdvertisement"
KIND_PEER = "BGPPeer"


def normalize_pools(
    ranges: Iterable[Mapping[str, Any]] | None, legacy_range: str | None
) -> list[dict[str, Any]]:
    """Return the pools as ``{name, addresses, auto_assign}``.

    ``auto_assign`` is ``None`` for the legacy string, so its pool renders exactly as before.
    A pool list wins over the legacy string. A list entry defaults ``auto_assign`` to true for the
    first pool and false for the others.
    """
    if ranges:
        pools, seen = [], set()
        for index, entry in enumerate(ranges):
            name = entry.get("name") if isinstance(entry, Mapping) else None
            addresses = entry.get("addresses") if isinstance(entry, Mapping) else None
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"pod_external_ip_ranges entry {index + 1} has no name.")
            if (
                not isinstance(addresses, list)
                or not addresses
                or not all(isinstance(a, str) and a.strip() for a in addresses)
            ):
                raise ValueError(
                    f"pod_external_ip_ranges pool '{name}' needs a non-empty list of addresses."
                )
            if name in seen:
                raise ValueError(
                    f"pod_external_ip_ranges pool name '{name}' is used more than once."
                )
            seen.add(name)
            auto_assign = entry.get("auto_assign", index == 0)
            if not isinstance(auto_assign, bool):
                raise ValueError(
                    f"pod_external_ip_ranges pool '{name}' has a non-boolean auto_assign."
                )
            pools.append(
                {
                    "name": name,
                    "addresses": [a.strip() for a in addresses],
                    "auto_assign": auto_assign,
                }
            )
        return pools
    if isinstance(legacy_range, str) and legacy_range.strip():
        return [
            {"name": LEGACY_POOL_NAME, "addresses": [legacy_range.strip()], "auto_assign": None}
        ]
    raise ValueError("Neither pod_external_ip_ranges nor pod_external_ip_range is set.")


def pool_document(pool: Mapping[str, Any], avoid_buggy_ips: bool | None = None) -> dict[str, Any]:
    """Return the ``IPAddressPool`` object of one pool."""
    spec: dict[str, Any] = {"addresses": list(pool["addresses"])}
    if avoid_buggy_ips is not None:
        spec["avoidBuggyIPs"] = avoid_buggy_ips
    if pool["auto_assign"] is not None:
        spec["autoAssign"] = pool["auto_assign"]
    return {
        "apiVersion": "metallb.io/v1beta1",
        "kind": KIND_POOL,
        "metadata": {"name": pool["name"], "namespace": NAMESPACE},
        "spec": spec,
    }


def patch_bgp_resources(text: str, pools: list[Mapping[str, Any]]) -> str:
    """Return the BGP resources with one ``IPAddressPool`` per pool, all in the advertisement."""
    documents = [doc for doc in yaml.safe_load_all(text) if doc]
    first = next((i for i, doc in enumerate(documents) if doc.get("kind") == KIND_POOL), None)
    advertisements = [doc for doc in documents if doc.get("kind") == KIND_ADVERTISEMENT]
    if first is None or not advertisements:
        raise ValueError("The BGP resources have no IPAddressPool or BGPAdvertisement to update.")
    avoid = documents[first].get("spec", {}).get("avoidBuggyIPs")
    rendered = [pool_document(pool, avoid) for pool in pools]
    documents = (
        [doc for doc in documents[:first] if doc.get("kind") != KIND_POOL]
        + rendered
        + [doc for doc in documents[first:] if doc.get("kind") != KIND_POOL]
    )
    for advertisement in advertisements:
        advertisement["spec"]["ipAddressPools"] = [pool["name"] for pool in pools]
    return yaml.safe_dump_all(documents, sort_keys=False, default_flow_style=False)


def session_plan(label_plan: str, resources: str) -> str:
    """Return ``speaker_ip rack_subnet tor_address`` lines, one per speaker node.

    A speaker's peer is the ``BGPPeer`` whose selector matches the speaker's subnet label (and its
    speaker-IP label, when the peer is per speaker).
    """
    peers = [doc for doc in yaml.safe_load_all(resources) if doc and doc.get("kind") == KIND_PEER]
    lines = []
    for raw in label_plan.splitlines():
        fields = raw.split()
        if len(fields) < 3 or fields[2] != "true":
            continue
        node, label = fields[0], fields[1]
        matches = [
            peer["spec"]["peerAddress"]
            for peer in peers
            for selector in peer["spec"].get("nodeSelectors", [])
            if selector.get("matchLabels", {}).get(SUBNET_LABEL) == label
            and selector["matchLabels"].get(SPEAKER_IP_LABEL, node.replace(".", "-"))
            == node.replace(".", "-")
        ]
        if not matches:
            raise ValueError(f"Speaker {node} in subnet {label} has no BGPPeer.")
        for address in matches:
            lines.append(
                (
                    ipaddress.ip_address(node),
                    f"{node} {label.rsplit('-', 1)[0]}/{label.rsplit('-', 1)[1]} {address}\n",
                )
            )
    return "".join(line for _, line in sorted(lines, key=lambda item: item[0]))
