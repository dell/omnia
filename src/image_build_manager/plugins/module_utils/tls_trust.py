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

"""Common TLS trust verification for external HTTPS entities (OME, OMRS, ...).

The operator gives the absolute path of one PEM file on the OIM. It holds either

* a trusted CA certificate (or a bundle of CA certificates): the server
  certificate chain, validity dates and IP/hostname SAN are verified against it.
  Expired or not-yet-valid CA members of a bundle are skipped (the load fails only
  when no valid CA remains); the CA file must hold a root or a self-contained
  trust anchor, because intermediate-only files are not accepted (pin the leaf
  instead), and a certificate without basicConstraints is treated as a leaf; or
* the pinned leaf (server) certificate: the server must present exactly this
  certificate, and its validity dates, IP/hostname SAN and server-auth usage are
  verified too. The issuing CA is not needed.

The kind is detected from the file. Verification is never disabled and never
falls back to an insecure connection. ``verify_server`` runs a handshake before
any credential or API request is sent.

Only the standard library and the ``openssl`` CLI are used, so the helper works
with any Python the playbook runs on.
"""

import hashlib
import os
import re
import socket
import ssl
import stat
import subprocess
import time

KIND_CA = "ca"
KIND_LEAF = "leaf"

_PEM_RE = re.compile(
    r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", re.DOTALL)

# OpenSSL X509_V_ERR_* codes mapped by verify_server().
_EXPIRED = 10
_NOT_YET_VALID = 9
_ISSUER_PROBLEMS = {2, 18, 19, 20, 21}
_HOSTNAME_MISMATCH = 62
_IP_MISMATCH = 64


class TlsTrustError(Exception):
    """A certificate input or server verification failure, with an operator message."""


class TrustMaterial:
    """The parsed operator certificate input."""

    def __init__(self, path, kind, certs_der, certs_pem):
        self.path = path
        self.kind = kind
        self.certs_der = certs_der
        self.certs_pem = certs_pem
        self.skipped = []

    @property
    def cadata(self):
        """The inspected PEM text; every context is built from it, never from the path again."""
        return "\n".join(self.certs_pem) + "\n"

    @property
    def leaf_der(self):
        return self.certs_der[0] if self.kind == KIND_LEAF else None

    @property
    def leaf_sha256(self):
        return hashlib.sha256(self.leaf_der).hexdigest() if self.leaf_der else None

    @property
    def description(self):
        return "pinned leaf certificate" if self.kind == KIND_LEAF else "trusted CA certificate"


def _openssl_inspect(pem, entity, path):
    """Return (is_ca, server_auth_ok, not_before, not_after) for one PEM certificate."""
    try:
        done = subprocess.run(
            ["openssl", "x509", "-noout", "-startdate", "-enddate",
             "-ext", "basicConstraints,extendedKeyUsage"],
            input=pem, capture_output=True, text=True, check=False, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TlsTrustError(
            f"{entity}: unable to inspect the certificate in {path} "
            f"(the openssl command is required on the OIM): {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise TlsTrustError(
            f"{entity}: invalid certificate format in {path}: the PEM block is not a "
            "valid X.509 certificate.")
    out = done.stdout
    is_ca = bool(re.search(r"CA:TRUE", out))
    has_eku = "Extended Key Usage" in out
    server_auth = (not has_eku) or ("TLS Web Server Authentication" in out)
    dates = {}
    for key in ("notBefore", "notAfter"):
        match = re.search(rf"{key}=(.+)", out)
        if not match:
            raise TlsTrustError(f"{entity}: could not read the validity dates of the certificate in {path}.")
        dates[key] = ssl.cert_time_to_seconds(match.group(1).strip())
    return is_ca, server_auth, dates["notBefore"], dates["notAfter"]


def load_trust_material(path, entity, now=None):
    """Read and classify the certificate file; raise TlsTrustError when unusable."""
    if not isinstance(path, str) or not path.strip():
        raise TlsTrustError(
            f"{entity}: a certificate path is required for TLS verification. Set the "
            "absolute path of a CA certificate or the pinned server certificate.")
    path = path.strip()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            mode = os.fstat(handle.fileno()).st_mode
            if mode & (stat.S_IWGRP | stat.S_IWOTH):
                raise TlsTrustError(
                    f"{entity}: the certificate file {path} is writable by group or others "
                    "(mode {:04o}). A trust file must not be writable by unprivileged users; "
                    "run chmod go-w on it.".format(stat.S_IMODE(mode)))
            text = handle.read()
    except FileNotFoundError as exc:
        raise TlsTrustError(f"{entity}: certificate file not found at {path}.") from exc
    except PermissionError as exc:
        raise TlsTrustError(f"{entity}: certificate file {path} is not readable.") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise TlsTrustError(
            f"{entity}: invalid certificate format in {path}: the file is not a PEM text file.") from exc

    blocks = _PEM_RE.findall(text)
    if not blocks:
        raise TlsTrustError(
            f"{entity}: invalid certificate format in {path}: no PEM certificate "
            "(BEGIN CERTIFICATE block) found.")

    now = time.time() if now is None else now
    entries = []
    for pem in blocks:
        try:
            der = ssl.PEM_cert_to_DER_cert(pem)
        except ValueError as exc:
            raise TlsTrustError(f"{entity}: invalid certificate format in {path}.") from exc
        is_ca, server_auth, not_before, not_after = _openssl_inspect(pem + "\n", entity, path)
        entries.append((der, pem, is_ca, server_auth, not_before, not_after))

    ca_count = sum(1 for e in entries if e[2])
    leaf_count = len(entries) - ca_count
    if leaf_count == 0:
        kind = KIND_CA
    elif ca_count == 0 and leaf_count == 1:
        kind = KIND_LEAF
    elif ca_count == 0:
        raise TlsTrustError(
            f"{entity}: unsupported certificate bundle in {path}: it holds {leaf_count} "
            "server certificates and no CA. Provide one server certificate to pin, or a CA certificate.")
    else:
        raise TlsTrustError(
            f"{entity}: ambiguous certificate bundle in {path}: it mixes CA and server "
            "certificates. Provide either the CA certificate(s) or only the server certificate to pin.")

    def _stamp(value):
        return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(value)) + " UTC"

    if kind == KIND_LEAF:
        der, pem, _, server_auth, not_before, not_after = entries[0]
        if now < not_before:
            raise TlsTrustError(
                f"{entity}: the certificate in {path} is not yet valid (valid from {_stamp(not_before)}).")
        if now > not_after:
            raise TlsTrustError(
                f"{entity}: the certificate in {path} has expired (expired {_stamp(not_after)}).")
        if not server_auth:
            raise TlsTrustError(
                f"{entity}: the leaf certificate in {path} is not valid for TLS server "
                "authentication (extendedKeyUsage lacks serverAuth).")
        return TrustMaterial(path, kind, [der], [pem])

    usable, skipped = [], []
    for der, pem, _, _, not_before, not_after in entries:
        if now < not_before:
            skipped.append(f"not yet valid (valid from {_stamp(not_before)})")
        elif now > not_after:
            skipped.append(f"expired {_stamp(not_after)}")
        else:
            usable.append((der, pem))
    if not usable:
        problem = "has expired" if all(r.startswith("expired") for r in skipped) else "is not yet valid"
        raise TlsTrustError(
            f"{entity}: no usable CA certificate in {path}: every CA certificate in the file "
            f"{problem} ({'; '.join(skipped)}).")
    material = TrustMaterial(path, kind, [c[0] for c in usable], [c[1] for c in usable])
    material.skipped = skipped
    return material


def build_ssl_context(material, check_hostname=True):
    """SSL context that verifies the chain and dates against the material.

    The IP/hostname SAN is matched by the context itself (check_hostname=True) or,
    for urllib3 connections, by urllib3 right after the handshake (check_hostname=False).
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = check_hostname
    context.load_verify_locations(cadata=material.cadata)
    if material.kind == KIND_LEAF:
        partial = getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", None)
        if partial is None:
            raise TlsTrustError(
                "Pinned leaf certificates need Python 3.10 or newer with OpenSSL 1.1.0 or newer.")
        context.verify_flags |= partial
    return context


def _failure_message(exc, material, entity, host):
    code = getattr(exc, "verify_code", None)
    reason = getattr(exc, "verify_message", "") or str(exc)
    leaf = material.kind == KIND_LEAF
    if code == _EXPIRED:
        return f"{entity}: the certificate presented by {host} has expired."
    if code == _NOT_YET_VALID:
        return f"{entity}: the certificate presented by {host} is not yet valid."
    if code == _IP_MISMATCH:
        return (f"{entity}: IP SAN mismatch: the certificate presented by {host} does not "
                f"list {host} in its subjectAltName.")
    if code == _HOSTNAME_MISMATCH:
        return (f"{entity}: hostname mismatch: the certificate presented by {host} is not "
                f"valid for {host}.")
    if code in _ISSUER_PROBLEMS:
        if leaf:
            return (f"{entity}: incorrect pinned leaf certificate: the certificate presented by "
                    f"{host} does not match {material.path}. The server certificate may have been "
                    "replaced; provide the current server certificate.")
        return (f"{entity}: incorrect Root CA certificate or invalid certificate chain: the "
                f"certificate presented by {host} is not trusted by {material.path} ({reason}).")
    return f"{entity}: TLS certificate verification of {host} failed ({reason})."


def verify_server(host, material, entity, port=443, timeout=15):
    """Handshake with host and verify its certificate before any credentials are sent.

    Raises TlsTrustError with a clear reason when verification fails.
    """
    context = build_ssl_context(material)
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                presented = tls.getpeercert(binary_form=True)
    except ssl.SSLCertVerificationError as exc:
        raise TlsTrustError(_failure_message(exc, material, entity, host)) from exc
    except ssl.SSLError as exc:
        raise TlsTrustError(
            f"{entity}: TLS handshake with {host}:{port} failed ({exc.reason or type(exc).__name__}).") from exc
    except (OSError, socket.timeout) as exc:
        raise TlsTrustError(
            f"{entity}: could not connect to {host}:{port} to verify its certificate "
            f"({type(exc).__name__}).") from exc
    if material.kind == KIND_LEAF and presented != material.leaf_der:
        raise TlsTrustError(
            f"{entity}: incorrect pinned leaf certificate: the certificate presented by {host} "
            f"does not exactly match {material.path} (SHA-256 {hashlib.sha256(presented).hexdigest()} "
            f"instead of {material.leaf_sha256}). The server certificate may have been replaced.")
    return material.kind


def make_adapter(material):
    """requests HTTPAdapter that applies the same trust context to every connection."""
    from requests.adapters import HTTPAdapter  # pylint: disable=import-outside-toplevel

    context = build_ssl_context(material, check_hostname=False)

    class _PinnedAdapter(HTTPAdapter):
        def cert_verify(self, conn, url, verify, cert):
            # Trust comes only from the in-memory context: never from a file path
            # (re-read, so replaceable) nor from the requests/certifi defaults.
            conn.cert_reqs = "CERT_REQUIRED"
            conn.ca_certs = None
            conn.ca_cert_dir = None
            conn.cert_file = None
            conn.key_file = None

        def init_poolmanager(self, *args, **kwargs):
            kwargs["ssl_context"] = context
            super().init_poolmanager(*args, **kwargs)

        def proxy_manager_for(self, *args, **kwargs):
            kwargs["ssl_context"] = context
            return super().proxy_manager_for(*args, **kwargs)

    return _PinnedAdapter()
