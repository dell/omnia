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
L2 (business logic) validator for build_stream_config.yml.

Validates cross-field constraints that cannot be expressed in JSON Schema:
  - If enable_build_stream is true, build_stream_host and gitlab_mode are required
  - The removed field build_stream_host_ip fails validation (ER-BSM-006 FR-7.1)
  - build_stream_host and gitlab_host follow the one host rule: hostname, IPv4 or
    IPv6 (ER-BSM-006 FR-2.1, FR-7.2; see host_rule.py)
  - gitlab_mode hosted requires gitlab_host and refuses an IPv6 literal, which
    GitLab Omnibus cannot serve (see host_rule.hosted_host_error); external requires
    gitlab_external_url and gitlab_project_namespace (ER-BSM-003); gitlab_external_url
    is checked as an HTTPS URL by the separate URL rule (host_rule.external_url_error),
    not by the host rule
  - gitlab_ca_cert_path, when set, must be an existing PEM CA bundle
  - Port numbers must be valid
  - The same-host warning compares resolved addresses, not strings
  - log_tail_lines_default and log_ci_preview_lines must not exceed log_tail_lines_max
  - redaction additions (ER-BSM-003 FR-3.3): key names and pattern ids are well formed,
    pattern ids are unique and not reserved, and every pattern passes the safety check
"""

import re
from typing import List

GITLAB_MODES = ("hosted", "external")
_KEY_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,39}")
_PATTERN_ID_RE = re.compile(r"[a-z][a-z0-9-]{1,40}")


def validate(config_data, logger=None) -> List[str]:
    """
    Validate build_stream_config.yml business logic.

    Args:
        config_data (dict): Parsed build_stream_config.yml content.
        logger: Optional logger instance.

    Returns:
        list: List of error message strings (empty if valid).
    """
    from ansible.module_utils.input_validation.messages import (  # pylint: disable=E0401,C0415
        build_stream_messages as msg,
    )
    from ansible.module_utils.input_validation.validators import (  # pylint: disable=E0401,C0415
        host_rule,
    )

    errors = []
    enable = config_data.get("enable_build_stream", False)

    if not enable:
        if logger:
            logger.info(msg.build_stream_disabled_msg())
        return errors

    host = config_data.get("build_stream_host", "")
    if _is_set(config_data, host_rule.REMOVED_HOST_FIELD):
        errors.append(host_rule.removed_host_field_message(
            config_data.get(host_rule.REMOVED_HOST_FIELD), host))
    host_kind = None
    if not _is_set(config_data, "build_stream_host"):
        errors.append(msg.missing_host_msg())
    else:
        host_kind, host_error = host_rule.check_host("build_stream_host", host)
        if host_error:
            errors.append(host_error)

    # Validate BSM port
    port = config_data.get("build_stream_port", 8010)
    try:
        port_int = int(port)
        if not 1 <= port_int <= 65535:
            errors.append(msg.invalid_port_msg(port))
    except (ValueError, TypeError):
        errors.append(msg.invalid_port_msg(port))

    gitlab_mode = config_data.get("gitlab_mode")
    gitlab_host = config_data.get("gitlab_host", "")
    if gitlab_mode not in GITLAB_MODES:
        errors.append(msg.invalid_gitlab_mode_msg())
    elif gitlab_mode == "hosted":
        gitlab_kind = None
        if not gitlab_host or not str(gitlab_host).strip():
            errors.append(msg.missing_gitlab_host_msg())
        else:
            gitlab_kind, gitlab_error = host_rule.check_host("gitlab_host", gitlab_host)
            # Hosted mode installs GitLab Omnibus, which cannot serve an IPv6
            # literal (it reaches gitlab.yml bracketed and unquoted).
            gitlab_error = gitlab_error or host_rule.hosted_host_error(gitlab_host, gitlab_kind)
            if gitlab_error:
                errors.append(gitlab_error)
        if host_kind and gitlab_kind and host_rule.same_host(str(host), str(gitlab_host)):
            _warn(logger, msg.same_host_warning_msg())
        if _is_set(config_data, "gitlab_external_url") or _is_set(
            config_data, "gitlab_project_namespace"
        ):
            _warn(logger, msg.external_params_ignored_warning_msg())
    else:
        errors.extend(_validate_external(config_data, logger, msg))

    # Validate GitLab HTTPS port
    gitlab_port = config_data.get("gitlab_https_port", 443)
    try:
        gitlab_port_int = int(gitlab_port)
        if not 1 <= gitlab_port_int <= 65535:
            errors.append(msg.invalid_gitlab_port_msg(gitlab_port))
    except (ValueError, TypeError):
        errors.append(msg.invalid_gitlab_port_msg(gitlab_port))

    # Log query defaults must stay within the configured tail ceiling
    tail_default = config_data.get("log_tail_lines_default", 50)
    tail_max = config_data.get("log_tail_lines_max", 10000)
    if (
        isinstance(tail_default, int) and isinstance(tail_max, int)
        and tail_default > tail_max
    ):
        errors.append(msg.log_tail_default_exceeds_max_msg(tail_default, tail_max))

    preview = config_data.get("log_ci_preview_lines", 50)
    if isinstance(preview, int) and isinstance(tail_max, int) and preview > tail_max:
        errors.append(msg.log_ci_preview_exceeds_max_msg(preview, tail_max))

    errors.extend(_validate_redaction(config_data, msg))
    return errors


def _validate_redaction(config_data, msg) -> List[str]:
    """Check operator redaction additions; errors name the rule id or entry index only."""
    # pylint: disable=C0415
    from ansible.module_utils.input_validation.validators.redaction_pattern_check import (
        RESERVED_RULE_IDS,
        check_pattern_safety,
    )

    errors = []
    section = config_data.get("redaction")
    if not isinstance(section, dict):
        return errors
    names = section.get("additional_secret_key_names")
    for index, name in enumerate(names if isinstance(names, list) else []):
        if not isinstance(name, str) or not _KEY_NAME_RE.fullmatch(name):
            errors.append(msg.invalid_redaction_key_name_msg(index))
    entries = section.get("additional_secret_patterns")
    used_ids = set(RESERVED_RULE_IDS)
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        if not isinstance(entry, dict):
            continue
        rule_id = entry.get("id")
        if isinstance(rule_id, str) and _PATTERN_ID_RE.fullmatch(rule_id):
            label = f"'{rule_id}'"
            if rule_id in RESERVED_RULE_IDS:
                errors.append(msg.reserved_redaction_id_msg(rule_id))
            elif rule_id in used_ids:
                errors.append(msg.duplicate_redaction_id_msg(rule_id))
            used_ids.add(rule_id)
        else:
            label = f"[{index}]"
            errors.append(msg.invalid_redaction_pattern_id_msg(index))
        reason = check_pattern_safety(entry.get("pattern"))
        if reason:
            errors.append(msg.unsafe_redaction_pattern_msg(label, reason))
    return errors


def _is_set(config_data, key) -> bool:
    """True when *key* holds a non-blank value."""
    value = config_data.get(key)
    return value is not None and bool(str(value).strip())


def _warn(logger, text) -> None:
    """Log a warning when a logger is available."""
    if logger:
        logger.warning(text)


def _validate_external(config_data, logger, msg) -> List[str]:
    """Offline checks for gitlab_mode: external (connectivity is probed at execute time)."""
    # pylint: disable=C0415
    from ansible.module_utils.external_gitlab.ca_cert import validate_pem_bundle
    from ansible.module_utils.external_gitlab.url_checks import (
        external_url_error,
        is_valid_namespace,
    )

    errors = []
    url = str(config_data.get("gitlab_external_url") or "").strip()
    if not url:
        errors.append(msg.missing_external_param_msg("gitlab_external_url"))
    else:
        # ER-BSM-006 FR-5.1: hostname, IPv4 or bracketed IPv6; an unbracketed
        # IPv6 literal is rejected with "IPv6 literals must be bracketed".
        url_error = external_url_error(url)
        if url_error:
            errors.append(url_error)

    namespace = str(config_data.get("gitlab_project_namespace") or "").strip()
    if not namespace:
        errors.append(msg.missing_external_param_msg("gitlab_project_namespace"))
    elif not is_valid_namespace(namespace):
        errors.append(msg.invalid_project_namespace_msg(namespace))

    if _is_set(config_data, "gitlab_host"):
        _warn(logger, msg.gitlab_host_ignored_warning_msg())

    ca_path = str(config_data.get("gitlab_ca_cert_path") or "").strip()
    if ca_path:
        detail = validate_pem_bundle(ca_path)
        if detail:
            errors.append(msg.ca_cert_error_msg(detail))
    return errors
