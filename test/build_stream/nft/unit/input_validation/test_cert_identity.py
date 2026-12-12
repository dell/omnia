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

"""State of the installed API certificate (ER-BSM-006 FR-1.2, Req-SEC-I-6)."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CERT_IDENTITY_PATH = (
    Path(__file__).resolve().parents[5] / "src" / "build_stream" / "plugins"
    / "module_utils" / "build_stream_api" / "cert_identity.py"
)
CERT, KEY = "/data/build_stream/ssl/bs_cert.pem", "/data/build_stream/ssl/bs_key.pem"
DNS = ["omniacp.omnia.test", "localhost"]
IPS = ["127.0.0.1", "172.16.107.254", "fd00::150"]
FINGERPRINT = "AB:CD:EF"
PUBKEY = "-----BEGIN PUBLIC KEY-----\nMII\n-----END PUBLIC KEY-----\n"
WARN_SECONDS = 60 * 86400
USAGE_SERVER_LEAF = ("X509v3 Basic Constraints: critical\n    CA:FALSE\n"
                     "X509v3 Extended Key Usage: \n    TLS Web Server Authentication\n")


@pytest.fixture(name="cert", scope="module")
def fixture_cert():
    spec = importlib.util.spec_from_file_location("bsm_cert_identity", CERT_IDENTITY_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeOpenssl:
    """Answers openssl calls for a certificate that carries *identities*."""

    def __init__(self, identities, key_pub=PUBKEY, expiring=False, server_leaf=True, warn=False):
        self.identities = set(identities)
        self.key_pub = key_pub
        self.expiring = expiring
        self.server_leaf = server_leaf
        self.warn = warn
        self.calls = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        if "-checkhost" in argv or "-checkip" in argv:
            value = argv[-1]
            label = "Hostname" if "-checkhost" in argv else "IP address"
            verdict = "does match" if value in self.identities else "does NOT match"
            return subprocess.CompletedProcess(argv, 0, f"{label} {value} {verdict} certificate\n", "")
        if "-fingerprint" in argv:
            return subprocess.CompletedProcess(argv, 0, f"sha256 Fingerprint={FINGERPRINT}\n", "")
        if "-pubkey" in argv:
            return subprocess.CompletedProcess(argv, 0, PUBKEY, "")
        if argv[1] == "pkey":
            return subprocess.CompletedProcess(argv, 0, self.key_pub, "")
        if "-checkend" in argv:
            seconds = int(argv[argv.index("-checkend") + 1])
            if seconds == WARN_SECONDS:
                return subprocess.CompletedProcess(argv, 1 if (self.warn or self.expiring) else 0, "", "")
            return subprocess.CompletedProcess(argv, 1 if self.expiring else 0, "", "")
        if "-ext" in argv:
            usage = (USAGE_SERVER_LEAF if self.server_leaf
                     else "X509v3 Basic Constraints: critical\n    CA:TRUE\n")
            return subprocess.CompletedProcess(argv, 0, usage, "")
        raise AssertionError(f"unexpected openssl call: {argv}")


def _exists(*present):
    return lambda path: path in present


class TestCertificateState:
    """Generate only when absent; never regenerate an installed certificate."""

    def test_absent_when_neither_file_exists(self, cert):
        """GIVEN no certificate and no key THEN the run may generate one."""
        runner = FakeOpenssl([])
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists())
        assert state["state"] == cert.STATE_ABSENT and runner.calls == []
        assert state["warnings"] == []

    def test_ok_when_every_identity_is_present(self, cert):
        """GIVEN a certificate with every identity THEN it is kept unchanged."""
        runner = FakeOpenssl(DNS + IPS)
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        assert state == {"state": cert.STATE_OK, "missing": [], "reasons": [], "warnings": [], "fingerprint": FINGERPRINT}

    def test_identities_are_checked_with_openssl_checkhost_and_checkip(self, cert):
        """FR-1.2: names use -checkhost, addresses (IPv6 too) use -checkip; no SAN text search."""
        runner = FakeOpenssl(DNS + IPS)
        cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        checks = [call for call in runner.calls if "-checkhost" in call or "-checkip" in call]
        assert ["-checkhost", "omniacp.omnia.test"] == checks[0][-2:]
        assert ["-checkip", "fd00::150"] == checks[-1][-2:]
        assert not any("subjectAltName" in " ".join(call) for call in runner.calls)

    def test_missing_identity_makes_the_certificate_invalid(self, cert):
        """GIVEN a certificate without the OIM IPv6 THEN it is invalid and not regenerated."""
        runner = FakeOpenssl(DNS + IPS[:2])
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        assert state["state"] == cert.STATE_INVALID and state["missing"] == ["fd00::150"]

    @pytest.mark.parametrize("present,reason", [
        ((CERT,), "the key"), ((KEY,), "the certificate"),
    ])
    def test_one_file_alone_is_invalid(self, cert, present, reason):
        """GIVEN only one of the two files THEN the run stops instead of generating."""
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=FakeOpenssl([]),
                                       exists=_exists(*present))
        assert state["state"] == cert.STATE_INVALID and state["reasons"][0].startswith(reason)

    def test_foreign_key_and_expiry_are_reported(self, cert):
        """GIVEN a key of another certificate that also expires THEN both reasons are listed."""
        runner = FakeOpenssl(DNS + IPS, key_pub="other", expiring=True)
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        assert state["state"] == cert.STATE_INVALID
        assert state["reasons"] == ["the key does not belong to the certificate",
                                    "the certificate expires within 30 days or cannot be read"]

    def test_expiry_window_is_thirty_days(self, cert):
        """The installed certificate is flagged 30 days before expiry, the earlier renewal window."""
        runner = FakeOpenssl(DNS + IPS)
        cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        checkend = [call for call in runner.calls if "-checkend" in call][0]
        assert checkend[checkend.index("-checkend") + 1] == str(30 * 86400)

    def test_certificate_expiring_within_sixty_days_is_warned_not_stopped(self, cert):
        """GIVEN a valid certificate that expires within 60 days THEN the run warns and keeps it."""
        runner = FakeOpenssl(DNS + IPS, warn=True)
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        assert state["state"] == cert.STATE_OK
        assert state["warnings"] and "within 60 days" in state["warnings"][0]
        assert "30 days" in state["warnings"][0]

    def test_no_warning_for_a_certificate_with_time_left(self, cert):
        """GIVEN a certificate with more than 60 days left THEN no warning is raised."""
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=FakeOpenssl(DNS + IPS),
                                       exists=_exists(CERT, KEY))
        assert state["warnings"] == []

    def test_stop_at_thirty_days_takes_precedence_over_the_warning(self, cert):
        """GIVEN a certificate inside the 30-day window THEN it stops and gives no warning."""
        runner = FakeOpenssl(DNS + IPS, expiring=True, warn=True)
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        assert state["state"] == cert.STATE_INVALID and state["warnings"] == []

    def test_holders_are_the_runner_only(self, cert):
        """GIVEN the cleanup message THEN the watcher is not named as a certificate holder."""
        state = {"state": "invalid", "missing": ["203.0.113.20"], "reasons": [], "fingerprint": FINGERPRINT}
        message = cert.cleanup_message(state, CERT, KEY)
        assert "the GitLab runner" in message and "watcher" not in message
        assert cert.HOLDERS == ("the GitLab runner (CI/CD variable BSM_API_CERT, refreshed by the execute step)",)

    def test_earlier_release_ca_certificate_is_invalid(self, cert):
        """GIVEN a CA:TRUE certificate from an earlier release THEN it stops the run, not regenerated."""
        runner = FakeOpenssl(DNS + IPS, server_leaf=False)
        state = cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        assert state["state"] == cert.STATE_INVALID
        assert state["reasons"][0].startswith("the certificate is not a TLS server leaf")

    def test_key_is_compared_through_its_public_key_only(self, cert):
        """Req-SEC-I-6: the private key is read only through 'openssl pkey -pubout'."""
        runner = FakeOpenssl(DNS + IPS)
        cert.certificate_state(CERT, KEY, DNS, IPS, runner=runner, exists=_exists(CERT, KEY))
        key_calls = [call for call in runner.calls if KEY in call]
        assert key_calls == [["openssl", "pkey", "-pubout", "-in", KEY]]


class TestCleanupMessage:
    """The stop message for an installed certificate the run will not regenerate."""

    def test_message_lists_identities_fingerprint_and_cleanup(self, cert):
        """GIVEN a missing identity THEN the message names it, the fingerprint and the cleanup."""
        state = {"state": "invalid", "missing": ["203.0.113.20"], "reasons": [],
                 "fingerprint": FINGERPRINT}
        message = cert.cleanup_message(state, CERT, KEY)
        assert "lacks the required identities: 203.0.113.20" in message
        assert f"Current SHA-256 fingerprint: {FINGERPRINT}" in message
        assert f"remove {CERT} and {KEY} on the OIM and rerun Build Stream" in message
        assert "BSM_API_CERT" in message
        assert "Nothing was changed and no hostname URL was written" in message

    def test_message_never_contains_key_material(self, cert):
        """Req-SEC-I-6: only paths and the public fingerprint are printed."""
        state = {"state": "invalid", "missing": [], "reasons": ["the key does not belong to the certificate"],
                 "fingerprint": ""}
        message = cert.cleanup_message(state, CERT, KEY)
        assert "PRIVATE KEY" not in message and "BEGIN" not in message
