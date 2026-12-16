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
# pylint: disable=missing-function-docstring

"""A stub of ``AnsibleModule`` shared by the unit tests of the Discovery modules.

``exit_json`` and ``fail_json`` end the run the way the real module does, by
leaving the process, so that ``except Exception`` blocks of the module under test
do not swallow them.
"""


class ModuleExit(SystemExit):
    """Raised by the stub module like ``AnsibleModule`` leaves the process."""

    def __init__(self, failed, result):
        super().__init__(1 if failed else 0)
        self.failed = failed
        self.result = result


class StubModule:
    """A stub of AnsibleModule that records warnings and ends the run with ModuleExit."""

    def __init__(self, params, check_mode=False):
        self.params = params
        self.check_mode = check_mode
        self.warnings = []

    def warn(self, message):
        self.warnings.append(message)

    def exit_json(self, **kwargs):
        raise ModuleExit(False, kwargs)

    def fail_json(self, **kwargs):
        raise ModuleExit(True, kwargs)
