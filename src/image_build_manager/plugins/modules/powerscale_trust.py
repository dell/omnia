#!/usr/bin/python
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

"""Validate the PowerScale CA and verify the PowerScale S3 endpoint before use."""

DOCUMENTATION = r"""
---
module: powerscale_trust
short_description: Verify a PowerScale S3 HTTPS endpoint against the operator CA
description:
  - Loads the operator CA file (CA certificates only, not group or world
    writable, expired members skipped), verifies the endpoint chain, dates and
    hostname or IP SAN with TLS 1.2 or newer, then verifies it again restricted
    to TLS 1.2 and the cipher suites iPXE v2.0.0 implements, and checks that the
    server and CA keys and signatures are usable by iPXE.
  - Never sends credentials and never falls back to an unverified connection.
  - Read-only; reports changed=false.
options:
  endpoint_url:
    description: PowerScale S3 endpoint, C(https://<host>[:<port>]).
    type: str
    required: true
  ca_cert_path:
    description: Absolute path on the OIM of the PEM file with the PowerScale issuing CA.
    type: str
    required: true
  timeout:
    description: Connection timeout in seconds.
    type: int
    default: 15
"""

EXAMPLES = r"""
- name: Verify the PowerScale S3 endpoint against the operator CA
  powerscale_trust:
    endpoint_url: "https://powerscale.example.com:9021"
    ca_cert_path: /root/pscerts/powerscale-ca.pem
  register: powerscale_trust_result

- name: Verify with a longer connection timeout
  powerscale_trust:
    endpoint_url: "https://192.0.2.10:9021"
    ca_cert_path: /root/pscerts/powerscale-ca.pem
    timeout: 30

- name: Show the identity of the verified trust set
  ansible.builtin.debug:
    msg: "CA sha256 {{ powerscale_trust_result.ca_sha256 }}"
"""

RETURN = r"""
host: {description: Endpoint host., type: str, returned: success}
port: {description: Endpoint port., type: int, returned: success}
host_is_ip: {description: Whether the host is an IP literal., type: bool, returned: success}
ca_pem: {description: Normalized PEM bundle that was inspected and verified (public)., type: str, returned: success}
ca_pems: {description: One PEM per CA certificate., type: list, elements: str, returned: success}
ca_sha256: {description: SHA-256 of ca_pem; identity of the trust set., type: str, returned: success}
ca_fingerprints: {description: SHA-256 DER fingerprint of every CA certificate., type: list, elements: str, returned: success}
server_sha256: {description: SHA-256 DER fingerprint of the presented server certificate., type: str, returned: success}
ipxe_cipher: {description: Cipher suite negotiated in the iPXE profile probe., type: str, returned: success}
findings: {description: Non-fatal findings (also emitted as warnings)., type: list, elements: str, returned: success}
"""

from ansible.module_utils.basic import AnsibleModule

try:
    from ansible.module_utils.powerscale_tls import verify_powerscale
    from ansible.module_utils.tls_trust import TlsTrustError
except ImportError:  # direct import outside Ansible (unit tests)
    from powerscale_tls import verify_powerscale  # type: ignore  # pylint: disable=import-error
    from tls_trust import TlsTrustError  # type: ignore  # pylint: disable=import-error


def main():
    """Module entry point."""
    module = AnsibleModule(
        argument_spec={
            "endpoint_url": {"type": "str", "required": True},
            "ca_cert_path": {"type": "str", "required": True},
            "timeout": {"type": "int", "default": 15},
        },
        supports_check_mode=True,
    )
    try:
        result = verify_powerscale(module.params["endpoint_url"], module.params["ca_cert_path"],
                                   timeout=module.params["timeout"])
    except TlsTrustError as exc:
        module.fail_json(msg=str(exc))
    result["findings"] = result.pop("warnings")
    for finding in result["findings"]:
        module.warn(finding)
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()
