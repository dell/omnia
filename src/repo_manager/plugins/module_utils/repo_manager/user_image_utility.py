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
"""Pulp remote handling for catalog-mapped configured registries."""

from ansible.module_utils.repo_manager.container_repo_utils import (
    extract_existing_tags,
    merge_remote_includes,
)
from ansible.module_utils.repo_manager.parse_and_download import execute_command
from ansible.module_utils.repo_manager.pulp_object_state import query_pulp_object
from ansible.module_utils.repo_manager.pulp_commands import (
    build_container_remote_command,
    pulp_container_commands,
)
from ansible.module_utils.repo_manager.pulp_container_remote_api import (
    reconcile_authenticated_container_remote,
)
from ansible.module_utils.repo_manager.security_utils import (
    validate_container_policy,
    validate_container_include,
    validate_container_reference,
    validate_repository_id,
    validate_repository_url,
)


def _build_remote_command(
    action, remote_name, registry_context, image_path, policy_type, tags=None
):
    """Build a Pulp container remote create/update argv list."""
    remote_name = validate_repository_id(remote_name)
    image_path = validate_container_reference(image_path)
    policy_type = validate_container_policy(policy_type)
    base_url = validate_repository_url(registry_context["base_url"])
    if tags is not None:
        tags = [validate_container_include(tag) for tag in tags]
    tls = registry_context.get("tls") or {}
    return build_container_remote_command(
        action,
        name=remote_name,
        url=base_url,
        upstream_name=image_path,
        policy=policy_type,
        include_tags=tags,
        tls_validation=not tls.get("insecure", False),
        ca_cert=f"@{tls['ca_path']}" if tls.get("ca_path") else None,
        client_cert=(
            f"@{tls['client_cert_path']}"
            if tls.get("client_cert_path") else None
        ),
        client_key=(
            f"@{tls['client_key_path']}"
            if tls.get("client_key_path") else None
        ),
        clear_missing=(action == "update"),
    )


def create_or_update_configured_remote(
    remote_name, registry_context, image_path, policy_type, logger, tag=None,
    replaces=None
):
    """Create or fully reconcile a configured-registry Pulp remote.

    ``tag`` is the include to add: an image tag, or the catalog digest of a
    pinned image. Existing includes are retained and deduplicated, except
    ``replaces`` (the tag of a pinned image), which is removed. Authentication,
    URL, policy, and TLS options are reconciled even when the include already
    exists.
    """
    remote_name = validate_repository_id(remote_name)
    image_path = validate_container_reference(image_path)
    policy_type = validate_container_policy(policy_type)
    if tag is not None:
        tag = validate_container_include(tag)
    remote_exists, remote_details = query_pulp_object(
        pulp_container_commands["show_remote"] % remote_name,
        logger,
        execute_command,
    )
    if remote_exists is None:
        logger.error(
            "Unable to determine configured registry remote state for '%s'.",
            remote_name,
        )
        return False

    tags = None if tag is None else merge_remote_includes(
        extract_existing_tags(remote_name, logger)
        if remote_exists is True else [],
        tag, replaces,
    )
    action = "update" if remote_exists is True else "create"
    if registry_context.get("auth_type") == "basic":
        result = reconcile_authenticated_container_remote(
            action,
            name=remote_name,
            url=registry_context["base_url"],
            upstream_name=image_path,
            policy=policy_type,
            include_tags=tags or (),
            username=registry_context.get("username"),
            password=registry_context.get("password"),
            logger=logger,
            remote_href=(
                remote_details.get("pulp_href")
                if isinstance(remote_details, dict) else None
            ),
            tls=registry_context.get("tls"),
        )
        if not result:
            return False
        logger.info(
            "Configured registry remote '%s' %sd successfully%s.",
            remote_name, action,
            f" with tags {tags}" if tags is not None else "",
        )
        return True

    command = _build_remote_command(
        action, remote_name, registry_context, image_path, policy_type, tags
    )
    result = execute_command(command, logger)
    if result is False or (
        isinstance(result, dict) and result.get("returncode", 1) != 0
    ):
        logger.error(
            "Failed to %s configured registry remote '%s' for registry '%s'.",
            action, remote_name, registry_context["name"]
        )
        return False

    logger.info(
        "Configured registry remote '%s' %sd successfully%s.",
        remote_name, action, f" with tags {tags}" if tags is not None else ""
    )
    return True
