# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Tests for container readiness, tag union and fail-closed query handling."""

# pylint: disable=protected-access

import unittest
from unittest.mock import Mock, patch

import source_loader  # noqa: F401  # pylint: disable=unused-import

from ansible.module_utils.repo_manager import (
    container_platform, container_repo_utils, download_image, process_parallel,
    user_image_utility,
)


DIGEST = "sha256:" + ("a" * 64)
OTHER_DIGEST = "sha256:" + ("b" * 64)
PINNED_PUBLIC = {
    "type": "image",
    "package": "docker.io/library/example",
    "tag": "1.0",
    "digest": DIGEST,
    "source_registry": "docker.io",
}


class ContainerReconciliationTests(unittest.TestCase):
    """Model ready, incomplete and unknown Pulp container states."""

    def setUp(self):
        self.logger = Mock()

    def test_ready_tag_and_distribution_are_reused(self):
        """A tag with a serving distribution performs no repair."""
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[
                {
                    "success": True,
                    "stdout": {"latest_version_href": "/repos/1/versions/2/"},
                },
                {"success": True, "stdout": {"results": [{"name": "1.0"}]}},
                {"success": True, "stdout": {"name": "repo"}},
            ],
        ) as execute:
            ready = download_image._image_already_synced("repo", "1.0", self.logger)
        self.assertTrue(ready)
        self.assertEqual(execute.call_count, 3)

    def test_missing_tag_is_incomplete(self):
        """An existing repository without the requested tag needs repair."""
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[
                {
                    "success": True,
                    "stdout": {"latest_version_href": "/repos/1/versions/2/"},
                },
                {"success": True, "stdout": {"results": []}},
            ],
        ):
            ready = download_image._image_already_synced("repo", "1.0", self.logger)
        self.assertFalse(ready)

    def test_missing_distribution_is_incomplete(self):
        """Content without a pullable distribution is not ready."""
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[
                {
                    "success": True,
                    "stdout": {"latest_version_href": "/repos/1/versions/2/"},
                },
                {"success": True, "stdout": {"results": [{"name": "1.0"}]}},
                {
                    "success": False,
                    "returncode": 1,
                    "stderr": "404 distribution does not exist",
                },
            ],
        ):
            ready = download_image._image_already_synced("repo", "1.0", self.logger)
        self.assertFalse(ready)

    def test_distribution_must_reference_current_repository_state(self):
        """Existence alone does not prove the distribution is current."""
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[
                {
                    "success": True,
                    "stdout": {"latest_version_href": "/repos/1/versions/2/"},
                },
                {"success": True, "stdout": {"results": [{"name": "1.0"}]}},
                {
                    "success": True,
                    "stdout": {"name": "repo", "repository": "/repos/other/"},
                },
            ],
        ):
            ready = download_image._image_already_synced(
                "repo", "1.0", self.logger
            )
        self.assertFalse(ready)

    def test_direct_manifest_requires_target_architecture(self):
        """A direct image manifest must match the selected node CPU."""
        responses = [
            {
                "success": True,
                "stdout": {"latest_version_href": "/repos/1/versions/2/"},
            },
            {
                "success": True,
                "stdout": {
                    "results": [{"tagged_manifest": "/manifests/amd64/"}]
                },
            },
            {
                "success": True,
                "stdout": {"architecture": "amd64", "os": "linux"},
            },
            {
                "success": True,
                "stdout": {"repository": "/repos/1/"},
            },
        ]
        with patch.object(
                download_image, "execute_command", side_effect=responses):
            ready = download_image._image_already_synced(
                "repo", "1.0", self.logger, "x86_64"
            )
        self.assertTrue(ready)

    def test_wrong_container_architecture_is_incomplete(self):
        """An amd64-only image is not ready for an aarch64 context."""
        responses = [
            {
                "success": True,
                "stdout": {"latest_version_href": "/repos/1/versions/2/"},
            },
            {
                "success": True,
                "stdout": {
                    "results": [{"tagged_manifest": "/manifests/amd64/"}]
                },
            },
            {
                "success": True,
                "stdout": {"architecture": "amd64", "os": "linux"},
            },
        ]
        with patch.object(
                download_image, "execute_command", side_effect=responses):
            ready = download_image._image_already_synced(
                "repo", "1.0", self.logger, "aarch64"
            )
        self.assertFalse(ready)

    def test_multiarch_index_supports_arm64_context(self):
        """A manifest list is ready when one child is Linux arm64."""
        responses = [
            {
                "success": True,
                "stdout": {"latest_version_href": "/repos/1/versions/2/"},
            },
            {
                "success": True,
                "stdout": {
                    "results": [{"tagged_manifest": "/manifests/index/"}]
                },
            },
            {
                "success": True,
                "stdout": {
                    "listed_manifests": [
                        "/manifests/amd64/", "/manifests/arm64/"
                    ]
                },
            },
            {
                "success": True,
                "stdout": {"architecture": "amd64", "os": "linux"},
            },
            {
                "success": True,
                "stdout": {"architecture": "arm64", "os": "linux"},
            },
            {
                "success": True,
                "stdout": {"repository": "/repos/1/"},
            },
        ]
        with patch.object(
                download_image, "execute_command", side_effect=responses):
            ready = download_image._image_already_synced(
                "repo", "1.0", self.logger, "aarch64"
            )
        self.assertTrue(ready)

    def test_digest_only_image_is_rejected_before_pulp_mutation(self):
        """A digest without a tag cannot mirror every upstream tag."""
        package = {
            "type": "image",
            "package": "docker.io/library/example",
            "digest": DIGEST,
        }
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "create_container_repository"
        ) as create_repository, patch.object(
            download_image, "sync_container_repository"
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            result = download_image.process_image(
                package, "/tmp/status.csv", {}, {}, "", "", "aarch64",
                self.logger,
            )
        self.assertEqual(result, "Failed")
        create_repository.assert_not_called()
        sync.assert_not_called()
        self.assertEqual(write_status.call_args.args[3], "Failed")

    def test_pinned_public_image_ready_check_requires_tag_and_digest(self):
        """A pinned image is ready only when its tag points to the pinned digest."""
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", return_value=True
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync"
        ) as validate_tag, patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            result = download_image.process_image(
                dict(PINNED_PUBLIC), "/tmp/status.csv", {}, {}, "", "",
                "x86_64", self.logger,
            )
        self.assertEqual(result, "Success")
        ready.assert_called_once()
        self.assertEqual(ready.call_args.args[1], "1.0")
        self.assertEqual(ready.call_args.kwargs["expected_digest"], DIGEST)
        validate_tag.assert_not_called()
        self.assertEqual(
            write_status.call_args.args[1], "docker.io/library/example:1.0"
        )

    def test_pinned_public_image_syncs_by_digest(self):
        """A pinned public image syncs its digest, not its upstream tag."""
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", side_effect=[False, False]
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ) as validate_tag, patch.object(
            download_image, "create_container_repository", return_value=True
        ), patch.object(
            download_image, "create_container_remote", return_value=True
        ) as create_remote, patch.object(
            download_image, "sync_container_repository", return_value=True
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ):
            result = download_image.process_image(
                dict(PINNED_PUBLIC), "/tmp/status.csv", {}, {}, "", "",
                "aarch64", self.logger,
            )
        self.assertEqual(result, "Success")
        self.assertEqual(
            [call.args[1] for call in ready.call_args_list], ["1.0", "1.0"]
        )
        validate_tag.assert_not_called()
        self.assertEqual(create_remote.call_args.args[4], DIGEST)
        self.assertEqual(create_remote.call_args.kwargs["replaces"], "1.0")
        self.assertEqual(sync.call_args.kwargs["tag"], "1.0")
        self.assertEqual(sync.call_args.kwargs["digest"], DIGEST)
        self.assertEqual(sync.call_args.kwargs["architecture"], "aarch64")

    def test_pinned_configured_image_syncs_by_digest(self):
        """A pinned configured-registry image syncs its digest, not its tag."""
        package = {
            "type": "image",
            "package": "registry.example/team/example",
            "tag": "1.0",
            "digest": DIGEST,
            "source_registry": "private",
        }
        registry_context = {
            "name": "private",
            "base_url": "https://registry.example",
            "auth_type": "none",
            "tls": {},
        }
        with patch.object(
            download_image, "_image_already_synced", side_effect=[False, False]
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ) as validate_tag, patch.object(
            download_image, "create_container_repository", return_value=True
        ), patch.object(
            download_image, "create_or_update_configured_remote", return_value=True
        ) as reconcile_remote, patch.object(
            download_image, "sync_container_repository", return_value=True
        ) as sync:
            result = download_image._process_configured_registry_image(
                package, {}, registry_context, "on_demand", "x86_64",
                self.logger,
            )
        self.assertEqual(
            result, ("Success", "registry.example/team/example:1.0")
        )
        self.assertEqual(
            [call.args[1] for call in ready.call_args_list], ["1.0", "1.0"]
        )
        validate_tag.assert_not_called()
        self.assertEqual(reconcile_remote.call_args.kwargs["tag"], DIGEST)
        self.assertEqual(reconcile_remote.call_args.kwargs["replaces"], "1.0")
        self.assertEqual(sync.call_args.kwargs["tag"], "1.0")
        self.assertEqual(sync.call_args.kwargs["digest"], DIGEST)

    def _sync_with_reference_states(self, states, execute=None):
        with patch.object(
            container_repo_utils, "execute_command",
            side_effect=execute,
            return_value={
                "returncode": 0,
                "stdout": {"latest_version_href": "/repos/1/versions/1/"},
            },
        ) as self.execute, patch.object(
            container_repo_utils, "query_pulp_object",
            return_value=(True, {"latest_version_href": "/repos/1/versions/2/"}),
        ), patch.object(
            container_repo_utils, "verify_container_reference",
            side_effect=states,
        ) as verify, patch.object(
            container_repo_utils, "create_container_distribution",
            return_value=True,
        ) as distribute:
            result = container_repo_utils.sync_container_repository(
                "repo", "remote", "library/example", self.logger,
                tag="1.0", architecture="x86_64", digest=DIGEST,
            )
        return result, verify, distribute

    def test_sync_rolls_back_digest_without_target_architecture(self):
        """A synced digest that lacks the node CPU is rolled back, not published."""
        with patch.object(
            container_repo_utils, "rollback_failed_digest_sync",
            return_value=True,
        ) as rollback, self.assertRaises(
            container_repo_utils.PinnedDigestMismatchError
        ):
            self._sync_with_reference_states([False])
        rollback.assert_called_once_with(
            "repo", "remote", DIGEST, "/repos/1/versions/1/",
            "/repos/1/versions/2/", self.logger,
        )

    def test_sync_reports_mismatch_when_rollback_fails(self):
        """A failed rollback still fails the image as a digest mismatch."""
        with patch.object(
            container_repo_utils, "rollback_failed_digest_sync",
            return_value=False,
        ), self.assertRaises(container_repo_utils.PinnedDigestMismatchError):
            self._sync_with_reference_states([False])

    def test_sync_unknown_digest_state_changes_nothing(self):
        """Unreadable Pulp state fails the image without touching Pulp."""
        with patch.object(
            container_repo_utils, "rollback_failed_digest_sync"
        ) as rollback:
            result, verify, distribute = self._sync_with_reference_states(
                [True, None]
            )
        self.assertFalse(result)
        self.assertEqual(verify.call_args.args[1], "1.0")
        self.assertEqual(verify.call_args.kwargs["expected_digest"], DIGEST)
        self.assertEqual(verify.call_args.args[2], "x86_64")
        rollback.assert_not_called()
        distribute.assert_not_called()

    def _rollback(self, version_before, executes, queries, tag_state=True,
                  remote_tags=None):
        with patch.object(
            container_repo_utils, "execute_command", side_effect=executes,
        ) as execute, patch.object(
            container_repo_utils, "query_pulp_object", side_effect=queries,
        ), patch.object(
            container_repo_utils, "verify_container_reference",
            return_value=tag_state,
        ), patch.object(
            container_repo_utils, "extract_existing_tags",
            return_value=remote_tags or [],
        ):
            result = container_repo_utils.rollback_failed_digest_sync(
                "repo", "remote", "1.0", version_before,
                "/repos/1/versions/3/", self.logger,
            )
        return result, [call.args[0] for call in execute.call_args_list]

    def test_rollback_keeps_earlier_tags_of_existing_image(self):
        """Only the failed version is destroyed; the tag's old copy stays."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}],
            [(False, None),
             (True, {"latest_version_href": "/repos/1/versions/2/"})],
            tag_state=True,
        )
        self.assertTrue(result)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][1:4], ["container", "repository", "version"])
        self.assertEqual(commands[0][-4:], ["--repository", "repo", "--version", "3"])

    def test_rollback_removes_new_failed_tag_from_remote(self):
        """A tag with no earlier copy is removed so other tags cannot pull it."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}, {"returncode": 0}],
            [(False, None),
             (True, {"latest_version_href": "/repos/1/versions/2/"})],
            tag_state=False,
            remote_tags=["0.9", "1.0"],
        )
        self.assertTrue(result)
        self.assertEqual(
            commands[1][1:], [
                "container", "remote", "update", "--name", "remote",
                "--include-tags", '["0.9"]',
            ],
        )

    def test_rollback_never_leaves_remote_without_tags(self):
        """An empty include list would mirror every upstream tag."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}],
            [(False, None),
             (True, {"latest_version_href": "/repos/1/versions/2/"})],
            tag_state=False,
            remote_tags=["1.0"],
        )
        self.assertFalse(result)
        self.assertEqual(len(commands), 1)

    def test_rollback_reports_failure_when_remote_update_fails(self):
        """The operator hint is logged when the remote keeps the failed tag."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}, False],
            [(False, None),
             (True, {"latest_version_href": "/repos/1/versions/2/"})],
            remote_tags=["0.9", "1.0"],
        )
        self.assertFalse(result)
        self.assertEqual(len(commands), 2)

    def test_rollback_removes_failed_tag_even_with_earlier_copy(self):
        """A sibling tag sync must not pull the moved tag again."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}, {"returncode": 0}],
            [(False, None),
             (True, {"latest_version_href": "/repos/1/versions/2/"})],
            tag_state=True,
            remote_tags=["0.9", "1.0"],
        )
        self.assertTrue(result)
        self.assertEqual(commands[1][-2:], ["--include-tags", '["0.9"]'])

    def test_malformed_digest_status_carries_error_message(self):
        """The status file explains why a malformed digest failed."""
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            download_image.process_image(
                dict(PINNED_PUBLIC, digest=DIGEST[:-3]), "/tmp/status.csv",
                {}, {}, "", "", "x86_64", self.logger,
            )
        self.assertIn("malformed", write_status.call_args.kwargs["error_message"])

    def test_missing_tag_status_carries_error_message(self):
        """The status file explains why an untagged image failed."""
        package = {k: v for k, v in PINNED_PUBLIC.items() if k != "tag"}
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            download_image.process_image(
                package, "/tmp/status.csv", {}, {}, "", "", "x86_64", self.logger,
            )
        self.assertIn("no tag", write_status.call_args.kwargs["error_message"])

    def test_rollback_deletes_new_image_entirely(self):
        """An image whose first sync failed is removed from Pulp."""
        result, commands = self._rollback(
            "/repos/1/versions/0/",
            [{"returncode": 0}, {"returncode": 0}, {"returncode": 0}],
            [
                (False, None),
                (True, {"latest_version_href": "/repos/1/versions/0/"}),
                (False, None),
                (True, {"name": "remote"}),
                (True, {"name": "repo"}),
            ],
        )
        self.assertTrue(result)
        self.assertEqual(
            [command[1:4] for command in commands[1:]],
            [["container", "remote", "destroy"],
             ["container", "repository", "destroy"]],
        )
        self.assertEqual(commands[1][-1], "remote")
        self.assertEqual(commands[2][-1], "repo")

    def test_rollback_moves_serving_distribution_off_failed_version(self):
        """Pulp cannot destroy a served version: pin, destroy, then follow again."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}, {"returncode": 0}, {"returncode": 0}],
            [(True, {"name": "repo"}),
             (True, {"latest_version_href": "/repos/1/versions/2/"})],
            tag_state=True,
        )
        self.assertTrue(result)
        self.assertEqual(commands[0][1:4], ["container", "distribution", "update"])
        self.assertEqual(commands[0][-2:], ["--version", "2"])
        self.assertEqual(commands[1][-2:], ["--version", "3"])
        self.assertEqual(commands[2][1:4], ["container", "distribution", "update"])
        self.assertNotIn("--version", commands[2])

    def test_rollback_with_unknown_distribution_changes_nothing(self):
        """Unreadable distribution state leaves Pulp unchanged."""
        result, commands = self._rollback(
            "/repos/1/versions/2/", [], [(None, None)],
        )
        self.assertFalse(result)
        self.assertEqual(commands, [])

    def _rollback_no_new_version(self, remote_tags, executes=()):
        with patch.object(
            container_repo_utils, "execute_command", side_effect=list(executes),
        ) as execute, patch.object(
            container_repo_utils, "extract_existing_tags", return_value=remote_tags,
        ):
            result = container_repo_utils.rollback_failed_digest_sync(
                "repo", "remote", "1.0", "/repos/1/versions/3/",
                "/repos/1/versions/3/", self.logger,
            )
        commands = [call.args[0] for call in execute.call_args_list]
        self.assertFalse(
            any(command[1:4] == ["container", "repository", "version"]
                for command in commands)
        )
        return result, commands

    def test_rollback_without_new_version_removes_failed_tag(self):
        """No version is destroyed, but a sibling sync cannot pull the failed tag."""
        result, commands = self._rollback_no_new_version(
            ["0.9", "1.0"], [{"returncode": 0}]
        )
        self.assertTrue(result)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][-2:], ["--include-tags", '["0.9"]'])

    def test_rollback_without_new_version_keeps_only_tag(self):
        """The only tag is kept and the cleanup is reported incomplete."""
        result, commands = self._rollback_no_new_version(["1.0"])
        self.assertFalse(result)
        self.assertEqual(commands, [])

    def test_rollback_without_new_version_reports_update_failure(self):
        """A failed remote update is reported as incomplete cleanup."""
        result, commands = self._rollback_no_new_version(["0.9", "1.0"], [False])
        self.assertFalse(result)
        self.assertEqual(len(commands), 1)

    def test_rollback_without_new_version_with_absent_tag_is_clean(self):
        """A failed tag already absent from the remote needs no change."""
        result, commands = self._rollback_no_new_version(["0.9"])
        self.assertTrue(result)
        self.assertEqual(commands, [])

    def test_rollback_requires_known_previous_version(self):
        """Without the pre-sync version Pulp is not changed."""
        result, commands = self._rollback(None, [], [])
        self.assertFalse(result)
        self.assertEqual(commands, [])

    def test_rollback_stops_when_restore_is_not_confirmed(self):
        """An unconfirmed restore does not go on to change the remote."""
        result, commands = self._rollback(
            "/repos/1/versions/2/",
            [{"returncode": 0}],
            [(False, None),
             (True, {"latest_version_href": "/repos/1/versions/3/"})],
            tag_state=False,
            remote_tags=["0.9", "1.0"],
        )
        self.assertFalse(result)
        self.assertEqual(len(commands), 1)

    def test_public_digest_mismatch_is_recorded_as_failed(self):
        """A digest mismatch is recorded as Failed with a specific reason."""
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", return_value=False
        ), patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ), patch.object(
            download_image, "create_container_repository", return_value=True
        ), patch.object(
            download_image, "create_container_remote", return_value=True
        ), patch.object(
            download_image, "sync_container_repository",
            side_effect=container_repo_utils.PinnedDigestMismatchError("repo"),
        ), patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            result = download_image.process_image(
                dict(PINNED_PUBLIC), "/tmp/status.csv", {}, {}, "", "",
                "x86_64", self.logger,
            )
        self.assertEqual(result, "Failed-DigestMismatch")
        self.assertEqual(
            write_status.call_args.args[1:4],
            ("docker.io/library/example:1.0", "image", "Failed"),
        )
        self.assertIn(
            "digest", write_status.call_args.kwargs["error_message"]
        )

    def test_configured_digest_mismatch_is_recorded_as_failed(self):
        """Configured-registry images record a digest mismatch as Failed."""
        package = dict(PINNED_PUBLIC, package="registry.example/team/example",
                       source_registry="private")
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_process_configured_registry_image",
            side_effect=container_repo_utils.PinnedDigestMismatchError("repo"),
        ), patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            result = download_image.process_image(
                package, "/tmp/status.csv", {}, {"private": {"name": "private"}},
                "", "", "x86_64", self.logger,
            )
        self.assertEqual(result, "Failed-DigestMismatch")
        self.assertEqual(write_status.call_args.args[3], "Failed")

    def test_digest_mismatch_task_is_shown_as_failed(self):
        """The task table shows FAILED; the specific outcome stays in output."""
        def determine(*_args):
            return (lambda **_kwargs: "Failed-DigestMismatch"), ()

        result = process_parallel.execute_task(
            dict(PINNED_PUBLIC), determine, {}, {}, "x86_64", "", "",
            self.logger, {}, "", "",
        )
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["output"], "Failed-DigestMismatch")

    def test_malformed_digest_is_rejected_before_pulp_work(self):
        """A mistyped digest fails at once with no download."""
        package = dict(PINNED_PUBLIC, digest=DIGEST[:-3])
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced"
        ) as ready, patch.object(
            download_image, "sync_container_repository"
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ) as write_status:
            result = download_image.process_image(
                package, "/tmp/status.csv", {}, {}, "", "", "x86_64",
                self.logger,
            )
        self.assertEqual(result, "Failed")
        ready.assert_not_called()
        sync.assert_not_called()
        self.assertEqual(
            write_status.call_args.args[1], "docker.io/library/example:1.0"
        )

    def test_sync_tags_pinned_digest_before_distribution(self):
        """The catalog tag is set on the synced digest before publication."""
        result, verify, distribute = self._sync_with_reference_states(
            [True, True]
        )
        self.assertTrue(result)
        self.assertEqual(
            [call.args[1] for call in verify.call_args_list], [DIGEST, "1.0"]
        )
        self.assertNotIn("expected_digest", verify.call_args_list[0].kwargs)
        self.assertEqual(verify.call_args_list[1].kwargs["expected_digest"], DIGEST)
        self.assertIn(
            ["container", "repository", "tag", "--name", "repo", "--tag", "1.0",
             "--digest", DIGEST],
            [call.args[0][1:] for call in self.execute.call_args_list],
        )
        distribute.assert_called_once()

    def test_ready_public_image_skips_upstream_tag_validation(self):
        """A later context reuses ready public content without upstream I/O."""
        package = {
            "type": "image",
            "package": "docker.io/library/example",
            "tag": "1.0",
            "source_registry": "docker.io",
        }
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", return_value=True
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync"
        ) as validate_tag, patch.object(
            download_image, "create_container_repository"
        ) as create_repository, patch.object(
            download_image, "sync_container_repository"
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ):
            result = download_image.process_image(
                package,
                "/tmp/status.csv",
                {},
                {},
                "",
                "",
                "x86_64",
                self.logger,
            )
        self.assertEqual(result, "Success")
        ready.assert_called_once()
        validate_tag.assert_not_called()
        create_repository.assert_not_called()
        sync.assert_not_called()

    def test_ready_configured_image_reconciles_without_tag_validation(self):
        """Ready private content still reconciles its remote without a probe."""
        package = {
            "type": "image",
            "package": "registry.example/team/example",
            "tag": "1.0",
            "source_registry": "private",
        }
        registry_context = {
            "name": "private",
            "base_url": "https://registry.example",
            "auth_type": "none",
            "tls": {},
        }
        with patch.object(
            download_image, "_image_already_synced", return_value=True
        ) as ready, patch.object(
            download_image, "create_or_update_configured_remote", return_value=True
        ) as reconcile_remote, patch.object(
            download_image, "validate_tag_via_pulp_sync"
        ) as validate_tag, patch.object(
            download_image, "create_container_repository"
        ) as create_repository, patch.object(
            download_image, "sync_container_repository"
        ) as sync:
            result = download_image._process_configured_registry_image(
                package,
                {},
                registry_context,
                "on_demand",
                "aarch64",
                self.logger,
            )
        self.assertEqual(
            result,
            ("Success", "registry.example/team/example:1.0"),
        )
        ready.assert_called_once()
        reconcile_remote.assert_called_once()
        validate_tag.assert_not_called()
        create_repository.assert_not_called()
        sync.assert_not_called()

    def test_incomplete_public_image_validates_and_synchronizes(self):
        """A missing public tag keeps the original validation and sync flow."""
        package = {
            "type": "image",
            "package": "docker.io/library/example",
            "tag": "1.0",
            "source_registry": "docker.io",
        }
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", side_effect=[False, False]
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ) as validate_tag, patch.object(
            download_image, "create_container_repository", return_value=True
        ) as create_repository, patch.object(
            download_image, "create_container_remote", return_value=True
        ) as create_remote, patch.object(
            download_image, "sync_container_repository", return_value=True
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ):
            result = download_image.process_image(
                package,
                "/tmp/status.csv",
                {},
                {},
                "",
                "",
                "x86_64",
                self.logger,
            )
        self.assertEqual(result, "Success")
        self.assertEqual(ready.call_count, 2)
        validate_tag.assert_called_once()
        create_repository.assert_called_once()
        create_remote.assert_called_once()
        sync.assert_called_once()

    def test_invalid_public_tag_is_rejected_before_persistent_mutation(self):
        """A missing upstream tag cannot create persistent Pulp objects."""
        package = {
            "type": "image",
            "package": "docker.io/library/example",
            "tag": "missing",
            "source_registry": "docker.io",
        }
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", return_value=False
        ), patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=False
        ) as validate_tag, patch.object(
            download_image, "create_container_repository"
        ) as create_repository, patch.object(
            download_image, "create_container_remote"
        ) as create_remote, patch.object(
            download_image, "sync_container_repository"
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ):
            result = download_image.process_image(
                package,
                "/tmp/status.csv",
                {},
                {},
                "",
                "",
                "x86_64",
                self.logger,
            )
        self.assertEqual(result, "Skipped-InvalidTag")
        validate_tag.assert_called_once()
        create_repository.assert_not_called()
        create_remote.assert_not_called()
        sync.assert_not_called()

    def test_second_os_context_reuses_first_image_sync(self):
        """RHEL 10.2 reuses the image synchronized during the 10.0 pass."""
        package = {
            "type": "image",
            "package": "docker.io/library/example",
            "tag": "1.0",
            "source_registry": "docker.io",
        }
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image,
            "_image_already_synced",
            side_effect=[False, False, True],
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ) as validate_tag, patch.object(
            download_image, "create_container_repository", return_value=True
        ) as create_repository, patch.object(
            download_image, "create_container_remote", return_value=True
        ) as create_remote, patch.object(
            download_image, "sync_container_repository", return_value=True
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ):
            first_result = download_image.process_image(
                package,
                "/tmp/status.csv",
                {"os_version": "10.0"},
                {},
                "",
                "",
                "x86_64",
                self.logger,
            )
            second_result = download_image.process_image(
                package,
                "/tmp/status.csv",
                {"os_version": "10.2"},
                {},
                "",
                "",
                "x86_64",
                self.logger,
            )
        self.assertEqual((first_result, second_result), ("Success", "Success"))
        self.assertEqual(ready.call_count, 3)
        validate_tag.assert_called_once()
        create_repository.assert_called_once()
        create_remote.assert_called_once()
        sync.assert_called_once()

    def test_process_image_preserves_positional_logger_compatibility(self):
        """The historic final positional logger argument remains supported."""
        package = {"type": "image", "package": ""}
        with patch.object(download_image, "write_status_to_file"):
            result = download_image.process_image(
                package,
                "/tmp/status.csv",
                {},
                {},
                "",
                "",
                self.logger,
            )
        self.assertEqual(result, "Failed")

    def test_repository_query_error_is_not_treated_as_absent(self):
        """Unknown repository state must not trigger create."""
        with patch.object(
            container_repo_utils,
            "execute_command",
            side_effect=[None, {"returncode": 0}],
        ) as execute:
            result = container_repo_utils.create_container_repository(
                "repo", self.logger
            )
        self.assertFalse(result)
        execute.assert_called_once()

    def test_distribution_query_error_does_not_trigger_mutation(self):
        """An unknown distribution state must fail without create/update."""
        with patch.object(
            container_repo_utils,
            "execute_command",
            side_effect=[None, {"returncode": 0}],
        ) as execute:
            result = container_repo_utils.create_container_distribution(
                "repo", "library/repo", self.logger
            )
        self.assertFalse(result)
        execute.assert_called_once()

    def test_remote_tag_query_error_does_not_become_empty_tag_set(self):
        """Unknown tags must not overwrite the existing tag union."""
        with patch.object(
            container_repo_utils, "execute_command", return_value=None
        ):
            with self.assertRaises(ValueError):
                container_repo_utils.extract_existing_tags("remote", self.logger)

    def test_new_tag_is_union_with_existing_tags(self):
        """Adding one tag preserves all tags already configured on the remote."""
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[
                {
                    "returncode": 0,
                    "success": True,
                    "stdout": {"name": "remote"},
                },
                {"returncode": 0},
            ],
        ), patch.object(
            download_image, "extract_existing_tags", return_value=["1.0", "2.0"]
        ), patch.object(
            download_image,
            "build_container_remote_command",
            return_value=["pulp", "container", "remote", "update"],
        ) as build:
            result = download_image.create_container_remote(
                "remote",
                "https://registry.example",
                "library/image",
                "on_demand",
                "3.0",
                self.logger,
            )
        self.assertTrue(result)
        self.assertEqual(
            build.call_args.kwargs["include_tags"],
            ["1.0", "2.0", "3.0"],
        )

    def test_remote_query_error_does_not_trigger_create(self):
        """Unknown remote state cannot be treated as confirmed absence."""
        with patch.object(
            download_image, "execute_command", return_value=None
        ) as execute:
            result = download_image.create_container_remote(
                "remote",
                "https://registry.example",
                "library/image",
                "on_demand",
                "1.0",
                self.logger,
            )
        self.assertFalse(result)
        execute.assert_called_once()

    def test_confirmed_missing_remote_is_created(self):
        """Only an explicit not-found response authorizes remote creation."""
        not_found = {
            "returncode": 1,
            "success": False,
            "stdout": None,
            "stderr": "404 not found",
        }
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[not_found, {"returncode": 0}],
        ), patch.object(
            download_image,
            "build_container_remote_command",
            return_value=["pulp", "container", "remote", "create"],
        ) as build:
            result = download_image.create_container_remote(
                "remote",
                "https://registry.example",
                "library/image",
                "on_demand",
                "1.0",
                self.logger,
            )
        self.assertTrue(result)
        self.assertEqual(build.call_args.args[0], "create")


    def test_remote_tag_attribute_error_is_normalized(self):
        """Malformed tag records stay wrapped as unknown remote state."""
        with patch.object(
            container_repo_utils, "query_pulp_object", return_value=(True, [None])
        ):
            with self.assertRaisesRegex(
                ValueError, "Container remote tag state is unknown"
            ):
                container_repo_utils.extract_existing_tags("remote", self.logger)
        self.logger.error.assert_called_with("Failed to extract container remote tags")

    def test_remote_tag_type_error_is_normalized(self):
        """Type errors in tag queries keep the same wrapped ValueError."""
        with patch.object(
            container_repo_utils, "query_pulp_object", side_effect=TypeError("boom")
        ):
            with self.assertRaisesRegex(
                ValueError, "Container remote tag state is unknown"
            ):
                container_repo_utils.extract_existing_tags("remote", self.logger)
        self.logger.error.assert_called_with("Failed to extract container remote tags")

    @staticmethod
    def _tag_response(manifest_href="/manifests/tagged/"):
        return {
            "success": True,
            "stdout": {"results": [{"name": "1.0", "tagged_manifest": manifest_href}]},
        }

    @staticmethod
    def _manifest_response(digest):
        return {
            "success": True,
            "stdout": {"digest": digest, "architecture": "amd64", "os": "linux"},
        }

    def test_tag_pointing_to_other_manifest_fails_pinned_digest(self):
        """A moved tag fails even though the old pinned manifest is still stored."""
        executor = Mock(side_effect=[
            self._tag_response(), self._manifest_response(OTHER_DIGEST),
        ])
        state = container_platform.verify_container_reference(
            "/repos/1/versions/2/", "1.0", None, self.logger, executor,
            expected_digest=DIGEST,
        )
        self.assertIs(state, False)
        self.assertEqual(executor.call_count, 2)

    def test_tag_pointing_to_pinned_manifest_passes_with_architecture(self):
        """The tag's own manifest must carry the pinned digest and platform."""
        executor = Mock(side_effect=[
            self._tag_response(),
            self._manifest_response(DIGEST),
            self._manifest_response(DIGEST),
        ])
        state = container_platform.verify_container_reference(
            "/repos/1/versions/2/", "1.0", "x86_64", self.logger, executor,
            expected_digest=DIGEST,
        )
        self.assertIs(state, True)

    def test_unreadable_tagged_manifest_is_unknown(self):
        """A tagged manifest that cannot be read never proves the pin."""
        executor = Mock(side_effect=[
            self._tag_response(),
            {"success": False, "returncode": 1, "stderr": "connection refused"},
        ])
        state = container_platform.verify_container_reference(
            "/repos/1/versions/2/", "1.0", None, self.logger, executor,
            expected_digest=DIGEST,
        )
        self.assertIsNone(state)

    def test_pinned_tag_without_manifest_reference_is_unknown(self):
        """Presence alone cannot prove a pin, even without an architecture."""
        executor = Mock(return_value={
            "success": True, "stdout": {"results": [{"name": "1.0"}]},
        })
        state = container_platform.verify_container_reference(
            "/repos/1/versions/2/", "1.0", None, self.logger, executor,
            expected_digest=DIGEST,
        )
        self.assertIsNone(state)

    def test_moved_tag_is_not_reported_ready(self):
        """A rerun does not skip a pinned image whose tag points elsewhere."""
        with patch.object(
            download_image,
            "execute_command",
            side_effect=[
                {
                    "success": True,
                    "stdout": {"latest_version_href": "/repos/1/versions/2/"},
                },
                self._tag_response(),
                self._manifest_response(OTHER_DIGEST),
            ],
        ) as execute:
            ready = download_image._image_ready(
                "repo", "1.0", DIGEST, self.logger, "x86_64"
            )
        self.assertIs(ready, False)
        self.assertEqual(execute.call_count, 3)

    def test_pinned_remote_replaces_tag_with_digest(self):
        """An existing remote syncs the pinned digest instead of the moved tag."""
        with patch.object(
            download_image, "query_pulp_object", return_value=(True, {}),
        ), patch.object(
            download_image, "extract_existing_tags", return_value=["1.0", "2.0"],
        ), patch.object(
            download_image, "execute_command", return_value=True,
        ) as execute:
            result = download_image.create_container_remote(
                "remote", "https://registry-1.docker.io", "library/example",
                "immediate", DIGEST, self.logger, replaces="1.0",
            )
        self.assertTrue(result)
        command = execute.call_args.args[0]
        self.assertEqual(
            command[command.index("--include-tags") + 1], f'["2.0", "{DIGEST}"]'
        )

    def test_pinned_remote_with_digest_present_is_not_updated(self):
        """A remote that already syncs the digest and not the tag is unchanged."""
        with patch.object(
            download_image, "query_pulp_object", return_value=(True, {}),
        ), patch.object(
            download_image, "extract_existing_tags", return_value=[DIGEST],
        ), patch.object(download_image, "execute_command") as execute:
            result = download_image.create_container_remote(
                "remote", "https://registry-1.docker.io", "library/example",
                "immediate", DIGEST, self.logger, replaces="1.0",
            )
        self.assertTrue(result)
        execute.assert_not_called()

    def test_configured_remote_replaces_pinned_tag_with_digest(self):
        """A configured-registry remote also swaps the pinned tag for its digest."""
        registry_context = {
            "name": "private",
            "base_url": "https://registry.example",
            "auth_type": "none",
            "tls": {},
        }
        with patch.object(
            user_image_utility, "query_pulp_object", return_value=(True, {}),
        ), patch.object(
            user_image_utility, "extract_existing_tags",
            return_value=["1.0", "2.0"],
        ), patch.object(
            user_image_utility, "execute_command", return_value=True,
        ) as execute:
            result = user_image_utility.create_or_update_configured_remote(
                "remote", registry_context, "team/example", "immediate",
                self.logger, tag=DIGEST, replaces="1.0",
            )
        self.assertTrue(result)
        command = execute.call_args.args[0]
        self.assertEqual(
            command[command.index("--include-tags") + 1], f'["2.0", "{DIGEST}"]'
        )

    def test_remote_includes_accept_tag_or_digest_only(self):
        """A combined tag@digest include is rejected: Pulp would sync nothing."""
        self.assertEqual(
            container_repo_utils.merge_remote_includes(["1.0"], DIGEST),
            ["1.0", DIGEST],
        )
        with self.assertRaises(ValueError):
            container_repo_utils.merge_remote_includes([], f"1.0@{DIGEST}")

    def test_unpinned_sync_verifies_tag_without_tagging(self):
        """An image without a digest checks its tag and is never retagged."""
        with patch.object(
            container_repo_utils, "execute_command",
            return_value={
                "returncode": 0,
                "stdout": {"latest_version_href": "/repos/1/versions/1/"},
            },
        ) as execute, patch.object(
            container_repo_utils, "query_pulp_object",
            return_value=(True, {"latest_version_href": "/repos/1/versions/2/"}),
        ), patch.object(
            container_repo_utils, "verify_container_reference",
            return_value=True,
        ) as verify, patch.object(
            container_repo_utils, "create_container_distribution",
            return_value=True,
        ) as distribute:
            result = container_repo_utils.sync_container_repository(
                "repo", "remote", "library/example", self.logger,
                tag="1.0", architecture="x86_64",
            )
        self.assertTrue(result)
        verify.assert_called_once()
        self.assertEqual(verify.call_args.args[1], "1.0")
        self.assertNotIn("expected_digest", verify.call_args.kwargs)
        self.assertNotIn(
            ["container", "repository", "tag"],
            [list(call.args[0])[1:4] for call in execute.call_args_list],
        )
        distribute.assert_called_once()

    def test_unpinned_public_image_syncs_by_tag(self):
        """A public image without a digest validates and syncs its tag."""
        package = {k: v for k, v in PINNED_PUBLIC.items() if k != "digest"}
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="on_demand",
        ), patch.object(
            download_image, "_image_already_synced", side_effect=[False, False]
        ) as ready, patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ) as validate_tag, patch.object(
            download_image, "create_container_repository", return_value=True
        ), patch.object(
            download_image, "create_container_remote", return_value=True
        ) as create_remote, patch.object(
            download_image, "sync_container_repository", return_value=True
        ) as sync, patch.object(
            download_image, "write_status_to_file"
        ):
            result = download_image.process_image(
                package, "/tmp/status.csv", {}, {}, "", "", "x86_64",
                self.logger,
            )
        self.assertEqual(result, "Success")
        self.assertIsNone(ready.call_args.kwargs["expected_digest"])
        validate_tag.assert_called_once()
        self.assertEqual(create_remote.call_args.args[4], "1.0")
        self.assertIsNone(create_remote.call_args.kwargs["replaces"])
        self.assertEqual(sync.call_args.kwargs["tag"], "1.0")
        self.assertIsNone(sync.call_args.kwargs["digest"])

    def test_unpinned_configured_image_syncs_by_tag(self):
        """A configured-registry image without a digest validates its tag."""
        package = {
            "type": "image",
            "package": "registry.example/team/example",
            "tag": "1.0",
            "source_registry": "private",
        }
        registry_context = {
            "name": "private",
            "base_url": "https://registry.example",
            "auth_type": "none",
            "tls": {},
        }
        with patch.object(
            download_image, "_image_already_synced", side_effect=[False, False]
        ), patch.object(
            download_image, "validate_tag_via_pulp_sync", return_value=True
        ) as validate_tag, patch.object(
            download_image, "create_container_repository", return_value=True
        ), patch.object(
            download_image, "create_or_update_configured_remote", return_value=True
        ) as reconcile_remote, patch.object(
            download_image, "sync_container_repository", return_value=True
        ) as sync:
            result = download_image._process_configured_registry_image(
                package, {}, registry_context, "on_demand", "x86_64",
                self.logger,
            )
        self.assertEqual(
            result, ("Success", "registry.example/team/example:1.0")
        )
        validate_tag.assert_called_once()
        self.assertEqual(reconcile_remote.call_args.kwargs["tag"], "1.0")
        self.assertIsNone(reconcile_remote.call_args.kwargs["replaces"])
        self.assertIsNone(sync.call_args.kwargs["digest"])

    def test_unpinned_include_keeps_existing_remote_includes(self):
        """Adding a tag without a digest never drops an existing include."""
        self.assertEqual(
            container_repo_utils.merge_remote_includes(
                ["2.0", DIGEST], "1.0", None
            ),
            ["2.0", DIGEST, "1.0"],
        )
        self.assertEqual(
            container_repo_utils.merge_remote_includes(
                ["1.0", "2.0"], "1.0", None
            ),
            ["1.0", "2.0"],
        )

    def test_failed_local_tag_blocks_distribution(self):
        """A pinned digest is not published when its tag cannot be set."""
        execute = [
            {"returncode": 0, "stdout": {"latest_version_href": "/repos/1/versions/1/"}},
            {"returncode": 0},
            False,
        ]
        result, _verify, distribute = self._sync_with_reference_states(
            [True], execute=execute
        )
        self.assertFalse(result)
        distribute.assert_not_called()

    def test_pinned_sync_failure_names_digest_and_registry(self):
        """A digest upstream no longer serves fails with digest and registry named."""
        with patch(
            "ansible.module_utils.repo_manager.repo_settings."
            "get_container_sync_policy",
            return_value="immediate",
        ), patch.object(
            download_image, "_image_already_synced", side_effect=[False, False]
        ), patch.object(
            download_image, "create_container_repository", return_value=True
        ), patch.object(
            download_image, "create_container_remote", return_value=True
        ), patch.object(
            download_image, "sync_container_repository", return_value=False
        ), patch.object(
            download_image, "write_status_to_file"
        ):
            result = download_image.process_image(
                dict(PINNED_PUBLIC), "/tmp/status.csv", {}, {}, "", "",
                "x86_64", self.logger,
            )
        self.assertEqual(result, "Failed")
        messages = [
            call.args[0] % call.args[1:] for call in self.logger.error.call_args_list
            if len(call.args) > 1
        ]
        self.assertTrue(any(
            DIGEST in message and "https://registry-1.docker.io" in message
            for message in messages
        ), messages)
        self.assertFalse(
            any("may no longer serve" in message for message in messages),
            messages,
        )

    def test_failed_sync_command_hints_missing_pinned_digest(self):
        """Only a failed Pulp sync of a pinned image points at the registry."""
        show = {
            "returncode": 0,
            "stdout": {"latest_version_href": "/repos/1/versions/1/"},
        }
        for digest, hinted in ((DIGEST, True), (None, False)):
            logger = Mock()
            with self.subTest(digest=digest), patch.object(
                container_repo_utils, "execute_command",
                side_effect=[show, False],
            ), patch.object(
                container_repo_utils, "create_container_distribution",
            ) as distribute:
                result = container_repo_utils.sync_container_repository(
                    "repo", "remote", "library/example", logger,
                    tag="1.0", architecture="x86_64", digest=digest,
                )
            self.assertFalse(result)
            distribute.assert_not_called()
            messages = [
                call.args[0] % call.args[1:] if len(call.args) > 1
                else call.args[0]
                for call in logger.error.call_args_list
            ]
            self.assertEqual(
                any("may no longer serve pinned digest" in m for m in messages),
                hinted, messages,
            )
            self.assertEqual(
                any("pulp_container 2.28.0" in m for m in messages),
                hinted, messages,
            )
            if hinted:
                self.assertTrue(any(DIGEST in m for m in messages), messages)

    def test_empty_pinned_sync_names_pulp_container_minimum(self):
        """An empty sync of a pinned digest names the pulp_container minimum."""
        show = {
            "returncode": 0,
            "stdout": {"latest_version_href": "/repos/1/versions/0/"},
        }
        for digest, hinted in ((DIGEST, True), (None, False)):
            logger = Mock()
            with self.subTest(digest=digest), patch.object(
                container_repo_utils, "execute_command",
                side_effect=[show, {"returncode": 0}],
            ), patch.object(
                container_repo_utils, "query_pulp_object",
                return_value=(True, show["stdout"]),
            ), patch.object(
                container_repo_utils, "create_container_distribution",
            ) as distribute:
                result = container_repo_utils.sync_container_repository(
                    "repo", "remote", "library/example", logger,
                    tag="1.0", architecture="x86_64", digest=digest,
                )
            self.assertFalse(result)
            distribute.assert_not_called()
            messages = [
                call.args[0] % call.args[1:] if len(call.args) > 1
                else call.args[0]
                for call in logger.error.call_args_list
            ]
            self.assertEqual(
                any("pulp_container 2.28.0" in m and DIGEST in m
                    for m in messages),
                hinted, messages,
            )

    def test_moved_upstream_tag_does_not_block_pinned_digest(self):
        """The pinned digest is synced, tagged and published after a tag move."""
        with patch.object(
            container_repo_utils,
            "execute_command",
            side_effect=[
                {
                    "success": True,
                    "returncode": 0,
                    "stdout": {"latest_version_href": "/repos/1/versions/1/"},
                },
                {"returncode": 0},
                {"success": True, "stdout": {"results": [
                    {"pulp_href": "/manifests/pinned/"}]}},
                self._manifest_response(DIGEST),
                {"returncode": 0},
                self._tag_response("/manifests/pinned/"),
                self._manifest_response(DIGEST),
                self._manifest_response(DIGEST),
            ],
        ) as execute, patch.object(
            container_repo_utils, "query_pulp_object",
            return_value=(True, {"latest_version_href": "/repos/1/versions/2/"}),
        ), patch.object(
            container_repo_utils, "rollback_failed_digest_sync",
        ) as rollback, patch.object(
            container_repo_utils, "create_container_distribution",
            return_value=True,
        ) as distribute:
            result = container_repo_utils.sync_container_repository(
                "repo", "remote", "library/example", self.logger,
                tag="1.0", architecture="x86_64", digest=DIGEST,
            )
        self.assertTrue(result)
        rollback.assert_not_called()
        distribute.assert_called_once()
        self.assertIn(
            ["container", "repository", "tag", "--name", "repo", "--tag", "1.0",
             "--digest", DIGEST],
            [call.args[0][1:] for call in execute.call_args_list],
        )


if __name__ == "__main__":
    unittest.main()
