# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Unit tests for bounded, transient-only Docker Hub login retry behavior."""

import unittest
from unittest.mock import Mock, patch

import requests

import source_loader  # noqa: F401  # pylint: disable=unused-import

from ansible.module_utils.repo_manager import process_parallel


def _response(status_code, retry_after=None):
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    return Mock(status_code=status_code, headers=headers)


class DockerHubLoginRetryTests(unittest.TestCase):
    """A slow or throttled Docker Hub login is retried; a wrong password is not."""

    def setUp(self):
        self.uniform = None

    def _load(self, side_effect, jitter=0.0):
        with patch.object(
            process_parallel, "load_repository_credentials",
            return_value={"docker_username": "user", "docker_password": "pw"},
        ), patch.object(
            process_parallel.requests, "post", side_effect=side_effect
        ) as post, patch.object(process_parallel.time, "sleep") as sleep, patch.object(
            process_parallel.random, "uniform", return_value=jitter
        ) as uniform:
            result = process_parallel.load_docker_credentials("f.yml", "key")
        self.uniform = uniform
        return post, sleep, result

    def test_success_logs_in_once_without_sleep(self):
        """A successful login returns the user and an encrypted secret."""
        post, sleep, result = self._load([_response(200)])
        self.assertEqual(result[0], "user")
        self.assertNotEqual(result[1], "pw")
        post.assert_called_once()
        sleep.assert_not_called()

    def test_timeout_is_retried_then_succeeds(self):
        """A login timeout is retried after the first delay."""
        post, sleep, result = self._load([requests.Timeout(), _response(200)])
        self.assertEqual(result[0], "user")
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(process_parallel.DOCKER_HUB_LOGIN_RETRY_DELAYS[0])

    def test_rate_limit_and_server_error_are_retried(self):
        """HTTP 429 and 5xx are transient."""
        post, sleep, result = self._load([_response(429), _response(503), _response(200)])
        self.assertEqual(result[0], "user")
        self.assertEqual(post.call_count, 3)
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list],
            list(process_parallel.DOCKER_HUB_LOGIN_RETRY_DELAYS))

    def test_persistent_failure_stops_after_configured_attempts(self):
        """The retry is bounded and the original message is kept."""
        attempts = len(process_parallel.DOCKER_HUB_LOGIN_RETRY_DELAYS) + 1
        with self.assertRaises(RuntimeError) as raised:
            self._load([requests.ConnectionError()] * attempts)
        self.assertIn("Unable to reach Docker Hub", str(raised.exception))

    def test_persistent_rate_limit_and_server_error_keep_their_messages(self):
        """After the last attempt a 429 and a 5xx fail with the message they always had."""
        attempts = len(process_parallel.DOCKER_HUB_LOGIN_RETRY_DELAYS) + 1
        for status, text in ((429, "rate limit exceeded"), (503, "server error (status 503)")):
            with self.subTest(status=status):
                with self.assertRaises(RuntimeError) as raised:
                    self._load([_response(status)] * attempts)
                self.assertIn(text, str(raised.exception))

    def test_tls_and_url_errors_are_not_retried(self):
        """An SSL or invalid URL error cannot succeed on a retry: fail at once, same message."""
        for error in (requests.exceptions.SSLError(), requests.exceptions.InvalidURL()):
            with self.subTest(error=type(error).__name__):
                with patch.object(
                    process_parallel, "load_repository_credentials",
                    return_value={"docker_username": "user", "docker_password": "pw"},
                ), patch.object(
                    process_parallel.requests, "post", side_effect=error
                ) as post, patch.object(process_parallel.time, "sleep") as sleep:
                    with self.assertRaises(RuntimeError) as raised:
                        process_parallel.load_docker_credentials("f.yml", "key")
                self.assertNotIsInstance(raised.exception, process_parallel.TransientDockerHubError)
                self.assertIn("Unable to reach Docker Hub", str(raised.exception))
                post.assert_called_once()
                sleep.assert_not_called()

    def test_retry_after_longer_than_the_delay_is_honored_up_to_the_cap(self):
        """A 429 asking for a longer wait is obeyed, but never beyond the cap."""
        cap = process_parallel.DOCKER_HUB_LOGIN_RETRY_AFTER_CAP_SECONDS
        for header, expected in (("20", 20), (str(cap * 10), cap)):
            with self.subTest(header=header):
                _, sleep, _ = self._load([_response(429, header), _response(200)])
                sleep.assert_called_once_with(expected)

    def test_unusable_retry_after_falls_back_to_the_delay(self):
        """A missing, date-form, shorter or invalid Retry-After keeps the fixed delay."""
        first = process_parallel.DOCKER_HUB_LOGIN_RETRY_DELAYS[0]
        for header in (None, "Wed, 21 Oct 2026 07:28:00 GMT", "-5", "1", "\u00b2"):
            with self.subTest(header=header):
                _, sleep, _ = self._load([_response(429, header), _response(200)])
                sleep.assert_called_once_with(first)

    def test_jitter_is_added_to_every_delay(self):
        """Each wait is the delay plus a random share of up to half of it."""
        _, sleep, _ = self._load([_response(429), _response(429), _response(200)], jitter=1.5)
        delays = process_parallel.DOCKER_HUB_LOGIN_RETRY_DELAYS
        self.assertEqual([call.args[0] for call in sleep.call_args_list],
                         [delay + 1.5 for delay in delays])
        self.assertEqual([call.args for call in self.uniform.call_args_list],
                         [(0, delay / 2) for delay in delays])

    def test_invalid_credentials_are_not_retried(self):
        """HTTP 401 and 400 fail at once."""
        for status in (401, 400, 418):
            with self.subTest(status=status):
                with patch.object(
                    process_parallel, "load_repository_credentials",
                    return_value={"docker_username": "user", "docker_password": "pw"},
                ), patch.object(
                    process_parallel.requests, "post", return_value=_response(status)
                ) as post, patch.object(process_parallel.time, "sleep") as sleep:
                    with self.assertRaises(RuntimeError):
                        process_parallel.load_docker_credentials("f.yml", "key")
                post.assert_called_once()
                sleep.assert_not_called()

    def test_anonymous_access_does_not_contact_docker_hub(self):
        """No username means no login and no retry."""
        with patch.object(
            process_parallel, "load_repository_credentials", return_value={}
        ), patch.object(process_parallel.requests, "post") as post:
            self.assertEqual(process_parallel.load_docker_credentials("f.yml", "key"), ("", ""))
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
