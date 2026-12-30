#!/usr/bin/env python3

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

"""Verify that served iPXE binaries trust the current Omnia cluster root CA.

Every binary of the served set is checked by format:

* ``.efi``: not compressed. The SHA-256 fingerprint of the root CA must be
  embedded and the built-in ``ca.ipxe.org`` cross-certificate source must be gone.
* Extra trust anchors (``--extra-fp``, the PowerScale boot store CA when
  PowerScale serves kernel and initramfs) must be embedded in every TLS-capable
  image as well, so a release built before the boot store CA was configured
  (or with another CA) is rejected.
* ``.kpxe`` (BIOS): the payload is compressed with raw LZMA (lc=2, lp=0, pb=0,
  see iPXE ``util/zbin.c``). It is decompressed and the fingerprint searched
  there. The policy is strict: every BIOS image must embed the current root.
  The only exception is the explicitly named ``undionly.kpxe`` (NON_TLS_BIOS),
  which the upstream build links without a TLS stack. It is accepted without
  the root only when it is positively identified as that image (its payload
  carries the ``undionly`` driver name, which the TLS-capable image does not)
  AND shows no TLS indicator at all (TLS_MARKERS).
  A stale, stock or wrong-root BIOS image therefore fails whether or not it
  contains any particular marker string.

Exit status is non-zero when any file fails, so a stale or wrong-root binary
can never be served.
"""

import argparse
import lzma
import sys
from pathlib import Path

LZMA_FILTERS = [{"id": lzma.FILTER_LZMA1, "lc": 2, "lp": 0, "pb": 0, "dict_size": 1 << 26}]
KPXE_SCAN_LIMIT = 1 << 16
KPXE_MIN_PAYLOAD = 4096
KPXE_MAX_INPUT = 1 << 21
KPXE_MAX_OUTPUT = 1 << 24
# Upstream BIOS images that are built without a TLS stack and therefore cannot
# trust any certificate, with the string that positively identifies each one.
# Everything else must embed the current root.
NON_TLS_BIOS = {"undionly.kpxe": b"undionly"}
# Strings present in any iPXE image that links the TLS/X.509 stack (setting names,
# crypto algorithm names, PEM markers). Several independent indicators are used so
# that disabling one feature (for example cross-certificates) cannot hide a TLS stack.
TLS_MARKERS = (b"crosscert", b"tls", b"rsa", b"aes", b"sha256", b"certificate", b"Certificate")
CROSS_CERT_HOST = b"ca.ipxe.org"


def kpxe_payloads(data):
    """Yield every raw-LZMA payload that decodes cleanly near the image start."""
    for offset in range(min(len(data), KPXE_SCAN_LIMIT)):
        if data[offset] != 0:
            continue
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=LZMA_FILTERS)
        try:
            out = decoder.decompress(data[offset:offset + KPXE_MAX_INPUT], max_length=KPXE_MAX_OUTPUT)
        except lzma.LZMAError:
            continue
        if decoder.eof and len(out) >= KPXE_MIN_PAYLOAD:
            yield out


def _missing_extra(blobs, extra):
    """Error naming the extra trust anchors absent from every blob, or None."""
    missing = [fp.hex()[:16] for fp in extra if not any(fp in blob for blob in blobs)]
    if missing:
        return "boot store CA fingerprint(s) not embedded: " + ", ".join(missing)
    return None


def check_efi(data, fingerprint, extra=()):
    """Return an error string, or None when the EFI binary is trusted."""
    if fingerprint not in data:
        return "cluster root CA fingerprint is not embedded"
    if CROSS_CERT_HOST in data:
        return "cross-signed certificate source (ca.ipxe.org) is still enabled"
    return _missing_extra([data], extra)


def check_kpxe(data, fingerprint, name="", extra=()):
    """Return an error string, or None when the BIOS binary is trusted."""
    payloads = list(kpxe_payloads(data))
    if not payloads:
        return "payload cannot be decompressed, so its trust anchor cannot be verified"
    if any(fingerprint in payload for payload in payloads):
        return _missing_extra(payloads, extra)
    if name not in NON_TLS_BIOS:
        return "the current cluster root CA is not embedded"
    if not any(NON_TLS_BIOS[name] in payload for payload in payloads):
        return "is not the expected no-TLS image and lacks the current root"
    if any(marker in payload for payload in payloads for marker in TLS_MARKERS):
        return "is expected to have no TLS stack but shows TLS indicators and lacks the current root"
    return None


def verify(directory, names, fingerprint, extra=()):
    """Check every named file; return a list of (name, error or None)."""
    results = []
    for name in names:
        path = Path(directory) / name
        if not path.is_file() or path.stat().st_size == 0:
            results.append((name, "file is missing or empty"))
            continue
        data = path.read_bytes()
        if name.endswith(".efi"):
            results.append((name, check_efi(data, fingerprint, extra)))
        elif name.endswith((".kpxe", ".pxe")):
            results.append((name, check_kpxe(data, fingerprint, name, extra)))
        else:
            results.append((name, f"unsupported binary type: {name}"))
    return results


def main():
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root-fp", required=True, help="lowercase hex SHA-256 of the root CA")
    parser.add_argument("--extra-fp", action="append", default=[],
                        help="lowercase hex SHA-256 of an additional required trust anchor (repeatable)")
    parser.add_argument("--dir", required=True, help="directory holding the binaries")
    parser.add_argument("files", nargs="+")
    args = parser.parse_args()
    try:
        fingerprint = bytes.fromhex(args.root_fp)
        extra = [bytes.fromhex(value) for value in args.extra_fp]
    except ValueError:
        print("invalid --root-fp or --extra-fp", file=sys.stderr)
        return 2
    failed = False
    for name, error in verify(args.dir, args.files, fingerprint, extra):
        print(f"{name}: {'OK' if error is None else 'FAIL - ' + error}")
        failed = failed or error is not None
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
