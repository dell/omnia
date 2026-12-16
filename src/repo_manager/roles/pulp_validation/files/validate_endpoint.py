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
"""Validate the Pulp endpoint identity on the OIM (ER-REPO-001 FR-1.1, FR-2.1).

Checks that the IPv6 value is a usable global or unique-local address assigned
to this host, and that the endpoint hostname resolves on this host to every
declared address. Exits 0 on success; on failure prints one message and exits 1.
"""
import argparse
import ipaddress
import json
import socket
import sys


def fail(message):
    """Print the failure message and exit non-zero."""
    print(message)
    sys.exit(1)


def normalize(values):
    """Return the set of normalized address strings for the given values."""
    result = set()
    for value in values:
        try:
            result.add(str(ipaddress.ip_address(str(value).split("%", 1)[0])))
        except ValueError:
            continue
    return result


ACCEPTED_IPV6 = (
    "Accepted: global unicast or unique-local addresses (2000::/3 and fc00::/7) "
    "assigned to the admin NIC."
)
ACCEPTED_IPV6_NETWORKS = (
    ipaddress.ip_network("2000::/3"), ipaddress.ip_network("fc00::/7"),
)


def check_ipv6(ipv6, local_ipv6):
    """Reject invalid, non-allowlisted (2000::/3 and fc00::/7 only) or non-local IPv6 values."""
    try:
        addr = ipaddress.IPv6Address(ipv6)
    except ValueError:
        fail(f"pulp_server_ipv6 '{ipv6}' is not a valid IPv6 address. {ACCEPTED_IPV6}")
    if addr.ipv4_mapped is not None or not any(addr in net for net in ACCEPTED_IPV6_NETWORKS):
        fail(
            f"pulp_server_ipv6 '{ipv6}' is not a global unicast or unique-local address; "
            "loopback, multicast, link-local, unspecified, IPv4-mapped, site-local and "
            f"reserved addresses are rejected. {ACCEPTED_IPV6}"
        )
    if local_ipv6 is not None and str(addr) not in normalize(local_ipv6):
        available = ", ".join(sorted(normalize(local_ipv6))) or "none"
        fail(
            f"pulp_server_ipv6 '{ipv6}' is not assigned to this host. "
            f"{ACCEPTED_IPV6} Available IPv6 addresses: {available}."
        )


def check_hostname(hostname, ipv4, ipv6):
    """Require the hostname to resolve on this host to every declared address."""
    try:
        resolved = normalize(info[4][0] for info in socket.getaddrinfo(hostname, None))
    except socket.gaierror:
        resolved = set()
    expected = normalize([ipv4] + ([ipv6] if ipv6 else []))
    if not expected <= resolved:
        fail(
            f"Pulp hostname '{hostname}' does not resolve on this host to the "
            f"declared addresses. Resolved: {', '.join(sorted(resolved)) or 'nothing'}. "
            f"Expected: {', '.join(sorted(expected))}. "
            "Fix /etc/hosts or DNS, then rerun."
        )


def main():
    """Entry point."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--hostname", required=True)
    parser.add_argument("--ipv4", required=True)
    parser.add_argument("--ipv6", default="")
    parser.add_argument(
        "--local-ipv6", default="null",
        help="JSON list of local IPv6 addresses, or null to skip the ownership check",
    )
    args = parser.parse_args()
    if args.ipv6:
        check_ipv6(args.ipv6, json.loads(args.local_ipv6))
    check_hostname(args.hostname, args.ipv4, args.ipv6)
    print("ok")


if __name__ == "__main__":
    main()
