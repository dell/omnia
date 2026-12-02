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

"""Contract tests for partial LDMS deployment on unhealthy Slurm nodes.

A single unhealthy Slurm node must only remove that node from LDMS: the
precheck and deploy phases record it with a reason, warn (with the iDRAC
pause), and keep deploying everything else. LDMS as a whole is only skipped
when no Slurm control node can provide the munge key.

The task files are executed by a small Ansible-like interpreter: set_fact,
when, loop, vars and delegate_facts are evaluated with native Jinja and the
Ansible set-theory filters, while module results (stat, sinfo, ping,
systemd) are supplied by each scenario.
"""

import json
import re
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from jinja2.nativetypes import NativeEnvironment, native_concat

REPO_ROOT = Path(__file__).resolve().parents[3]
TELEMETRY = REPO_ROOT / "src/telemetry"
PRECHECK_ROLE = TELEMETRY / "roles/precheck"
LDMS_ROLE = TELEMETRY / "roles/deploy_ldms"
COMMON_ROLE = TELEMETRY / "roles/common"
VICTORIA_METRICS = TELEMETRY / "roles/deploy_victoria/metrics"
DEPLOY_PLAYBOOK = TELEMETRY / "playbooks/deploy/deploy.yml"
LDMS_PLAYBOOK = TELEMETRY / "playbooks/deploy/sources/deploy_ldms.yml"
MUNGE = "/etc/munge/munge.key"


# -----------------------------------------------------------------------------
# Ansible-like evaluation helpers
# -----------------------------------------------------------------------------

def _unique(values):
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


def _to_bool(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("yes", "on", "1", "true")


class AnsibleLikeUndefined(StrictUndefined):
    """Strict on use, but chainable like Ansible's undefined (x.y | default)."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self

    def __getitem__(self, _key):
        return self


def _environment(native=True):
    env_class = NativeEnvironment if native else Environment
    # Ansible's Templar uses trim_blocks=True.
    env = env_class(undefined=AnsibleLikeUndefined, autoescape=False, trim_blocks=True)
    env.filters.update({
        "bool": _to_bool,
        "dict2items": lambda d: [{"key": k, "value": v} for k, v in d.items()],
        "difference": lambda a, b: [x for x in _unique(a) if x not in b],
        "intersect": lambda a, b: [x for x in _unique(a) if x in b],
        "union": lambda a, b: _unique(list(a) + list(b)),
        "unique": _unique,
        "combine": lambda a, *b: {**a, **{k: v for d in b for k, v in d.items()}},
        "to_json": json.dumps,
    })
    env.tests.update({
        "match": lambda value, pattern: re.match(pattern, value) is not None,
        "search": lambda value, pattern: re.search(pattern, value) is not None,
    })
    env.globals["lookup"] = lambda *_args, **_kwargs: ""
    return env


ENV = _environment()


class LazyDict(dict):
    """Nested variable mapping whose values are rendered on access."""

    def __init__(self, raw, context):
        super().__init__(raw)
        self._lazy_context = context

    def __getitem__(self, key):
        return render_lazy(super().__getitem__(key), self._lazy_context)


class Vars(dict):
    """Lazily rendered variables, mirroring Ansible's lazy templating."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rendered = set()

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if key not in self.rendered:
            value = render_lazy(value, self)
            super().__setitem__(key, value)
            self.rendered.add(key)
        return value

    def set(self, key, value):
        """Set a value that is already rendered."""
        super().__setitem__(key, value)
        self.rendered.add(key)

    def child(self, extra):
        """Return a scope with extra task variables layered on top."""
        child = Vars(dict.items(self))
        child.rendered = set(self.rendered)
        for key, value in dict.items(self):
            # Lazy mappings are re-bound so they see the child's task vars.
            if isinstance(value, LazyDict):
                dict.__setitem__(child, key, dict(value))
                child.rendered.discard(key)
        for key, value in (extra or {}).items():
            dict.__setitem__(child, key, value)
            child.rendered.discard(key)
        return child


def render_lazy(value, context):
    """Render a variable lookup; nested mappings stay lazy."""
    if isinstance(value, dict) and not isinstance(value, LazyDict):
        return LazyDict(value, context)
    return render(value, context)


def render(value, context):
    """Render task arguments eagerly (all nested values)."""
    if isinstance(value, str) and ("{{" in value or "{%" in value):
        template = ENV.from_string(value)
        result = native_concat(
            template.root_render_func(template.new_context(context, shared=True))
        )
        if isinstance(result, str) and ("{{" in result or "{%" in result):
            return render(result, context)
        return result
    if isinstance(value, dict):
        return {key: render(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [render(item, context) for item in value]
    return value


def _condition(when, context):
    conditions = when if isinstance(when, list) else [when]
    return all(
        _to_bool(render("{{ (" + str(cond) + ") }}", context))
        if not isinstance(cond, bool) else cond
        for cond in conditions
    )


def _module(task):
    return next(
        key for key in task
        if key.startswith("ansible.builtin.") or key in ("block",)
    )


def run_tasks(  # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    tasks, context, results=None, start=None,
):
    """Run task dicts against context; return emitted debug/pause messages."""
    results = results or {}
    events = []
    started = start is None
    for task in tasks:
        if not started:
            started = task.get("name") == start
            if not started:
                continue
        task_context = context.child(task.get("vars"))
        module = _module(task)
        loop_items = None
        if "loop" in task:
            loop_items = render(task["loop"], task_context)

        if "when" in task and loop_items is None and not _condition(
            task["when"], task_context
        ):
            if "register" in task:
                context.set(task["register"], {"skipped": True, "changed": False})
            continue

        if module == "ansible.builtin.set_fact":
            facts = {
                key: render(value, task_context)
                for key, value in task[module].items()
            }
            if task.get("delegate_facts"):
                localhost = context["hostvars"]["localhost"]
                localhost.update(facts)
            else:
                for key, value in facts.items():
                    context.set(key, value)
        elif module in ("ansible.builtin.debug", "ansible.builtin.pause"):
            args = render(task[module], task_context)
            events.append((module.rsplit(".", 1)[1], task["name"], args))
        elif module == "ansible.builtin.add_host":
            for item in loop_items or []:
                item_context = task_context.child({"item": item})
                args = render(task[module], item_context)
                group = context["groups"].setdefault(args["groups"], [])
                if args["name"] not in group:
                    group.append(args["name"])
        elif module == "block":
            raise AssertionError(f"Unexpected block in simulated tasks: {task['name']}")
        else:
            producer = results.get(task["name"])
            if loop_items is not None:
                task_results = []
                for item in loop_items:
                    item_context = task_context.child({"item": item})
                    if "when" in task and not _condition(task["when"], item_context):
                        task_results.append({"item": item, "skipped": True})
                        continue
                    result = dict(producer(item) if producer else {})
                    result["item"] = item
                    task_results.append(result)
                registered = {"results": task_results, "changed": False}
            else:
                registered = dict(producer(None) if producer else {})
            if "register" in task:
                context.set(task["register"], registered)
    return events


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _task_by_name(tasks, name):
    return next(task for task in tasks if task.get("name") == name)


def _walk_tasks(tasks):
    for task in tasks or []:
        yield task
        for section in ("block", "rescue", "always"):
            yield from _walk_tasks(task.get(section))


def _role_vars(role, keys):
    data = _load(role / "vars/main.yml")
    return {key: data[key] for key in keys}


# -----------------------------------------------------------------------------
# Precheck scenarios
# -----------------------------------------------------------------------------

def _precheck_context(control, compute, login=None):
    context = Vars(_role_vars(
        PRECHECK_ROLE,
        ["ldms_warning_pause_seconds", "ldms_warning_messages", "ldms_success_messages"],
    ))
    context.set("hostvars", {"localhost": {}})
    context.set("slurm_control_hosts", control)
    context.set("slurm_compute_hosts", compute)
    context.set("slurm_login_hosts", login or {})
    context.set("slurm_login_compiler_hosts", {})
    return context


def _run_precheck(context, unreachable_ips, service_states):
    tasks = _load(PRECHECK_ROLE / "tasks/check_ldms_slurm_nodes.yml")

    def _nc(item):
        ip = item["value"]["ansible_host"]
        return {"stdout": "UNREACHABLE" if ip in unreachable_ips else "Connected"}

    def _systemd(item):
        state = service_states.get(item["key"], "active")
        if state == "unreachable":
            return {"unreachable": True, "msg": "Permission denied"}
        return {"status": {"ActiveState": state}}

    return run_tasks(
        tasks,
        context,
        results={
            "Check network reachability for all Slurm nodes": _nc,
            "Check slurmctld service status on Slurm control nodes": _systemd,
            "Check slurmd service status on Slurm compute nodes": _systemd,
        },
        start="Build list of all Slurm node IPs for service validation",
    )


def test_precheck_reports_unhealthy_slurm_nodes_without_failing():
    """slurmd down / SSH failures become recorded warnings with the iDRAC pause."""
    context = _precheck_context(
        control={"ctrl1": {"ansible_host": "10.0.0.10"}},
        compute={
            "c1": {"ansible_host": "10.0.0.11"},
            "c2": {"ansible_host": "10.0.0.12"},
            "c3": {"ansible_host": "10.0.0.13"},
            "c4": {"ansible_host": "10.0.0.14"},
        },
        login={"login1": {"ansible_host": "10.0.0.20"}},
    )
    events = _run_precheck(
        context,
        unreachable_ips={"10.0.0.13", "10.0.0.20"},
        service_states={"c2": "inactive", "c4": "unreachable"},
    )

    skipped = context["hostvars"]["localhost"]["ldms_precheck_skipped_nodes"]
    by_node = {entry["node"]: entry for entry in skipped}
    assert set(by_node) == {"c2", "c3", "c4", "login1"}
    assert by_node["c2"]["reason"] == "slurmd_inactive"
    assert by_node["c2"]["detail"] == "slurmd state: inactive"
    assert by_node["c3"]["reason"] == "ssh_unreachable"
    assert by_node["c4"]["reason"] == "ssh_unreachable"
    assert by_node["login1"] == {
        "node": "login1",
        "ip": "10.0.0.20",
        "reason": "ssh_unreachable",
        "detail": "SSH port 22 is not reachable from the Ansible controller",
    }

    names = [name for _kind, name, _args in events]
    assert "Warn about Slurm nodes that will be skipped for LDMS" in names
    assert "LDMS Slurm validation passed" not in names
    pause = next(args for kind, _name, args in events if kind == "pause")
    # Precheck, deploy_ldms and the iDRAC invalid-BMC warning use one duration.
    idrac_pause = _load(TELEMETRY / "roles/deploy_idrac_telemetry/vars/main.yml")["waiting_time_30"]
    assert int(pause["seconds"]) == idrac_pause
    pause_key = ["ldms_warning_pause_seconds"]
    assert _role_vars(PRECHECK_ROLE, pause_key) == _role_vars(LDMS_ROLE, pause_key)
    warning = next(
        args["msg"] for _kind, name, args in events
        if name == "Warn about Slurm nodes that will be skipped for LDMS"
    )
    assert "c2 (10.0.0.12): slurmd_inactive" in warning
    assert "aggregator cannot be read" not in warning


def test_precheck_passes_cleanly_and_flags_unusable_control_nodes():
    """No warning/pause when healthy; the warning names a missing control node."""
    healthy = _precheck_context(
        control={"ctrl1": {"ansible_host": "10.0.0.10"}},
        compute={"c1": {"ansible_host": "10.0.0.11"}},
    )
    events = _run_precheck(healthy, unreachable_ips=set(), service_states={})
    assert healthy["hostvars"]["localhost"]["ldms_precheck_skipped_nodes"] == []
    assert [name for _kind, name, _args in events] == [
        "Display Slurm cluster inventory summary",
        "Display node reachability check — PASSED",
        "LDMS Slurm validation passed",
    ]

    no_control = _precheck_context(
        control={"ctrl1": {"ansible_host": "10.0.0.10"}},
        compute={"c1": {"ansible_host": "10.0.0.11"}},
    )
    events = _run_precheck(
        no_control, unreachable_ips={"10.0.0.10"}, service_states={}
    )
    warning = next(
        args["msg"] for _kind, name, args in events
        if name == "Warn about Slurm nodes that will be skipped for LDMS"
    )
    assert "ctrl1 (10.0.0.10): ssh_unreachable" in warning
    assert "LDMS (aggregator, store and Vector-LDMS" in warning


def test_precheck_fails_only_on_structural_inventory_errors():
    """Per-node checks must never use fail/assert; structural checks still do."""
    tasks = _load(PRECHECK_ROLE / "tasks/check_ldms_slurm_nodes.yml")
    fatal = [
        task["name"] for task in tasks
        if "ansible.builtin.fail" in task or "ansible.builtin.assert" in task
    ]
    assert fatal == [
        "Fail if cluster inventory file does not exist",
        "Fail if cluster inventory file is not valid YAML",
        "Fail if no Slurm control nodes found in inventory",
        "Fail if no Slurm compute nodes found in inventory",
        "Fail if nc is not available on the Ansible controller",
    ]
    for name in (
        "Check slurmctld service status on Slurm control nodes",
        "Check slurmd service status on Slurm compute nodes",
    ):
        task = _task_by_name(tasks, name)
        assert task["ignore_unreachable"] is True
        assert task["failed_when"] is False

    probe = _task_by_name(tasks, "Check network reachability for all Slurm nodes")
    assert "NC_MISSING" in probe["ansible.builtin.shell"]["cmd"]
    assert "for attempt in" in probe["ansible.builtin.shell"]["cmd"]
    assert probe["failed_when"] is False
    # An exhausted until/retries loop fails the task despite failed_when.
    assert "until" not in probe
    nc_missing = _task_by_name(tasks, "Fail if nc is not available on the Ansible controller")
    for stdout, expected in (("NC_MISSING", True), ("UNREACHABLE", False), ("Connected", False)):
        context = Vars({"node_reachability_check": {"results": [{"stdout": stdout}]}})
        assert _condition(nc_missing["when"], context) is expected, stdout


# -----------------------------------------------------------------------------
# Deploy inventory scenarios
# -----------------------------------------------------------------------------

def _deploy_context(groups, precheck_skipped=None):
    hosts = sorted({host for members in groups.values() for host in members})
    context = Vars(_role_vars(
        LDMS_ROLE,
        [
            "munge_key_path",
            "ldms_sinfo_command",
            "ldms_warning_pause_seconds",
            "ldms_warning_pause_prompt",
            "ldms_deploy_skipped_msg",
            "ldms_deploy_nodes_skipped_msg",
        ],
    ))
    hostvars = {
        host: {"ansible_host": f"10.0.1.{index + 10}"}
        for index, host in enumerate(hosts)
    }
    hostvars["localhost"] = {}
    if precheck_skipped is not None:
        hostvars["localhost"]["ldms_precheck_skipped_nodes"] = precheck_skipped
    context.set("hostvars", hostvars)
    context.set("groups", {key: list(value) for key, value in groups.items()})
    return context


def _run_deploy_inventory(context, munge=None, sinfo=None, ping=None):
    """munge: host -> 'ok'|'missing'|'unreachable'; sinfo: dict result."""
    tasks = _load(LDMS_ROLE / "tasks/build_deployment_inventory.yml")
    munge = munge or {}
    ping = ping or {}

    def _stat(host):
        state = munge.get(host, "ok")
        if state == "unreachable":
            return {"unreachable": True, "msg": "Failed to connect"}
        return {"stat": {"exists": state == "ok", "isreg": state == "ok"}}

    def _ping(host):
        if ping.get(host, "pong") == "unreachable":
            return {"unreachable": True, "msg": "Failed to connect"}
        return {"ping": "pong"}

    def _sinfo(_item):
        return sinfo

    return run_tasks(
        tasks,
        context,
        results={
            "Inspect munge keys on Slurm control nodes": _stat,
            "Get Slurm node status from control node (sinfo)": _sinfo,
            "Check SSH reachability of login and login-compiler nodes": _ping,
        },
        start="Import LDMS node findings from precheck",
    )


def _sinfo_ok(*nodes):
    return {"rc": 0, "stdout": "\n".join(nodes), "stdout_lines": list(nodes), "stderr": ""}


def _skipped_by_node(context):
    details = context["hostvars"]["localhost"]["_deploy_skipped_node_details"]["ldms"]
    return {entry["node"]: entry["reason"] for entry in details}


def test_deploy_skips_precheck_flagged_node_even_if_sinfo_reports_it_healthy():
    """Issue #1786: c2 has slurmd stopped but sinfo still lists it (SlurmdTimeout)."""
    context = _deploy_context(
        {"slurm_control_node": ["ctrl1"], "slurm_node": ["c1", "c2"]},
        precheck_skipped=[{
            "node": "c2", "ip": "10.0.1.11",
            "reason": "slurmd_inactive", "detail": "slurmd state: inactive",
        }],
    )
    events = _run_deploy_inventory(context, sinfo=_sinfo_ok("c1", "c2"))

    assert context["_ldms_deploy_skip"] is False
    assert context["_ldms_deploy_reachable_hosts"] == ["c1", "ctrl1"]
    assert context["groups"]["ldms_deploy_reachable"] == ["c1", "ctrl1"]
    assert context["_ldms_host_map_hosts"] == ["c1", "ctrl1"]
    assert context["_ldms_deploy_aggregator_control_host"] == "ctrl1"
    localhost = context["hostvars"]["localhost"]
    assert _skipped_by_node(context) == {"c2": "slurmd_inactive"}
    assert localhost["_ldms_deploy_skip_reason"] == ""
    # Precheck already warned and paused for c2; deploy must not repeat it.
    assert not events


def test_deploy_keeps_aggregator_when_all_compute_nodes_are_down():
    """No healthy sampler node: aggregator still deploys with a full host map."""
    precheck = [
        {"node": "c1", "ip": "10.0.1.10", "reason": "slurmd_inactive", "detail": "x"},
        {"node": "c2", "ip": "10.0.1.11", "reason": "slurmd_inactive", "detail": "x"},
        {"node": "ctrl1", "ip": "10.0.1.12", "reason": "slurmctld_inactive", "detail": "x"},
    ]
    context = _deploy_context(
        {"slurm_control_node": ["ctrl1"], "slurm_node": ["c1", "c2"]},
        precheck_skipped=precheck,
    )
    events = _run_deploy_inventory(
        context,
        sinfo={"rc": 1, "stdout": "", "stdout_lines": [],
               "stderr": "slurm_load_partitions: Unable to contact slurm controller"},
    )

    assert context["_ldms_deploy_skip"] is False
    assert context["_ldms_deploy_aggregator_control_host"] == "ctrl1"
    assert context["_ldms_deploy_reachable_hosts"] == []
    assert "ldms_deploy_reachable" not in context["groups"]
    assert context["_ldms_host_map_fallback"] is True
    assert context["_ldms_host_map_hosts"] == ["c1", "c2", "ctrl1"]
    assert context["groups"]["ldms_deploy_aggregator_control"] == ["ctrl1"]
    assert _skipped_by_node(context) == {
        "c1": "slurmd_inactive", "c2": "slurmd_inactive", "ctrl1": "slurmctld_inactive",
    }
    warning = next(args["msg"] for kind, _n, args in events if kind == "debug")
    assert "aggregator and store are still deployed" in warning
    assert not any(kind == "pause" for kind, _n, _a in events)


def test_deploy_skips_ldms_with_warning_when_no_control_node_has_munge_key():
    """No usable control node: skip LDMS (warning + pause), never fail."""
    context = _deploy_context(
        {"slurm_control_node": ["ctrl1", "ctrl2"], "slurm_node": ["c1"]},
        precheck_skipped=[{
            "node": "ctrl1", "ip": "10.0.1.11",
            "reason": "ssh_unreachable", "detail": "x",
        }],
    )
    events = _run_deploy_inventory(context, munge={"ctrl2": "missing"})

    assert context["_ldms_deploy_skip"] is True
    assert context["_ldms_deploy_reachable_hosts"] == []
    assert "ldms_deploy_aggregator_control" not in context["groups"]
    reason = context["hostvars"]["localhost"]["_ldms_deploy_skip_reason"]
    assert reason == f"No reachable Slurm control node has a readable munge key at {MUNGE}"
    assert _skipped_by_node(context) == {
        "c1": "ldms_skipped",
        "ctrl1": "ssh_unreachable",
        "ctrl2": "munge_key_unavailable",
    }
    assert context["_ldms_sinfo_output"] == {"skipped": True, "changed": False}
    kinds = [kind for kind, _n, _a in events]
    assert kinds == ["debug", "pause"]
    warning = events[0][2]["msg"]
    assert "LDMS telemetry skipped for this run" in warning
    assert "ctrl1 (10.0.1.11):" in warning and "SSH unreachable" in warning
    assert f"ctrl2 (10.0.1.12):\n    munge key not readable at {MUNGE}" in warning
    assert int(events[1][2]["seconds"]) == 30


def test_deploy_uses_next_control_node_and_reports_unavailable_sinfo():
    """An unreachable first control node is skipped; sinfo failure is non-fatal."""
    context = _deploy_context(
        {
            "slurm_control_node": ["ctrl1", "ctrl2"],
            "slurm_node": ["c1", "c2"],
            "login_node": ["login1", "login2"],
        },
        precheck_skipped=[],
    )
    events = _run_deploy_inventory(
        context,
        munge={"ctrl1": "unreachable"},
        sinfo={"rc": 1, "stdout": "", "stdout_lines": [], "stderr": "sinfo: error"},
        ping={"login2": "unreachable"},
    )

    assert context["_ldms_deploy_aggregator_control_host"] == "ctrl2"
    assert context["_ldms_deploy_reachable_hosts"] == ["ctrl2", "login1"]
    assert _skipped_by_node(context) == {
        "c1": "sinfo_unavailable",
        "c2": "sinfo_unavailable",
        "ctrl1": "ssh_unreachable",
        "login2": "ssh_unreachable",
    }
    details = context["hostvars"]["localhost"]["_deploy_skipped_node_details"]["ldms"]
    c1 = next(entry for entry in details if entry["node"] == "c1")
    assert c1["detail"] == "sinfo failed on ctrl2: sinfo: error"
    assert [kind for kind, _n, _a in events] == ["debug", "pause"]


def test_deploy_reports_unresponsive_nodes_from_sinfo():
    """A node missing from sinfo (no precheck finding) is reported, not fatal."""
    context = _deploy_context(
        {"slurm_control_node": ["ctrl1"], "slurm_node": ["c1", "c2", "c3"]},
    )
    _run_deploy_inventory(context, sinfo=_sinfo_ok("c1", "c3"))
    assert context["_ldms_deploy_reachable_hosts"] == ["c1", "c3", "ctrl1"]
    assert _skipped_by_node(context) == {"c2": "slurm_not_responsive"}


def test_deploy_inventory_has_no_fatal_per_node_checks():
    """No assert/fail remains, and every delegated probe tolerates failures."""
    tasks = _load(LDMS_ROLE / "tasks/build_deployment_inventory.yml")
    for task in _walk_tasks(tasks):
        assert "ansible.builtin.assert" not in task, task["name"]
        assert "ansible.builtin.fail" not in task, task["name"]
    for name in (
        "Inspect munge keys on Slurm control nodes",
        "Get Slurm node status from control node (sinfo)",
        "Check SSH reachability of login and login-compiler nodes",
    ):
        task = _task_by_name(tasks, name)
        assert task["failed_when"] is False
        assert task["ignore_unreachable"] is True
    sinfo = _task_by_name(tasks, "Get Slurm node status from control node (sinfo)")
    assert "for attempt in" in sinfo["ansible.builtin.shell"]["cmd"]
    assert "ldms_sinfo_command | map('quote')" in sinfo["ansible.builtin.shell"]["cmd"]
    assert "until" not in sinfo
    sampler_tasks = _load(LDMS_ROLE / "tasks/prepare_ldms_sampler_config.yml")
    for task in sampler_tasks:
        if "delegate_to" in task:
            assert task["delegate_to"] == "{{ _ldms_deploy_aggregator_control_host }}"


def test_aggregator_deployment_is_guarded_by_munge_availability():
    """enable.yml skips the whole aggregator block only when LDMS is skipped."""
    tasks = _load(LDMS_ROLE / "tasks/enable.yml")
    block = _task_by_name(tasks, "Deploy LDMS aggregator with secure munge key handling")
    assert block["when"] == "not (_ldms_deploy_skip | default(false) | bool)"
    included = [task.get("ansible.builtin.include_tasks") for task in block["block"]]
    assert included == [
        "configure_ldms_aggregator.yml",
        "prepare_ldms_sampler_config.yml",
        "deploy_ldms_aggregator_k8s.yml",
        "reconcile_vector_ldms_bridge.yml",
        "verify_ldms.yml",
    ]


def _render_host_map(context_values):
    environment = Environment(
        loader=FileSystemLoader(str(LDMS_ROLE / "templates/ldms")),
        undefined=StrictUndefined,
        autoescape=False,
    )
    template = environment.get_template("host_map.slurm-cluster.json.j2")
    return json.loads(template.render(**context_values))


def test_host_map_renders_fallback_with_all_nodes():
    """The aggregator host map is never empty when Slurm nodes are defined."""
    groups = {"slurm_control_node": ["ctrl1"], "slurm_node": ["c1"], "login_node": ["l1"]}
    hostvars = {
        "localhost": {"domain_name": "cluster.local"},
        "ctrl1": {"ansible_host": "10.0.0.1"},
        "c1": {"ansible_host": "10.0.0.2"},
        "l1": {"ansible_host": "10.0.0.3"},
    }
    host_map = _render_host_map({
        "_ldms_deploy_reachable_hosts": [],
        "_ldms_host_map_hosts": ["c1", "ctrl1", "l1"],
        "groups": groups,
        "hostvars": hostvars,
    })
    assert [(entry["hostname"], entry["subrole"]) for entry in host_map] == [
        ("c1.cluster.local", "Compute"),
        ("ctrl1.cluster.local", "Control"),
        ("l1.cluster.local", "Login"),
    ]
    legacy = _render_host_map({
        "_ldms_deploy_reachable_hosts": ["c1"],
        "groups": groups,
        "hostvars": hostvars,
    })
    assert [entry["ip_address"] for entry in legacy] == ["10.0.0.2"]


# -----------------------------------------------------------------------------
# Sampler play and final status
# -----------------------------------------------------------------------------

def test_sampler_failures_are_rescued_and_reported():
    """A failing sampler node is recorded with a reason instead of failing."""
    node_tasks = _load(LDMS_ROLE / "tasks/configure_ldms_sampler_node.yml")
    block = _task_by_name(node_tasks, "Configure LDMS sampler and record the outcome")
    assert block["rescue"], "sampler configuration must be rescued per node"
    rescue_fact = _task_by_name(block["rescue"], "Record LDMS sampler configuration failure")
    assert rescue_fact["ansible.builtin.set_fact"]["_ldms_sampler_result"]["status"] == "failed"

    playbook = _load(LDMS_PLAYBOOK)
    sampler_play = _task_by_name(playbook, "Configure LDMS Sampler on Reachable Slurm Nodes")
    assert sampler_play["any_errors_fatal"] is False
    record_play = _task_by_name(playbook, "Record LDMS Sampler Results")
    assert record_play["hosts"] == "kube_vip_group"

    context = Vars(_role_vars(
        LDMS_ROLE,
        ["ldms_warning_pause_seconds", "ldms_warning_pause_prompt",
         "ldms_sampler_nodes_failed_msg"],
    ))
    context.set("groups", {"ldms_deploy_reachable": ["c1", "c2", "c3", "c4"]})
    context.set("hostvars", {
        "localhost": {
            "_deploy_skipped_node_details": {"ldms": [
                {"node": "c9", "ip": "10.0.0.9", "reason": "slurmd_inactive", "detail": "x"},
            ]},
        },
        "c1": {"ansible_host": "10.0.0.1",
               "_ldms_sampler_result": {"status": "configured", "detail": ""}},
        "c2": {"ansible_host": "10.0.0.2",
               "_ldms_sampler_result": {"status": "failed", "detail": "Wait: timeout"}},
        "c3": {"ansible_host": "10.0.0.3",
               "_ldms_sampler_result": {"status": "unreachable", "detail": "lost"}},
        "c4": {"ansible_host": "10.0.0.4"},
    })
    events = run_tasks(_load(LDMS_ROLE / "tasks/record_sampler_results.yml"), context)

    localhost = context["hostvars"]["localhost"]
    reasons = {e["node"]: e["reason"] for e in localhost["_deploy_skipped_node_details"]["ldms"]}
    assert reasons == {
        "c9": "slurmd_inactive",
        "c2": "sampler_config_failed",
        "c3": "ssh_unreachable",
        "c4": "sampler_config_failed",
    }
    assert [kind for kind, _n, _a in events] == ["debug", "pause"]
    assert "c2 (10.0.0.2): sampler_config_failed — Wait: timeout" in events[0][2]["msg"]


def _ldms_status(cfg_on, skip_reason, aggregator_running):
    play = _task_by_name(_load(DEPLOY_PLAYBOOK), "Set deployment result facts")
    sources = _task_by_name(play["tasks"], "Set source metrics-only results")
    bridges = _task_by_name(play["tasks"], "Set bridge results")
    ok = {"rc": 0, "stdout": "1", "stdout_lines": ["vector-ldms Running"]}
    down = {"rc": 1, "stdout": "", "stdout_lines": []}
    context = Vars({
        "_cfg": {
            "telemetry_sources": {"ldms": {"metrics_enabled": cfg_on}, "idrac": {}},
            "telemetry_bridges": {"vector_ldms": {"metrics_enabled": True}, "vector_ome": {}},
        },
        "_kv": {
            "_ldms_aggregator_sts": ok if aggregator_running else down,
            "_ldms_aggregator_pods": ok if aggregator_running else down,
            "_ldms_store_sts": ok if aggregator_running else down,
            "_ldms_store_pods": ok if aggregator_running else down,
            "_vector_ldms_deployment": ok if aggregator_running else down,
            "_vector_ldms_pods": ok if aggregator_running else down,
        },
        "_ldms_deploy_skip_reason": skip_reason,
    })
    ldms = render(
        sources["ansible.builtin.set_fact"]["_deploy_result_ldms_metrics"],
        context.child(sources["vars"]),
    )
    bridge = render(
        bridges["ansible.builtin.set_fact"]["_deploy_result_vector_ldms"],
        context.child(bridges["vars"]),
    )
    return str(ldms).strip(), str(bridge).strip()


def test_ldms_status_is_skipped_when_munge_key_is_unavailable():
    """LDMS skipped for missing munge key reports 'skipped', not 'failed'."""
    assert _ldms_status(True, "No reachable Slurm control node", False) == ("skipped", "skipped")
    assert _ldms_status(True, "", False) == ("failed", "failed")
    assert _ldms_status(True, "", True) == ("deployed", "deployed")


def test_status_reports_skipped_ldms_nodes_and_warnings():
    """telemetry_status.yml lists skipped nodes with reasons and warnings."""
    tasks = _load(COMMON_ROLE / "tasks/write_telemetry_status.yml")
    context = Vars({
        "_deploy_skipped_node_details": {"ldms": [
            {"node": "c2", "ip": "10.0.0.2", "reason": "slurmd_inactive", "detail": "d2"},
            {"node": "c1", "ip": "10.0.0.1", "reason": "ssh_unreachable", "detail": "d1"},
        ]},
        "hostvars": {"localhost": {}},
    })
    for name in ("Normalize skipped deployment nodes", "Build deployment warnings"):
        run_tasks([_task_by_name(tasks, name)], context)
    assert context["_deploy_warnings"] == [
        "LDMS sampler skipped on 2 Slurm node(s); "
        "fix them and re-run telemetry.yml to add them to LDMS"
    ]
    events = run_tasks([_task_by_name(tasks, "Display LDMS skipped node details")], context)
    assert events[0][2]["msg"][1:] == [
        "  - c1 (10.0.0.1): ssh_unreachable — d1",
        "  - c2 (10.0.0.2): slurmd_inactive — d2",
    ]

    skipped_context = Vars({
        "_deploy_skipped_node_details": {"ldms": [
            {"node": "c1", "ip": "10.0.0.1", "reason": "ssh_unreachable", "detail": "d1"},
        ]},
        "_ldms_deploy_skip_reason": "No Slurm control node is defined in the cluster inventory",
        "hostvars": {"localhost": {}},
    })
    for name in ("Normalize skipped deployment nodes", "Build deployment warnings"):
        run_tasks([_task_by_name(tasks, name)], skipped_context)
    assert skipped_context["_deploy_warnings"] == [
        "LDMS skipped: No Slurm control node is defined in the cluster inventory"
    ]

    environment = _environment(native=False)
    environment.loader = FileSystemLoader(str(COMMON_ROLE / "templates"))
    status = yaml.safe_load(environment.get_template("telemetry_status.yml.j2").render(
        _deployment_status="passed",
        telemetry_namespace="telemetry",
        ansible_date_time={"iso8601": "2026-11-27T00:00:00Z"},
        project_name="project_default",
        _sink_results={}, _source_results={}, _bridge_results={},
        _deploy_skipped_node_details=context["_deploy_skipped_node_details"],
        _deploy_warnings=context["_deploy_warnings"],
    ))
    assert status["overall_status"] == "success"
    assert "deploy_unreachable_nodes" not in status
    assert status["deploy_skipped_nodes"]["ldms"][0] == {
        "node": "c1", "ip": "10.0.0.1", "reason": "ssh_unreachable", "detail": "d1",
    }
    assert status["deploy_warnings"] == context["_deploy_warnings"]


def test_ldms_only_run_does_not_apply_empty_vmscrape_manifest():
    """An LDMS-only run renders no scrape object, so kubectl apply is skipped."""
    tasks = _load(VICTORIA_METRICS / "tasks/deploy.yml")
    read_task = _task_by_name(tasks, "Read the rendered VMPodScrape manifest")
    assert read_task["register"] == "_vmscrape_manifest"
    guard = _task_by_name(tasks, "Apply VMPodScrape CR")["when"][1]
    assert "_vmscrape_manifest.content" in guard and "b64decode" in guard
    pattern = re.search(r"search\('([^']+)'\)", guard).group(1)

    environment = _environment(native=False)
    environment.loader = FileSystemLoader(str(VICTORIA_METRICS / "templates"))
    template = environment.get_template("victoria-operator-vmscrape.yaml.j2")

    def _render(enabled):
        sources = {name: {} for name in ("idrac", "powerscale", "ufm", "vast")}
        sources["ldms"] = {"metrics_enabled": True}
        for name in enabled:
            sources[name] = {"metrics_enabled": True}
        return template.render(
            telemetry_namespace="telemetry",
            telemetry_config={"telemetry_sources": sources, "ufm_configuration": {}},
        )

    ldms_only = _render([])
    assert re.search(pattern, ldms_only) is None
    assert [doc for doc in yaml.safe_load_all(ldms_only) if doc] == []

    with_ufm = _render(["ufm"])
    assert re.search(pattern, with_ufm) is not None
    assert [doc["kind"] for doc in yaml.safe_load_all(with_ufm) if doc] == ["VMServiceScrape"]
