# Flat-mode golden fixtures (ER-ORCH-012, AC-006)

These files are the flat-mode resources that the first control-plane cloud-init template
(`src/orchestrator/roles/provision_common/templates/metadata_svc/ms-group-service_kube_control_plane_first_x86_64.yaml.j2`)
writes when all control planes are in one subnet (kube-vip VIP and MetalLB L2). They are the
output **before** ER-ORCH-012: they were rendered from `main` at commit
`4934bb510911cf2bffad2b6ce3c01acfc10ffa45`, which does not contain any ER-ORCH-012 change, with
the fixed inputs in `test_flat_mode_golden_render.py`. The `IPAddressPool` fixture has one reviewed
change: AC-028 always sets `autoAssign`, so it now has `autoAssign: true`.

| File | Written to the node as |
|---|---|
| `kube-vip.yaml.golden` | `/tmp/kube-vip.yaml`, then the kube-vip static pod manifest |
| `ipaddress_pool.yaml.golden` | `/tmp/ipaddress_pool.yaml` (`IPAddressPool first-pool`) |
| `l2advertisement.yaml.golden` | `/tmp/l2advertisement.yaml` (`L2Advertisement default`) |

`test_flat_mode_golden_render.py` renders the current template with the same inputs and fails when a
file differs, naming the resource.

The files end in `.golden` on purpose: the kube-vip manifest holds a `{{ ds... }}` cloud-init placeholder, so it is not
valid YAML on its own and a repository YAML scan would reject it.

## Changing a fixture

A fixture change means the flat output of existing deployments changed. Do it only for a reviewed,
intended change, and say in the pull request why flat clusters are allowed to change. To regenerate,
render the template with the inputs of the test (`_variables()`), parse the cloud-config with
`yaml.safe_load` twice (the metadata-service document, then its `file.content`), and write the
`content` of the `write_files` entry with the matching `path`.
