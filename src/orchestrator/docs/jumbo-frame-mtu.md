# Set and Test Jumbo Frames on a Node (Day 2)

**Domain**: `orchestrator` | **Audience**: Omnia administrators

Jumbo frames (an MTU of 9000) reduce packet overhead for storage, gateway, and
telemetry traffic on Ethernet networks outside the compute fabric. This page
shows how to change the MTU of one Ethernet interface on a running node and to
check one network path with a large don't-fragment ping.

The procedure uses the `apply-playbook` tool with two reference playbooks that
ship in `src/orchestrator/playbooks/mtu/`:

| File | Purpose |
|------|---------|
| `set_mtu_9000.yml` | Sets MTU 9000 on one physical Ethernet interface, selected by MAC address |
| `test_mtu_path.yml` | Sends one IPv4 don't-fragment ping from that interface to a probe target |

The tool has no MTU logic. It runs any playbook the same way on one node.

## Before you start

- Configure the same MTU on every switch port and device along the path you
  want to use. Omnia does not configure physical switches. If a switch on the
  path is limited to 1500, the test fails (see [Outcomes](#outcomes-and-exit-statuses)).
- The node must be provisioned by Omnia, running, and reachable over the
  passwordless SSH set up by the orchestrator. The playbooks support RHEL 10 with
  NetworkManager on x86_64. Python and `nmcli` must be installed on the node.
- Run the tool on the OIM as root. It reads the orchestrator inventory
  `orchestrator_inventory.yml`, queries OpenCHAMI (SMD), and runs
  `ansible-playbook` from the OIM virtual environment as root over SSH. Secrets
  are read from Ansible Vault with the orchestrator Vault key file; never pass
  secrets on the command line.
- To call the tool as `apply-playbook`, link the launcher onto the `PATH`:
  `sudo ln -s <omnia>/src/orchestrator/tools/apply-playbook /usr/local/bin/apply-playbook`.

## Procedure

1. List the nodes you can target and note the xname of the node:

   ```bash
   apply-playbook --list-hosts
   ```

   Each run targets exactly one xname. Wildcards, `all`, lists of xnames, the OIM,
   and hosts outside Omnia are rejected.

2. Find the MAC address of the interface to change, for example with
   `ip -br link` on the node. The interface is selected by MAC address, not by
   name or subnet.

3. Copy both playbooks and edit the copies:

   - In `set_mtu_9000.yml` set `mtu_interface_mac` to the MAC address.
   - In `test_mtu_path.yml` set `mtu_interface_mac` to the same MAC address and
     `mtu_probe_target` to the IPv4 address of a host on the path to test. Each
     probed path needs its own copy of the test playbook.

4. Check the preconditions without changing anything:

   ```bash
   apply-playbook --host-xname x1000c0s0b0n0 \
     --playbook set_mtu_9000.yml --test test_mtu_path.yml --dry-run
   ```

   `--dry-run` resolves the node, checks that both files exist and that
   OpenCHAMI and `ansible-playbook` are available, prints the commands it would
   run, and runs neither playbook.

5. Set the MTU and test the path:

   ```bash
   apply-playbook --host-xname x1000c0s0b0n0 \
     --playbook set_mtu_9000.yml --test test_mtu_path.yml
   ```

   The last line on standard output is a JSON result, for example:

   ```json
   {"xname": "x1000c0s0b0n0", "hostname": "nid0001", "outcome": "test_passed", "exit_status": 0, "test_requested": true, "path_mtu_verified": true, "detail": "..."}
   ```

   Verify the runtime MTU on the node with `ip -d link show <interface>`.

## What the playbooks do

`set_mtu_9000.yml` refuses to change:

- the interface that carries the node's administrative address (`ansible_host`),
  so the node never loses its connection to the OIM;
- InfiniBand, VLAN, bond, and bridge interfaces, members of a bond, and the parent
  of a VLAN.

It fails when no interface has the MAC address, or when Python or `nmcli` is
missing on the node. It then writes the MTU to the NetworkManager profile of the
interface and applies it with a live reapply. If the driver does not carry the MTU
that way, the playbook sets it directly on the device. Running it again leaves
the same end state. It does not check the maximum MTU of the interface or for
active sessions.

`test_mtu_path.yml` sends one IPv4 ping with the don't-fragment bit set, a payload
of 8972 bytes (9000 minus 28 bytes of headers), and a timeout of 5 seconds. The
ping is bound to the changed interface, so it does not leave through the admin
interface even when a route exists there. The test passes only when the probe
target answers.

## Outcomes and exit statuses

Each run ends in one outcome with its own exit status:

| Outcome | Exit status | Meaning |
|---------|-------------|---------|
| `test_passed` | 0 | Both playbooks succeeded |
| `precondition_failed` | 1 | Usage error, unknown xname, missing file, or OpenCHAMI or `ansible-playbook` unavailable; nothing ran |
| `host_unreachable` | 2 | The node did not answer on SSH; no change was made |
| `applied_no_test` | 3 | The main playbook succeeded and no `--test` was given |
| `main_playbook_failed` | 4 | The main playbook failed (for example, the admin interface was refused); the test did not run |
| `test_failed` | 5 | The main playbook succeeded and the test failed; the MTU stays at 9000 |

`path_mtu_verified` is `true` only for `test_passed`, and then only one path, from
the changed interface to the probe target, was verified. In every other result
the path MTU was not verified. A run without `--test` applies the MTU but does not
prove that the network carries it.

## Restore the previous MTU

A failed test does not revert the change. To restore the previous MTU, copy
`set_mtu_9000.yml`, set `mtu_value` to the previous value (usually `1500`), and run
the copy with the same `--host-xname`.

## Limits and warnings

- **Reboots and re-provisioning undo the change.** Omnia nodes boot stateless
  images. After a reboot, or after the node is re-provisioned (see *Reprovision a
  cluster* in the Operations documentation), run the tool again.
- **A brief link reset can occur** on the changed interface while the MTU is
  applied. Existing TCP and iSCSI sessions on that interface can stall or reset,
  because the playbook does not check for active sessions. Change the MTU while the
  interface is idle.
- Any playbook you can read runs as root on the node. Only the access to the OIM
  controls who can run it, and the tool keeps no record of who ran which playbook.
- Not supported: declaring the MTU at provisioning, persisting it across reboots,
  automatic revert, selecting the interface by subnet, several nodes per run, and
  `--extra-vars`, `--limit`, `--check`, `--inventory`, `--force`, and `--revert`.
