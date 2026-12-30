# Telemetry Architecture

## Architecture

The telemetry domain deploys a modular telemetry stack on top of a Kubernetes
cluster. It consists of:

1. **Sinks** — Data storage and querying backends:
   - Kafka / Strimzi (data streaming)
   - VictoriaMetrics (time-series metrics)
   - VictoriaLogs (log aggregation)

2. **Sources** — Telemetry collectors:
   - iDRAC (Dell server hardware BMC)
   - LDMS (Lightweight Distributed Metric Service, HPC)
   - OME (OpenManage Enterprise)
   - UFM (Unified Fabric Manager, InfiniBand)
   - PowerScale (Dell Isilon storage)
   - VAST (VAST Data storage)

3. **Bridges** — Data ingestion pipelines:
   - Vector-LDMS (Kafka-to-VictoriaMetrics for LDMS)
   - Vector-OME (Kafka-to-VictoriaMetrics for OME)

4. **External integrations** — Clients such as SFM (Smart Fabric Manager) are not deployed by
   this domain. The `external_kafka` and `external_victoria` utility tags print the Kafka and
   VictoriaMetrics/VictoriaLogs connection details (endpoints, TLS certificates) they need.

## Execution Flow

```
playbooks/telemetry.yml (entry point)
  |
  |  STEP 0 (always): telemetry_setup role
  |    - Read omnia.env (OMNIA_DATA_PATH, OMNIA_PROJECT_NAME, OMNIA_VENV_PATH, ...)
  |    - Derive input_project_dir, output_project_dir, log_dir
  |    - Auto-copy input files from source if runtime dir is missing
  |    - Create runtime directories
  |
  |  DEFAULT FLOW (no tags = validate + precheck + deploy):
  |
  +-- validate/validation.yml          [tag: validate]      L1 + L2 validation
  +-- precheck/precheck.yml            [tags: precheck, deploy, execute]
  |     +-- K8s API, nodes, control plane, workers, and pod health
  |     +-- Slurm nodes and services when LDMS is enabled
  +-- deploy/deploy.yml                [tag: deploy]
  |     +-- telemetry_prereq.yml       Phase 0: config, flags, kube_vip
  |     +-- sinks/deploy_sinks.yml     Phase 1: Kafka, VM, VL
  |     +-- sources/deploy_*.yml       Phase 2: per-source (conditional)
  |     +-- (kustomize apply)          Phase 3-4: root kustomization + apply
  |     +-- write_telemetry_status     Phase 5: write output/telemetry_status.yml
  |
  |  OPT-IN FLOWS (require explicit --tags):
  |
  +-- cleanup/cleanup.yml              [tag: cleanup]       Runtime removal
  |     +-- Delete_volume=false        Preserve PVCs + Kafka identity (default)
  |     +-- Delete_volume=true         Delete PVCs + Kafka identity
  |     +-- sources/cleanup_*.yml      Per-source cleanup (vars from ../../vars/cleanup.yml)
  |     +-- cleanup_sinks             [tag: cleanup_sinks]  Selective sink cleanup with dependency checking (-e sinks=... or -e kafka)
```

### Tag Safety

Opt-in recovery/destructive flows (`cleanup`) use
Ansible's `never` tag and execute only when explicitly requested. Precheck is a
mandatory gate for the default, `deploy`, and `execute` flows; `--tags precheck`
runs the same checks without deploying. Validation-only, cleanup, and
utility-only flows intentionally do not require the cluster to be fully healthy.

## Environment Configuration (omnia.env)

The `telemetry_setup` role reads environment variables from `omnia.env` at
runtime, matching the `image_build_setup` pattern used by image_build_manager.

| Variable | Default | Used For |
|----------|---------|----------|
| `OMNIA_DATA_PATH` | `/opt/omnia` | Root for `input_project_dir`, `output_project_dir` |
| `OMNIA_PROJECT_NAME` | `project_default` | Project subdirectory name |
| `OMNIA_VENV_PATH` | `/opt/omnia/venv` | Shared Python virtual environment |
| `SYSTEM_ADMIN_NIC_IPV4` | _(required)_ | OIM host IP |
| `SYSTEM_HOSTNAME` | `oim` | Host identification |
| `SYSTEM_DOMAIN_NAME` | `omnia.cluster` | Domain identification |
| `TELEMETRY_DATA_PATH` | `$OMNIA_DATA_PATH/telemetry` | Override telemetry data root |

Derived paths:
- `input_project_dir` = `$TELEMETRY_DATA_PATH/input/$OMNIA_PROJECT_NAME`
- `output_project_dir` = `$TELEMETRY_DATA_PATH/output/$OMNIA_PROJECT_NAME`
- `log_dir` = `$TELEMETRY_DATA_PATH/log/$OMNIA_PROJECT_NAME`

## Deploy Phases

| Phase | Playbook | Description |
|-------|----------|-------------|
| 0 | `telemetry_prereq.yml` | Load config, derive sink flags, resolve kube_vip |
| 1 | `deploy_sinks.yml` | Deploy Kafka, VictoriaMetrics, VictoriaLogs |
| 2 | `sources/deploy_<source>.yml` | Per-source manifest generation (conditional) |
| 3 | (inline play) | Generate root `kustomization.yaml` |
| 4 | (inline play) | `kubectl apply -k deployments/` + pod stabilization |
| 5 | `write_telemetry_status` | Write `telemetry_status.yml` to output dir |

## Configuration

All configuration is read from `input/telemetry_config.yml`. Only sources with
`metrics_enabled: true` (or `logs_enabled: true`) are deployed. iDRAC is also
reconciled when `metrics_enabled: false`: an existing `idrac-telemetry`
StatefulSet is scaled to zero while its definition, PVCs, secrets, generated
configuration, and MySQL data are retained for re-enable.

## Kubernetes Integration

All Kubernetes tasks (kubectl, helm) execute on the `kube_vip` host via SSH
delegation. The domain requires a functioning Kubernetes cluster with Helm
support.

On clusters without a floating VIP (for example multi-subnet clusters, whose
API endpoint is a node-local HAProxy), the orchestrator inventory has a
`kube_vip_group` entry with a blank `ansible_host`. Telemetry then uses the first SSH-reachable
control plane, `service_kube_control_plane_first_*` first, as the `kube_vip`
host. Each control plane's `admin.conf` targets its local HAProxy, so `kubectl`
there reaches any live API server.

## Input Validation

The domain implements two-level input validation:
- **L1 (Schema)**: JSON Schema validation of all three input files
- **L2 (Logic)**: Cross-field logical validation (e.g., PowerScale requires
  VictoriaMetrics when metrics_enabled is true)
