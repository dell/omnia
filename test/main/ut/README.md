# Omnia Main Unit Tests

The local unit suite exercises `omnia-cli`, shared Bash completion, and
`omnia.sh` catalog management against temporary data paths. It does not run
playbooks or modify the installed Omnia environment.

## Execution

From `test/main/`:

```bash
python3 -m unittest discover -s ut -p 'test_*.py'
```

To run the catalog and completion cases only:

```bash
python3 -m unittest ut.test_omnia_cli.OmniaCliTest \
  -k catalog
python3 -m unittest ut.test_omnia_cli.OmniaCliTest \
  -k completion
```

## Coverage

The 37 cases in `test_omnia_cli.py` cover:

- domain input guidance, direct editing, and requirement labels;
- status/output contracts for all supported domains;
- log and nested-output handling, path overrides, and symlink confinement;
- command-aware completion for projects, domain tags, extra variables, and
  version-prefixed catalog selectors;
- recursive catalog discovery, exact selector activation, preservation during
  setup, and confirmed replacement with a timestamped backup.

The functional counterpart is `MAIN_FVT_CLI_V035`, documented in
`../fvt/README.md`; it runs `omnia.sh --list-catalogs` through the standard
Main validation framework and verifies discovery of the RHEL 10.0 and 10.2
catalog directories.

## ER-MAIN-002 unit test case map

Each ER test case is named in the docstring of its file; `test_omnia_case_map.py` keeps this
table, the docstrings and the files in agreement.

| ER test case | Component | Unit test file |
|--------------|-----------|----------------|
| TC-UT-002 | `load_env` | `test_omnia_env_contract.py` |
| TC-UT-003 | `validate_env` | `test_omnia_env_contract.py` |
| TC-UT-004 | IPv6 validator | `test_omnia_ipv6_class.py` |
| TC-UT-005 | Hosts manager | `test_omnia_hosts_check.py` |
| TC-UT-006 | Podman network manager | `test_omnia_podman_ipv6.py` |
| TC-UT-007 | Exporter | `test_omnia_env_contract.py` |

## OIM environment contract (`test_omnia_env_contract.py`)

The 35 cases cover ER-MAIN-002 TC-UT-002 (`load_env`), TC-UT-003 (`validate_env`) and
TC-UT-007 (the exporter) of `omnia.sh` and `omnia-cli`. `hostname`, `ip` and `podman`
are replaced by shims. `validate_env` rewrites the managed lines of `/etc/hosts` when it
passes, so the tests source a copy of `omnia.sh` in which the one line that names the hosts
file points at a temporary file (the test refuses to run unless that line is found exactly
once); the production script has no override for it. The Podman network file is redirected
with `PODMAN_NETWORK_CONF`, which `omnia.sh` already honours. Every test checks afterwards that
`/etc/hosts`, the Podman network file and `/etc/omnia/omnia.env` are unchanged.

- `load_env`: defaults, the derived `<hostname>.<domain>`, a caller value that beats the
  installed file, an IPv6 export that is empty when undeclared, unsafe and symbolic-link
  data paths refused; `omnia-cli` canonicalises the IPv6 and stops on a rejected class, on
  an address on another interface and on an admin IPv4 that no interface carries;
- `validate_env` failures: missing variables, hostname mismatch, invalid DNS label, rejected
  IPv6 class, IPv6 on another interface or an interface without a global IPv6, admin IPv4
  not on the host, overlap with `fd00:88::/64`, several errors counted together, a missing
  admin IPv4 that must not hide the later checks, and no change after a failed validation;
- `validate_env` success (redirected files): one managed hosts line per family and no
  duplicates on a rerun, a matching operator line kept, the IPv6 line dropped when the value
  is removed, other lines untouched, the Podman summary for a skipped or an enabled network;
- exporter: a child process receives the OIM name, IPv4 and canonical IPv6 from both tools,
  an empty IPv6 is still exported, and no credential-like variable is exported.

```bash
python3 -m unittest ut.test_omnia_env_contract
```

## OIM `/etc/hosts` check (`test_omnia_hosts_check.py`)

The 14 cases run `oim_hosts_check` from `omnia.sh` against temporary hosts files
(ER-MAIN-002 FR-2.2):

- an unmarked line matches when its address equals a declared address and the OIM
  name is its first name; a missing or extra short alias, other letter case and a
  different IPv6 spelling (`FD00::150`) are all matches and are kept;
- an address that is not declared, the OIM name only as a later alias
  (`10.41.12.150 gateway oim.example`) and two lines that disagree stop setup, and the
  report names each line;
- Omnia-marked lines, lines for other names and names that appear only in a trailing
  comment are ignored, and a missing hosts file is not a conflict.

```bash
python3 -m unittest ut.test_omnia_hosts_check
```

## Podman IPv6 setup (`test_omnia_podman_ipv6.py`)

The 19 cases cover the Podman IPv6 handling of `omnia.sh` setup (ER-MAIN-002 FR-2.3
and FR-3.2). The prompt and subnet detection run against a stubbed `podman` and a
temporary network file, with standard input closed, piped and a terminal:

- closed or piped input never enables IPv6 and reports a non-interactive skip;
- a terminal `y` adds `fd00:88::/64` and keeps the IPv4 subnet, a terminal `n` declines;
- the prompt warns about forwarding, Router Advertisement and redeploy before it asks;
- an IPv6 subnet already on the network is accepted without a prompt, a network with
  only the `ipv6_enabled` flag is not treated as enabled and is prompted for and repaired,
  the prompt note says so ("has ipv6_enabled set but no IPv6 subnet") instead of "does not
  have IPv6 enabled", and one helper serves detection, the setup summary and the removal advisory;
- the summary and the removal advisory text (residual-exposure state, affected ports,
  supported removal sequence, no `podman network update`), and that setup never
  removes the subnet.

```bash
python3 -m unittest ut.test_omnia_podman_ipv6
```

## Setup interrupt (`test_omnia_interrupt.py`)

ER-MAIN-002 TC-NFT-004 / NFR-2.5. The trap lines `setup_venv` registers are taken from `omnia.sh` and run
in a harness that loops until it is signalled: SIGINT must end the script with exit status 130 and
SIGTERM with 143, the interruption is reported once, and the script does not carry on. A handler that
only printed (the earlier `trap cleanup_on_failure EXIT INT TERM`) let setup continue after Ctrl-C and
exit 0.

```bash
python3 -m unittest ut.test_omnia_interrupt
```
