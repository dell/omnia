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
# pylint: disable=import-error,no-name-in-module,line-too-long,broad-exception-caught
# pylint: disable=no-else-return,too-many-locals,too-many-nested-blocks
# pylint: disable=too-many-return-statements,too-many-branches,too-many-statements

"""
Container repository utilities for Pulp operations.

This module provides functions for creating, syncing, and managing
container repositories and distributions in Pulp.
"""

import json
import multiprocessing
import re
from ansible.module_utils.repo_manager.container_platform import (
    verify_container_reference,
)
from ansible.module_utils.repo_manager.parse_and_download import execute_command
from ansible.module_utils.repo_manager.pulp_object_state import query_pulp_object
from ansible.module_utils.repo_manager.pulp_commands import pulp_container_commands
from ansible.module_utils.repo_manager.security_utils import (
    validate_container_digest,
    validate_container_include,
    validate_container_reference,
    validate_container_tag,
    validate_repository_id,
)
remote_creation_lock = multiprocessing.Lock()
repository_creation_lock = multiprocessing.Lock()

# Per-distribution locks for container operations
_container_distribution_locks = {}
_container_dist_locks_lock = multiprocessing.Lock()

_REPOSITORY_VERSION_NUMBER = re.compile(r"/versions/(\d+)/$")
_PULP_DIGEST_SYNC_HINT = (
    "Syncing pinned digest %s needs pulp_container 2.28.0 or later; an older "
    "Pulp syncs nothing for a digest"
)


class PinnedDigestMismatchError(RuntimeError):
    """A pinned digest was synced but does not serve the target architecture."""


def get_container_distribution_lock(dist_name):
    """
    Get or create lock for specific container distribution.

    This allows different container distributions to be processed in parallel
    while preventing race conditions for the same distribution.

    Args:
        dist_name (str): The distribution name to get a lock for.

    Returns:
        Lock: The lock for this specific distribution.
    """
    with _container_dist_locks_lock:
        if dist_name not in _container_distribution_locks:
            _container_distribution_locks[dist_name] = multiprocessing.Lock()
        return _container_distribution_locks[dist_name]


def create_container_repository(repo_name, logger):
    """
    Creates a container repository.
    Args:
        repo_name (str): The name of the repository.
    Returns:
        bool: True if the repository was created successfully or already exists,
              False if there was an error.
    """
    try:
        repo_name = validate_repository_id(repo_name)
        present, _details = query_pulp_object(
            pulp_container_commands["show_repository"] % repo_name,
            logger,
            execute_command,
        )
        if present is None:
            logger.error("Unable to determine container repository state")
            return False
        if present is False:
            command = pulp_container_commands["create_repository"] % repo_name
            result = execute_command(command, logger)
            logger.info(f"Repository created successfully: {repo_name}")
            return result
        logger.info(f"Repository {repo_name} already exists.")
        return True
    except Exception:
        logger.error("Failed to create the container repository")
        return False


def extract_existing_tags(remote_name, logger):
    """
    Extracts existing include_tags from a container remote.
    Args:
        remote_name (str): The name of the remote.
    Returns:
        list: A list of existing tags, or an empty list if an error occurs.
    """
    try:
        remote_name = validate_repository_id(remote_name)
        command = pulp_container_commands["list_remote_tags"] % remote_name
        present, remotes = query_pulp_object(command, logger, execute_command)
        if present is not True:
            logger.error("Failed to fetch remote tags.")
            raise ValueError("Container remote tag state is unknown")
        if not isinstance(remotes, list) or len(remotes) == 0:
            logger.error("Unexpected data format for remote tags.")
            raise ValueError("Container remote tag response is invalid")

        # pulp-cli exposes ContainerRemote.include_tags as ``includes``.
        # Keep the old key as a compatibility alias for older responses.
        return remotes[0].get("includes", remotes[0].get("include_tags", []))

    except ValueError:
        raise
    except (AttributeError, TypeError) as error:
        logger.error("Failed to extract container remote tags")
        raise ValueError("Container remote tag state is unknown") from error
    except Exception as error:
        logger.error("Failed to extract container remote tags")
        raise ValueError("Container remote tag state is unknown") from error


def merge_remote_includes(existing, include, replaces=None):
    """Return remote includes with ``include`` added and ``replaces`` removed.

    A pinned image is synced by its digest, so the tag it replaces is dropped
    from the remote: an upstream tag that moves can then no longer be synced
    into the repository.
    """
    values = [
        validate_container_include(value)
        for value in existing if value != replaces
    ]
    return list(dict.fromkeys(values + [validate_container_include(include)]))


def create_container_distribution(repo_name, package_content, logger):
    """
    Create or update a distribution for a repository.

    Args:
        repo_name (str): The name of the repository.
        package_content (str): The content of the package.
        logger (logging.Logger): The logger instance.
    Returns:
        bool: True if the distribution is created or updated successfully, False otherwise.
    Raises:
        Exception: If there is an error creating or updating the distribution.
    """
    try:
        repo_name = validate_repository_id(repo_name)
        package_content = validate_container_reference(package_content)
        # Get lock for this specific distribution
        dist_lock = get_container_distribution_lock(repo_name)

        with dist_lock:
            repository_present, repository_details = query_pulp_object(
                pulp_container_commands["show_repository"] % repo_name,
                logger,
                execute_command,
            )
            if repository_present is not True or not isinstance(
                    repository_details, dict):
                logger.error("Unable to verify container repository state")
                return False
            expected_repository = repository_details.get("pulp_href")
            if not isinstance(expected_repository, str) or not expected_repository:
                logger.error("Container repository has no Pulp href")
                return False

            present, _details = query_pulp_object(
                pulp_container_commands["show_distribution"] % repo_name,
                logger,
                execute_command,
            )
            if present is None:
                logger.error("Unable to determine container distribution state")
                return False
            if present is False:
                command = pulp_container_commands["distribution_create"] % (
                    repo_name, repo_name, package_content,
                )
            else:
                command = pulp_container_commands["distribution_update"] % (
                    repo_name, repo_name, package_content,
                )
            if not execute_command(command, logger):
                return False
            verified, details = query_pulp_object(
                pulp_container_commands["show_distribution"] % repo_name,
                logger,
                execute_command,
            )
            if verified is not True or not isinstance(details, dict):
                logger.error("Unable to verify container distribution state")
                return False
            if details.get("repository") != expected_repository:
                logger.error(
                    "Container distribution does not reference its repository"
                )
                return False
            return True
    except Exception:
        logger.error("Failed to create the container distribution")
        return False


def sync_container_repository(
        repo_name, remote_name, package_content, logger, tag=None,
        architecture=None, digest=None):
    """
    Synchronizes and distribute container repository with a remote.
    Args:
        repo_name (str): The name of the repository.
        remote_name (str): The name of the remote.
        package_content (str): Upstream name.
        logger: Logger instance.
        tag (str, optional): The tag to validate in repository content. For a
            pinned image, the tag that is set on the pinned digest.
        digest (str, optional): The pinned digest. The remote syncs this
            digest; it must be present for the target architecture, and
            ``tag`` is then set on it in Pulp before the repository is
            distributed.
    Returns:
        bool: True if the synchronization is successful, False otherwise.
    """
    try:
        repo_name = validate_repository_id(repo_name)
        remote_name = validate_repository_id(remote_name)
        package_content = validate_container_reference(package_content)
        if tag is not None:
            if str(tag).startswith("sha256:"):
                tag = validate_container_digest(tag)
            else:
                tag = validate_container_tag(tag)
        if digest is not None:
            digest = validate_container_digest(digest)
        logger.info(f"Getting repository version before sync for {repo_name}")
        verify_command = (
            pulp_container_commands["show_repository"] % repo_name
        )
        verify_result_before = execute_command(verify_command, logger, type_json=True)

        version_before = None
        if (verify_result_before and isinstance(verify_result_before, dict) and
                "stdout" in verify_result_before):
            repo_data_before = verify_result_before["stdout"]
            if isinstance(repo_data_before, dict):
                version_before = repo_data_before.get("latest_version_href")
                logger.info(f"Repository version before sync: {version_before}")

        command = pulp_container_commands["sync_repository"] % (
            repo_name, remote_name,
        )
        result = execute_command(command, logger)
        if result is False or (isinstance(result, dict) and result.get("returncode", 1) != 0):
            logger.error(f"Sync command failed for repository {repo_name}")
            if digest is not None:
                logger.error(
                    "The registry may no longer serve pinned digest %s", digest
                )
                logger.error(_PULP_DIGEST_SYNC_HINT, digest)
            return False

        logger.info(f"Validating sync result for repository {repo_name}")
        repository_state, repo_data_after = query_pulp_object(
            verify_command, logger, execute_command
        )
        if repository_state is not True or not isinstance(repo_data_after, dict):
            logger.error("Unable to verify repository after container sync")
            return False
        version_after = repo_data_after.get("latest_version_href")
        logger.info(f"Repository version after sync: {version_after}")
        if (
                not isinstance(version_after, str)
                or version_after.endswith("/versions/0/")):
            logger.error(
                "Sync completed but no content was downloaded for %s",
                repo_name,
            )
            if digest is not None:
                logger.error(_PULP_DIGEST_SYNC_HINT, digest)
            return False
        if digest is not None:
            digest_state = verify_container_reference(
                version_after, digest, architecture, logger, execute_command
            )
            if digest_state is not True:
                logger.error(
                    "Pinned digest '%s' is %s after sync; it does not serve "
                    "the target architecture %s",
                    digest,
                    "unknown" if digest_state is None else "absent or incompatible",
                    architecture or "(unspecified)",
                )
                if digest_state is None:
                    return False
                logger.error(_PULP_DIGEST_SYNC_HINT, digest)
                if not rollback_failed_digest_sync(
                        repo_name, remote_name, digest, version_before,
                        version_after, logger):
                    logger.error(
                        "Automatic removal of the failed download from %s did "
                        "not complete; remove it with cleanup_repos "
                        "(cleanup_containers=<image>) before rerunning",
                        repo_name,
                    )
                raise PinnedDigestMismatchError(repo_name)
            if tag is not None:
                version_after = tag_pinned_digest(
                    repo_name, tag, digest, architecture, logger
                )
                if version_after is None:
                    return False
        elif tag is not None:
            reference_state = verify_container_reference(
                version_after, tag, architecture, logger, execute_command
            )
            if reference_state is not True:
                logger.error(
                    "Container reference '%s' is %s after sync",
                    tag,
                    "unknown" if reference_state is None else "absent or incompatible",
                )
                return False
        logger.info(
            "Sync validation successful: repository %s version changed "
            "from %s to %s",
            repo_name,
            version_before,
            version_after,
        )
        result = create_container_distribution(repo_name, package_content, logger)
        return result
    except PinnedDigestMismatchError:
        raise
    except Exception:
        logger.error("Failed to synchronize the container repository")
        return False


def tag_pinned_digest(repo_name, tag, digest, architecture, logger):
    """Set the catalog tag on a pinned digest in Pulp and verify it.

    Nodes that pull by tag then receive the pinned image, whatever the
    upstream tag points to now.

    Returns:
        str | None: The repository version that serves the tag, or ``None``
        when the tag could not be set or verified.
    """
    repo_name = validate_repository_id(repo_name)
    tag = validate_container_tag(tag)
    digest = validate_container_digest(digest)
    if not execute_command(
            pulp_container_commands["tag_repository"] % (repo_name, tag, digest),
            logger):
        logger.error("Unable to set tag '%s' on pinned digest %s", tag, digest)
        return None
    state, details = query_pulp_object(
        pulp_container_commands["show_repository"] % repo_name,
        logger,
        execute_command,
    )
    version = details.get("latest_version_href") if (
        state is True and isinstance(details, dict)) else None
    if not isinstance(version, str) or verify_container_reference(
            version, tag, architecture, logger, execute_command,
            expected_digest=digest) is not True:
        logger.error("Tag '%s' does not point to pinned digest %s", tag, digest)
        return None
    logger.info("Tag '%s' set on pinned digest %s in %s", tag, digest, repo_name)
    return version


def _delete_if_present(show_command, delete_command, logger):
    """Delete one Pulp object; an object that is already absent is success."""
    present, _details = query_pulp_object(show_command, logger, execute_command)
    if present is False:
        return True
    if present is not True:
        return False
    return bool(execute_command(delete_command, logger))


def _delete_new_image(repo_name, remote_name, logger):
    """Delete the Pulp objects of an image whose first sync failed.

    The caller holds the image's remote lock, so no sibling tag sync is in
    flight while these objects are deleted.
    """
    results = [
        _delete_if_present(
            pulp_container_commands["show_distribution"] % repo_name,
            pulp_container_commands["delete_distribution"] % repo_name,
            logger,
        ),
        _delete_if_present(
            pulp_container_commands["show_remote"] % remote_name,
            pulp_container_commands["delete_remote"] % remote_name,
            logger,
        ),
        _delete_if_present(
            pulp_container_commands["show_repository"] % repo_name,
            pulp_container_commands["delete_repository"] % repo_name,
            logger,
        ),
    ]
    if all(results):
        logger.info("Deleted new image %s from Pulp after digest mismatch", repo_name)
        return True
    logger.error("Unable to delete every Pulp object of new image %s", repo_name)
    return False


def _remove_failed_tag_from_remote(remote_name, tag, logger):
    """Stop the remote syncing a tag whose download failed verification.

    Without this, the next sync of another tag of the same image would pull
    the failed tag again and publish it unverified, whether or not the tag
    already had an earlier copy in Pulp. Any earlier copy stays in Pulp and
    the next run of the failed tag adds it back to the remote.
    """
    existing_tags = extract_existing_tags(remote_name, logger)
    if tag not in existing_tags:
        return True
    remaining_tags = [value for value in existing_tags if value != tag]
    if not remaining_tags:
        # An empty include list would make the remote sync every upstream tag.
        logger.warning("Remote %s would have no tags left; tags unchanged", remote_name)
        return False
    if not execute_command(
            pulp_container_commands["update_remote_include_tags"] % (
                remote_name, json.dumps(remaining_tags)),
            logger):
        logger.error("Unable to remove tag '%s' from remote %s", tag, remote_name)
        return False
    logger.info("Removed tag '%s' from remote %s", tag, remote_name)
    return True


def _pin_distribution(repo_name, version_number, logger):
    """Serve one repository version so the newer failed version can be removed.

    Pulp refuses to destroy a version that a distribution is serving, and a
    distribution that follows the repository serves the newest version.

    Returns:
        bool | None: True when pinned, False when no distribution exists and
        None when the state is unknown or the update failed.
    """
    present, _details = query_pulp_object(
        pulp_container_commands["show_distribution"] % repo_name,
        logger,
        execute_command,
    )
    if present is not True:
        return present
    if not execute_command(
            pulp_container_commands["distribution_pin_version"] % (
                repo_name, repo_name, version_number),
            logger):
        return None
    return True


def _drop_failed_tag(remote_name, tag, logger):
    """Remove the failed tag from the remote; False when cleanup is incomplete."""
    try:
        return _remove_failed_tag_from_remote(remote_name, tag, logger)
    except ValueError:
        logger.warning("Unable to read the tags of remote %s", remote_name)
        return False


def rollback_failed_digest_sync(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        repo_name, remote_name, tag, version_before, version_after, logger):
    """Remove the download of a sync whose pinned digest did not match.

    Only the repository version created by that sync is destroyed, so the
    repository returns to its state before the sync and the distribution
    serves that state again. Tags that were already in Pulp are kept. An image
    that had no content before the sync is deleted from Pulp entirely. Disk
    space is reclaimed by the orphan cleanup that runs after all workers end.

    Returns:
        bool: True when Pulp no longer holds the failed download.
    """
    if isinstance(version_before, str) and version_after == version_before:
        # The sync added no repository version, but the remote may still
        # include the failed tag, so a sibling tag sync could pull it again.
        logger.info("Sync added no new content to %s; no version to remove", repo_name)
        return _drop_failed_tag(remote_name, tag, logger)
    match = _REPOSITORY_VERSION_NUMBER.search(version_after or "")
    if not isinstance(version_before, str) or not match or match.group(1) == "0":
        logger.warning("No new repository version of %s can be removed", repo_name)
        return False
    version_number = match.group(1)
    previous_match = _REPOSITORY_VERSION_NUMBER.search(version_before)
    if not previous_match:
        logger.warning("Previous version of %s is unreadable", repo_name)
        return False
    pinned = _pin_distribution(repo_name, previous_match.group(1), logger)
    if pinned is None:
        logger.error("Unable to stop the distribution of %s serving the failed download", repo_name)
        return False
    if not execute_command(
            pulp_container_commands["destroy_repository_version"] % (
                repo_name, version_number),
            logger):
        # A pinned distribution keeps serving the previous version, and the
        # next readiness check reports the image incomplete.
        logger.error(
            "Unable to remove version %s of %s", version_number, repo_name
        )
        return False
    if pinned and not execute_command(
            pulp_container_commands["distribution_follow_repository"] % (
                repo_name, repo_name),
            logger):
        logger.warning(
            "Distribution of %s still serves the restored version directly", repo_name
        )
    state, details = query_pulp_object(
        pulp_container_commands["show_repository"] % repo_name,
        logger,
        execute_command,
    )
    restored = details.get("latest_version_href") if (
        state is True and isinstance(details, dict)) else None
    if restored != version_before:
        logger.error("Repository %s was not restored to %s", repo_name, version_before)
        return False
    logger.info(
        "Removed version %s of %s after digest mismatch; restored %s",
        version_number, repo_name, version_before,
    )
    if version_before.endswith("/versions/0/"):
        return _delete_new_image(repo_name, remote_name, logger)
    return _drop_failed_tag(remote_name, tag, logger)
