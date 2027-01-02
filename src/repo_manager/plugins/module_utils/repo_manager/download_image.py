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

# pylint:
# disable=import-error,no-name-in-module,too-many-branches,too-many-positional-arguments,too-many-arguments,too-many-locals,too-many-statements,broad-exception-caught,broad-exception-raised
"""This module handles mirroring of container images in the local repository."""

import logging
import re
from multiprocessing import Lock
from ansible.module_utils.repo_manager.process_parallel import docker_password_cipher
from ansible.module_utils.repo_manager.parse_and_download import (
    DIGEST_MISMATCH_ERROR, DIGEST_MISMATCH_STATUS, execute_command,
    write_status_to_file,
)
from ansible.module_utils.repo_manager.user_image_utility import (
    create_or_update_configured_remote,
)
from ansible.module_utils.repo_manager.registry_utils import (
    get_image_path_for_registry,
    is_public_registry,
)
from ansible.module_utils.repo_manager.container_repo_utils import (
    PinnedDigestMismatchError,
    create_container_repository,
    extract_existing_tags,
    merge_remote_includes,
    sync_container_repository,
    remote_creation_lock,
    repository_creation_lock,
)
from ansible.module_utils.repo_manager.container_platform import (
    verify_container_reference,
)
from ansible.module_utils.repo_manager.pulp_commands import (
    build_container_remote_command,
    pulp_container_commands,
)
from ansible.module_utils.repo_manager.pulp_object_state import query_pulp_object
from ansible.module_utils.repo_manager.pulp_container_remote_api import (
    reconcile_authenticated_container_remote,
)
from ansible.module_utils.repo_manager.security_utils import (
    render_catalog_placeholders,
    validate_container_digest,
    validate_container_include,
    validate_container_policy,
    validate_container_reference,
    validate_container_tag,
    validate_repository_id,
    validate_repository_url,
)
from ansible.module_utils.repo_manager.tag_validator import validate_tag_via_pulp_sync

file_lock = Lock()
_CATALOG_DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def _write_image_status(status_file_path, package_identifier, package_type,
                        status, logger):
    """Record an image outcome; a digest mismatch is recorded as Failed."""
    mismatch = status == DIGEST_MISMATCH_STATUS
    write_status_to_file(
        status_file_path, package_identifier, package_type,
        "Failed" if mismatch else status, logger, file_lock,
        error_message=DIGEST_MISMATCH_ERROR if mismatch else None,
    )


def _image_already_synced(repository_name, tag, logger, architecture=None,
                          expected_digest=None):
    """
    Check if a specific tag already exists in the Pulp repository AND distribution exists.

    An image is only considered "already synced" if BOTH conditions are met:
    1. The tag exists in the repository
    2. The distribution exists (so the image can be pulled)

    Args:
        repository_name (str): Name of the Pulp repository.
        tag (str): Specific tag to check.
        logger: Logger instance.

    Returns:
        bool or None: True when ready, False when confirmed incomplete, and
        None when Pulp state is unknown.
    """
    try:
        repository_name = validate_repository_id(repository_name)
        if ":" in tag:
            tag = validate_container_digest(tag)
        else:
            tag = validate_container_tag(tag)
        repository_state, repo_data = query_pulp_object(
            pulp_container_commands["show_repository"] % repository_name,
            logger,
            execute_command,
        )
        if repository_state is not True:
            return repository_state
        if not isinstance(repo_data, dict):
            return None
        version_href = repo_data.get("latest_version_href")
        if not isinstance(version_href, str):
            return None
        if version_href.endswith("/versions/0/"):
            return False

        content_state = verify_container_reference(
            version_href, tag, architecture, logger, execute_command,
            expected_digest=expected_digest,
        )
        if content_state is not True:
            return content_state

        distribution_state, dist_data = query_pulp_object(
            pulp_container_commands["show_distribution"] % repository_name,
            logger,
            execute_command,
        )
        if distribution_state is not True:
            return distribution_state
        if not isinstance(dist_data, dict):
            return None
        expected_repository = version_href.split("versions/", maxsplit=1)[0]
        distribution_repository = dist_data.get("repository")
        distribution_version = dist_data.get("repository_version")
        if (
                distribution_repository
                and distribution_repository != expected_repository
        ) or (
                distribution_version
                and distribution_version != version_href
        ):
            logger.warning(
                "Container distribution does not reference the current "
                "repository state"
            )
            return False

        logger.info(
            "Container reference '%s' is ready for %s in repository %s; "
            "skipping sync",
            tag,
            architecture or "unspecified architecture",
            repository_name,
        )
        return True
    except Exception:  # pylint: disable=broad-exception-caught
        logger.warning("Unable to verify whether the container image is synchronized")
        return None


def _pinned_digest(package):
    """Return the catalog digest pinned to the image tag, if any.

    Raises:
        ValueError: The digest is not ``sha256:`` plus 64 lowercase hex digits.
    """
    digest = package.get("digest")
    if not digest:
        return None
    if not _CATALOG_DIGEST.fullmatch(str(digest)):
        raise ValueError("Catalog image digest is malformed")
    return digest


def _image_ready(repository_name, tag, digest, logger, architecture=None):
    """Return whether the tag is ready and, when pinned, points to the digest."""
    return _image_already_synced(
        repository_name, tag, logger, architecture, expected_digest=digest
    )


def _remote_include(tag, digest):
    """Return the remote include for an image and the include it replaces.

    A pinned image is synced by its catalog digest, so the digest is synced
    even after the upstream tag has moved to another image, and the tag is
    removed from the remote. An image without a digest is synced by its tag.
    """
    return (digest, tag) if digest else (tag, None)


def _log_pinned_sync_failure(digest, package_identifier, registry_url, logger):
    """Name the digest and registry when a pinned image is not published.

    The sync, digest check, tag step or distribution step may have failed;
    the preceding errors name the step, so the registry is not blamed.
    """
    if digest:
        logger.error(
            "Pinned digest %s of %s (registry %s) was not synced and "
            "published; see the preceding errors for the failing step. "
            "Other images continue.",
            digest, package_identifier, registry_url,
        )


def create_container_remote_with_auth(
    remote_name, remote_url, package, policy_type,
    tag, logger, docker_username, docker_secret_token, replaces=None
):
    """
    Create a container remote with authentication.

    Creates a new container remote or updates an existing one with the provided tag
    and authentication credentials.

    Parameters:
        remote_name (str): Name of the container remote.
        remote_url (str): URL of the container remote.
        package (str): Package name.
        policy_type (str): Policy type.
        tag (str): Include to add: an image tag, or the catalog digest of a
            pinned image.
        logger (object): Logger instance.
        docker_username (str): Docker username.
        docker_password (str): Docker password.
        replaces (str, optional): Include to remove, the tag of a pinned image.

    Returns:
        bool: True if the container remote was created or updated successfully,
              False otherwise.
    """
    try:
        remote_name = validate_repository_id(remote_name)
        remote_url = validate_repository_url(remote_url)
        package = validate_container_reference(package)
        policy_type = validate_container_policy(policy_type)
        tag = validate_container_include(tag)
        docker_password = docker_password_cipher.decrypt(
            docker_secret_token.encode("utf-8")
        ).decode("utf-8")
        remote_exists, remote_details = query_pulp_object(
            pulp_container_commands["show_remote"] % remote_name,
            logger,
            execute_command,
        )
        if remote_exists is None:
            logger.error("Unable to determine authenticated remote state")
            return False
        existing_tags = (
            extract_existing_tags(remote_name, logger)
            if remote_exists is True else []
        )
        new_tags = merge_remote_includes(existing_tags, tag, replaces)
        action = "update" if remote_exists is True else "create"
        result = reconcile_authenticated_container_remote(
            action,
            name=remote_name,
            url=remote_url,
            upstream_name=package,
            policy=policy_type,
            include_tags=new_tags,
            username=docker_username,
            password=docker_password,
            logger=logger,
            remote_href=(
                remote_details.get("pulp_href")
                if isinstance(remote_details, dict) else None
            ),
        )
        if result:
            logger.info(
                "Remote '%s' %sd successfully with authenticated tag set.",
                remote_name, action,
            )
            return True
        logger.error(
            "Failed to %s authenticated remote '%s'.", action, remote_name
        )
        return False

    except Exception:  # pylint: disable=broad-exception-caught
        logger.error(
            "Error while creating or updating authenticated remote '%s'.",
            remote_name,
        )
        return False


def create_container_remote(remote_name, remote_url, package, policy_type, tag, logger,
                            replaces=None):
    """
    Creates or updates a container remote with the specified tag.

    If the remote does not exist, it is created with the provided tag. If the remote
    already exists, the function retrieves the current tags, checks if the new tag is
    already included, and updates the remote if necessary.

    Args:
        remote_name (str): The name of the container remote.
        remote_url (str): The URL of the container remote.
        package (str): The upstream package name.
        policy_type (str): The policy type for the remote (e.g., "immediate" or "on_demand").
        tag (str): The include to add: an image tag, or the catalog digest of
            a pinned image.
        logger (Logger): Logger instance for logging messages.
        replaces (str, optional): Include to remove, the tag of a pinned image.

    Returns:
        bool: True if the remote was successfully created or updated, False otherwise.
    """
    try:
        remote_name = validate_repository_id(remote_name)
        remote_url = validate_repository_url(remote_url)
        package = validate_container_reference(package)
        policy_type = validate_container_policy(policy_type)
        tag = validate_container_include(tag)
        # Check if the remote exists
        remote_exists, _remote_details = query_pulp_object(
            pulp_container_commands["show_remote"] % remote_name,
            logger,
            execute_command,
        )
        if remote_exists is None:
            logger.error("Unable to determine container remote state")
            return False
        if remote_exists is False:
            # If remote does not exist, create it with the provided tag
            command = build_container_remote_command(
                "create", name=remote_name, url=remote_url,
                upstream_name=package, policy=policy_type,
                include_tags=[tag],
            )
            result = execute_command(command, logger)
            if result:
                logger.info(f"Remote '{remote_name}' created successfully.")
                return True
            logger.error(f"Failed to create remote '{remote_name}'.")
            return False

        logger.info(f"Remote '{remote_name}' already exists. Updating include_tags.")
        # Retrieve existing tags
        existing_tags = extract_existing_tags(remote_name, logger)
        # If the include already exists, no update is needed
        if tag in existing_tags and replaces not in existing_tags:
            logger.info(
                f"Tag '{tag}' already exists for remote '{remote_name}'. No update needed."
            )
            return True
        # Append the new include, drop a replaced tag, and update
        new_tags = merge_remote_includes(existing_tags, tag, replaces)
        update_command = build_container_remote_command(
            "update", name=remote_name, url=remote_url,
            upstream_name=package, policy=policy_type,
            include_tags=new_tags,
        )
        result = execute_command(update_command, logger)
        if result:
            logger.info(f"Remote '{remote_name}' updated successfully with tags: {new_tags}")
            return True
        logger.error(f"Failed to update remote '{remote_name}'.")
        return False

    except Exception:  # pylint: disable=broad-exception-caught
        logger.error("Failed to create or update the container remote")
        return False


def get_repo_url_and_content(package):
    """
    Get the repository URL and content from a given package.
    Parameters:
        package (str): The package to extract the URL and content from.
    Returns:
        tuple: A tuple containing the repository URL and content.
    Raises:
        ValueError: If the package prefix is not supported.
    """
    package = validate_container_reference(package)
    patterns = {
        r"^(ghcr\.io)(:\d+)?(/.+)": "https://ghcr.io",
        r"^(docker\.io)(:\d+)?(/.+)": "https://registry-1.docker.io",
        r"^(quay\.io)(:\d+)?(/.+)": "https://quay.io",
        r"^(registry\.k8s\.io)(:\d+)?(/.+)": "https://registry.k8s.io",
        r"^(nvcr\.io)(:\d+)?(/.+)": "https://nvcr.io",
        r"^(public\.ecr\.aws)(:\d+)?(/.+)": "https://public.ecr.aws",
        r"^(gcr\.io)(:\d+)?(/.+)": "https://gcr.io",
    }
    for pattern, repo_url in patterns.items():
        match = re.match(pattern, package)
        if match:
            base_url = repo_url

            # If user provided a port, preserve it
            if match.group(2):
                base_url = f"{repo_url}{match.group(2)}"

            package_content = match.group(3).lstrip("/")
            return base_url, package_content

    raise ValueError("Unsupported public container registry")


def _process_configured_registry_image(
    package, version_variables, registry_context, policy_type, architecture,
    logger
):
    """Process one image from its exact catalog-mapped configured registry."""
    package_reference = validate_container_reference(package["package"])
    policy_type = validate_container_policy(policy_type)
    source_registry = package["source_registry"]
    package_content = get_image_path_for_registry(
        package_reference, source_registry, registry_context
    )
    package_content = validate_container_reference(package_content)
    # Keep the configuration key as the internal Pulp identity. The catalog
    # exposes the real endpoint, while an endpoint change should reconcile the
    # existing Pulp objects instead of creating duplicates.
    internal_reference = f"{source_registry}/{package_content}"
    repository_name = (
        f"container_repo_{internal_reference.replace('/', '_').replace(':', '_')}"
    )
    remote_name = (
        f"remote_{internal_reference.replace('/', '_').replace(':', '_')}"
    )
    repository_name = validate_repository_id(repository_name)
    remote_name = validate_repository_id(remote_name)
    package_identifier = package_reference

    tag_val = render_catalog_placeholders(
        package["tag"], version_variables, "configured registry image tag"
    )
    tag_val = validate_container_tag(tag_val)
    package_identifier += f":{package['tag']}"
    digest_val = _pinned_digest(package)
    include_val, replaced_tag = _remote_include(tag_val, digest_val)

    image_state = _image_ready(
        repository_name, tag_val, digest_val, logger, architecture
    )
    if image_state is None:
        raise RuntimeError("Container image state is unknown")
    if image_state is True:
        # Configured registries still reconcile their remote on every selected
        # run so credential, TLS, endpoint, policy, and tag-union changes are
        # not hidden by otherwise-ready Pulp content.
        with remote_creation_lock:
            result = create_or_update_configured_remote(
                remote_name,
                registry_context,
                package_content,
                policy_type,
                logger,
                tag=include_val,
                replaces=replaced_tag,
            )
        if not result:
            raise RuntimeError(f"Failed to reconcile remote: {remote_name}")
        logger.info(
            "Reusing image %s from Pulp; upstream validation and sync are "
            "not required.",
            package_identifier,
        )
        return "Success", package_identifier

    # A pinned image is synced by its digest, so the upstream tag need not
    # exist; a digest upstream no longer serves fails the sync itself.
    tag_valid = digest_val is not None or validate_tag_via_pulp_sync(
        image_name=package_reference,
        tag=tag_val,
        logger=logger,
        execute_command=execute_command,
        create_container_repository=create_container_repository,
        get_repo_url_and_content=get_repo_url_and_content,
        registry_context=registry_context,
        package_content=package_content,
        create_configured_remote=create_or_update_configured_remote,
    )
    if not tag_valid:
        logger.error(
            "SKIPPING: Tag '%s' does not exist upstream for %s.",
            tag_val, package["package"]
        )
        return "Skipped-InvalidTag", package_identifier

    with repository_creation_lock:
        result = create_container_repository(repository_name, logger)
    if result is False or (
        isinstance(result, dict) and result.get("returncode", 1) != 0
    ):
        raise RuntimeError(f"Failed to create repository: {repository_name}")

    # This lock is created before the worker pool and is therefore shared by
    # worker processes. It prevents concurrent tag updates from losing tags.
    with remote_creation_lock:
        result = create_or_update_configured_remote(
            remote_name,
            registry_context,
            package_content,
            policy_type,
            logger,
            tag=include_val,
            replaces=replaced_tag,
        )
        if not result:
            raise RuntimeError(f"Failed to reconcile remote: {remote_name}")

        image_state = _image_ready(
            repository_name, tag_val, digest_val, logger, architecture
        )
        if image_state is None:
            raise RuntimeError("Container image state is unknown")
        if image_state is True:
            logger.info("Image %s is already synchronized.", package_identifier)
            return "Success", package_identifier

        result = sync_container_repository(
            repository_name,
            remote_name,
            package_content,
            logger,
            tag=tag_val,
            architecture=architecture,
            digest=digest_val,
        )
        if result is False or (
            isinstance(result, dict) and result.get("returncode", 1) != 0
        ):
            _log_pinned_sync_failure(
                digest_val, package_identifier, registry_context["base_url"],
                logger,
            )
            raise RuntimeError(f"Failed to sync repository: {repository_name}")

    return "Success", package_identifier


def process_image(package, status_file_path, version_variables,
                  registry_contexts, docker_username, docker_secret_token,
                  architecture=None, logger=None):
    """
    Thread-safe image processing with readiness-first tag validation.

    ENFORCEMENTS:
    1. Ready Pulp content is reused before any upstream validation sync
    2. New or incomplete tags are validated before persistent synchronization
    3. Invalid tags are REJECTED (no fail-open)
    4. Remote-level locking prevents concurrent modifications
    5. Strict validation infrastructure requirements

    PRESERVED:
    - Repository naming (podman pull compatible)
    - Distribution naming
    - Remote naming (single remote per image)
    - Tag accumulation in remote

    THREAD SAFETY:
    - Operation lock on remote name ensures only one thread modifies a given remote
    - Different remotes can be processed in parallel
    - No rollback needed - validation gate prevents bad state

    Args:
        package (dict): The package to process.
        repo_store_path (str): The path to the repository store.
        status_file_path (str): The path to the status file.
        cluster_os_type (str): The type of the cluster operating system.
        cluster_os_version (str): The version of the cluster operating system.
        registry_contexts (dict): Configured registry contexts keyed by catalog registry.
        logger (Logger): The logger.
    Returns:
        str: "Success" if the image was processed successfully, "Failed" otherwise.
    """
    # Preserve the historic direct-call form whose final positional argument
    # was the logger. The parallel executor supplies the new architecture
    # value positionally and the logger by keyword.
    if logger is None and hasattr(architecture, "info"):
        logger = architecture
        architecture = None
    if logger is None:
        logger = logging.getLogger(__name__)
    logger.info(f"--- {process_image.__name__} START ---")
    status = "Success"
    result = False

    # Read container sync policy from config
    from ansible.module_utils.repo_manager.repo_settings import (
        _config, get_container_sync_policy
    )
    policy_type = get_container_sync_policy(_config)

    package_identifier = None
    tag_val = None

    try:
        package_reference = validate_container_reference(package.get("package"))
    except (TypeError, ValueError, KeyError):
        logger.error("Container image reference is invalid")
        write_status_to_file(
            status_file_path, "invalid-container-image",
            package.get("type", "image"), "Failed", logger, file_lock
        )
        return "Failed"

    if "tag" not in package:
        # Catalog images carry a tag and an optional digest. A pinned image is
        # synced by its digest and published under its tag, so both are needed.
        logger.error(
            "Container image %s has no tag; pinned images need tag and digest",
            package_reference,
        )
        write_status_to_file(
            status_file_path, package_reference, package.get("type", "image"),
            "Failed", logger, file_lock,
            error_message="Image entry has no tag; pinned images need tag and digest",
        )
        return "Failed"

    try:
        validated_tag = validate_container_tag(package["tag"])
    except (TypeError, ValueError):
        logger.error("Container image %s has invalid tag '%s'", package_reference, package.get("tag"))
        write_status_to_file(
            status_file_path, package_reference, package.get("type", "image"),
            "Failed", logger, file_lock,
            error_message="Image tag is invalid",
        )
        return "Failed"

    try:
        _pinned_digest(package)
    except ValueError:
        # Reject a mistyped digest before any download or Pulp change.
        logger.error(
            "Container image %s:%s has invalid digest '%s'; expected sha256: "
            "followed by 64 lowercase hex characters",
            package_reference, validated_tag, package.get("digest"),
        )
        write_status_to_file(
            status_file_path, f"{package_reference}:{validated_tag}",
            package.get("type", "image"), "Failed", logger, file_lock,
            error_message="Image digest is malformed; expected sha256: plus 64 hex characters",
        )
        return "Failed"

    source_registry = package.get("source_registry", "")
    registry_context = (registry_contexts or {}).get(source_registry)
    if registry_context:
        # Build full package identifier before try block
        # so it's available for error reporting if exception occurs
        package_identifier = f"{package_reference}:{package['tag']}"

        try:
            status, package_identifier = _process_configured_registry_image(
                package, version_variables, registry_context, policy_type,
                architecture, logger
            )
        except PinnedDigestMismatchError:
            status = DIGEST_MISMATCH_STATUS
            logger.error(
                "Image %s failed digest verification", package_identifier
            )
        except Exception:  # pylint: disable=broad-exception-caught
            status = "Failed"
            logger.error(
                "Failed to process configured registry image %s",
                package_identifier,
            )
        _write_image_status(
            status_file_path, package_identifier, package["type"], status, logger
        )
        logger.info(f"--- {process_image.__name__} END ---")
        return status

    if source_registry and not is_public_registry(source_registry):
        status = "Failed"
        package_identifier = package_reference
        logger.error(
            "Catalog registry '%s' has no configured registry context.", source_registry
        )
        write_status_to_file(
            status_file_path, package_identifier, package["type"], status, logger, file_lock
        )
        return status

    try:
        base_url, package_content = get_repo_url_and_content(package_reference)
        repo_name_prefix = "container_repo_"
        safe_reference = package_reference.replace('/', '_').replace(':', '_')
        repository_name = validate_repository_id(f"{repo_name_prefix}{safe_reference}")
        remote_name = validate_repository_id(f"remote_{safe_reference}")
        package_identifier = package_reference

        # Reject unsupported catalog syntax before creating or changing any
        # Pulp object. Configured-registry tags cross the same boundary in
        # _process_configured_registry_image before its first Pulp operation.
        tag_val = validate_container_tag(
            render_catalog_placeholders(
                package['tag'], version_variables, "public registry image tag"
            )
        )
        digest_val = _pinned_digest(package)
        include_val, replaced_tag = _remote_include(tag_val, digest_val)
        package_identifier += f":{package['tag']}"

        # A later OS/version/architecture context can reuse the same
        # physical multiarch Pulp image. Verify the exact reference, requested
        # platform, and serving distribution before contacting upstream.
        image_state = _image_ready(
            repository_name, tag_val, digest_val, logger, architecture
        )
        if image_state is None:
            raise RuntimeError("Container image state is unknown")
        if image_state is True:
            logger.info(
                "Reusing image %s from Pulp; upstream validation and sync "
                "are not required.",
                package_identifier,
            )
            write_status_to_file(
                status_file_path, package_identifier, package['type'],
                "Success", logger, file_lock
            )
            return "Success"

        if digest_val:
            # The digest decides what is synced; the upstream tag may have
            # moved. A digest upstream no longer serves fails the sync itself.
            logger.info(
                "Syncing pinned image %s by digest %s from %s",
                package_identifier, digest_val, base_url,
            )
            tag_valid = True
        else:
            logger.info(f"Validating tag '{tag_val}' for {package['package']}...")
            tag_valid = validate_tag_via_pulp_sync(
                image_name=package_reference,
                tag=tag_val,
                logger=logger,
                execute_command=execute_command,
                create_container_repository=create_container_repository,
                get_repo_url_and_content=get_repo_url_and_content
            )
        if not tag_valid:
            logger.error(
                f"SKIPPING: Tag '{tag_val}' does not exist upstream "
                f"for {package['package']}."
            )
            status = "Skipped-InvalidTag"
            write_status_to_file(
                status_file_path, package_identifier, package['type'],
                status, logger, file_lock
            )
            return status

        # Create container repository first (must exist before idempotency check)
        with repository_creation_lock:
            result = create_container_repository(repository_name, logger)
        if result is False or (isinstance(result, dict) and result.get("returncode", 1) != 0):
            raise RuntimeError(f"Failed to create repository: {repository_name}")

        with remote_creation_lock:
            # Recheck after upstream validation in case another caller made
            # the shared repository ready while validation was in progress.
            image_state = _image_ready(
                repository_name, tag_val, digest_val, logger, architecture
            )
            if image_state is None:
                raise RuntimeError("Container image state is unknown")
            if image_state is True:
                logger.info(f"Image {package_identifier} already synced. Skipping.")
                write_status_to_file(
                    status_file_path, package_identifier, package['type'],
                    "Success", logger, file_lock
                )
                return "Success"

            if package['package'].startswith('docker.io/') and docker_username and docker_secret_token:
                result = create_container_remote_with_auth(
                    remote_name, base_url, package_content, policy_type,
                    include_val, logger, docker_username, docker_secret_token,
                    replaces=replaced_tag,
                )
            else:
                result = create_container_remote(
                    remote_name, base_url, package_content, policy_type,
                    include_val, logger, replaces=replaced_tag,
                )

            if result is False or (isinstance(result, dict) and result.get("returncode", 1) != 0):
                raise RuntimeError(f"Failed to create remote: {remote_name}")

            # Sync and distribute (inside operation lock). A pinned image is
            # synced by digest, checked for the target architecture, and then
            # published under its catalog tag.
            result = sync_container_repository(
                repository_name, remote_name, package_content, logger,
                tag=tag_val, architecture=architecture, digest=digest_val
            )
            if result is False or (isinstance(result, dict) and result.get("returncode", 1) != 0):
                _log_pinned_sync_failure(
                    digest_val, package_identifier, base_url, logger
                )
                raise RuntimeError(f"Failed to sync repository: {repository_name}")

    except PinnedDigestMismatchError:
        status = DIGEST_MISMATCH_STATUS
        logger.error("Image %s failed digest verification", package_identifier)
    except Exception:  # pylint: disable=broad-exception-caught
        status = "Failed"
        logger.error("Failed to process the container image")

    _write_image_status(
        status_file_path, package_identifier, package['type'], status, logger
    )
    logger.info(f"--- {process_image.__name__} END ---")
    return status
