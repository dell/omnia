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

"""TLS trust for a PowerScale S3 boot store (image build and PXE boot).

PowerScale is an external system: it keeps its own PKI and Omnia never signs a
PowerScale certificate. The operator supplies the PowerScale issuing CA
(``s3_configurations.ca_cert_path``). The same CA is trusted by every client of
the boot store, so it has to satisfy the strictest one, iPXE:

* iPXE embeds trust anchors at build time (``IPXE_TRUST_CA``) and upstream
  accepts CA certificates only (``basicConstraints CA:TRUE``, one per file).
  A pinned server certificate therefore cannot be used; the file must hold CA
  certificates only.
* iPXE v2.0.0 speaks TLS 1.2 at most, with RSA or ECDSA keys, (EC)DHE or RSA
  key exchange and AES-CBC/GCM. It does not implement RSA-PSS or EdDSA
  signatures. A server that only offers TLS 1.3, or a chain signed with an
  unsupported algorithm, verifies on the OIM but fails on every booting node.
  ``verify_powerscale`` checks this up front, from the OIM, before a node boots.

This file is kept byte-identical in image_build_manager and orchestrator
(test_powerscale_tls_copies_are_identical). It depends on ``tls_trust`` (also
identical to the discovery copy), the standard library and the openssl CLI.
"""

import hashlib
import ipaddress
import re
import socket
import ssl
import subprocess
import time
from urllib.parse import urlsplit

try:
    from ansible.module_utils.tls_trust import (
        KIND_CA, TlsTrustError, build_ssl_context, load_trust_material, verify_server)
except ImportError:  # direct import outside Ansible (unit tests)
    from tls_trust import (  # type: ignore  # pylint: disable=import-error
        KIND_CA, TlsTrustError, build_ssl_context, load_trust_material, verify_server)

ENTITY = "PowerScale S3"

# TLS 1.2 suites implemented by iPXE v2.0.0 (src/config/crypto.h defaults),
# strongest first. Used only to prove the server can negotiate with iPXE.
IPXE_TLS12_CIPHERS = ":".join([
    "ECDHE-ECDSA-AES256-GCM-SHA384", "ECDHE-ECDSA-AES128-GCM-SHA256",
    "ECDHE-RSA-AES256-GCM-SHA384", "ECDHE-RSA-AES128-GCM-SHA256",
    "ECDHE-ECDSA-AES256-SHA384", "ECDHE-ECDSA-AES128-SHA256",
    "ECDHE-RSA-AES256-SHA384", "ECDHE-RSA-AES128-SHA256",
    "DHE-RSA-AES256-GCM-SHA384", "DHE-RSA-AES128-GCM-SHA256",
    "DHE-RSA-AES256-SHA256", "DHE-RSA-AES128-SHA256",
    "AES256-GCM-SHA384", "AES128-GCM-SHA256", "AES256-SHA256", "AES128-SHA256",
    "ECDHE-ECDSA-AES256-SHA", "ECDHE-ECDSA-AES128-SHA",
    "ECDHE-RSA-AES256-SHA", "ECDHE-RSA-AES128-SHA",
    "DHE-RSA-AES256-SHA", "DHE-RSA-AES128-SHA", "AES256-SHA", "AES128-SHA",
])

# Signature algorithms iPXE v2.0.0 can verify (RSA PKCS#1 v1.5 and ECDSA with
# SHA-1/SHA-2), as printed by "openssl x509 -text".
_IPXE_SIGNATURES = re.compile(
    r"^(sha(1|224|256|384|512)WithRSAEncryption|ecdsa-with-SHA(1|224|256|384|512))$")
# Public keys iPXE can use: RSA and ECDSA on P-256 / P-384.
_IPXE_EC_CURVES = ("prime256v1", "secp384r1", "P-256", "P-384")
# Warn when the CA expires within this many seconds (30 days).
CA_EXPIRY_WARNING_SECONDS = 30 * 24 * 3600


def parse_endpoint(url):
    """Return (host, port) of an https:// PowerScale endpoint; reject anything else."""
    if not isinstance(url, str) or not url.strip():
        raise TlsTrustError(f"{ENTITY}: s3_configurations.endpoint_url is empty.")
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        raise TlsTrustError(
            f"{ENTITY}: endpoint_url {url} must use https://. Plain HTTP is not supported: "
            "nodes download kernel, initramfs and rootfs from this endpoint and must verify it.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise TlsTrustError(
            f"{ENTITY}: endpoint_url {url} must not contain credentials, a query or a fragment.")
    if parts.path not in ("", "/"):
        raise TlsTrustError(
            f"{ENTITY}: endpoint_url {url} must not contain a path; give only https://<host>[:<port>].")
    if not parts.hostname:
        raise TlsTrustError(f"{ENTITY}: endpoint_url {url} has no host.")
    try:
        port = parts.port or 443
    except ValueError as exc:
        raise TlsTrustError(f"{ENTITY}: endpoint_url {url} has an invalid port.") from exc
    return parts.hostname, port


def is_ip_address(host):
    """True when host is an IPv4/IPv6 literal (matched against an IP SAN)."""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def load_powerscale_ca(path, now=None):
    """Load the operator file and require CA certificates only (usable by iPXE)."""
    material = load_trust_material(path, ENTITY, now=now)
    if material.kind != KIND_CA:
        raise TlsTrustError(
            f"{ENTITY}: {path} holds a server (leaf) certificate, but a CA certificate is "
            "required. Booting nodes fetch kernel, initramfs and rootfs from PowerScale, and "
            "iPXE can only trust CA certificates (basicConstraints CA:TRUE). Provide the CA "
            "that issued the PowerScale HTTPS certificate. If PowerScale uses a self-signed "
            "certificate, replace it with one issued by your CA, or with a self-signed "
            "certificate that has basicConstraints CA:TRUE and a subjectAltName for the "
            "endpoint host.")
    return material


def split_pem(material):
    """One PEM text per certificate (iPXE takes one certificate per trust file)."""
    return [pem.strip() + "\n" for pem in material.certs_pem]


def fingerprints(material):
    """SHA-256 fingerprints (lowercase hex of the DER) of each CA certificate."""
    return [hashlib.sha256(der).hexdigest() for der in material.certs_der]


def bundle_sha256(material):
    """SHA-256 of the normalized bundle text Omnia installs (stable identity of the trust set)."""
    return hashlib.sha256(material.cadata.encode("ascii")).hexdigest()


def describe_certificate(der):
    """Signature algorithm, key type, key size/curve, subject and notAfter of a DER certificate."""
    try:
        done = subprocess.run(
            ["openssl", "x509", "-inform", "DER", "-noout", "-text", "-nameopt", "RFC2253"],
            input=der, capture_output=True, check=False, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TlsTrustError(f"{ENTITY}: unable to inspect a certificate with openssl "
                            f"({type(exc).__name__}).") from exc
    if done.returncode != 0:
        raise TlsTrustError(f"{ENTITY}: a certificate presented by the server could not be parsed.")
    text = done.stdout.decode("utf-8", "replace")

    def first(pattern):
        match = re.search(pattern, text, re.MULTILINE)
        return match.group(1).strip() if match else ""

    curve = first(r"(?:NIST CURVE|ASN1 OID):\s*(\S+)")
    return {
        "signature": first(r"Signature Algorithm:\s*(\S+)"),
        "key_type": first(r"Public Key Algorithm:\s*(\S+)"),
        "key_bits": int(first(r"Public-Key:\s*\((\d+) bit\)") or 0),
        "curve": curve,
        "subject": first(r"Subject:\s*(.+)$"),
        "not_after": first(r"Not After\s*:\s*(.+)$"),
    }


def ipxe_problems(info, role):
    """Reasons why iPXE v2.0.0 could not use this certificate (empty list when usable)."""
    problems = []
    if role == "server" and not _IPXE_SIGNATURES.match(info["signature"]):
        problems.append(f"the server certificate is signed with {info['signature'] or 'an unknown algorithm'}; "
                        "iPXE verifies only RSA PKCS#1 v1.5 or ECDSA signatures with SHA-1/SHA-2 "
                        "(not RSA-PSS or EdDSA)")
    key = info["key_type"]
    if key == "id-ecPublicKey":
        if info["curve"] not in _IPXE_EC_CURVES:
            problems.append(f"the {role} key uses curve {info['curve'] or 'unknown'}; iPXE supports P-256 and P-384")
    elif key not in ("rsaEncryption",):
        problems.append(f"the {role} key type {key or 'unknown'} is not supported by iPXE (RSA or ECDSA only)")
    return problems


def probe_ipxe_profile(host, port, material, timeout=15):
    """Handshake as iPXE would (TLS 1.2 only, iPXE suites); return (cipher, server DER)."""
    context = build_ssl_context(material)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.set_ciphers(IPXE_TLS12_CIPHERS)
    except ssl.SSLError as exc:
        raise TlsTrustError(f"{ENTITY}: the OIM OpenSSL cannot offer the iPXE cipher suites ({exc}).") from exc
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                return tls.cipher()[0], tls.getpeercert(binary_form=True)
    except ssl.SSLCertVerificationError as exc:
        raise TlsTrustError(f"{ENTITY}: certificate verification of {host}:{port} failed over TLS 1.2 "
                            f"({exc.verify_message}).") from exc
    except ssl.SSLError as exc:
        raise TlsTrustError(
            f"{ENTITY}: {host}:{port} does not negotiate TLS 1.2 with any cipher suite that iPXE "
            f"implements ({exc.reason or type(exc).__name__}). Booting nodes could not download "
            "kernel and initramfs. Enable TLS 1.2 with an ECDHE-RSA/ECDHE-ECDSA AES-GCM suite on "
            "the PowerScale S3 HTTPS service.") from exc
    except OSError as exc:
        raise TlsTrustError(f"{ENTITY}: could not connect to {host}:{port} ({type(exc).__name__}).") from exc


def verify_powerscale(endpoint_url, ca_path, timeout=15, now=None):
    """Validate the CA file and verify the PowerScale endpoint for the OIM and for iPXE.

    Raises TlsTrustError on any failure; never falls back to an unverified connection.
    Returns a dict that describes the verified trust and endpoint.
    """
    host, port = parse_endpoint(endpoint_url)
    material = load_powerscale_ca(ca_path, now=now)
    warnings = [f"{ENTITY}: skipped CA certificate in {ca_path}: {reason}" for reason in material.skipped]

    # 1. Full verification (TLS >= 1.2, chain, dates, hostname or IP SAN).
    verify_server(host, material, ENTITY, port=port, timeout=timeout)
    # 2. The same verification restricted to what iPXE can negotiate.
    cipher, server_der = probe_ipxe_profile(host, port, material, timeout=timeout)

    problems = ipxe_problems(describe_certificate(server_der), "server")
    current = time.time() if now is None else now
    for der in material.certs_der:
        info = describe_certificate(der)
        problems += [f"{p} (CA {info['subject']})" for p in ipxe_problems(info, "CA")]
        if info["not_after"] and ssl.cert_time_to_seconds(info["not_after"]) - current < CA_EXPIRY_WARNING_SECONDS:
            warnings.append(f"{ENTITY}: CA {info['subject']} expires on {info['not_after']}. Nodes "
                            "stop booting from PowerScale when it expires; renew it and re-run the "
                            "image build and the orchestrator deployment.")
    if problems:
        raise TlsTrustError(f"{ENTITY}: {host}:{port} verifies on the OIM but booting nodes could "
                            "not verify it with iPXE: " + "; ".join(problems) + ".")

    if not is_ip_address(host):
        warnings.append(
            f"{ENTITY}: endpoint host {host} is a name. Booting nodes must resolve it through the "
            "DNS server handed out by DHCP (iPXE and dracut), otherwise use an IP address that is "
            "listed in the PowerScale certificate subjectAltName.")

    return {
        "host": host,
        "port": port,
        "host_is_ip": is_ip_address(host),
        "ca_pem": material.cadata,
        "ca_pems": split_pem(material),
        "ca_sha256": bundle_sha256(material),
        "ca_fingerprints": fingerprints(material),
        "ca_count": len(material.certs_der),
        "server_sha256": hashlib.sha256(server_der).hexdigest(),
        "ipxe_cipher": cipher,
        "warnings": warnings,
    }
