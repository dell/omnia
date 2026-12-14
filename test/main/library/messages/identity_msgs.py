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

"""Log and assertion messages for the OIM identity setup FVT."""

from typing import Dict

IDENTITY_LOG_MSGS: Dict[str, str] = {
    "address_verified": "Admin IPv6 {address} validated and shown as verified ({form})",
    "foreign_interface": "Address on another interface rejected naming interface {interface}",
    "class_rejected": "{address} rejected: only global unicast and unique-local are accepted",
    "malformed": "Malformed IPv6 value rejected naming the variable and the value",
    "name_derived": "Canonical OIM name {name} derived and shown in the setup summary",
    "invalid_domain": "Invalid domain label rejected as not a valid DNS name",
    "hostname_mismatch": "Hostname mismatch blocked setup with the existing error",
    "identity_received": "{tool} run receives name {name}, IPv4 {ipv4} and IPv6 {ipv6}",
    "no_credentials": "The identity contract carries no credential variables",
    "edited_env": "omnia-cli stopped with the setup validation error after the edit",
    "managed_written": "Managed entries resolve {name} over IPv4 and IPv6; rerun adds none",
    "matching_kept": "Matching operator line ({line}) kept; only the missing family added",
    "conflict": "Conflicting operator entry stopped setup; /etc/hosts unchanged",
    "ipv6_removed": "IPv6 removed: only the IPv4 managed entry remains",
    "disagreeing": "Two disagreeing operator entries both named; /etc/hosts unchanged",
    "errors_together": "Both errors reported with the count ({count})",
    "pages": "Customer pages document the contract and every setup error",
    "flag_only": "Flag-only network prompted, named the missing subnet and was repaired",
    "skipped": "Skipped: {reason}",
}

IDENTITY_ASSERT_MSGS: Dict[str, str] = {
    "setup_failed": "Setup exited {rc} but must succeed. Output tail: {tail}",
    "setup_succeeded": "Setup exited 0 but must fail. Output tail: {tail}",
    "text_missing": "Expected text not in the output: {text!r}. Output tail: {tail}",
    "text_present": "Unexpected text in the output: {text!r}",
    "hosts_changed": "/etc/hosts changed ({before} -> {after}) but must not",
    "identity": "{tool} identity expected {expected}, observed {observed}",
    "credentials": "Credential-like variables exported by the identity contract: {names}",
    "managed": "Managed hosts lines expected {expected}, observed {observed}",
    "resolution": "{name} resolves over IPv{family} to {observed}, expected {expected}",
    "kept_line": "Operator line {line!r} was not kept in /etc/hosts",
    "page_missing": "Page {page} lacks {text!r}",
    "cli_succeeded": "omnia-cli exited 0 but must stop on the invalid environment: {tail}",
    "count": "Setup reported {count} error(s) but at least 2 are expected",
}
