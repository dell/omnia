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


def check_ipv6(ipv6, local_ipv6):
    """Reject invalid, link-local, loopback, multicast or non-local IPv6 values."""
    try:
        addr = ipaddress.IPv6Address(ipv6)
    except ValueError:
        fail(f"pulp_server_ipv6 '{ipv6}' is not a valid IPv6 address. "
             "Accepted: global unicast or unique-local (fd00::/8) addresses assigned to the admin NIC.")
    if addr.is_loopback or addr.is_multicast or addr.is_link_local or addr.is_unspecified:
        fail(f"pulp_server_ipv6 '{ipv6}' is a loopback, multicast, link-local or unspecified address. "
             "Accepted: global unicast or unique-local (fd00::/8) addresses assigned to the admin NIC.")
    if local_ipv6 is not None and str(addr) not in normalize(local_ipv6):
        fail(f"pulp_server_ipv6 '{ipv6}' is not assigned to this host. "
             "Accepted: global unicast or unique-local (fd00::/8) addresses assigned to the admin NIC. "
             f"Available IPv6 addresses: {', '.join(sorted(normalize(local_ipv6))) or 'none'}.")


def check_hostname(hostname, ipv4, ipv6):
    """Require the hostname to resolve on this host to every declared address."""
    try:
        resolved = normalize(info[4][0] for info in socket.getaddrinfo(hostname, None))
    except socket.gaierror:
        resolved = set()
    expected = normalize([ipv4] + ([ipv6] if ipv6 else []))
    if not expected <= resolved:
        fail(f"Pulp hostname '{hostname}' does not resolve on this host to the declared addresses. "
             f"Resolved: {', '.join(sorted(resolved)) or 'nothing'}. "
             f"Expected: {', '.join(sorted(expected))}. "
             "Fix /etc/hosts or DNS (ER-MAIN-002 FR-2.2), then rerun.")


def main():
    """Entry point."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--hostname", required=True)
    parser.add_argument("--ipv4", required=True)
    parser.add_argument("--ipv6", default="")
    parser.add_argument("--local-ipv6", default="null", help="JSON list of local IPv6 addresses, or null to skip the ownership check")
    args = parser.parse_args()
    if args.ipv6:
        check_ipv6(args.ipv6, json.loads(args.local_ipv6))
    check_hostname(args.hostname, args.ipv4, args.ipv6)
    print("ok")


if __name__ == "__main__":
    main()
