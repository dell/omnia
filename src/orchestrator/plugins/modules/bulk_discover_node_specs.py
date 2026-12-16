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
#!/usr/bin/python
# pylint: disable=import-error,no-name-in-module,line-too-long,too-many-locals
"""
Ansible module to bulk-discover hardware specs from iDRAC Redfish API
across multiple nodes in parallel.

Supports two discovery modes:

  Heterogeneous (per-node):  Each compute node is individually queried
      via its iDRAC.  Use the ``nodes`` parameter.

  Homogeneous (per-group):  For each hardware group one sample node is
      queried and the discovered specs are replicated to every node in
      that group.  Use the ``groups`` parameter.

Exactly one of ``nodes`` or ``groups`` must be provided.

Designed for HPC clusters with 500-2000 nodes where serial Ansible
URI loops are prohibitively slow (50-80 min at 1000 nodes serial
vs ~4 min at 20 parallel threads).

GPU fallback detection via PCIe device enumeration is included.

Usage in playbook (heterogeneous):
  bulk_discover_node_specs:
    nodes: "{{ cmpt_list }}"
    bmc_ip_map: "{{ bmc_ip_map }}"
    bmc_username: "{{ bmc_username }}"
    bmc_password: "{{ bmc_password }}"
    max_parallel: 20
    connect_timeout: 60
    defaults:
      real_memory: 884736
      corespersocket: 72
      threadspercore: 1
  register: bulk_discovery

Usage in playbook (homogeneous group):
  bulk_discover_node_specs:
    groups: "{{ sample_idrac_groups }}"
    bmc_ip_map: "{{ bmc_ip_map }}"
    bmc_username: "{{ bmc_username }}"
    bmc_password: "{{ bmc_password }}"
    max_parallel: 20
    connect_timeout: 60
    defaults:
      real_memory: 884736
      corespersocket: 72
      threadspercore: 1
      sockets: 2
  register: bulk_discovery
"""
import json
import re
import socket
import ssl
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from ansible.module_utils.basic import AnsibleModule

DOCUMENTATION = r'''
---
module: bulk_discover_node_specs
short_description: Discover hardware specifications from multiple iDRACs
description:
  - Queries Dell iDRAC Redfish endpoints concurrently to discover CPU, memory, and GPU details.
  - In heterogeneous mode, discovers every host supplied in O(nodes).
  - In homogeneous mode, discovers one reachable sample from each group in O(groups) and applies
    those specifications to every host in that group.
  - Exactly one of O(nodes) and O(groups) must be supplied.
options:
  nodes:
    description:
      - Hostnames to discover individually in heterogeneous mode.
      - Mutually exclusive with O(groups).
    type: list
    elements: str
  groups:
    description:
      - Mapping of hardware-group names to lists of hostnames for homogeneous discovery.
      - Mutually exclusive with O(nodes).
    type: dict
  bmc_ip_map:
    description:
      - Mapping of each hostname to its iDRAC IP address or resolvable hostname.
    type: dict
    required: true
  bmc_ipv6_map:
    description:
      - Mapping of each hostname to its iDRAC IPv6 address (C(BMC_IPV6)).
      - A node with both addresses is reached over IPv6 when a TCP connect to port 443 succeeds within O(connect_timeout), otherwise over IPv4.
      - If the first Redfish request over IPv6 gets no HTTP answer, it is repeated once over IPv4 and the node keeps that family.
      - An HTTP error status never switches the family.
    type: dict
    default: {}
  bmc_username:
    description:
      - Username used to authenticate to the iDRAC Redfish API.
    type: str
    required: true
  bmc_password:
    description:
      - Password used to authenticate to the iDRAC Redfish API.
    type: str
    required: true
  max_parallel:
    description:
      - Maximum number of concurrent node or group discovery workers.
    type: int
    default: 20
  connect_timeout:
    description:
      - Timeout, in seconds, for each Redfish request and for the TCP connect that selects the address family.
    type: int
    default: 60
  defaults:
    description:
      - Hardware values used when a Redfish property is unavailable.
      - Supported keys are C(real_memory), C(corespersocket), C(threadspercore), and C(sockets).
      - C(real_memory) must be specified in megabytes (MB) for Slurm compatibility.
    type: dict
    default: {}
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Discover every compute node independently
  omnia.orchestrator.bulk_discover_node_specs:
    nodes: "{{ compute_nodes }}"
    bmc_ip_map: "{{ bmc_ip_map }}"
    bmc_username: "{{ bmc_username }}"
    bmc_password: "{{ bmc_password }}"
    max_parallel: 20
    connect_timeout: 60
    defaults:
      real_memory: 884736
      corespersocket: 72
      threadspercore: 1
  register: node_discovery

- name: Discover one representative node per homogeneous hardware group
  omnia.orchestrator.bulk_discover_node_specs:
    groups: "{{ hardware_groups }}"
    bmc_ip_map: "{{ bmc_ip_map }}"
    bmc_username: "{{ bmc_username }}"
    bmc_password: "{{ bmc_password }}"
    defaults:
      real_memory: 884736
      corespersocket: 72
      threadspercore: 1
      sockets: 2
  register: group_discovery
'''

RETURN = r'''
node_params:
  description: Discovered or defaulted Slurm node parameters for the requested hosts.
  type: list
  elements: dict
  returned: always
  sample:
    - NodeName: node01
      Sockets: 2
      CoresPerSocket: 32
      ThreadsPerCore: 2
      RealMemory: 524288
      Gres: gpu:4
gpu_params:
  description: Mapping of hostnames to Redfish GPU records for hosts with detected GPUs.
  type: dict
  returned: always
bmc_endpoint_report:
  description:
    - One entry per queried node with the address family used and whether IPv4 was used as a fallback.
    - Each entry has C(hostname), C(family) (C(ipv6) or C(ipv4)), C(fallback) (boolean), C(result) (C(ok), C(unreachable) or C(http_error)) and C(http_status) (integer or null).
    - Neither an address nor a credential is included.
  type: list
  elements: dict
  returned: always
failed_nodes:
  description: Hostnames that could not be discovered in heterogeneous mode.
  type: list
  elements: str
  returned: always
total_nodes:
  description: Total number of hosts requested.
  type: int
  returned: always
discovered_count:
  description: Number of hosts whose specifications were discovered successfully.
  type: int
  returned: always
failed_groups:
  description: Hardware groups for which no sample iDRAC responded.
  type: list
  elements: str
  returned: when O(groups) is supplied
total_groups:
  description: Total number of hardware groups requested.
  type: int
  returned: when O(groups) is supplied
group_sample_nodes:
  description: Mapping of hardware-group names to the sample host used for discovery.
  type: dict
  returned: when O(groups) is supplied
'''


# ─── Input validation helpers ────────────────────────────────────────────────

def _validate_int_value(value, attr_name, min_val, max_val, default_val, hostname, validation_failures):
    """Validate an integer hardware attribute against min/max bounds.

    Args:
        value: The value to validate (can be int, float, or string)
        attr_name: Name of the attribute for logging
        min_val: Minimum allowed value
        max_val: Maximum allowed value
        default_val: Default value to use if validation fails
        hostname: Node hostname for logging
        validation_failures: List to record validation failures

    Returns:
        Validated integer value or default_val if validation fails
    """
    try:
        # Type check: must be convertible to int
        int_value = int(value)
    except (ValueError, TypeError):
        msg = f"{hostname}: {attr_name} - Invalid type '{value}' (expected integer). Using default value: {default_val}"
        print(f"[VALIDATION WARNING] {msg}")
        validation_failures.append(msg)
        return default_val

    # Range check
    if int_value < min_val:
        msg = f"{hostname}: {attr_name} - Value {int_value} is below minimum {min_val}. Using default value: {default_val}"
        print(f"[VALIDATION WARNING] {msg}")
        validation_failures.append(msg)
        return default_val
    if int_value > max_val:
        msg = f"{hostname}: {attr_name} - Value {int_value} exceeds maximum {max_val}. Using default value: {default_val}"
        print(f"[VALIDATION WARNING] {msg}")
        validation_failures.append(msg)
        return default_val

    return int_value


def _validate_hostname(hostname):
    """Validate NodeName contains only safe characters.

    Rejects newlines, equals signs, and shell metacharacters.
    """
    if not hostname or not isinstance(hostname, str):
        return False
    # Allow alphanumeric, hyphens, dots only
    if not re.match(r'^[A-Za-z0-9._-]+$', hostname):
        return False
    # Reject newlines, equals, and shell metacharacters
    forbidden = ['\n', '\r', '=', ';', '&', '|', '$', '`', '(', ')', '<', '>']
    if any(char in hostname for char in forbidden):
        return False
    return True


# Validation bounds (based on vendor research)
VALIDATION_BOUNDS = {
    "sockets": {"min": 1, "max": 16},
    "cores_per_socket": {"min": 1, "max": 160},
    "threads_per_core": {"min": 1, "max": 2},
    "real_memory_mb": {"min": 8192, "max": 8000000000},  # 8GB to 8TB in MB
    "gpu_count": {"min": 0, "max": 16},
}


# ─── Redfish API helpers ───────────────────────────────────────────────────

def _create_ssl_context():
    """Create an unverified SSL context for iDRAC self-signed certs."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _authority(host):
    """Return ``host`` as a URL authority, bracketing an IPv6 literal."""
    host = str(host)
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def _tcp_connects(address, timeout, port=443):
    """Return True when a TCP connection to ``address`` opens within ``timeout``.

    No data is sent, so no credential reaches the iDRAC.
    """
    try:
        with socket.create_connection((address, port), timeout=timeout):
            return True
    except OSError:
        return False


def _select_endpoint(bmc_ipv4, bmc_ipv6, timeout):
    """Choose the iDRAC address of a node (ER-ORCH-013 FR-1.5).

    Returns (address, family, fallback). A node with both addresses uses IPv6
    when a TCP connect to port 443 succeeds and IPv4 otherwise (fallback).
    """
    if bmc_ipv6 and bmc_ipv4:
        if _tcp_connects(bmc_ipv6, timeout):
            return bmc_ipv6, "ipv6", False
        return bmc_ipv4, "ipv4", True
    if bmc_ipv6:
        return bmc_ipv6, "ipv6", False
    return bmc_ipv4, "ipv4", False


def _http_status(error):
    """Return the HTTP status in a ``_redfish_get`` error, or None when nothing answered."""
    match = re.match(r"HTTP (\d{3})", str(error))
    return int(match.group(1)) if match else None


def _redfish_get(bmc_ip, path, username, password, timeout):
    """Perform a Redfish GET request and return parsed JSON.

    Returns (success, json_data_or_error_string). An error that starts with
    ``HTTP <status>`` means the iDRAC answered.
    """
    url = f"https://{_authority(bmc_ip)}{path}"
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "OData-Version": "4.0",
    }

    # Build basic auth header
    import base64
    credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
    headers["Authorization"] = f"Basic {credentials}"

    req = urllib.request.Request(url, headers=headers, method="GET")
    ctx = _create_ssl_context()

    try:
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)  # nosec B310
        try:
            data = json.loads(resp.read().decode())
            return (True, data)
        except ValueError:
            return (False, f"HTTP {getattr(resp, 'status', 200)}: invalid JSON response")
        finally:
            resp.close()
    except urllib.error.HTTPError as exc:
        return (False, f"HTTP {exc.code}: {exc.reason}")
    except urllib.error.URLError as exc:
        return (False, f"URL error: {exc.reason}")
    except Exception as exc:  # pylint: disable=broad-except
        return (False, str(exc))



# ─── GPU detection ─────────────────────────────────────────────────────────

def _detect_gpus_from_processors(proc_members):
    """Extract NVIDIA GPUs from Processor members (primary detection)."""
    gpus = []
    for member in proc_members:
        if member.get("ProcessorType") != "GPU":
            continue
        manufacturer = member.get("Manufacturer", "")
        if re.search(r"nvidia", manufacturer, re.IGNORECASE):
            gpus.append(member)
    return gpus


def _detect_gpus_from_pcie(bmc_ip, username, password, timeout):
    """Fallback GPU detection via PCIe device enumeration.

    Queries PCIeDevices collection, then individual devices for ClassCode
    and manufacturer matching.
    """
    gpus = []

    # Get PCIe device list
    ok, data = _redfish_get(
        bmc_ip,
        "/redfish/v1/Chassis/System.Embedded.1/PCIeDevices",
        username, password, timeout,
    )
    if not ok or "Members" not in data:
        return gpus

    device_urls = [
        m.get("@odata.id", "") for m in data.get("Members", [])
        if m.get("@odata.id")
    ]

    # Query each PCIe device for GPU identification
    for dev_url in device_urls:
        ok, dev_data = _redfish_get(bmc_ip, dev_url, username, password, timeout)
        if not ok:
            continue

        class_code = dev_data.get("ClassCode", "")
        vendor_id = dev_data.get("VendorId", "")
        manufacturer = dev_data.get("Manufacturer", "")
        name = dev_data.get("Name", "")

        # ClassCode 0x0300 = VGA controller, 0x0302 = 3D controller
        if class_code in ("0x0300", "0x0302") and vendor_id:
            gpus.append(dev_data)
        elif (re.search(r"nvidia", manufacturer, re.IGNORECASE)
              and re.search(r"GPU|RTX|TESLA|A100|H100|L40|GB", name, re.IGNORECASE)):
            gpus.append(dev_data)

    return gpus


# ─── Per-node discovery ────────────────────────────────────────────────────

def _discover_single_node(hostname, bmc_ip, username, password,
                          timeout, defaults, validation_failures,
                          bmc_ipv6="", report=None):
    """Discover hardware specs for a single node via iDRAC Redfish.

    ``bmc_ip`` is the BMC_IPV4 address and ``bmc_ipv6`` the optional BMC_IPV6
    address. When ``report`` is a list, one endpoint entry is appended to it.

    Returns (hostname, node_params_dict, gpu_list, error_string_or_None).
    """
    # Get user-provided defaults with hardcoded fallbacks (values in MB)
    user_default_memory = defaults.get("real_memory", 884736)
    user_default_cores = defaults.get("corespersocket", 72)
    user_default_threads = defaults.get("threadspercore", 1)
    user_default_sockets = defaults.get("sockets", 2)

    # Validate user-provided defaults (soft failure - use hardcoded fallback if invalid)
    bounds = VALIDATION_BOUNDS
    default_memory = _validate_int_value(
        user_default_memory, "User default RealMemory",
        bounds["real_memory_mb"]["min"], bounds["real_memory_mb"]["max"],
        884736, hostname, validation_failures
    )
    default_cores = _validate_int_value(
        user_default_cores, "User default CoresPerSocket",
        bounds["cores_per_socket"]["min"], bounds["cores_per_socket"]["max"],
        72, hostname, validation_failures
    )
    default_threads = _validate_int_value(
        user_default_threads, "User default ThreadsPerCore",
        bounds["threads_per_core"]["min"], bounds["threads_per_core"]["max"],
        1, hostname, validation_failures
    )
    default_sockets = _validate_int_value(
        user_default_sockets, "User default Sockets",
        bounds["sockets"]["min"], bounds["sockets"]["max"],
        2, hostname, validation_failures
    )

    # ── Step 0: Choose the address family ──
    address, family, fallback = _select_endpoint(bmc_ip, bmc_ipv6, timeout)

    # ── Step 1: Read Processors ──
    proc_path = "/redfish/v1/Systems/System.Embedded.1/Processors?$expand=*($levels=1)"
    ok, proc_data = _redfish_get(address, proc_path, username, password, timeout)
    if not ok and family == "ipv6" and bmc_ip and _http_status(proc_data) is None:
        # No HTTP answer over IPv6: repeat once over IPv4 and keep that family.
        address, family, fallback = bmc_ip, "ipv4", True
        ok, proc_data = _redfish_get(address, proc_path, username, password, timeout)
    first_error = None if ok else proc_data

    proc_ok = ok
    if ok:
        members = proc_data.get("Members", [])
        cpus = [m for m in members if m.get("ProcessorType") == "CPU"]
        gpus = _detect_gpus_from_processors(members)
    else:
        cpus = []
        gpus = []

    # ── Step 2: GPU fallback via PCIe devices ──
    if not gpus:
        gpus = _detect_gpus_from_pcie(address, username, password, timeout)

    # ── Step 3: Read System info for memory ──
    ok, sys_data = _redfish_get(
        address,
        "/redfish/v1/Systems/System.Embedded.1",
        username, password, timeout,
    )

    sys_ok = ok

    if report is not None:
        if proc_ok or sys_ok:
            outcome, status = "ok", 200
        else:
            status = _http_status(first_error)
            outcome = "http_error" if status else "unreachable"
        report.append({
            "hostname": hostname, "family": family, "fallback": fallback,
            "result": outcome, "http_status": status,
        })
    if ok:
        total_gib = (sys_data
                     .get("MemorySummary", {})
                     .get("TotalSystemMemoryGiB", default_memory))
        # Convert GiB to MB for Slurm compatibility (1 GiB = 1024 MB)
        total_mb = int(total_gib * 1024)
        real_memory = int(total_mb * 0.90)
    else:
        real_memory = default_memory

    # If both processor and system calls failed, iDRAC is unreachable - use defaults and return error for tracking
    if not proc_ok and not sys_ok:
        # Build node_params with defaults
        node_params = {
            "NodeName": hostname,
            "Sockets": default_sockets,
            "CoresPerSocket": default_cores,
            "ThreadsPerCore": default_threads,
            "RealMemory": default_memory,
        }
        tried = [bmc_ipv6, address] if fallback else [address]
        return (hostname, node_params, [], f"iDRAC unreachable at {', '.join(tried)}")

    # ── Step 4: Build node_params ──
    sockets = max(len(cpus), 1)
    if cpus:
        cores_per_socket = cpus[0].get("TotalEnabledCores", default_cores)
        total_threads = cpus[0].get("TotalThreads", default_threads)
        total_cores = cpus[0].get("TotalCores", 1)
        threads_per_core = total_threads // max(total_cores, 1)
    else:
        cores_per_socket = default_cores
        threads_per_core = default_threads

    # ── Step 5: Validate hostname ──
    if not _validate_hostname(hostname):
        print(f"[VALIDATION WARNING] {hostname}: Invalid hostname '{hostname}' (contains unsafe characters). Skipping node.")
        return (hostname, {}, [], f"Invalid hostname: {hostname}")

    # ── Step 6: Validate hardware attributes (use validated defaults as fallback)
    bounds = VALIDATION_BOUNDS

    validated_sockets = _validate_int_value(
        sockets, "Sockets",
        bounds["sockets"]["min"], bounds["sockets"]["max"],
        default_sockets, hostname, validation_failures
    )

    validated_cores = _validate_int_value(
        cores_per_socket, "CoresPerSocket",
        bounds["cores_per_socket"]["min"], bounds["cores_per_socket"]["max"],
        default_cores, hostname, validation_failures
    )

    validated_threads = _validate_int_value(
        threads_per_core, "ThreadsPerCore",
        bounds["threads_per_core"]["min"], bounds["threads_per_core"]["max"],
        default_threads, hostname, validation_failures
    )

    validated_memory = _validate_int_value(
        real_memory, "RealMemory",
        bounds["real_memory_mb"]["min"], bounds["real_memory_mb"]["max"],
        default_memory, hostname, validation_failures
    )

    gpu_count = len(gpus) if gpus else 0
    validated_gpu_count = _validate_int_value(
        gpu_count, "GPU count",
        bounds["gpu_count"]["min"], bounds["gpu_count"]["max"],
        0, hostname, validation_failures
    )

    node_params = {
        "NodeName": hostname,
        "Sockets": validated_sockets,
        "CoresPerSocket": validated_cores,
        "ThreadsPerCore": validated_threads,
        "RealMemory": validated_memory,
    }

    if validated_gpu_count > 0:
        node_params["Gres"] = f"gpu:{validated_gpu_count}"

    return (hostname, node_params, gpus, None)


# ─── Per-group discovery (homogeneous) ────────────────────────────────────

def _discover_group(group_name, group_nodes, bmc_ip_map, username,
                    password, timeout, defaults, validation_failures,
                    bmc_ipv6_map=None, report=None):
    """Discover hardware specs for a homogeneous group via iDRAC Redfish.

    Tries each node in the group sequentially until one iDRAC responds,
    then replicates the discovered specs to all nodes in the group.

    Returns (group_name, node_params_list, gpu_dict, sample_node_or_None,
             failed_bool).
    """
    default_memory = defaults.get("real_memory", 884736)
    default_cores = defaults.get("corespersocket", 72)
    default_threads = defaults.get("threadspercore", 1)
    default_sockets = defaults.get("sockets", 2)

    # Try each node until one responds
    sample_hostname = None
    sample_params = None
    sample_gpus = []
    attempted_any = False
    all_failed = True

    for hostname in group_nodes:
        bmc_ip = bmc_ip_map.get(hostname) or ""
        bmc_ipv6 = (bmc_ipv6_map or {}).get(hostname) or ""
        if not bmc_ip and not bmc_ipv6:
            continue
        attempted_any = True
        _, params, gpus, error = _discover_single_node(
            hostname, bmc_ip, username, password, timeout, defaults,
            validation_failures, bmc_ipv6, report,
        )
        if error is None:
            sample_hostname = hostname
            sample_params = params
            sample_gpus = gpus
            all_failed = False
            break

    # Replicate discovered (or default) specs to all nodes in group
    node_params_list = []
    gpu_dict = {}

    if sample_params:
        for hostname in group_nodes:
            entry = dict(sample_params)
            entry["NodeName"] = hostname
            node_params_list.append(entry)
            if sample_gpus:
                gpu_dict[hostname] = sample_gpus
    else:
        # All iDRACs in group failed — use defaults with validation
        bounds = VALIDATION_BOUNDS
        for hostname in group_nodes:
            if not _validate_hostname(hostname):
                print(f"[VALIDATION WARNING] {hostname}: Invalid hostname '{hostname}' (contains unsafe characters). Skipping node.")
                continue

            validated_sockets = _validate_int_value(
                default_sockets, "Sockets",
                bounds["sockets"]["min"], bounds["sockets"]["max"],
                default_sockets, hostname, validation_failures
            )

            validated_cores = _validate_int_value(
                default_cores, "CoresPerSocket",
                bounds["cores_per_socket"]["min"], bounds["cores_per_socket"]["max"],
                default_cores, hostname, validation_failures
            )

            validated_threads = _validate_int_value(
                default_threads, "ThreadsPerCore",
                bounds["threads_per_core"]["min"], bounds["threads_per_core"]["max"],
                default_threads, hostname, validation_failures
            )

            validated_memory = _validate_int_value(
                default_memory, "RealMemory",
                bounds["real_memory_mb"]["min"], bounds["real_memory_mb"]["max"],
                default_memory, hostname, validation_failures
            )

            node_params_list.append({
                "NodeName": hostname,
                "Sockets": validated_sockets,
                "CoresPerSocket": validated_cores,
                "ThreadsPerCore": validated_threads,
                "RealMemory": validated_memory,
            })

    return (group_name, node_params_list, gpu_dict, sample_hostname,
            all_failed)


# ─── Main module ────────────────────────────────────────────────────────────

def run_module():
    """Ansible module entry point."""
    module_args = {
        "nodes": {
            "type": "list", "required": False, "default": None,
            "elements": "str",
        },
        "groups": {
            "type": "dict", "required": False, "default": None,
        },
        "bmc_ip_map": {"type": "dict", "required": True},
        "bmc_ipv6_map": {"type": "dict", "required": False, "default": {}},
        "bmc_username": {"type": "str", "required": True, "no_log": True},
        "bmc_password": {"type": "str", "required": True, "no_log": True},
        "max_parallel": {
            "type": "int", "required": False, "default": 20,
        },
        "connect_timeout": {
            "type": "int", "required": False, "default": 60,
        },
        "defaults": {
            "type": "dict", "required": False, "default": {},
        },
    }

    module = AnsibleModule(
        argument_spec=module_args,
        supports_check_mode=True,
        mutually_exclusive=[("nodes", "groups")],
        required_one_of=[("nodes", "groups")],
    )

    nodes = module.params["nodes"]
    groups = module.params["groups"]
    bmc_ip_map = module.params["bmc_ip_map"]
    bmc_ipv6_map = module.params["bmc_ipv6_map"] or {}
    bmc_username = module.params["bmc_username"]
    bmc_password = module.params["bmc_password"]
    max_parallel = module.params["max_parallel"]
    connect_timeout = module.params["connect_timeout"]
    defaults = module.params["defaults"]

    # Dispatch to per-node or per-group discovery
    if groups is not None:
        _run_group_discovery(
            module, groups, bmc_ip_map, bmc_username, bmc_password,
            max_parallel, connect_timeout, defaults, bmc_ipv6_map,
        )
    else:
        _run_node_discovery(
            module, nodes or [], bmc_ip_map, bmc_username, bmc_password,
            max_parallel, connect_timeout, defaults, bmc_ipv6_map,
        )


def _run_node_discovery(module, nodes, bmc_ip_map, bmc_username,
                        bmc_password, max_parallel, connect_timeout,
                        defaults, bmc_ipv6_map=None):
    """Heterogeneous mode: discover every node individually in parallel."""
    bmc_ipv6_map = bmc_ipv6_map or {}
    endpoint_report = []
    result = {
        "changed": False,
        "node_params": [],
        "gpu_params": {},
        "failed_nodes": [],
        "total_nodes": len(nodes),
        "discovered_count": 0,
        "bmc_endpoint_report": [],
    }

    if module.check_mode or not nodes:
        module.exit_json(**result)

    # Validate that all nodes have BMC IPs
    missing_bmc = [n for n in nodes if n not in bmc_ip_map and n not in bmc_ipv6_map]
    if missing_bmc:
        module.warn(
            f"No BMC IP found for {len(missing_bmc)} node(s): "
            f"{', '.join(missing_bmc[:10])}"
            f"{'...' if len(missing_bmc) > 10 else ''}"
        )

    # Parallel iDRAC discovery
    validation_failures = []
    workers = min(max_parallel, len(nodes))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {}
        for hostname in nodes:
            bmc_ip = bmc_ip_map.get(hostname) or ""
            bmc_ipv6 = bmc_ipv6_map.get(hostname) or ""
            if not bmc_ip and not bmc_ipv6:
                result["failed_nodes"].append(hostname)
                continue
            future = pool.submit(
                _discover_single_node,
                hostname, bmc_ip, bmc_username, bmc_password,
                connect_timeout, defaults, validation_failures,
                bmc_ipv6, endpoint_report,
            )
            futures[future] = hostname

        for future in as_completed(futures):
            hostname = futures[future]
            try:
                _, node_params, gpus, error = future.result()
                if error:
                    result["failed_nodes"].append(hostname)
                    result["node_params"].append(node_params)
                    module.warn(
                        f"iDRAC discovery failed for {hostname}: {error} "
                        f"— falling back to default values"
                    )
                else:
                    result["node_params"].append(node_params)
                    if gpus:
                        result["gpu_params"][hostname] = gpus
                    result["discovered_count"] += 1
            except Exception as exc:  # pylint: disable=broad-except
                result["failed_nodes"].append(hostname)
                # Still append default node_params so the node appears in slurm.conf
                result["node_params"].append({
                    "NodeName": hostname,
                    "Sockets": defaults.get("sockets", 2),
                    "CoresPerSocket": defaults.get("corespersocket", 72),
                    "ThreadsPerCore": defaults.get("threadspercore", 1),
                    "RealMemory": defaults.get("real_memory", 884736),
                })
                module.warn(
                    f"iDRAC discovery exception for {hostname}: {exc} "
                    f"— falling back to default values"
                )

    if result["failed_nodes"]:
        module.warn(
            f"iDRAC discovery failed for {len(result['failed_nodes'])} of "
            f"{len(nodes)} node(s)"
        )

    # Add validation failures to result
    result["validation_failures"] = validation_failures
    result["validation_failed"] = len(validation_failures) > 0
    result["bmc_endpoint_report"] = sorted(endpoint_report, key=lambda e: e["hostname"])

    module.exit_json(**result)


def _run_group_discovery(module, groups, bmc_ip_map, bmc_username,
                         bmc_password, max_parallel, connect_timeout,
                         defaults, bmc_ipv6_map=None):
    """Homogeneous mode: discover one sample per group in parallel."""
    endpoint_report = []
    all_nodes = [h for hosts in groups.values() for h in hosts]
    result = {
        "changed": False,
        "node_params": [],
        "gpu_params": {},
        "failed_nodes": [],
        "failed_groups": [],
        "total_nodes": len(all_nodes),
        "total_groups": len(groups),
        "discovered_count": 0,
        "group_sample_nodes": {},
        "bmc_endpoint_report": [],
    }

    if module.check_mode or not groups:
        module.exit_json(**result)

    # Parallel group discovery — one thread per group
    validation_failures = []
    workers = min(max_parallel, len(groups))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {}
        for group_name, group_nodes in groups.items():
            future = pool.submit(
                _discover_group,
                group_name, group_nodes, bmc_ip_map,
                bmc_username, bmc_password, connect_timeout, defaults,
                validation_failures, bmc_ipv6_map, endpoint_report,
            )
            futures[future] = group_name

        for future in as_completed(futures):
            group_name = futures[future]
            try:
                (_, node_params_list, gpu_dict, sample_node,
                 failed) = future.result()
                result["node_params"].extend(node_params_list)
                result["gpu_params"].update(gpu_dict)
                if sample_node:
                    result["group_sample_nodes"][group_name] = sample_node
                if failed:
                    result["failed_groups"].append(group_name)
                    module.warn(
                        f"All iDRACs failed for group '{group_name}' "
                        f"({len(groups[group_name])} nodes) — "
                        f"using defaults"
                    )
                else:
                    result["discovered_count"] += len(
                        groups[group_name]
                    )
            except Exception as exc:  # pylint: disable=broad-except
                result["failed_groups"].append(group_name)
                # Still append default node_params for all nodes in the group
                for node_hostname in groups[group_name]:
                    result["node_params"].append({
                        "NodeName": node_hostname,
                        "Sockets": defaults.get("sockets", 2),
                        "CoresPerSocket": defaults.get("corespersocket", 72),
                        "ThreadsPerCore": defaults.get("threadspercore", 1),
                        "RealMemory": defaults.get("real_memory", 884736),
                    })
                module.warn(
                    f"Group discovery exception for '{group_name}': "
                    f"{exc} — falling back to default values for "
                    f"{len(groups[group_name])} node(s)"
                )

    if result["failed_groups"]:
        module.warn(
            f"iDRAC group discovery failed for "
            f"{len(result['failed_groups'])} of "
            f"{len(groups)} group(s)"
        )

    # Add validation failures to result
    result["validation_failures"] = validation_failures
    result["validation_failed"] = len(validation_failures) > 0
    result["bmc_endpoint_report"] = sorted(endpoint_report, key=lambda e: e["hostname"])

    module.exit_json(**result)


def main():
    """Module entry point."""
    run_module()


if __name__ == "__main__":
    main()
