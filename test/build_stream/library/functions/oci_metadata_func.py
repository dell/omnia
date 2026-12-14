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
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****
"""Execute — OCI image name checks (ER-BSM-004; TC-FVT-005 and TC-FVT-006).

TC-FVT-005 reads the live ``images`` table, the BuildStream API and each
composite-id ``build_status.yml``, and runs the production reader inside the
BuildStream container against synthetic files in a temporary directory.
TC-FVT-006 creates a disposable database, runs the Alembic migrations on it and
drops it afterwards. The production database is never migrated.
"""

import json
import shlex
import uuid
from typing import Any, Dict, List, Optional, Tuple

import yaml
from omnia_auto import run_on_host

from ..functions.bsm_api_func import bsm_access_token, load_bsm_context
from ..functions.db_func import query
from ..functions.execute_probe_func import data_path, project_name
from ..functions.http_func import http_json
from ..functions.log_query_func import add_check, blocked_result, finish, new_result
from ..vars.execute_vars import BSM_API_PREFIX, BSM_CONTAINER, BSM_POSTGRES_CONTAINER

MAX_OCI_NAME_LENGTH = 512
PSQL_SCRIPT = 'psql -U "$POSTGRES_USER" -d "$1" -v ON_ERROR_STOP=1 -At -F "|" -c "$2"'
IMAGE_ROWS_SQL = ("select image_group_id, role, coalesce(image_name, ''), coalesce(oci_image_name, '') "
                  "from images order by image_group_id, role")
IMAGE_COLUMNS_SQL = ("select column_name || ' ' || data_type"
                     " || coalesce('(' || character_maximum_length || ')', '') || ' '"
                     " || case when is_nullable = 'YES' then 'nullable' else 'not null' end"
                     " from information_schema.columns where table_name = 'images'"
                     " order by ordinal_position")
READER_PROBE = r'''
import json, os, shutil, tempfile
from orchestrator.common.build_status_reader import BuildStatusError, read_oci_names
ROLE, CID = "slurm_node_x86_64", "fvt-oci-probe-v1"
HEAD = ('overall_status: "success"\nfunctional_group_images:\n  - x86_64:\n'
        '      - functional_group: ' + ROLE + '\n        kernel: k\n        initrd: i\n'
        '        image: im\n')
def with_oci(body, status_text=HEAD):
    return status_text + "        oci:\n" + body
CASES = {
    "external_preferred": with_oci(
        '          registry_mode: "external"\n'
        '          reference: "localreg.example.com:5000/example/slurm:1"\n'
        '          external_reference: "harbor.example.com/example/slurm:1"\n'
        '          retained: true\n'),
    "local_reference": with_oci(
        '          registry_mode: "local"\n'
        '          reference: "localreg.example.com:5000/example/slurm:1"\n'
        '          retained: true\n'),
    "oversize_name": with_oci(
        '          registry_mode: "external"\n'
        '          external_reference: "' + "x" * 600 + '"\n'
        '          retained: true\n'),
    "invalid_yaml": "overall_status: [unclosed\n",
    "non_success": HEAD.replace('"success"', '"failed"'),
    "missing_file": None,
}
root = tempfile.mkdtemp(prefix="fvt-oci-")
os.environ["IMAGE_BUILD_MANAGER_DATA_PATH"] = root
os.environ["OMNIA_PROJECT_NAME"] = "fvt-proj"
out = {}
try:
    for case, text in CASES.items():
        shutil.rmtree(os.path.join(root, "output"), ignore_errors=True)
        folder = os.path.join(root, "output", "fvt-proj", CID)
        os.makedirs(folder)
        if text is not None:
            with open(os.path.join(folder, "build_status.yml"), "w", encoding="utf-8") as handle:
                handle.write(text)
        try:
            out[case] = {"names": read_oci_names(CID).names}
        except BuildStatusError as exc:
            out[case] = {"error": str(exc)}
finally:
    shutil.rmtree(root, ignore_errors=True)
print(json.dumps(out, sort_keys=True))
'''
ALEMBIC_WRAPPER = r'''
import os, subprocess, sys, urllib.parse
database, args = sys.argv[1], sys.argv[2:]
url = urllib.parse.urlsplit(os.environ["DATABASE_URL"])
env = dict(os.environ, DATABASE_URL=url._replace(path="/" + database).geturl())
proc = subprocess.run([sys.executable, "-m", "alembic", "-c", "infra/db/alembic.ini", *args],
                      cwd=os.getcwd(), env=env, capture_output=True, text=True)
print(proc.stdout[-1000:])
print(proc.stderr[-1000:])
sys.exit(proc.returncode)
'''


# =============================================================================
# Helpers
# =============================================================================

def _container(host: Any, command: str) -> Any:
    """Run ``command`` inside the BuildStream container."""
    return run_on_host(host, f"podman exec {BSM_CONTAINER} {command}")


def _sql(host: Any, database: str, sql: str) -> Tuple[int, str, str]:
    """Run SQL in ``database`` on the PostgreSQL container, unquoted output."""
    result = run_on_host(host, f"podman exec {BSM_POSTGRES_CONTAINER} sh -c "
                               f"{shlex.quote(PSQL_SCRIPT)} sh {shlex.quote(database)} "
                               f"{shlex.quote(sql)}")
    return result.rc, result.stdout.strip(), result.stderr.strip()


def _alembic(host: Any, database: str, *args: str) -> Tuple[int, str]:
    """Run an Alembic command against ``database`` inside the BuildStream container."""
    command = (f"podman exec {BSM_CONTAINER} python3 -c {shlex.quote(ALEMBIC_WRAPPER)} "
               f"{shlex.quote(database)} " + " ".join(shlex.quote(arg) for arg in args))
    result = run_on_host(host, command)
    return result.rc, (result.stdout + result.stderr).strip()


def _expected_name(document: Dict[str, Any], role: str) -> Optional[str]:
    """Return the OCI name the reader must store for ``role`` (mirrors _oci_name)."""
    for block in document.get("functional_group_images") or []:
        for entries in (block or {}).values():
            for entry in entries or []:
                if not isinstance(entry, dict) or entry.get("functional_group") != role:
                    continue
                oci = entry.get("oci")
                if not isinstance(oci, dict):
                    return None
                name = oci.get("external_reference") or (
                    oci.get("reference") if oci.get("retained") is True else None)
                if not isinstance(name, str) or not name or len(name) > MAX_OCI_NAME_LENGTH:
                    return None
                return name
    return None


def _split_rows(rows: List[List[str]]) -> List[Tuple[str, str, str, str]]:
    """Pad psql rows to four columns (an empty trailing value is dropped by split)."""
    return [tuple((row + ["", "", "", ""])[:4]) for row in rows]


# =============================================================================
# TC-FVT-005: names registered and returned
# =============================================================================

def verify_oci_registered_names(host: Any, settings: Dict[str, Any], emit: Any) -> Dict[str, Any]:
    """Each image row stores the OCI name its composite-id build_status.yml names.

    Covers AC-001 (the S3 image_name is unchanged and the OCI name is stored next to it)
    and AC-016 (a group without an oci section keeps a null name).
    """
    del settings, emit
    rows = query(host, IMAGE_ROWS_SQL)
    if not rows["success"]:
        return blocked_result(f"images query failed: {rows['error']}")
    if not rows["rows"]:
        return blocked_result("no image rows; run a catalog build first")
    result = new_result()
    data, project = data_path(host), project_name(host)
    for group, role, s3_name, db_name in _split_rows(rows["rows"]):
        status_file = host.file(f"{data}/image_build_manager/output/{project}/{group}/build_status.yml")
        if not status_file.exists:
            add_check(result, False, f"{group}/{role}", "build_status.yml not found")
            continue
        expected = _expected_name(yaml.safe_load(status_file.content_string) or {}, role)
        result["fields"].append((f"{group}/{role}: image_name (S3, informational)", s3_name or "empty"))
        add_check(result, (expected or "") == db_name, f"{group}/{role}: oci_image_name",
                  f"db={db_name or '-'} build_status={expected or '-'}")
    return finish(result)


def verify_oci_api_names(host: Any, settings: Dict[str, Any], emit: Any) -> Dict[str, Any]:
    """``GET /api/v1/images`` returns image_name and oci_image_name matching the table."""
    del settings, emit
    context = load_bsm_context(host)
    if not context["success"]:
        return blocked_result(context["error"])
    token = bsm_access_token(context)
    result = new_result()
    if not token["success"]:
        add_check(result, False, "API token", token["error"])
        return finish(result)
    response = http_json(context["bsm_tls"], "GET", f"{context['bsm_url']}{BSM_API_PREFIX}/images",
                         headers={"Authorization": f"Bearer {token['token']}"})
    status = response["status"]
    add_check(result, response["success"] and status == 200, "GET /api/v1/images", f"HTTP {status}",
              response.get("error") or f"HTTP {status}")
    if not response["success"] or status != 200:
        return finish(result)
    api: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for group in (response["data"] or {}).get("image_groups", []):
        for image in group.get("images", []):
            api[(group.get("image_group_id", group.get("id")), image.get("role"))] = image
    rows = query(host, IMAGE_ROWS_SQL)
    if not rows["success"]:
        add_check(result, False, "images query", rows["error"])
        return finish(result)
    for group, role, s3_name, db_name in _split_rows(rows["rows"]):
        image = api.get((group, role))
        if image is None:
            add_check(result, False, f"{group}/{role}", "missing from API response")
            continue
        add_check(result, "oci_image_name" in image and "image_name" in image,
                  f"{group}/{role}: fields", sorted(image.keys()))
        add_check(result, (image.get("oci_image_name") or "") == db_name
                  and (image.get("image_name") or "") == s3_name,
                  f"{group}/{role}: API matches table",
                  f"api={image.get('oci_image_name') or '-'} db={db_name or '-'}")
    return finish(result)


def verify_reader_contract(host: Any, settings: Dict[str, Any], emit: Any) -> Dict[str, Any]:
    """The production reader, run in the BuildStream container on synthetic files.

    Covers AC-004 (local reference), AC-015 (missing, invalid and non-success files
    fail the stage), and the 512-character limit (AC-016 warning, name dropped).
    """
    del settings, emit
    result = new_result()
    probe = _container(host, f"python3 -c {shlex.quote(READER_PROBE)}")
    if probe.rc != 0:
        add_check(result, False, "reader probe", probe.stderr.strip()[-300:])
        return finish(result)
    outcome = json.loads(probe.stdout)
    role = "slurm_node_x86_64"
    expectations = {
        "external_preferred": ("names", {role: "harbor.example.com/example/slurm:1"}),
        "local_reference": ("names", {role: "localreg.example.com:5000/example/slurm:1"}),
        "oversize_name": ("names", {role: None}),
        "invalid_yaml": ("error", None),
        "non_success": ("error", None),
        "missing_file": ("error", None),
    }
    for case, (kind, expected) in expectations.items():
        got = outcome.get(case, {})
        if kind == "names":
            add_check(result, got.get("names") == expected, f"reader: {case}", got.get("names"),
                      f"{case}: expected {expected}, got {got.get('names')} / {got.get('error')}")
        else:
            add_check(result, "error" in got, f"reader: {case} rejected", got.get("error", "accepted"),
                      f"{case}: the reader accepted the file")
    return finish(result)


# =============================================================================
# TC-FVT-006: Alembic migration round trip on a disposable database
# =============================================================================

def verify_migration_round_trip(host: Any, settings: Dict[str, Any], emit: Any) -> Dict[str, Any]:
    """Upgrade to 011, seed rows, upgrade to 012, downgrade to 011, upgrade again.

    The column is nullable varchar(512), existing rows are unchanged by the upgrade,
    and the downgrade removes the column while the other data stays intact.
    """
    del settings, emit
    result = new_result()
    database = f"fvt_oci_{uuid.uuid4().hex[:8]}"
    rc, _, err = _sql(host, "postgres", f"CREATE DATABASE {database}")
    if rc != 0:
        add_check(result, False, "create scratch database", err[-200:])
        return finish(result)
    try:
        rc, out = _alembic(host, database, "upgrade", "011")
        add_check(result, rc == 0, "upgrade to 011", "ok" if rc == 0 else out[-200:])
        version = _sql(host, database, "select version_num from alembic_version")[1]
        add_check(result, version == "011", "revision after 011", version)
        before_cols = _sql(host, database, IMAGE_COLUMNS_SQL)[1].splitlines()
        add_check(result, not any(c.startswith("oci_image_name") for c in before_cols),
                  "column absent before 012", f"{len(before_cols)} columns")
        seeded = _seed(host, database)
        add_check(result, seeded, "seed one image group with two images", "seeded" if seeded else "failed")
        before_rows = _rows(host, database)
        add_check(result, len(before_rows) == 2, "rows before upgrade", len(before_rows))

        rc, out = _alembic(host, database, "upgrade", "head")
        add_check(result, rc == 0, "upgrade to head", "ok" if rc == 0 else out[-200:])
        version = _sql(host, database, "select version_num from alembic_version")[1]
        add_check(result, version == "012", "revision after upgrade", version)
        after_cols = _sql(host, database, IMAGE_COLUMNS_SQL)[1].splitlines()
        add_check(result, "oci_image_name character varying(512) nullable" in after_cols,
                  "column added nullable varchar(512)",
                  next((c for c in after_cols if c.startswith("oci_image_name")), "missing"))
        add_check(result, _rows(host, database) == before_rows, "rows unchanged by upgrade",
                  f"{len(before_rows)} rows")
        nulls = _sql(host, database, "select count(*) from images where oci_image_name is null")[1]
        add_check(result, nulls == "2", "existing rows have null oci_image_name", nulls)

        _sql(host, database, "update images set oci_image_name = 'registry.example.com/fvt:1' "
                             "where role = 'os_fvt'")
        rc, out = _alembic(host, database, "downgrade", "011")
        add_check(result, rc == 0, "downgrade to 011", "ok" if rc == 0 else out[-200:])
        down_cols = _sql(host, database, IMAGE_COLUMNS_SQL)[1].splitlines()
        add_check(result, not any(c.startswith("oci_image_name") for c in down_cols),
                  "column removed by downgrade", f"{len(down_cols)} columns")
        add_check(result, _rows(host, database) == before_rows, "other data intact after downgrade",
                  f"{len(before_rows)} rows")

        rc, out = _alembic(host, database, "upgrade", "head")
        version = _sql(host, database, "select version_num from alembic_version")[1]
        add_check(result, rc == 0 and version == "012", "re-upgrade to 012", version or out[-200:])
    finally:
        _sql(host, "postgres", f"DROP DATABASE IF EXISTS {database}")
    return finish(result)


def _seed(host: Any, database: str) -> bool:
    """Insert one job, one image group and two images (the rows the upgrade must keep)."""
    rc, _, _ = _sql(host, database,
                    "insert into jobs (job_id, client_id, request_client_id, job_state, created_at, "
                    "updated_at) values ('fvt-job-1', 'fvt-client', 'fvt-client', 'COMPLETED', now(), now())")
    if rc != 0:
        return False
    rc, _, _ = _sql(host, database,
                    "insert into image_groups (id, job_id, status, created_at, updated_at, "
                    "deploy_count, is_protected) values ('fvt-grp-1', 'fvt-job-1', 'BUILT', now(), now(), 0, false)")
    if rc != 0:
        return False
    rc, _, _ = _sql(host, database,
                    "insert into images (id, image_group_id, role, image_name, created_at) values "
                    "('fvt-img-1', 'fvt-grp-1', 'os_fvt', 's3://boot-images/os_fvt/fvt/', now()), "
                    "('fvt-img-2', 'fvt-grp-1', 'slurm_fvt', 's3://boot-images/slurm_fvt/fvt/', now())")
    return rc == 0


def _rows(host: Any, database: str) -> List[str]:
    """Return the images rows without the OCI column, for before/after comparison."""
    return _sql(host, database, "select id, image_group_id, role, image_name from images order by id")[1].splitlines()
