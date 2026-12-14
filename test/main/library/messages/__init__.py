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
Omnia Main — Messages

Log and assertion messages for all FVT tests.
"""

from .omnia_main_msgs import (
    TEST_LOG_MSGS,
    TEST_ASSERT_MSGS,
    OMNIA_MAIN_MSGS,
)

from .identity_msgs import (
    IDENTITY_ASSERT_MSGS,
    IDENTITY_LOG_MSGS,
)
from .podman_ipv6_msgs import (
    PODMAN_IPV6_ASSERT_MSGS,
    PODMAN_IPV6_LOG_MSGS,
)

__all__ = [
    "IDENTITY_ASSERT_MSGS",
    "IDENTITY_LOG_MSGS",
    "PODMAN_IPV6_ASSERT_MSGS",
    "PODMAN_IPV6_LOG_MSGS",
    "TEST_LOG_MSGS",
    "TEST_ASSERT_MSGS",
    "OMNIA_MAIN_MSGS",
]
