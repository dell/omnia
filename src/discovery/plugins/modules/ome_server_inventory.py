#!/usr/bin/python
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

"""Ansible module to collect server inventory from OME or OMRS.

OME is Dell OpenManage Enterprise and OMRS is Dell OpenManage Rack Scale.
"""

import json
import logging
import math
import re
import time
import urllib3
from urllib.parse import urlparse, urljoin
from ansible.module_utils.basic import AnsibleModule

try:
    from ansible.module_utils.tls_trust import TlsTrustError, load_trust_material, make_adapter, verify_server
except ImportError:
    # Fallback for direct imports outside Ansible (e.g. unit tests).
    import importlib.util as _ilu
    import pathlib as _pl
    import sys as _sys
    _tls_path = _pl.Path(__file__).resolve().parent.parent / "module_utils" / "tls_trust.py"
    _tls_spec = _ilu.spec_from_file_location("tls_trust", str(_tls_path))
    _tls_mod = _ilu.module_from_spec(_tls_spec)
    _sys.modules.setdefault("tls_trust", _tls_mod)
    _tls_spec.loader.exec_module(_tls_mod)
    TlsTrustError = _tls_mod.TlsTrustError
    load_trust_material = _tls_mod.load_trust_material
    make_adapter = _tls_mod.make_adapter
    verify_server = _tls_mod.verify_server

logger = logging.getLogger("ome_server_inventory")

# Security: IB_NIC_NAME allowlist — reject malformed OME PortId values at source.
# Keep in sync with pxe_mapping_validator.py, configure-ib-network.sh.j2,
# and pxe_boot_inventory/vars/main.yml.
_IB_NIC_NAME_RE = re.compile(
    r"^(?:(?:InfiniBand\.PCIe\.Slot\.|InfiniBand\.Slot\.|"
    r"NIC\.InfiniBand\.)[0-9A-Fa-f]+-[0-9]+|"
    r"InfiniBand\.Single-[0-9]+)$"
)

try:
    import requests
    from requests.exceptions import (
        ConnectionError,
        HTTPError,
        RequestException,
        SSLError,
        Timeout,
        TooManyRedirects,
    )
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

DOCUMENTATION = r'''
---
module: ome_server_inventory
short_description: Collect server inventory from Dell OME or Dell OpenManage Rack Scale (OMRS)
description:
    - This module connects to Dell OpenManage Enterprise (OME) or Dell OpenManage Rack Scale (OMRS)
      and collects server inventory information including service tags,
      iDRAC details, and network interface information.
    - OME serves its REST API under C(/api) and OMRS under C(/api/v1).
      The O(discovery_mechanism) option selects the console type and, with it,
      the API prefix. Both consoles expose the same resource model.
options:
    discovery_mechanism:
        description:
            - Console type to query.
            - C(ome) uses the OME REST API prefix C(/api).
            - C(omrs) uses the OMRS REST API prefix C(/api/v1).
        required: false
        type: str
        choices: [ome, omrs]
        default: ome
    console_ip:
        description: IP address or hostname of the OME or OMRS server
        required: true
        type: str
        aliases: [ome_ip]
    console_username:
        description: Username for OME or OMRS authentication
        required: true
        type: str
        aliases: [ome_username]
    console_password:
        description: Password for OME or OMRS authentication
        required: true
        type: str
        no_log: true
        aliases: [ome_password]
    device_type:
        description: Device type to filter (1000 for servers)
        required: false
        type: int
        default: 1000
    ca_path:
        description:
            - Path of the PEM certificate (the `ome_ca_cert_path` input) used to verify the
              OME server certificate. It is either a trusted CA certificate or the pinned
              OME server (leaf) certificate; the kind is detected from the file.
            - Applies to OME only. OME is always reached over HTTPS and TLS verification is
              always enabled; there is no option to disable it.
            - The console must present a leaf certificate issued by this CA, with its
              IP address in the subjectAltName.
            - When omitted, the system trust store of the OIM is used.
        required: false
        type: path
    verify_ssl:
        description:
            - Whether to verify SSL certificates for OMRS connections. Not used for OME,
              which is always verified (see ca_path).
            - "SECURITY WARNING: The default is false for backward compatibility"
            - "with self-signed certificates common in enterprise OMRS."
        required: false
        type: bool
        default: false
    page_size:
        description:
            - Number of devices to request per page from OME OData API.
            - Must be between 1 and 1000. Values above 1000 risk overloading OME.
        required: false
        type: int
        default: 200
author:
    - Dell Inc.
'''

EXAMPLES = r'''
- name: Collect server inventory from OME (default mechanism)
  ome_server_inventory:
    console_ip: "192.168.1.100"
    console_username: "admin"
    console_password: "password"
    ca_path: "/root/pscerts/lab-ca.crt"
  register: inventory_result

- name: Collect server inventory from OMRS
  ome_server_inventory:
    discovery_mechanism: omrs
    console_ip: "192.168.1.101"
    console_username: "admin"
    console_password: "password"
  register: inventory_result

- name: Collect with custom page size for large environments
  ome_server_inventory:
    console_ip: "192.168.1.100"
    console_username: "admin"
    console_password: "password"
    page_size: 500
  register: inventory_result
'''

RETURN = r'''
devices:
    description: List of discovered server devices with inventory details
    type: list
    returned: always
    sample:
        - service_tag: "ABC1234"
          idrac_hostname: "idrac-server01"
          idrac_ip: "192.168.1.10"
          idrac_mac: "AA:BB:CC:DD:EE:01"
          first_nic_name: "NIC.Integrated.1-1-1"
          first_nic_mac: "AA:BB:CC:DD:EE:10"
          group_name: "Rack-A"
          model: "PowerEdge R640"
          ib_nic_name: "InfiniBand.Slot.7-1"
'''


# Default mechanism, kept in sync with discovery_config.yml and the role vars.
DEFAULT_DISCOVERY_MECHANISM = "ome"

# Supported discovery mechanisms: "ome" is Dell OpenManage Enterprise and "omrs"
# is Dell OpenManage Rack Scale. ``api_prefix`` is the REST API root served by
# the console and ``label`` is the console name used in messages.
DISCOVERY_MECHANISMS = {
    "ome": {"api_prefix": "/api", "label": "OME"},
    "omrs": {"api_prefix": "/api/v1", "label": "OMRS"},
}

# Allowed OME inventory type identifiers used in the DeviceService endpoint.
# Only these values may be interpolated into the URL path to prevent injection.
_ALLOWED_INVENTORY_TYPES = frozenset({
    "deviceLocation",
    "serverNetworkInterfaces",
    "deviceNics",
    "deviceCapabilities",
    "serverProcessors",
    "serverMemory",
    "deviceSoftware",
    "deviceFru",
    "deviceManagement",
})


class OMEClient:
    """Client for the Dell OpenManage Enterprise (OME) and Dell OpenManage Rack Scale (OMRS) REST API."""

    # Maximum retries for transient HTTP failures (5xx / timeouts)
    MAX_RETRIES = 3
    # Initial backoff delay in seconds; doubles on each retry
    BACKOFF_BASE = 2
    # (connect, read) timeout in seconds for every HTTP call to the console
    HTTP_TIMEOUT = (30, 120)

    def __init__(self, ip, username, password, ca_path=None, page_size=200, module=None,
                 discovery_mechanism=DEFAULT_DISCOVERY_MECHANISM, verify_ssl=False):
        if discovery_mechanism not in DISCOVERY_MECHANISMS:
            raise ValueError(f"Unsupported discovery_mechanism '{discovery_mechanism}'")
        profile = DISCOVERY_MECHANISMS[discovery_mechanism]
        self.discovery_mechanism = discovery_mechanism
        self.label = profile["label"]
        self.base_url = f"https://{ip}"
        # REST API root, e.g. https://<ip>/api (OME) or https://<ip>/api/v1 (OMRS)
        self.api_url = f"{self.base_url}{profile['api_prefix']}"
        self.username = username
        self.password = password
        self.ca_path = ca_path or None
        # Clamp page_size to [1, 1000] to prevent OME overload
        self.page_size = max(1, min(int(page_size), 1000))
        self.session = requests.Session()
        if discovery_mechanism == "ome":
            # OME TLS verification is always on: the configured CA when given,
            # otherwise the system trust store. It is never disabled.
            self.session.verify = self.ca_path or True
        else:
            self.session.verify = verify_ssl
            if not verify_ssl:
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                if module:
                    module.warn(
                        "SSL verification disabled — connections are not secure. "
                        "Set verify_ssl: true in production. The default will "
                        "change to true in a future release."
                    )
                else:
                    logger.warning("SSL verification disabled — connections are not secure")
        self.auth_token = None
        self.auth_status = None
        self.module = module

    def apply_trust(self, material):
        """Use one verified trust anchor (CA or pinned leaf) for every request of the session."""
        self.session.verify = True
        self.session.mount("https://", make_adapter(material))

    def authenticate(self):
        """Authenticate with the console and obtain the session token."""
        auth_url = f"{self.api_url}/SessionService/Sessions"
        auth_payload = {
            "UserName": self.username,
            "Password": self.password,
            "SessionType": "API"
        }
        headers = {"Content-Type": "application/json"}

        try:
            # Never follow a redirect: a 307/308 would resend the credentials to
            # whatever origin the console names, and TLS only authenticates that host.
            response = self.session.post(auth_url, json=auth_payload, headers=headers,
                                         timeout=self.HTTP_TIMEOUT, allow_redirects=False)
        finally:
            # Clear password from memory after authentication attempt
            self.password = None
            del auth_payload
        self.auth_status = response.status_code
        if response.status_code in [200, 201]:
            self.auth_token = response.headers.get("X-Auth-Token")
            self.session.headers.update({"X-Auth-Token": self.auth_token})
            return True
        return False

    def logout(self):
        """Logout and invalidate the session."""
        if self.auth_token:
            try:
                logout_url = f"{self.api_url}/SessionService/Sessions('current')"
                self.session.delete(logout_url, timeout=self.HTTP_TIMEOUT, allow_redirects=False)
            except Exception:
                pass
            self.session.cookies.clear()

    def _request_with_retry(self, method, url, **kwargs):
        """Execute an HTTP request with retry on transient failures (5xx / timeout)."""
        last_exc = None
        kwargs.setdefault("timeout", self.HTTP_TIMEOUT)
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                response = self.session.request(method, url, allow_redirects=False, **kwargs)
                if response.status_code < 500:
                    return response
                logger.warning("%s returned %s for %s (attempt %d/%d)",
                               self.label, response.status_code, url, attempt, self.MAX_RETRIES)
            except SSLError:
                # A certificate failure is not transient: never retry it.
                raise
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                logger.warning("Transient error fetching %s (attempt %d/%d): %s",
                               url, attempt, self.MAX_RETRIES, type(exc).__name__)
                last_exc = exc
            if attempt < self.MAX_RETRIES:
                time.sleep(self.BACKOFF_BASE ** attempt)
        # After all retries exhausted, return last response or raise
        if last_exc:
            raise last_exc
        return response  # 5xx response from final attempt

    def get_paginated(self, url):
        """Fetch all pages from an OData endpoint using explicit $top/$skip.

        OME does NOT return all records in a single response for large
        inventories.  This method uses OData $top (page size) and $skip
        (offset) parameters to iterate deterministically through all
        pages, rather than relying solely on @odata.nextLink.

        Returns:
            tuple: (all_results, pagination_stats) where pagination_stats
                   is a dict with total_devices, page_size, total_pages,
                   and pages_fetched.

        Raises:
            requests.exceptions.HTTPError: a page returned a non-200 status after
                the retries; no partial result is returned.
        """
        page_size = self.page_size
        skip = 0
        total = None
        total_pages = 1
        pages_fetched = 0
        all_results = []

        while True:
            # Build the paginated URL with OData query parameters
            separator = "&" if "?" in url else "?"
            paginated_url = f"{url}{separator}$top={page_size}&$skip={skip}"

            response = self._request_with_retry("GET", paginated_url)
            if response.status_code != 200:
                # A page that still fails after the retries fails the whole collection: returning
                # the pages read so far would publish a partial inventory as if it were complete.
                logger.error("%s API returned HTTP %s for %s",
                             self.label, response.status_code, paginated_url)
                raise requests.exceptions.HTTPError(
                    f"{self.label} returned HTTP {response.status_code} for {paginated_url}",
                    response=response,
                )

            data = response.json()

            # On the first page, read @odata.count to know the total
            if total is None:
                if "@odata.count" not in data:
                    raise ValueError(
                        f"{self.label} response for {url} is missing '@odata.count'. "
                        "Cannot determine total number of records for safe pagination."
                    )
                total = data["@odata.count"]
                total_pages = math.ceil(total / page_size) if total > 0 else 1
                logger.info("%s pagination: total=%d, page_size=%d, total_pages=%d",
                            self.label, total, page_size, total_pages)

            page_items = data.get("value", [])
            all_results.extend(page_items)
            pages_fetched += 1

            current_page = (skip // page_size) + 1
            logger.info("%s page %d/%d fetched: %d items (skip=%d, accumulated=%d/%d)",
                        self.label, current_page, total_pages, len(page_items), skip,
                        len(all_results), total)

            # Stop when the page is smaller than requested (last page)
            if len(page_items) < page_size:
                break

            # Stop when we have accumulated all expected records
            if len(all_results) >= total:
                break

            skip += page_size

        pagination_stats = {
            "total_devices_in_ome": total if total is not None else 0,
            "page_size": page_size,
            "total_pages": total_pages,
            "pages_fetched": pages_fetched,
            "devices_retrieved": len(all_results)
        }
        return all_results, pagination_stats

    def get_all_devices(self, device_type=None):
        """Get all devices managed by OME, optionally filtered by type.

        Uses explicit $top/$skip pagination to handle inventories of any
        size (8k–20k+ nodes) without relying on OME default page sizes.

        Returns:
            tuple: (devices, pagination_stats)
        """
        url = f"{self.api_url}/DeviceService/Devices"
        devices, pagination_stats = self.get_paginated(url)
        if device_type:
            filtered = [d for d in devices if d.get("Type") == device_type]
            pagination_stats["devices_after_type_filter"] = len(filtered)
            pagination_stats["device_type_filter"] = device_type
            devices = filtered
        return devices, pagination_stats

    def get_device_inventory(self, device_id, inventory_type):
        """Get specific inventory type for a device."""
        if inventory_type not in _ALLOWED_INVENTORY_TYPES:
            raise ValueError(
                f"Unsupported inventory type '{inventory_type}'; "
                f"allowed: {sorted(_ALLOWED_INVENTORY_TYPES)}"
            )
        url = f"{self.api_url}/DeviceService/Devices({device_id})/InventoryDetails('{inventory_type}')"
        try:
            response = self.session.get(url, timeout=self.HTTP_TIMEOUT, allow_redirects=False)
            if response.status_code == 200:
                data = response.json()
                # OME may return a list instead of a dict for some inventory types
                if isinstance(data, list):
                    return {"InventoryInfo": data}
                return data
        except SSLError:
            raise
        except Exception as exc:
            logger.warning("Failed to fetch inventory type '%s' for device %s: %s",
                           inventory_type, device_id, type(exc).__name__)
        return {}

    def get_device_management_info(self, device_id):
        """Get device management info including iDRAC details."""
        url = f"{self.api_url}/DeviceService/Devices({device_id})/DeviceManagement"
        response = self.session.get(url, timeout=self.HTTP_TIMEOUT, allow_redirects=False)
        if response.status_code == 200:
            return response.json().get("value", [])
        return []

    def get_group_inventory_details(self, group_id):
        """Fetch InventoryDetails for all devices in a group (bulk).

        Uses the group-level InventoryDetails endpoint which returns
        inventory data for every device in the group in a single call,
        avoiding per-device API requests.

        Returns:
            list: Raw InventoryDetails response value, or empty list on failure.
        """
        url = f"{self.api_url}/GroupService/Groups({group_id})/InventoryDetails"
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code == 200:
                data = response.json()
                return data.get("value", data) if isinstance(data, dict) else data
        except SSLError:
            raise
        except Exception as exc:
            logger.warning("Failed to fetch group %s InventoryDetails: %s",
                           group_id, type(exc).__name__)
        return []

    def build_device_location_map(self, target_groups, device_ids):
        """Build a device_id -> location dict from OME deviceLocation inventory.

        Strategy:
          1. Bulk fetch: one GET Groups({id})/InventoryDetails per static group,
             filter for InventoryType == "deviceLocation".
          2. Per-device fallback: for any device_id not covered by group responses,
             GET Devices({id})/InventoryDetails('deviceLocation').

        Args:
            target_groups: list of OME group dicts (must have 'Id' key).
            device_ids: set of all device IDs that need location data.

        Returns:
            dict: device_id -> {"aisle": str, "rack": str, "rackslot": str}
        """
        location_map = {}

        # Step 1: bulk fetch per group
        for group in target_groups:
            group_id = group.get("Id")
            if not group_id:
                continue
            inventory_entries = self.get_group_inventory_details(group_id)
            if not isinstance(inventory_entries, list):
                continue
            for entry in inventory_entries:
                dev_id = entry.get("DeviceId")
                if not dev_id or dev_id in location_map:
                    continue
                for inv in entry.get("InventoryDetails", []):
                    if inv.get("InventoryType") != "deviceLocation":
                        continue
                    for item in inv.get("InventoryInfo", []):
                        location_map[dev_id] = {
                            "aisle": str(item.get("Aisle", "") or "").strip(),
                            "rack": str(item.get("Rack", "") or "").strip(),
                            "rackslot": str(item.get("Rackslot", "") or "").strip(),
                        }
                        break  # first deviceLocation entry per device
                    break  # first deviceLocation inventory block

        # Step 2: per-device fallback for devices not found in group responses
        missing_ids = device_ids - set(location_map)
        for dev_id in missing_ids:
            loc_inv = self.get_device_inventory(dev_id, "deviceLocation")
            info_list = loc_inv.get("InventoryInfo", [])
            if info_list and isinstance(info_list, list):
                item = info_list[0]
                location_map[dev_id] = {
                    "aisle": str(item.get("Aisle", "") or "").strip(),
                    "rack": str(item.get("Rack", "") or "").strip(),
                    "rackslot": str(item.get("Rackslot", "") or "").strip(),
                }
            else:
                location_map[dev_id] = {"aisle": "", "rack": "", "rackslot": ""}

        return location_map

    def build_device_group_map(self):
        """Build a device_id -> group_name map from Custom Groups -> Static Groups in OME.

        Primary strategy: locate the 'Static Groups' container by name, then select
        all groups whose ParentId matches that container's Id.
        Fallback: skip well-known OME system/container group names and use any group
        that has at least one device.

        Returns (device_group_map, conflicts, debug, target_groups):
            device_group_map: dict mapping device_id -> first group_name
            conflicts: dict mapping device_id -> list of all group_names (only for
                       devices found in more than one static group)
            debug: diagnostic info dict
            target_groups: list of target group dicts (for location fetch)
        """
        device_group_map = {}
        device_all_groups = {}

        all_groups_url = f"{self.api_url}/GroupService/Groups"
        all_groups, _ = self.get_paginated(all_groups_url)

        # Names of OME built-in container/system groups to always skip
        _SYSTEM_NAMES = {
            "All Devices", "Ungrouped Devices", "Recently Discovered",
            "System Groups", "Custom Groups", "Static Groups",
            "Query Groups", "Servers", "Chassis", "IO Modules",
            "Dell iDRAC Servers", "Non-Dell Servers", "Plugins",
        }

        # Primary: find the "Static Groups" container and use ParentId
        static_container = next(
            (g for g in all_groups if g.get("Name") == "Static Groups"), None
        )

        if static_container:
            container_id = static_container.get("Id")
            target_groups = [
                g for g in all_groups if g.get("ParentId") == container_id
            ]
        else:
            # Fallback: any group not in the system names list
            target_groups = [
                g for g in all_groups
                if g.get("Name", "") not in _SYSTEM_NAMES
            ]

        for group in target_groups:
            group_id = group.get("Id")
            group_name = group.get("Name", "")
            if not group_id or not group_name:
                continue

            # Use the navigation link from the group object (Dell official approach).
            # Resolve relative to base_url and validate same-origin to prevent
            # SSRF / X-Auth-Token leak if OME returns a foreign absolute URL.
            nav_link = group.get("Devices@odata.navigationLink", "")
            fallback_url = f"{self.api_url}/GroupService/Groups({group_id})/Devices"
            if nav_link:
                resolved_url = urljoin(self.base_url + "/", nav_link)
                parsed = urlparse(resolved_url)
                parsed_base = urlparse(self.base_url)
                if parsed.hostname == parsed_base.hostname and parsed.scheme == "https":
                    devices_url = resolved_url
                else:
                    logger.warning(
                        "Ignoring foreign navigation link '%s' for group %s, using fallback",
                        nav_link, group_name
                    )
                    devices_url = fallback_url
            else:
                devices_url = fallback_url

            group_devices, _ = self.get_paginated(devices_url)
            for gd in group_devices:
                dev_id = gd.get("Id")
                if not dev_id:
                    continue
                device_all_groups.setdefault(dev_id, []).append(group_name)
                if dev_id not in device_group_map:
                    device_group_map[dev_id] = group_name

        # Detect devices present in multiple static groups
        conflicts = {
            dev_id: groups
            for dev_id, groups in device_all_groups.items()
            if len(groups) > 1
        }

        empty_groups = [g.get("Name") for g in target_groups
                         if g.get("Name") not in [device_group_map.get(d) for d in device_group_map]]

        debug = {
            "all_group_names": [g.get("Name") for g in all_groups],
            "static_container_found": static_container is not None,
            "static_container_id": static_container.get("Id") if static_container else None,
            "target_group_names": [g.get("Name") for g in target_groups],
            "device_ids_mapped": list(device_group_map.keys()),
            "empty_groups": empty_groups,
            "conflicting_device_count": len(conflicts),
        }
        return device_group_map, conflicts, debug, target_groups


def extract_server_info(client, device, device_group_map=None, device_location_map=None):
    """Extract required fields from device and its inventory."""
    device_id = device.get("Id")

    info = {
        "service_tag": device.get("Identifier") or device.get("DeviceServiceTag", ""),
        "idrac_hostname": device.get("DeviceName", ""),
        "model": device.get("Model", ""),
        "idrac_ip": "",
        "idrac_mac": "",
        "idrac_link_status": "",
        "first_nic_name": "",
        "first_nic_mac": "",
        "first_nic_link_status": "",
        "group_name": "",
        "ib_nic_name": "",
        "ib_nic_link_status": "",
        "aisle": "",
        "rack": "",
        "rackslot": ""
    }

    # Get management IP from device info
    mgmt_list = device.get("DeviceManagement", [])
    if mgmt_list:
        for mgmt in mgmt_list:
            if mgmt.get("ManagementType") == 2:  # iDRAC management
                info["idrac_ip"] = mgmt.get("NetworkAddress", "")
                info["idrac_mac"] = mgmt.get("MacAddress", "")
                info["idrac_link_status"] = "Up"
                mgmt_hostname = (
                    mgmt.get("InstrumentationName") or
                    mgmt.get("DnsName") or
                    ""
                )
                if mgmt_hostname:
                    info["idrac_hostname"] = mgmt_hostname
                break

    # If not found in device info, try DeviceManagement endpoint
    if not info["idrac_ip"]:
        mgmt_info = client.get_device_management_info(device_id)
        for mgmt in mgmt_info:
            if mgmt.get("ManagementType") == 2:
                info["idrac_ip"] = mgmt.get("NetworkAddress", "")
                info["idrac_mac"] = mgmt.get("MacAddress", "")
                info["idrac_link_status"] = "Up"
                mgmt_hostname = (
                    mgmt.get("InstrumentationName") or
                    mgmt.get("DnsName") or
                    ""
                )
                if mgmt_hostname:
                    info["idrac_hostname"] = mgmt_hostname
                break

    # Get network interface inventory for first NIC
    nic_inventory = client.get_device_inventory(device_id, "serverNetworkInterfaces")
    nic_info_list = nic_inventory.get("InventoryInfo", [])

    # Find first non-iDRAC NIC with LinkStatus "Up"; fall back to first non-iDRAC NIC
    fallback_nic_name = ""
    fallback_nic_mac = ""
    fallback_nic_link_status = ""
    for nic in nic_info_list:
        nic_id = nic.get("NicId", "")
        if "iDRAC" not in nic_id.upper() and "INFINIBAND" not in nic_id.upper():
            ports = nic.get("Ports", [])
            for port in ports:
                partitions = port.get("Partitions", [])
                if not partitions:
                    continue
                mac = partitions[0].get("CurrentMacAddress", "")
                if not mac:
                    continue
                # Remember first non-iDRAC NIC as fallback
                if not fallback_nic_mac:
                    fallback_nic_name = nic_id
                    fallback_nic_mac = mac
                    fallback_nic_link_status = (port.get("LinkStatus") or "Unknown").strip()
                # Prefer port with LinkStatus "Up"
                link_status = (port.get("LinkStatus") or "Unknown").strip()
                if link_status.upper() == "UP":
                    info["first_nic_name"] = nic_id
                    info["first_nic_mac"] = mac
                    info["first_nic_link_status"] = link_status
                    break
            if info["first_nic_mac"]:
                break
    # Use fallback if no NIC with link up was found
    if not info["first_nic_mac"] and fallback_nic_mac:
        info["first_nic_name"] = fallback_nic_name
        info["first_nic_mac"] = fallback_nic_mac
        info["first_nic_link_status"] = fallback_nic_link_status

    # Fallback to deviceNics inventory type
    if not info["first_nic_mac"]:
        device_nics = client.get_device_inventory(device_id, "deviceNics")
        for nic in device_nics.get("InventoryInfo", []):
            nic_id = nic.get("NicId", "")
            if "iDRAC" not in str(nic_id).upper() and "INFINIBAND" not in str(nic_id).upper():
                info["first_nic_name"] = nic_id
                info["first_nic_mac"] = nic.get("MacAddress", "")
                break

    # Get InfiniBand NIC: FQDD contains "InfiniBand"
    # Priority: Up (best) > Unknown (fallback) > Down/other (last resort)
    # (iDRAC may report "Unknown" even when IB is active at OS level — OMN01D-2442)
    _IB_STATUS_PRIORITY = {"UP": 0, "UNKNOWN": 1}
    fallback_ib_nic_name = ""
    fallback_ib_link_status = ""
    fallback_ib_priority = 99
    for nic in nic_info_list:
        nic_id = nic.get("NicId", "")
        if "infiniband" not in nic_id.lower():
            continue
        for port in nic.get("Ports", []):
            port_id = port.get("PortId", "")
            candidate = port_id if port_id else nic_id
            # Security: validate IB NIC name against allowlist before use
            if candidate and not _IB_NIC_NAME_RE.fullmatch(candidate):
                logger.warning(
                    "Rejected malformed IB PortId '%s' for device %s",
                    candidate, device_id,
                )
                continue
            link_status = (port.get("LinkStatus") or "Unknown").strip().upper()
            if link_status == "UP":
                info["ib_nic_name"] = candidate
                info["ib_nic_link_status"] = "Up"
                break
            port_priority = _IB_STATUS_PRIORITY.get(link_status, 2)
            if port_priority < fallback_ib_priority:
                fallback_ib_nic_name = candidate
                fallback_ib_link_status = (port.get("LinkStatus") or "Unknown").strip()
                fallback_ib_priority = port_priority
            elif port_priority == fallback_ib_priority and not fallback_ib_nic_name:
                fallback_ib_nic_name = candidate
                fallback_ib_link_status = (port.get("LinkStatus") or "Unknown").strip()
        if info["ib_nic_name"]:
            break
    if not info["ib_nic_name"] and fallback_ib_nic_name:
        info["ib_nic_name"] = fallback_ib_nic_name
        info["ib_nic_link_status"] = fallback_ib_link_status

    # Get group name from pre-built device→group map
    if device_group_map:
        info["group_name"] = device_group_map.get(device_id, "")

    # Get physical location from pre-built device→location map
    if device_location_map:
        location = device_location_map.get(device_id, {})
        info["aisle"] = location.get("aisle", "")
        info["rack"] = location.get("rack", "")
        info["rackslot"] = location.get("rackslot", "")

    return info


def main():
    """Main function for the Ansible module."""
    module_args = {
        "discovery_mechanism": {
            "type": "str",
            "required": False,
            "default": DEFAULT_DISCOVERY_MECHANISM,
            "choices": list(DISCOVERY_MECHANISMS),
        },
        "console_ip": {"type": "str", "required": True, "aliases": ["ome_ip"]},
        "console_username": {"type": "str", "required": True, "aliases": ["ome_username"]},
        "console_password": {
            "type": "str",
            "required": True,
            "no_log": True,
            "aliases": ["ome_password"],
        },
        "device_type": {"type": "int", "required": False, "default": 1000},
        "ca_path": {"type": "path", "required": False},
        "verify_ssl": {"type": "bool", "required": False, "default": False},
        "page_size": {"type": "int", "required": False, "default": 200}
    }

    module = AnsibleModule(
        argument_spec=module_args,
        supports_check_mode=True
    )

    if not HAS_REQUESTS:
        module.fail_json(msg="The 'requests' Python library is required for this module")

    console_ip = module.params['console_ip']
    discovery_mechanism = module.params['discovery_mechanism']
    device_type = module.params['device_type']
    ca_path = module.params.get('ca_path') or None
    verify_ssl = bool(module.params.get('verify_ssl', False))
    page_size = module.params['page_size']
    label = DISCOVERY_MECHANISMS.get(discovery_mechanism, {}).get("label", "OME")

    client = OMEClient(
        console_ip,
        module.params['console_username'],
        module.params['console_password'],
        ca_path,
        page_size,
        module,
        discovery_mechanism,
        verify_ssl
    )
    trust_source = f"the certificate in ome_ca_cert_path ({ca_path})" if ca_path else "the OIM system trust store"

    if discovery_mechanism == "ome" and ca_path:
        try:
            trust = load_trust_material(ca_path, label)
            verify_server(console_ip, trust, label)
        except TlsTrustError as exc:
            module.fail_json(msg=f"Error collecting {label} inventory: {exc}")
        for reason in trust.skipped:
            module.warn(f"{label}: ignoring a CA certificate in {ca_path} that is {reason}.")
        client.apply_trust(trust)

    try:
        if not client.authenticate():
            if client.auth_status is not None and 300 <= client.auth_status < 400:
                module.fail_json(msg=(
                    f"{label} at {console_ip} answered the login with an HTTP {client.auth_status} "
                    "redirect. Redirects are not followed so that credentials are never sent to "
                    f"another host. Check that {discovery_mechanism}_ip in discovery_config.yml is the "
                    f"address of the {label} console itself (not an alias or load balancer that "
                    "redirects), then rerun the playbook."
                ))
            module.fail_json(msg=(
                f"Failed to authenticate with {label} at {console_ip} "
                f"(HTTP {client.auth_status}, REST API {client.api_url}). "
                f"Please verify the {discovery_mechanism}_username and "
                f"{discovery_mechanism}_password provided in "
                "discovery_credentials.yml (managed via discovery_credentials role) "
                "and that discovery_mechanism in discovery_config.yml matches the "
                "console at this IP, then rerun the playbook."
            ))

        devices, pagination_stats = client.get_all_devices(device_type)
        device_group_map, conflicts, group_debug, target_groups = client.build_device_group_map()

        if not group_debug["static_container_found"]:
            module.warn(f"{label}: 'Static Groups' container not found under Custom Groups. "
                        "Group names will not be assigned to any device.")
        elif not group_debug["target_group_names"]:
            module.warn(f"{label}: 'Static Groups' container found but contains no groups. "
                        "Group names will not be assigned to any device.")
        elif group_debug["empty_groups"]:
            for grp in group_debug["empty_groups"]:
                module.warn(f"{label}: Static group '{grp}' exists but has no devices assigned. "
                            f"Devices in this group will fall back to the default functional group.")

        # Fail if any device belongs to multiple static groups
        if conflicts:
            # Build a human-readable summary keyed by service tag
            svc_tag_map = {d.get("Id"): d.get("Identifier") or d.get("DeviceServiceTag", str(d.get("Id")))
                           for d in devices}
            conflict_lines = []
            for dev_id, groups in conflicts.items():
                tag = svc_tag_map.get(dev_id, str(dev_id))
                conflict_lines.append(f"  Device {tag}: member of groups [{', '.join(groups)}]")
            module.fail_json(msg=(
                f"Conflicting {label} static group assignments detected. "
                "Each server must belong to exactly one static group. "
                "The following devices are assigned to multiple groups:\n"
                + "\n".join(conflict_lines)
                + f"\nPlease fix the group assignments in {label} and rerun discovery."
            ))

        # Fetch physical location data (aisle/rack/rackslot) for all devices
        all_device_ids = {d.get("Id") for d in devices if d.get("Id")}
        device_location_map = client.build_device_location_map(target_groups, all_device_ids)

        server_info_list = []
        for device in devices:
            info = extract_server_info(client, device, device_group_map, device_location_map)
            if info["service_tag"]:  # Only include devices with valid service tags
                server_info_list.append(info)

        module.exit_json(
            changed=False,
            devices=server_info_list,
            device_count=len(server_info_list),
            group_debug=group_debug,
            pagination=pagination_stats
        )

    # SSLError is a subclass of ConnectionError, so it must be handled first.
    except SSLError:
        module.fail_json(msg=(
            f"Error collecting {label} inventory: TLS certificate verification failed for "
            f"{label} at https://{console_ip}, checked against {trust_source}. "
            f"ome_ca_cert_path must be the CA that issued the {label} certificate or the "
            f"{label} server certificate itself, and the certificate must list {console_ip} in "
            "its subjectAltName. TLS verification cannot be disabled."
        ))
    except ConnectionError:
        module.fail_json(msg=f"Error collecting {label} inventory: Failed to connect to {label}. Check network connectivity and {label} server status.")
    except Timeout:
        module.fail_json(msg=f"Error collecting {label} inventory: Connection to {label} timed out. Check network latency and {label} server responsiveness.")
    except HTTPError as e:
        module.fail_json(msg=f"Error collecting {label} inventory: {label} returned HTTP error {e.response.status_code}. Check {label} server logs.")
    except TooManyRedirects:
        module.fail_json(msg=f"Error collecting {label} inventory: Too many redirects. Check {label} URL configuration.")
    except RequestException:
        module.fail_json(msg=f"Error collecting {label} inventory: Failed to communicate with {label}. Check {label} server and network configuration.")
    except Exception:
        module.fail_json(msg=f"Error collecting {label} inventory: An unexpected error occurred. Check {label} server logs and module configuration.")
    finally:
        client.logout()


if __name__ == '__main__':
    main()
