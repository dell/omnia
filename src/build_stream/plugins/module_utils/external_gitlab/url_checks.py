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

"""Syntax checks for external GitLab URL and namespace inputs (ER-BSM-003, ER-BSM-006 FR-5.1)."""

import re

from ansible.module_utils.input_validation.validators import host_rule

_NAMESPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*(/[A-Za-z0-9][A-Za-z0-9_.-]*)*$")


def external_url_error(value: str) -> str:
    """Return why gitlab_external_url is rejected, or an empty string.

    Uses the external GitLab URL rule of host_rule.py, which is separate from
    the gitlab_host rule.

    A hostname, an IPv4 address or a bracketed IPv6 address is accepted; an
    unbracketed IPv6 literal fails with "IPv6 literals must be bracketed".
    """
    return host_rule.external_url_error(value)


def is_valid_external_url(value: str) -> bool:
    """True for an HTTPS URL with a valid host, optional port (1-65535) and path."""
    return not external_url_error(value)


def is_valid_namespace(value: str) -> bool:
    """True for a GitLab group path such as 'infra/omnia-builds'."""
    return bool(_NAMESPACE_RE.match(value))
