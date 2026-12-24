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
"""
One rule for the Build Stream host fields (ER-BSM-006 FR-2.1, FR-7.1, FR-7.2).

``gitlab_host`` and ``build_stream_host`` accept a DNS hostname (RFC 1123), an
IPv4 address or an IPv6 address (global unicast or unique-local, unbracketed).
The L2 validator, the playbook checks (``validate_host_value``), the API plan
(``build_stream_api_plan``) and the cadence scheduler use these functions, so
they accept and reject the same values with the same message.

Hosted GitLab narrows that rule: ``gitlab_mode: hosted`` refuses an IPv6
literal, because GitLab Omnibus cannot serve one (``hosted_host_error``).

The module also holds a separate rule for ``gitlab_external_url`` (FR-5.1).
That field is the HTTPS URL of an external GitLab application, not a host
value: ``external_url_error`` checks the scheme, the host part (a hostname,
an IPv4 address or a bracketed IPv6 address), the port and the path, and is
used only in ``gitlab_mode: external``. It shares only the address checks of
its host part with the host rule; ``gitlab_host`` is never checked as a URL
and ``gitlab_external_url`` is never checked as a host.

The module also holds the hosted GitLab identity plan (FR-3.1: IP entry for
a literal, DNS entry for a hostname, OIM identities only when GitLab runs on
the OIM).

The module uses the standard library only: the cadence scheduler loads it by
file path outside Ansible.
"""

import ipaddress
import re
import socket
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

KIND_HOSTNAME = "hostname"
KIND_IPV4 = "ipv4"
KIND_IPV6 = "ipv6"

REMOVED_HOST_FIELD = "build_stream_host_ip"
HOST_FIELD = "build_stream_host"

RULE_TEXT = (
    "Use a DNS hostname (RFC 1123), an IPv4 address, or an IPv6 address "
    "(global unicast or unique-local, without brackets)."
)

_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_TEMPLATE_RE = re.compile(r"\{\{|\{%|\{#")
_UNIQUE_LOCAL = ipaddress.ip_network("fc00::/7")
_MAX_HOSTNAME_LENGTH = 253

Resolver = Callable[..., Sequence[tuple]]


def host_rule_message(field: str, value: object, reason: str) -> str:
    """Return the one message every component reports for a rejected host value."""
    return f"{field} '{value}' is invalid: {reason}. {RULE_TEXT}"


def removed_host_field_message(old_value: object, new_value: object = "") -> str:
    """Return the message for a configuration that still sets build_stream_host_ip."""
    both = (
        f" Both fields are set ({REMOVED_HOST_FIELD} '{old_value}', "
        f"{HOST_FIELD} '{new_value}'); remove {REMOVED_HOST_FIELD}."
        if _is_set(new_value) else ""
    )
    return (
        f"{REMOVED_HOST_FIELD} is removed and is no longer read. "
        f"Move its value '{old_value}' to {HOST_FIELD} in build_stream_config.yml "
        f"and remove {REMOVED_HOST_FIELD}.{both}"
    )


def _is_set(value: object) -> bool:
    """True when *value* holds a non-blank value."""
    return value is not None and bool(str(value).strip())


def address_reason(address: "ipaddress._BaseAddress") -> str:
    """Return why *address* cannot name a Build Stream host, or an empty string."""
    if address.version == 6 and address.ipv4_mapped is not None:
        return "an IPv4-mapped address is not accepted"
    if address.is_unspecified:
        return "the unspecified address is not accepted"
    if address.is_loopback:
        return "a loopback address is not accepted"
    if address.is_link_local:
        return "a link-local address is not accepted"
    if address.is_multicast:
        return "a multicast address is not accepted"
    if address.version == 6 and not (address.is_global or address in _UNIQUE_LOCAL):
        return "only global unicast and unique-local IPv6 addresses are accepted"
    if address.version == 4 and address.is_reserved:
        return "a reserved IPv4 address is not accepted"
    return ""


def _hostname_reason(text: str) -> str:
    """Return why *text* is not an RFC 1123 hostname, or an empty string."""
    if len(text) > _MAX_HOSTNAME_LENGTH:
        return "a hostname must not exceed 253 characters"
    labels = text.split(".")
    if not all(_LABEL_RE.fullmatch(label) for label in labels):
        return "not a valid hostname (RFC 1123: letters, digits and '-' in dot-separated labels)"
    if labels[-1].isdigit():
        return "not a valid IPv4 address or hostname"
    return ""


def classify_host(value: object) -> Tuple[Optional[str], str]:
    """
    Classify a host value.

    Returns:
        (kind, "") for an accepted value, where kind is ``hostname``, ``ipv4``
        or ``ipv6``; (None, reason) for a rejected value.
    """
    if not isinstance(value, str):
        return None, "the value must be a string"
    if not value:
        return None, "the value is empty"
    if value != value.strip():
        return None, "leading or trailing whitespace is not accepted"
    if _TEMPLATE_RE.search(value):
        return None, "template syntax is not accepted"
    if "[" in value or "]" in value:
        return None, "an IPv6 address must be given without brackets"
    if "%" in value:
        return None, "an IPv6 zone index (%) is not accepted"
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        address = None
    if address is not None:
        reason = address_reason(address)
        if reason:
            return None, reason
        return (KIND_IPV4 if address.version == 4 else KIND_IPV6), ""
    if ":" in value:
        return None, "not a valid IPv6 address"
    reason = _hostname_reason(value)
    if reason:
        return None, reason
    return KIND_HOSTNAME, ""


def check_host(field: str, value: object) -> Tuple[Optional[str], str]:
    """Return (kind, "") or (None, message) using the shared message."""
    kind, reason = classify_host(value)
    if kind is None:
        return None, host_rule_message(field, value, reason)
    return kind, ""


HOSTED_IPV6_REASON = (
    "hosted GitLab cannot be reached at an IPv6 literal: external_url must bracket the "
    "literal, and GitLab Omnibus writes that bracketed value into gitlab.yml unquoted, "
    "where YAML reads it as a list and 'gitlab-ctl reconfigure' fails"
)
HOSTED_IPV6_RULE_TEXT = (
    "Set gitlab_host to a hostname of the GitLab host (an AAAA record keeps GitLab "
    "reachable over IPv6) or to its IPv4 address. A bracketed IPv6 URL stays accepted "
    "for gitlab_mode 'external'."
)


def hosted_host_error(value: object, kind: Optional[str], field: str = "gitlab_host") -> str:
    """
    Return why *value* cannot name a hosted GitLab host, or an empty string.

    Hosted mode installs GitLab Omnibus, which derives ``gitlab.yml`` from
    ``external_url``. An IPv6 literal has to be bracketed there and Omnibus
    renders it unquoted, so Rails reads ``host`` as a list and the reconfigure
    aborts. A hostname or an IPv4 address carries no brackets and is accepted;
    the GitLab host still serves IPv6 (nginx listens on ``[::]``) whenever it
    has a usable IPv6 address.
    """
    if kind != KIND_IPV6:
        return ""
    return f"{field} '{value}' is invalid: {HOSTED_IPV6_REASON}. {HOSTED_IPV6_RULE_TEXT}"


def normalize_address(value: str) -> str:
    """Return the canonical text of an address, without a zone index."""
    return str(ipaddress.ip_address(str(value).split("%", 1)[0]))


def _unique(values: Iterable[str]) -> List[str]:
    """Return *values* without duplicates, keeping their first order."""
    seen = set()
    result = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def resolve_host(value: str, kind: str, resolver: Resolver = socket.getaddrinfo) -> List[str]:
    """
    Return the addresses a host value names, resolved once.

    A literal names itself. A hostname names every A and AAAA record the
    resolver returns. An unresolvable hostname names no address.
    """
    if kind in (KIND_IPV4, KIND_IPV6):
        return [normalize_address(value)]
    try:
        records = resolver(value, None, 0, socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        return []
    return _unique(normalize_address(record[4][0]) for record in records)


def usable_addresses(addresses: Iterable[str]) -> List[str]:
    """Drop resolved addresses that cannot name a host (loopback, link-local and so on)."""
    return [
        address for address in addresses
        if not address_reason(ipaddress.ip_address(address))
    ]


def foreign_addresses(addresses: Iterable[str], local_addresses: Iterable[str]) -> List[str]:
    """Return the addresses that are not assigned to an interface of the OIM."""
    local = set()
    for value in local_addresses or []:
        try:
            local.add(normalize_address(str(value).split("/", 1)[0]))
        except ValueError:
            continue
    return [address for address in addresses if address not in local]


def _safe_normalize(value: object) -> str:
    """Return the canonical address text, or an empty string for a blank or invalid value."""
    if not _is_set(value):
        return ""
    try:
        return normalize_address(str(value).strip())
    except ValueError:
        return ""


def bind_addresses(
    host_addresses: Iterable[str], oim_ipv6: str = "", oim_ipv4: str = ""
) -> List[str]:
    """
    Return the API bind set: every address the host names, plus the OIM IPv6.

    The OIM IPv4 is added when the host names no IPv4 address, so an IPv6 value
    still leaves the API reachable over IPv4.
    """
    named = list(host_addresses)
    extra = [] if any(":" not in address for address in named) else [_safe_normalize(oim_ipv4)]
    return _unique(named + extra + [_safe_normalize(oim_ipv6)])


def admin_addresses(oim_ipv4: str, oim_ipv6: str) -> List[str]:
    """Return the declared OIM admin addresses in canonical form (invalid values skipped)."""
    return _unique(_safe_normalize(value) for value in (oim_ipv4, oim_ipv6))


def advertised_name(host_value: str, kind: str, oim_hostname: str) -> str:
    """Return the API hostname: an explicit hostname value, else the OIM canonical name."""
    if kind == KIND_HOSTNAME:
        return host_value
    return str(oim_hostname).strip() if _is_set(oim_hostname) else ""


def required_identities(
    oim_hostname: str,
    oim_ipv4: str,
    oim_ipv6: str,
    host_value: str,
    kind: str,
    bound: Iterable[str],
) -> Tuple[List[str], List[str]]:
    """
    Return the (DNS names, IP addresses) an API certificate must carry (FR-1.2).

    Names come from the installed environment and the configured value only;
    nothing is reverse-resolved. Empty values are skipped, and a hostname
    value is never written as an IP entry.
    """
    names = [oim_hostname, "localhost"]
    if kind == KIND_HOSTNAME:
        names.append(host_value)
    addresses = ["127.0.0.1", oim_ipv4, oim_ipv6] + list(bound)
    dns = _unique(str(name).strip().lower() for name in names if _is_set(name))
    ips = _unique(_safe_normalize(addr) for addr in addresses)
    return dns, ips


def certificate_identities(
    required_dns: Iterable[str], required_ips: Iterable[str], short_hostname: str
) -> Tuple[List[str], List[str]]:
    """Return the identities written into a new certificate (required plus the short name)."""
    dns = list(required_dns)
    if _is_set(short_hostname):
        dns = _unique(dns + [str(short_hostname).strip().lower()])
    return dns, list(required_ips)


def subject_name(oim_hostname: str, short_hostname: str) -> str:
    """Return the certificate subject name: the canonical name, else the short name."""
    return oim_hostname if _is_set(oim_hostname) else short_hostname


def san_extension(dns: Iterable[str], ips: Iterable[str]) -> str:
    """Return the subjectAltName value: names as DNS entries, literals as IP entries."""
    return ",".join([f"DNS:{name}" for name in dns] + [f"IP:{addr}" for addr in ips])


def url_host(value: str) -> str:
    """Return *value* ready for a URL authority: an IPv6 literal is bracketed."""
    text = str(value)
    return f"[{text}]" if ":" in text and not text.startswith("[") else text


def gitlab_base_url(gitlab_host: str, port: object = 443) -> str:
    """Return the hosted GitLab base URL Build Stream calls: ``https://<host>:<port>``.

    An IPv6 literal is bracketed (ER-BSM-006 FR-3.1), so ``fd00::60`` gives
    ``https://[fd00::60]:443``.
    """
    return f"https://{url_host(gitlab_host)}:{port}"


# --------------------------------------------------------------------------
# External GitLab URL (ER-BSM-006 FR-5.1, ER-BSM-003 external mode).
# A separate rule from the gitlab_host rule above: the value is a URL.
# --------------------------------------------------------------------------
EXTERNAL_URL_FIELD = "gitlab_external_url"
EXTERNAL_URL_BRACKET_RULE = "IPv6 literals must be bracketed"
EXTERNAL_URL_RULE_TEXT = (
    "Provide an HTTPS URL whose host is a hostname, an IPv4 address or a bracketed "
    "IPv6 address, for example https://gitlab.example.com or https://[fd00::70]."
)
_EXTERNAL_URL_RE = re.compile(
    r"^https://(?P<host>\[[^\]/]*\]|[^/:\[\]]+)(?::(?P<port>[0-9]{1,5}))?"
    r"(?P<path>/[A-Za-z0-9._~/-]*)?$"
)
_EXTERNAL_NAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")


def external_url_error(value: object, field: str = EXTERNAL_URL_FIELD) -> str:
    """
    Return why an external GitLab URL is rejected, or an empty string.

    Accepted: ``https://`` followed by a hostname, an IPv4 address or a
    bracketed IPv6 address (global unicast or unique-local, no zone index),
    an optional port (1-65535) and an optional path. An unbracketed IPv6
    literal such as ``https://fd00::70`` is rejected with a message that
    states that IPv6 literals must be bracketed.
    """
    if not isinstance(value, str) or not value.strip():
        return f"{field} is empty. {EXTERNAL_URL_RULE_TEXT}"
    text = value.strip()
    if _TEMPLATE_RE.search(text):
        return f"{field} '{value}' is invalid: template syntax is not accepted. {EXTERNAL_URL_RULE_TEXT}"
    if not text.lower().startswith("https://"):
        return f"{field} '{value}' is invalid: the URL must start with https://. {EXTERNAL_URL_RULE_TEXT}"
    authority = text[len("https://"):].split("/", 1)[0]
    if not authority.startswith("[") and authority.count(":") > 1:
        try:
            example = f"https://[{ipaddress.IPv6Address(authority.split('%', 1)[0])}]"
        except ValueError:
            example = "https://[fd00::70]:8443"
        return (
            f"{field}: {EXTERNAL_URL_BRACKET_RULE}. '{value}' names an IPv6 address "
            f"without brackets; write it as {example}."
        )
    match = _EXTERNAL_URL_RE.match(text)
    if not match:
        return f"{field} '{value}' is invalid. {EXTERNAL_URL_RULE_TEXT}"
    port = match.group("port")
    if port is not None and not 1 <= int(port) <= 65535:
        return f"{field} '{value}' is invalid: the port must be 1-65535. {EXTERNAL_URL_RULE_TEXT}"
    host = match.group("host")
    if host.startswith("["):
        inner = host[1:-1]
        if "%" in inner:
            return f"{field} '{value}' is invalid: an IPv6 zone index (%) is not accepted. {EXTERNAL_URL_RULE_TEXT}"
        try:
            address = ipaddress.IPv6Address(inner)
        except ValueError:
            return f"{field} '{value}' is invalid: '{inner}' is not a valid IPv6 address. {EXTERNAL_URL_RULE_TEXT}"
        reason = address_reason(address)
        if reason:
            return f"{field} '{value}' is invalid: {reason}. {EXTERNAL_URL_RULE_TEXT}"
        return ""
    if not _EXTERNAL_NAME_RE.match(host):
        return f"{field} '{value}' is invalid. {EXTERNAL_URL_RULE_TEXT}"
    return ""


# --------------------------------------------------------------------------
# Hosted GitLab identities (ER-BSM-006 FR-3.1, HLD D2)
# --------------------------------------------------------------------------
def _host_local_addresses(addresses: Iterable[str]) -> List[str]:
    """Return the usable addresses of a host in canonical form (prefix and zone dropped)."""
    result = []
    for value in addresses or []:
        try:
            address = normalize_address(str(value).split("/", 1)[0].strip())
        except ValueError:
            continue
        if not address_reason(ipaddress.ip_address(address)):
            result.append(address)
    return _unique(result)


def plan_hosted_gitlab(  # pylint: disable=too-many-arguments,too-many-locals,too-many-branches
    gitlab_host: object,
    host_addresses: Iterable[str],
    host_label: str = "the GitLab host",
    oim_hostname: str = "",
    oim_ipv4: str = "",
    oim_ipv6: str = "",
    additional_dns: Iterable[str] = (),
    additional_ips: Iterable[str] = (),
    resolver: Resolver = socket.getaddrinfo,
) -> Dict[str, object]:
    """
    Derive the hosted GitLab identities and listen families from gitlab_host.

    * An IPv6 literal is refused: GitLab Omnibus cannot serve one
      (``hosted_host_error``).
    * An IPv4 literal is written as an IP entry only (no DNS entry) and must be
      assigned on the GitLab host.
    * A hostname is written as a DNS entry only.
    * The OIM canonical name and OIM IPv6 are added only when the GitLab host
      is the OIM (it carries a declared OIM admin address); GitLab normally
      runs on a separate server reached through ``add_host``.
    * ``host_ipv6`` is true when the GitLab host has a usable IPv6 address
      (not loopback or link-local); nginx then also listens on ``[::]``.

    Returns a dictionary with ``errors``, ``warnings``, ``kind``, ``address``,
    ``on_oim``, ``host_ipv6``, ``host_addresses``, ``resolved_addresses``,
    ``probe_addresses``, ``san_dns``, ``san_ips``, ``subject`` and
    ``identity_checks`` (one ``{"flag": "-checkhost"|"-checkip", "value": ...}``
    per identity, for the openssl reissue check).
    """
    plan: Dict[str, object] = {
        "errors": [], "warnings": [], "kind": "", "address": "", "on_oim": False,
        "host_ipv6": False, "host_addresses": [], "resolved_addresses": [],
        "probe_addresses": [], "san_dns": [], "san_ips": [], "subject": "",
        "identity_checks": [],
    }
    errors: List[str] = plan["errors"]  # type: ignore[assignment]
    warnings: List[str] = plan["warnings"]  # type: ignore[assignment]
    kind, message = check_host("gitlab_host", gitlab_host)
    if kind is None:
        errors.append(message)
        return plan
    hosted_message = hosted_host_error(gitlab_host, kind)
    if hosted_message:
        errors.append(hosted_message)
        return plan
    host = str(gitlab_host)
    plan["kind"] = kind
    plan["subject"] = host
    local = _host_local_addresses(host_addresses)
    plan["host_addresses"] = local
    plan["host_ipv6"] = any(":" in address for address in local)
    plan["on_oim"] = bool(set(admin_addresses(oim_ipv4, oim_ipv6)) & set(local))

    dns: List[str] = []
    ips: List[str] = []
    if kind in (KIND_IPV4, KIND_IPV6):
        address = normalize_address(host)
        plan["address"] = address
        plan["resolved_addresses"] = [address]
        if address not in local:
            _error(errors, (
                f"gitlab_host '{host}' is not assigned to an interface of {host_label} "
                f"(its addresses: {', '.join(local) or 'none'}). Set gitlab_host to an "
                f"address of {host_label}, or to its hostname."
            ))
            return plan
        plan["probe_addresses"] = [address]
        ips.append(address)
    else:
        resolved = usable_addresses(resolve_host(host, kind, resolver))
        plan["resolved_addresses"] = resolved
        if not resolved:
            _error(errors, (
                f"gitlab_host '{host}' does not resolve to a usable address from the OIM."
            ))
            return plan
        plan["probe_addresses"] = [address for address in resolved if address in local]
        foreign = [address for address in resolved if address not in local]
        if foreign:
            warnings.append(
                f"gitlab_host '{host}' resolves to {', '.join(foreign)}, which is not assigned "
                f"to an interface of {host_label}; clients that use that address cannot reach GitLab."
            )
        if plan["host_ipv6"] and not any(":" in address for address in resolved):
            warnings.append(
                f"{host_label} has IPv6 ({', '.join(a for a in local if ':' in a)}) but gitlab_host "
                f"'{host}' has no AAAA record, so clients that use the name reach GitLab over IPv4 only."
            )
        dns.append(host.lower())

    if plan["on_oim"]:
        if _is_set(oim_hostname):
            dns.append(str(oim_hostname).strip().lower())
        ips.append(_safe_normalize(oim_ipv6))
    for name in additional_dns or []:
        if _is_set(name):
            dns.append(str(name).strip().lower())
    for value in additional_ips or []:
        if not _is_set(value):
            continue
        normalized = _safe_normalize(value)
        if not normalized:
            _error(errors, f"gitlab_additional_ip_sans entry '{value}' is not an IP address.")
            continue
        ips.append(normalized)
    plan["san_dns"] = _unique(dns)
    plan["san_ips"] = _unique(ips)
    plan["identity_checks"] = (
        [{"flag": "-checkhost", "value": name} for name in plan["san_dns"]]
        + [{"flag": "-checkip", "value": address} for address in plan["san_ips"]]
    )
    return plan


def _tcp_connect(address: str, port: int, timeout: float) -> bool:
    """True when a TCP connection to (address, port) succeeds within *timeout*."""
    try:
        with socket.create_connection((address, port), timeout=timeout):
            return True
    except OSError:
        return False


def unreachable_message(  # pylint: disable=too-many-arguments
    field: str,
    value: str,
    kind: str,
    port: int,
    timeout: float = 5.0,
    resolver: Resolver = socket.getaddrinfo,
    connector: Callable[[str, int, float], bool] = _tcp_connect,
) -> str:
    """
    Return why an accepted host value is not reachable from here, or an empty string.

    The value is resolved once; it is reachable when at least one of its
    addresses accepts a TCP connection on *port* (FR-2.1: validation fails
    before any change when the value is not reachable).
    """
    addresses = resolve_host(value, kind, resolver)
    if not addresses:
        return f"{field} '{value}' does not resolve to an address from the OIM."
    if any(connector(address, port, timeout) for address in addresses):
        return ""
    return (
        f"{field} '{value}' is not reachable from the OIM on port {port} "
        f"(tried {', '.join(addresses)}). Check the address, routing and firewall."
    )


def same_host(
    first: str, second: str, resolver: Resolver = socket.getaddrinfo
) -> bool:
    """True when two host values resolve to at least one common address."""
    first_kind, _ = classify_host(first)
    second_kind, _ = classify_host(second)
    if first_kind is None or second_kind is None:
        return False
    first_set = set(resolve_host(first, first_kind, resolver))
    return bool(first_set & set(resolve_host(second, second_kind, resolver)))


def _error(errors: List[str], text: str) -> None:
    errors.append(text)


def plan_build_stream_host(  # pylint: disable=too-many-arguments,too-many-locals
    value: object,
    oim_hostname: str = "",
    short_hostname: str = "",
    oim_ipv4: str = "",
    oim_ipv6: str = "",
    local_addresses: Optional[Iterable[str]] = None,
    resolver: Resolver = socket.getaddrinfo,
) -> Dict[str, object]:
    """
    Resolve build_stream_host once and derive the bind set and certificate identities.

    Returns a dictionary with ``errors`` (empty when the value is usable),
    ``kind``, ``addresses``, ``bind_addresses``, ``advertised_name``,
    ``advertised_addresses``, ``required_dns``, ``required_ips``, ``san_dns``,
    ``san_ips``, ``subject``, ``network_ipv6`` and ``outside_admin_addresses``.
    """
    plan: Dict[str, object] = {
        "errors": [], "kind": "", "addresses": [], "bind_addresses": [],
        "advertised_name": "", "advertised_addresses": [], "required_dns": [],
        "required_ips": [], "san_dns": [], "san_ips": [], "subject": "",
        "network_ipv6": False, "outside_admin_addresses": [],
    }
    errors: List[str] = plan["errors"]  # type: ignore[assignment]
    kind, message = check_host(HOST_FIELD, value)
    if kind is None:
        _error(errors, message)
        return plan
    host = str(value)
    plan["kind"] = kind
    addresses = usable_addresses(resolve_host(host, kind, resolver))
    plan["addresses"] = addresses
    if not addresses:
        _error(errors, (
            f"{HOST_FIELD} '{host}' does not resolve on the OIM to a usable address "
            "(no A or AAAA record other than loopback or link-local)."
        ))
        return plan
    foreign = foreign_addresses(addresses, local_addresses or [])
    if foreign:
        _error(errors, (
            f"{HOST_FIELD} '{host}' names {', '.join(foreign)}, which is not assigned to "
            "an interface of the OIM. Every address it names must be assigned on the OIM."
        ))
        return plan
    if not _is_set(oim_ipv4) and all(":" in address for address in addresses):
        _error(errors, (
            f"{HOST_FIELD} '{host}' names only IPv6 addresses, but SYSTEM_ADMIN_NIC_IPV4 "
            "is not declared. IPv6-only operation is not supported; declare the OIM IPv4."
        ))
        return plan
    bound = bind_addresses(addresses, oim_ipv6, oim_ipv4)
    plan["bind_addresses"] = bound
    plan["network_ipv6"] = any(":" in address for address in bound)
    admin = admin_addresses(oim_ipv4, oim_ipv6)
    plan["outside_admin_addresses"] = [address for address in bound if address not in admin]
    name = advertised_name(host, kind, oim_hostname)
    plan["advertised_name"] = name
    if not name:
        _error(errors, (
            f"{HOST_FIELD} '{host}' is an address, so the API hostname is the OIM canonical name, "
            "but SYSTEM_OIM_HOSTNAME is not set. Set SYSTEM_OIM_HOSTNAME or set "
            f"{HOST_FIELD} to a hostname that resolves to an OIM address."
        ))
        return plan
    # An explicit hostname value is the API hostname: reuse its one resolution
    # (FR-7.2, Req-SEC-I-8). Only the OIM canonical name is looked up separately.
    if name == host:
        name_addresses = list(addresses)
    else:
        name_addresses = resolve_host(name, KIND_HOSTNAME, resolver) if _is_set(name) else []
    plan["advertised_addresses"] = name_addresses
    if not set(name_addresses) & set(bound):
        _error(errors, (
            f"The API hostname '{name}' resolves on the OIM to "
            f"{', '.join(name_addresses) or 'no address'}, but the API binds "
            f"{', '.join(bound)}. Make '{name}' resolve to a bound address or set "
            f"{HOST_FIELD} to a hostname that does."
        ))
    required_dns, required_ips = required_identities(
        oim_hostname, oim_ipv4, oim_ipv6, host, kind, bound
    )
    plan["required_dns"] = required_dns
    plan["required_ips"] = required_ips
    san_dns, san_ips = certificate_identities(required_dns, required_ips, short_hostname)
    plan["san_dns"] = san_dns
    plan["san_ips"] = san_ips
    plan["subject"] = subject_name(oim_hostname, short_hostname)
    return plan
