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

"""The theme's settings (<theme>_test_config.yml): load and check them, write them
into the suites.

Each FVT suite reads its own ``test/<suite>/test_config.yml``. ./setup_env.sh
--configure writes there, with the comment-preserving editor of the dataset
generator (the rest of the suite's file stays exactly as it was):

* the ``cleanup`` block (whitelisted keys, booleans only);
* the theme block (``build_stream:`` catalog, cadence_catalog,
  allow_pipeline_cancel, debug_mode; ``observability:`` configure_ome, ome_ip,
  configure_sfm, sfm_api_ip ...), mapped by THEMES[theme]["fvt_settings"], plus the
  theme's fixed_fvt_settings and derived_fvt_settings;
* the report settings of the run (the FVT results go to <run folder>/fvt/).
"""

import os
import re
from typing import Any, Callable, Dict, List

import yaml

from dataset_generator.dataset_edit import Change, dump_yaml, load_yaml, set_value, split_header

from .catalog_settings import CatalogSettingsError, load_catalog_settings
from .fvt_func import domain_dir
from .svt_report_func import fvt_report_settings
from ..messages.svt_msgs import CONFIG_MSGS
from ..vars.common_vars import (
    CONFIG_KEYS,
    DEFAULT_SVT_REPORT_NAME,
    DEFAULT_SVT_REPORT_PATH,
    FVT_TEST_CONFIG,
    HOST_RE,
    INPUTS_FILE,
    MAX_PORT,
    MODULE_ROOT,
    NFS_CLEANUP_KEY,
    OPENBAO_KEYS,
    OPENBAO_PATH_RE,
    OPENBAO_URL_RE,
    REPORT_NAME_RE,
    REPORT_PATH_RE,
    RUN_ID_RE,
    THEME_CONFIG,
)
from ..vars.theme_vars import (
    CLEANUP_ENABLED_KEY,
    CLEANUP_FLAGS,
    MAIN_CLEANUP_ALL_KEY,
    NFS_CLEANUP_FLAGS,
    REPORT_KEYS,
    REPORT_SUITES,
    THEMES,
)

Emit = Callable[[str], None]


class ConfigError(ValueError):
    """The theme's test_config is missing or invalid; the message says what to fix."""


def _require_bool(value: Any, where: str, path: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(CONFIG_MSGS["not_bool"].format(path=path, where=where, value=value))
    return value


def theme_config_path(theme: str) -> str:
    """Return the settings file of ``theme``: <theme>_test_config.yml."""
    return THEME_CONFIG.format(theme=theme)


def load_svt_config(theme: str) -> Dict[str, Any]:
    """Return the checked settings of ``theme`` from <theme>_test_config.yml.

    Returns:
        Dict with keys: theme, path, cleanup ({suite: {flag:
        bool}}, every suite of CLEANUP_FLAGS, "enabled" included), report,
        nfs ({flag: bool} of cleanup.nfs, default true), fvt_settings
        ({key: value} of the theme block).

    Raises:
        ConfigError: When the theme is unknown, or the file cannot be read or
            holds an unknown key or value.
    """
    if theme not in THEMES:
        raise ConfigError(CONFIG_MSGS["unknown_theme"].format(
            path="--theme", theme=theme, known=", ".join(THEMES)))
    path = theme_config_path(theme)
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
    except OSError as exc:
        raise ConfigError(CONFIG_MSGS["unreadable"].format(path=path, error=exc.strerror)) from exc
    except yaml.YAMLError as exc:
        raise ConfigError(CONFIG_MSGS["invalid_yaml"].format(path=path, error=exc)) from exc
    if not isinstance(data, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where="the file"))
    if "cleanup" in data:
        raise ConfigError(CONFIG_MSGS["cleanup_moved"].format(theme_path=path, path=INPUTS_FILE))
    if "use_discovery_mapping" in data:
        _require_bool(data["use_discovery_mapping"], "use_discovery_mapping", path)
    for fg_gate in ("enable_fg_aarch64", "enable_fg_scale",
                    "enable_fg_cross_br", "enable_fg_airgap"):
        if fg_gate in data:
            _require_bool(data[fg_gate], fg_gate, path)
    values = THEMES[theme].get("config_values") or {}
    unknown_keys = sorted(set(data) - {*CONFIG_KEYS, theme, *values})
    if unknown_keys:
        raise ConfigError(CONFIG_MSGS["unknown_key"].format(
            path=path, names=", ".join(unknown_keys),
            known=", ".join((*CONFIG_KEYS, *values, theme))))
    cleanup_block, cleanup_path = _cleanup_source(data, path)
    nfs_block = cleanup_block.get(NFS_CLEANUP_KEY) or {}
    unknown = sorted(set(cleanup_block) - set(CLEANUP_FLAGS) - {NFS_CLEANUP_KEY})
    if unknown:
        raise ConfigError(CONFIG_MSGS["unknown_suite"].format(
            path=cleanup_path, names=", ".join(unknown),
            known=", ".join((*CLEANUP_FLAGS, NFS_CLEANUP_KEY))))
    cleanup: Dict[str, Dict[str, bool]] = {}
    for suite, (_, allowed) in CLEANUP_FLAGS.items():
        block = cleanup_block.get(suite) or {}
        if not isinstance(block, dict):
            raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=cleanup_path,
                                                                where=f"cleanup.{suite}"))
        bad = sorted(set(block) - {CLEANUP_ENABLED_KEY, *allowed})
        if bad:
            raise ConfigError(CONFIG_MSGS["unknown_flag"].format(
                path=cleanup_path, suite=suite, names=", ".join(bad),
                known=", ".join((CLEANUP_ENABLED_KEY, *allowed))))
        cleanup[suite] = {key: _require_bool(value, f"cleanup.{suite}.{key}", cleanup_path)
                          for key, value in block.items()}
        cleanup[suite].setdefault(CLEANUP_ENABLED_KEY, True)
    return {"theme": theme, "path": path, "cleanup": cleanup,
            "use_discovery_mapping": bool(data.get("use_discovery_mapping", False)),
            "enable_fg_aarch64": bool(data.get("enable_fg_aarch64", False)),
            "enable_fg_scale": bool(data.get("enable_fg_scale", False)),
            "enable_fg_cross_br": bool(data.get("enable_fg_cross_br", False)),
            "enable_fg_airgap": bool(data.get("enable_fg_airgap", False)),
            **_load_config_values(values, data, path),
            "nfs": _load_nfs_block(theme, nfs_block, cleanup_path),
            "stages": _load_stages_block(theme, data.get("stages") or {}, path),
            "report": _load_report_block(data.get("report") or {}, path),
            **_load_theme_settings(theme, data.get(theme), path)}


def _load_config_values(spec: Dict[str, str], data: Dict[str, Any], path: str) -> Dict[str, Any]:
    """Return the theme's extra top-level keys of its test_config, checked by kind.

    Kinds: ``bool`` (default false), ``list`` (comma separated or list, default empty),
    ``float`` (default 0), ``text`` and ``choice:a,b`` (default: the first choice).
    """
    out: Dict[str, Any] = {}
    for key, kind in spec.items():
        value = data.get(key)
        if kind == "bool":
            out[key] = _require_bool(False if value is None else value, key, path)
        elif kind == "list":
            out[key] = _load_list(value, key, path)
        elif kind == "float":
            try:
                out[key] = float(0 if value in (None, "") else value)
            except (TypeError, ValueError) as exc:
                raise ConfigError(CONFIG_MSGS["not_bool"].format(
                    path=path, where=key, value=value)) from exc
        else:
            out[key] = _check_setting("text" if kind == "text" else kind,
                                      "" if value is None else value, key, path)
            if kind.startswith("choice:") and out[key] == "":
                out[key] = kind.split(":", 1)[1].split(",")[0]
    return out


def _load_list(value: Any, where: str, path: str) -> List[str]:
    """Return ``value`` (a comma separated text or a list) as a list of alphanumeric items."""
    if value in (None, ""):
        return []
    items = value if isinstance(value, list) else str(value).split(",")
    items = [str(item).strip() for item in items if str(item).strip()]
    bad = [item for item in items
           if not re.sub(r"[_=.]", "", item).isalnum()]
    if bad:
        raise ConfigError(CONFIG_MSGS["invalid_choice"].format(
            path=path, where=where, value=", ".join(bad),
            choices="alphanumeric items (letters, digits, _, . and = only)"))
    return items


def _cleanup_source(data: Dict[str, Any], path: str):
    """Return (the cleanup block, the file it is in).

    The cleanup is shared by every theme and lives only in the ``cleanup`` block of
    user_inputs.yml. A theme file with a ``cleanup`` block of its own is refused.
    """
    block = _read_inputs_block("cleanup") or {}
    if not isinstance(block, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=INPUTS_FILE, where="cleanup"))
    return block, INPUTS_FILE


def _read_inputs_block(name: str, path: str = INPUTS_FILE) -> Any:
    """Return the top-level block ``name`` of user_inputs.yml, or None when it is absent."""
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream) or {}
    except OSError as exc:
        raise ConfigError(CONFIG_MSGS["unreadable"].format(path=path, error=exc.strerror)) from exc
    except yaml.YAMLError as exc:
        raise ConfigError(CONFIG_MSGS["invalid_yaml"].format(path=path, error=exc)) from exc
    return data.get(name) if isinstance(data, dict) else None


def _load_theme_settings(theme: str, block: Any, path: str) -> Dict[str, Any]:
    """Return the checked theme block: FVT settings, plus catalog settings for catalog themes."""
    if not THEMES[theme].get("catalog_plan"):
        return {"fvt_settings": _load_theme_block(theme, block or {}, path)}
    try:
        return {"fvt_settings": {}, "catalog": load_catalog_settings(block, path)}
    except CatalogSettingsError as exc:
        raise ConfigError(str(exc)) from exc


def _check_setting(kind: str, value: Any, where: str, path: str) -> Any:
    """Return a checked theme setting: a bool, a text (free-form string),
    a host (IP or name, "" = not set), a port (1-65535), or a catalog
    (number, absolute path or "")."""
    if kind == "bool":
        return _require_bool(value, where, path)
    text = "" if value is None else str(value).strip()
    if kind == "text" or kind.startswith("choice:"):
        if kind.startswith("choice:"):
            allowed = kind.split(":", 1)[1].split(",")
            if text not in allowed:
                raise ConfigError(CONFIG_MSGS["invalid_choice"].format(
                    path=path, where=where, value=text, choices=", ".join(allowed)))
        return text
    if kind == "host":
        if text and not HOST_RE.fullmatch(text):
            raise ConfigError(CONFIG_MSGS["invalid_host"].format(path=path, where=where,
                                                                 value=text))
        return text
    if kind == "port":
        if isinstance(value, bool) or not text.isdigit() or not 0 < int(text) <= MAX_PORT:
            raise ConfigError(CONFIG_MSGS["invalid_port"].format(path=path, where=where,
                                                                 value=value))
        return int(text)
    if text == "" or (text.isdigit() and int(text) > 0):
        return int(text) if text else ""
    if text.startswith("/") and ".." not in text.split("/"):
        return text
    raise ConfigError(CONFIG_MSGS["invalid_catalog"].format(path=path, where=where, value=text))


def _load_theme_block(theme: str, block: Any, path: str) -> Dict[str, Any]:
    """Return the checked theme block (only the keys given; the FVT default stays otherwise),
    plus the theme's fixed_fvt_settings and derived_fvt_settings (the value of the setting
    they follow, when that one is given). The theme config cannot set those two kinds."""
    if not isinstance(block, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where=theme))
    allowed = THEMES[theme]["fvt_settings"]
    fixed = THEMES[theme].get("fixed_fvt_settings") or {}
    derived = THEMES[theme].get("derived_fvt_settings") or {}
    settable = [key for key in allowed if key not in fixed and key not in derived]
    unknown = sorted(set(block) - set(settable))
    if unknown:
        raise ConfigError(CONFIG_MSGS["unknown_key"].format(
            path=path, names=", ".join(f"{theme}.{key}" for key in unknown),
            known=", ".join(settable)))
    settings = {key: _check_setting(allowed[key][3], value, f"{theme}.{key}", path)
                for key, value in block.items()}
    settings.update(fixed)
    settings.update({key: settings[source] for key, source in derived.items()
                     if source in settings})
    return settings


def _load_report_block(block: Any, path: str) -> Dict[str, str]:
    """Return the checked report block (empty strings mean the default)."""
    if not isinstance(block, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where="report"))
    unknown = sorted(set(block) - set(REPORT_KEYS))
    if unknown:
        raise ConfigError(CONFIG_MSGS["unknown_report_key"].format(
            path=path, names=", ".join(unknown), known=", ".join(REPORT_KEYS)))
    patterns = {"report_path": REPORT_PATH_RE, "report_name": REPORT_NAME_RE, "run_id": RUN_ID_RE}
    report = {}
    for key in REPORT_KEYS:
        value = block.get(key)
        text = "" if value is None else str(value).strip()
        if text and (not patterns[key].fullmatch(text) or ".." in text.split("/")):
            raise ConfigError(CONFIG_MSGS["invalid_report_value"].format(
                path=path, key=key, value=text))
        report[key] = text
    return report


def _load_stages_block(theme: str, block: Any, path: str) -> Dict[str, bool]:
    """Return the on/off flag of each optional stage of ``theme`` (default off, on for the
    theme's optional_stages_on)."""
    optional = tuple(THEMES[theme].get("optional_stages") or ())
    default_on = set(THEMES[theme].get("optional_stages_on") or ())
    if not isinstance(block, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where="stages"))
    bad = sorted(set(block) - set(optional))
    if bad:
        raise ConfigError(CONFIG_MSGS["unknown_flag"].format(
            path=path, suite="stages", names=", ".join(bad), known=", ".join(optional)))
    return {stage: _require_bool(block.get(stage, stage in default_on), f"stages.{stage}", path)
            for stage in optional}


def _load_nfs_block(theme: str, block: Any, path: str) -> Dict[str, bool]:
    """Return the checked cleanup.nfs flags (one per NFS share of the theme, default true)."""
    flags = tuple(THEMES[theme].get("nfs_shares") or ())
    known = tuple(dict.fromkeys(flag for item in THEMES.values()
                                for flag in (item.get("nfs_shares") or ())))
    if not isinstance(block, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where="cleanup.nfs"))
    bad = sorted(set(block) - set(known))
    if bad:
        raise ConfigError(CONFIG_MSGS["unknown_flag"].format(
            path=path, suite=NFS_CLEANUP_KEY, names=", ".join(bad), known=", ".join(known)))
    return {flag: _require_bool(block.get(flag, True), f"cleanup.nfs.{flag}", path)
            for flag in flags}


def _load_openbao_block(block: Any, path: str) -> Dict[str, Any]:
    """Return the checked openbao block (where --domain-creds-from-openbao reads).

    Empty values mean "not set"; the loader says what is missing when it is used.
    The token is never a setting: it comes from BAO_TOKEN or a prompt.
    """
    block = block or {}
    if not isinstance(block, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where="openbao"))
    unknown = sorted(set(block) - set(OPENBAO_KEYS))
    if unknown:
        raise ConfigError(CONFIG_MSGS["unknown_openbao_key"].format(
            path=path, names=", ".join(unknown), known=", ".join(OPENBAO_KEYS)))
    server = "" if block.get("server_url") is None else str(block["server_url"]).strip().rstrip("/")
    secret = "" if block.get("secret_path") is None else str(block["secret_path"]).strip("/ ")
    ca_cert = "" if block.get("ca_cert") is None else str(block["ca_cert"]).strip()
    checks = (("server_url", server, not server or OPENBAO_URL_RE.fullmatch(server),
               "use https://host:port"),
              ("secret_path", secret, not secret or OPENBAO_PATH_RE.fullmatch(secret),
               "letters, digits, _ - and / only (KV v2: secret/data/<path>)"),
              ("ca_cert", ca_cert, not ca_cert or os.path.isabs(ca_cert),
               "an absolute file path"))
    for key, value, valid, why in checks:
        if not valid:
            raise ConfigError(CONFIG_MSGS["invalid_openbao_value"].format(
                path=path, key=key, value=value, why=why))
    return {"server_url": server, "secret_path": secret, "ca_cert": ca_cert,
            "tls_skip_verify": _require_bool(block.get("tls_skip_verify", False),
                                             "openbao.tls_skip_verify", path)}


def load_openbao_settings(path: str = INPUTS_FILE) -> Dict[str, Any]:
    """Return the checked ``openbao`` block of user_inputs.yml (the one place OpenBao is set).

    Raises:
        ConfigError: user_inputs.yml cannot be read or the block holds an invalid value.
    """
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream) or {}
    except OSError as exc:
        raise ConfigError(CONFIG_MSGS["unreadable"].format(path=path, error=exc.strerror)) from exc
    except yaml.YAMLError as exc:
        raise ConfigError(CONFIG_MSGS["invalid_yaml"].format(path=path, error=exc)) from exc
    return _load_openbao_block(data.get("openbao") if isinstance(data, dict) else None, path)


def cleanup_all(config: Dict[str, Any]) -> bool:
    """Return whether the main cleanup is the complete reset (omnia.sh --cleanup --all)."""
    main = config["cleanup"].get("main", {})
    return bool(main.get(CLEANUP_ENABLED_KEY, True) and main.get(MAIN_CLEANUP_ALL_KEY, False))


def report_settings(config: Dict[str, Any], run_id: str) -> Dict[str, str]:
    """Return the report folder of the run (<report_path>/<run_id>), report_name and ``run_id``.

    Every run has its own folder, so a report holds one run and one theme.
    """
    block = config["report"]
    path = block["report_path"] or DEFAULT_SVT_REPORT_PATH
    if not os.path.isabs(path):
        path = os.path.join(MODULE_ROOT, path)
    name = block["report_name"] or DEFAULT_SVT_REPORT_NAME.format(theme=config["theme"])
    return {"report_path": os.path.normpath(os.path.join(path, run_id)), "report_name": name,
            "run_id": run_id}


def cleanup_enabled(config: Dict[str, Any], suite: str) -> bool:
    """Return whether the cleanup step of ``suite`` runs."""
    return bool(config["cleanup"].get(suite, {}).get(CLEANUP_ENABLED_KEY, True))


def _write_suite_values(suite: str, section: str, values: Dict[str, Any],
                        changes: List[Change]) -> None:
    """Write ``values`` into test/<suite>/test_config.yml (only the values that differ).

    ``section`` is the mapping that holds the keys ("" = top level). Every key
    must already exist there, so a renamed or removed setting is reported
    instead of silently added.
    """
    path = os.path.join(domain_dir(suite), FVT_TEST_CONFIG)
    with open(path, "r", encoding="utf-8") as stream:
        text = stream.read()
    header, body = split_header(text)
    document = load_yaml(body)
    if not isinstance(document, dict):
        raise ConfigError(CONFIG_MSGS["not_mapping"].format(path=path, where="the file"))
    target = document.get(section) if section else document
    if not isinstance(target, dict):
        raise ConfigError(CONFIG_MSGS["suite_section_missing"].format(path=path, section=section))
    before = len(changes)
    for key, value in values.items():
        if key not in target:
            raise ConfigError(CONFIG_MSGS["suite_key_missing"].format(
                path=path, key=f"{section}.{key}" if section else key))
        set_value(target, key, value, changes, path, section or suite)
    if len(changes) > before:
        temp = f"{path}.svt-tmp"
        with open(temp, "w", encoding="utf-8") as stream:
            stream.write(header + dump_yaml(document))
        os.replace(temp, path)


def apply_cleanup_flags(config: Dict[str, Any], emit: Emit) -> List[Change]:
    """Write the cleanup flags of every enabled suite into its test_config.yml.

    Returns:
        The changes made: (file, key, old, new).
    """
    changes: List[Change] = []
    for suite, flags in config["cleanup"].items():
        values = {key: value for key, value in flags.items() if key != CLEANUP_ENABLED_KEY}
        if suite == "orchestrator" and not THEMES[config["theme"]].get("nfs_shares"):
            values.update({flag: False for flag in NFS_CLEANUP_FLAGS if flag in values})
        if values and cleanup_enabled(config, suite):
            _write_suite_values(suite, CLEANUP_FLAGS[suite][0], values, changes)
    _report_changes(changes, emit, CONFIG_MSGS["flags_current"])
    return changes


def apply_fvt_settings(config: Dict[str, Any], emit: Emit) -> List[Change]:
    """Write the theme block (catalog, cadence_catalog, ...) into the FVT suites' test_config.

    Returns:
        The changes made: (file, key, old, new).
    """
    mapping = THEMES[config["theme"]]["fvt_settings"]
    grouped: Dict[tuple, Dict[str, Any]] = {}
    for key, value in config["fvt_settings"].items():
        suite, section, target, _ = mapping[key]
        grouped.setdefault((suite, section), {})[target] = value
    changes: List[Change] = []
    for (suite, section), values in grouped.items():
        _write_suite_values(suite, section, values, changes)
    _report_changes(changes, emit, CONFIG_MSGS["settings_current"])
    return changes


def apply_report_settings(settings: Dict[str, str], emit: Emit) -> List[Change]:
    """Write the FVT report settings of the run (<run folder>/fvt) into every suite.

    Returns:
        The changes made: (file, key, old, new).
    """
    changes: List[Change] = []
    fvt = fvt_report_settings(settings)
    for suite in REPORT_SUITES:
        _write_suite_values(suite, "", {key: fvt[key] for key in REPORT_KEYS}, changes)
    _report_changes(changes, emit, CONFIG_MSGS["report_current"])
    return changes


def reapply_run_settings(config: Dict[str, Any], settings: Dict[str, str],
                         emit: Emit) -> List[Change]:
    """Write the run's settings into the suites again before a step (drift repair).

    The suites' test_config.yml files are tracked and shared: a hand edit or a
    git checkout between two steps would send an FVT step's results or flags
    elsewhere. Only values that differ are rewritten; nothing is printed when
    every suite still matches.
    """
    def quiet(_text: str) -> None:
        return None

    changes = (apply_cleanup_flags(config, quiet) + apply_fvt_settings(config, quiet)
               + apply_report_settings(settings, quiet))
    if changes:
        emit(CONFIG_MSGS["drift"].format(count=len(changes)))
        _report_changes(changes, emit, "")
    return changes


def _report_changes(changes: List[Change], emit: Emit, unchanged: str) -> None:
    for path, key, old, new in changes:
        emit(CONFIG_MSGS["flag_set"].format(path=os.path.relpath(path, os.path.dirname(
            os.path.dirname(path))), key=key, old=old, new=new))
    if not changes:
        emit(unchanged)
