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

"""Static contract for the OIM Runner record Ansible module (BSM_UT_005_007)."""

import pytest

from .conftest import PLUGINS

pytestmark = pytest.mark.unit


def test_record_module_marks_both_tokens_no_log():
    """GIVEN the record module THEN API and Runner tokens are protected by no_log."""
    source = (PLUGINS / "modules" / "oim_runner_record.py").read_text(encoding="utf-8")
    assert '"token": {"type": "str", "required": True, "no_log": True}' in source
    assert '"local_token": {"type": "str", "default": "", "no_log": True}' in source
