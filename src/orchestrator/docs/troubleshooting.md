# Orchestrator -- Troubleshooting

## Common Issues

### 1. Project input directory or configuration is missing

```text
Required Orchestrator configuration was not found at .../orchestrator_config.yml
```

Run setup to stage the domain inputs, then edit the selected project:

```bash
cd src/main
sudo ./omnia.sh -s
source /etc/profile.d/omnia-env.sh
vi "$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/orchestrator_config.yml"
```

Setup initializes a missing project directory but never overwrites an existing
one. Restore individual missing files from `src/orchestrator/input/` when the
directory already exists.

---

### 2. PXE mapping file is missing or invalid

```text
pxe_mapping_file.csv not found
```

Confirm `pxe_mapping_file_path` and validate the staged file:

```bash
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --tags validate
```

The file requires the 12-column header documented in the input contract (the
legacy 11-column format with `IB_IP` is also accepted).
Service Tags, admin/BMC MAC addresses, and admin/BMC IP addresses must be
populated and unique. Do not add an XNAME column.

---

### 3. Repository Manager status or certificate is missing

```text
Required Repo Manager output was not found
```

Run Repository Manager for the same project or correct
`repo_manager_output_path` in `orchestrator_config.yml`. The status must report
`overall_status: success`, contain supported repositories, and reference an
existing Pulp CA certificate when certificate data is present.

---

### 4. Image Build Manager status or boot artifact is unavailable

```text
image_build_manager output not found
```

Run Image Build Manager first and verify `image_build_manager_output_path`.
Every functional group used by the mapping must have kernel, initrd, and rootfs
paths. Orchestrator validates the complete artifact URLs before provisioning.

```bash
cd src/main
./omnia.sh --run image_build_manager --tags build
./omnia.sh --run orchestrator --tags precheck
```

---

### 5. Required catalog is missing or invalid

```text
Required catalog was not found
```

Run main setup to install the default catalog, set `CATALOG_FILE_PATH`, or set
`catalog_file_path` in `orchestrator_config.yml`. The catalog must contain
`catalog.groups`, `catalog.functionallayer`, `catalog.packages`, and base OS
metadata.

---

### 6. OpenCHAMI API authentication or TLS validation fails

Typical symptoms include HTTP 401/403 responses, certificate verification
errors, or failure of the `check_apis` action.

- Confirm the OpenCHAMI gateway and TokenSmith containers are healthy.
- Confirm the configured CA file exists and trusts the gateway certificate.
- Confirm the project token environment key matches the normalized OIM name.
- Rerun the deployment validation instead of disabling certificate checks.

```bash
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --tags validate-deployment
systemctl status openchami.target
```

Do not pass JWT values on a command line or replace the CA with an insecure TLS
option.

---

### 7. Ansible cannot resolve an Orchestrator module

```text
couldn't resolve module/action 'omnia.orchestrator.openchami_reconcile'
```

Use the configured Omnia virtual environment and run from the domain playbook
directory so `ansible.cfg` loads the local module and module-utils paths:

```bash
source /etc/profile.d/omnia-env.sh
source "$OMNIA_VENV_PATH/bin/activate"
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --syntax-check
```

For an installed collection, rebuild and reinstall the collection after source
changes before running through its FQCN.

---

### 8. Service Tag or network identity conflict

```text
SERVICE_TAG ... maps to multiple SMD XNAMEs
```

Identity reconciliation deliberately fails closed when a Service Tag, MAC, IP,
or existing SMD interface points to conflicting hardware. Compare the PXE mapping
with SMD Hardware Inventory and Ethernet interfaces. Correct the bad source
record deliberately; do not delete all Hardware Inventory to force allocation.

See [`hardware-identity-mapping.md`](hardware-identity-mapping.md) for the
identity and conflict rules.

---

### 9. Existing SMD nodes block new XNAME allocation

```text
SMD still has node components without Service Tag inventory
```

Orchestrator will not allocate over an existing unclaimed component. Ensure the
node's admin and BMC interfaces provide consistent evidence, or create the
correct Service Tag-to-XNAME Hardware Inventory binding under change control.
Rerun provisioning after the ambiguity is resolved.

---

### 10. Provision succeeds but reprovision_required remains true

This is expected when desired Metadata Service content changed. Provisioning
updates controller-side desired state but does not claim that a running node
has consumed it.

Run the PXE phase with node registration verification enabled. Only a fresh
boot with successful SSH and cloud-init verification clears
`reprovision_required` and records `pxeboot.state: success`.

---

### 11. Stale metadata group cannot be deleted

```text
Refusing to delete stale Metadata Service groups that still have SMD members
```

Move or remove the remaining nodes from the SMD group through the intended
functional-group change, then rerun provision. Orchestrator deletes only
Omnia-owned groups that are absent from desired state and have no SMD members.
Unmanaged groups are retained.

---

### 12. iDRAC is not ready or PXE boot fails

```text
Failed. iDRAC is not ready. Retry again after iDRAC is ready
```

Verify the BMC IP, credentials, network reachability, and iDRAC readiness.
PXE processing records the failed node and continues according to the playbook
strategy; it does not treat an unreachable BMC as a successful boot.

Review `orchestrator_status.yml` and `failed_nodes.json` before retrying the PXE
tag.

---

### 13. Node registration or cloud-init verification fails

The node must be reachable over passwordless SSH, have `/usr/bin/python3` and
`/usr/bin/cloud-init`, report a boot newer than the PXE request, and complete
cloud-init without an unaccepted error.

On the affected node, inspect:

```bash
cloud-init status --long
journalctl -u cloud-init -u cloud-final --no-pager
cat /proc/uptime
```

The known OpenCHAMI empty user-data warning is accepted only when it is the sole
degraded condition. Other cloud-init errors or recoverable warnings fail node
verification.

---

### 13a. SELinux on provisioned nodes

RHEL-family nodes boot with `selinux=1 enforcing=0` (Permissive). Enforcing mode
is not yet supported for the Kubernetes and Slurm roles.

On a node, check:

```bash
getenforce                              # Permissive
cat /etc/omnia-selinux-relabel          # ok = image labels were written
ls -Z /usr/bin/bash /usr/sbin/sshd      # shell_exec_t / sshd_exec_t, not fusefs_t or unlabeled_t
ausearch -m avc,user_avc -ts boot       # denials to review before Enforcing
```

If the marker says `failed` or `skipped`, or files show `fusefs_t`, the image
build host could not store labels. Check the "Warn when SELinux labels cannot be
written" message in the Image Build Manager output; the build host needs
`/var/lib/containers` on local xfs (`ftype=1`) or ext4. To disable SELinux on
nodes, set `boot_kernel_params: "selinux=0"` and re-provision.

---

### 14. OpenLDAP container does not become healthy

```bash
systemctl status omnia_auth.service
podman ps --all --filter name=omnia_auth
podman logs omnia_auth
```

Check the rendered Quadlet, mounted `slapd.conf`, bootstrap LDIF, certificates,
and persistence directory. After correcting configuration, reload systemd and
restart the service through the deployment workflow.

---

### 14a. Cluster root CA is missing or iPXE/boot TLS fails

`Cluster root CA not found` or `The boot TLS material is missing`: create the root from the main
domain, then rerun the orchestrator (the boot leaf and iPXE are rebuilt automatically):

```bash
cd src/main && ./omnia.sh --setup-pki
```

If the root was recreated, rebuild the node images with `image_build_manager` first, then rerun
the orchestrator. Check the boot listener with
`openssl s_client -connect <admin_ip>:8082 -tls1_2 -CAfile $OMNIA_DATA_PATH/pki/ca/cluster-root-ca.crt`.

### 15. Cleanup removed credentials unexpectedly

Full cleanup removes the encrypted credential file and vault key by default.
To preserve them:

```bash
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --tags cleanup \
  -e cleanup_credentials=false
```

The standalone `domain-init.sh --cleanup` helper removes staged input/log paths;
it does not replace component cleanup.

### 16. InfiniBand IPv6 address not configured (DEGRADED_IPV6)

After provisioning, the IB interface has an IPv4 address but no IPv6 address
despite `IB_IPV6` being set in the PXE mapping file.

**Possible causes:**

- `ipv6_subnet` and `ipv6_netmask_bits` are not configured in `network_spec.yml`
- The cloud-init IB configuration script exited before reaching IPv6 setup
- NetworkManager failed to apply the IPv6 address

**Resolution:**

```bash
# On the affected node, discover IB interface name (predictable naming, not ib0)
IB_IFACE=$(ls /sys/class/net/ | grep '^ib' | head -1)

# Check if IPv6 is configured
ip -6 addr show "$IB_IFACE"

# Check cloud-init logs for IB configuration errors
journalctl -u cloud-init --no-pager | grep -i "ipv6\|IB_IPV6\|DEGRADED"

# Verify network_spec.yml on the OIM
cat "$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/network_spec.yml" | grep -A2 ib_network

# Re-provision the node (idempotent)
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --tags provision
```

---

### 17. IPv6 Duplicate Address Detection (DAD) failure

A node's IPv6 address shows `dadfailed` state, indicating another device on the
IB fabric has the same address.

```bash
# Discover IB interface name (predictable naming, e.g., ibp161s0)
IB_IFACE=$(ls /sys/class/net/ | grep '^ib' | head -1)

# Check for dadfailed addresses
ip -6 addr show dev "$IB_IFACE" | grep dadfailed
```

**Resolution:**

1. Identify the duplicate: search the PXE mapping file for the conflicting
   `IB_IPV6` value.
2. Verify uniqueness: the orchestrator validator rejects duplicate `IB_IPV6`
   values. If the CSV passed validation, the conflict is from an external
   device.
3. Clear the DAD failure and reassign:

```bash
# On the affected node
IB_IFACE=$(ls /sys/class/net/ | grep '^ib' | head -1)
ip -6 addr del <address>/<prefix> dev "$IB_IFACE"
ip -6 addr add <address>/<prefix> dev "$IB_IFACE"
```

4. If the conflict persists, check for other hosts outside Omnia management
   that may be using the same IPv6 address on the IB fabric.

---

### 18. IB device not found or wrong interface selected

The cloud-init IB configuration script cannot map the `IB_NIC_NAME` slot number
to an mlx5 device.

```text
ERROR: Could not resolve PCI address for slot 7
```

**Resolution:**

```bash
# On the affected node, list available IB devices
ibstat
ibdev2netdev

# Check PCI slot mapping
dmidecode -t slot | grep -A2 "Slot 7"

# Verify the IB_NIC_NAME in the PXE mapping matches the actual hardware
# The slot number must match the physical PCIe slot
lspci | grep -i mellanox
```

See [hardware-identity-mapping.md](hardware-identity-mapping.md) for the
slot-to-PCI device resolution algorithm.

---

### 19. InfiniBand link layer is Ethernet (RoCE), not InfiniBand

The cloud-init script filters mlx5 devices by link layer. Devices reporting
`Link layer: Ethernet` (RoCE mode) are excluded from IB configuration.

```text
ERROR: ibstat filtering found no InfiniBand-capable mlx5 devices
```

**Resolution:**

- Confirm the adapter firmware is configured for InfiniBand mode, not Ethernet
- Check `ibstat` output on the node for `Link layer:` values
- ConnectX-6 Dx adapters are Ethernet-only and cannot be used for IPoIB

---

### 20. Legacy PXE mapping file (IB_IP header) not recognized

If you see a header mismatch error mentioning `IB_IP`, the orchestrator
supports both the legacy 11-column format (`IB_IP`) and the new 12-column
format (`IB_IPV4`, `IB_IPV6`). The validator normalizes `IB_IP` to `IB_IPV4`
automatically.

If you still see errors, ensure the CSV header has no extra whitespace or
hidden characters:

```bash
head -1 "$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/pxe_mapping_file.csv" | cat -A
```

---

## Log Locations

| Log or report | Path |
|---------------|------|
| Top-level Ansible log | `/var/log/omnia/orchestrator/orchestrator.log` |
| Phase logs | `/var/log/omnia/orchestrator/{precheck,prepare,deploy,provision,pxeboot,validate,cleanup}.log` |
| Domain logs | `<ORCHESTRATOR_DATA_PATH>/log/` |
| Provision report | `<ORCHESTRATOR_DATA_PATH>/output/<project>/provisioning_report.yml` |
| Aggregate status | `<ORCHESTRATOR_DATA_PATH>/output/<project>/orchestrator_status.yml` |
| Failed-node view | `<ORCHESTRATOR_DATA_PATH>/output/<project>/failed_nodes.json` |

## Diagnostic Commands

```bash
# Validate inputs without contacting deployed services.
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --tags validate

# Run environment, repository, image, and configuration prechecks.
ansible-playbook orchestrator.yml --tags precheck

# Validate deployed services.
ansible-playbook orchestrator.yml --tags validate-deployment

# Validate playbook/module loading without executing tasks.
ansible-playbook orchestrator.yml --syntax-check

# Inspect OpenCHAMI and OpenLDAP services.
systemctl status openchami.target
systemctl status omnia_auth.service
podman ps --all

# Inspect the latest lifecycle state.
python3 -m json.tool \
  "$ORCHESTRATOR_DATA_PATH/output/$OMNIA_PROJECT_NAME/failed_nodes.json"
```

Use `-vvv` only after checking the normal error and report files. Verbose
Ansible output may contain infrastructure details; protect logs accordingly.
