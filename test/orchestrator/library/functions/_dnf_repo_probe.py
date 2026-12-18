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

"""Node-side probe for DNF's effective repositories (ER-MAIN-003, AC-014, V727).

The probe runs on a deployed node and reports every repository DNF would use, with its
effective ``enabled`` and ``gpgcheck`` values.

Supported path: the DNF Python API (DNF4, the package manager of the supported RHEL 10.x
images), which applies dnf.conf, reposdir and repository overrides exactly as DNF does.

File fallback: only when the DNF API is absent. It resolves DNF4's file rules (``[main]``
gpgcheck with built-in default False, libdnf ``reposdir`` defaults or override, repository
sections inside ``dnf.conf``). If any DNF5 override or drop-in location, or a ``dnf5`` binary,
exists the file view cannot be proven complete, and the probe reports it as incomplete so the
node is *not verified* rather than passed.
"""

from __future__ import annotations

import json
import shlex
from typing import Any, Dict, List, Optional, Tuple


EFFECTIVE_REPO_PROBE_MARKER = "OMNIA_EFFECTIVE_REPOS="

# Runs on the node with python3 (or platform-python); see the module docstring for the
# supported (DNF API) and fallback (DNF4 files, incomplete when DNF5 artefacts exist) paths.
EFFECTIVE_REPO_PROBE_SCRIPT = r"""
import configparser, glob, json, os, re, sys
ROOT = os.environ.get('OMNIA_REPO_PROBE_ROOT', '/')
TRUE = ('1', 'true', 'yes', 'on')
DEFAULT_REPOSDIR = ['/etc/yum.repos.d', '/etc/yum/repos.d', '/etc/distro.repos.d',
                    '/usr/share/dnf5/repos.d']
MARKER = 'OMNIA_EFFECTIVE_REPOS='
# DNF5 reads these in addition to (or instead of) the DNF4 files resolved below, e.g.
# 'dnf5 config-manager setopt' writes repository overrides to repos.override.d.
DNF5_ARTEFACTS = ['/etc/dnf/repos.override.d', '/usr/share/dnf5/repos.override.d',
                  '/etc/dnf/libdnf5.conf.d', '/usr/share/dnf5/libdnf.conf.d',
                  '/etc/dnf/libdnf5.conf', '/usr/bin/dnf5', '/usr/sbin/dnf5']


def emit(source, repos, findings, complete=True, unresolved=()):
    sys.stdout.write(MARKER + json.dumps({'source': source, 'repos': repos,
                                          'findings': findings, 'complete': complete,
                                          'unresolved': list(unresolved)}) + '\n')


def under_root(path):
    return os.path.join(ROOT, path.lstrip('/'))


def flag(value, default):
    return default if value is None else str(value).strip().lower() in TRUE


def from_api():
    import dnf
    base = dnf.Base()
    base.conf.read()
    base.read_all_repos()
    repos = []
    for repo in base.repos.all():
        repos.append({'id': repo.id, 'file': getattr(repo, 'repofile', '') or '',
                      'enabled': bool(repo.enabled), 'gpgcheck': bool(repo.gpgcheck),
                      'baseurl': ' '.join(list(repo.baseurl or [])),
                      'mirrorlist': repo.mirrorlist or '', 'metalink': repo.metalink or ''})
    emit('dnf-api', repos, [])


def read_ini(path, findings):
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with open(under_root(path), encoding='utf-8') as handle:
            parser.read_file(handle)
    except (OSError, UnicodeDecodeError, configparser.Error) as exc:
        findings.append('Cannot parse %s: %s' % (path, exc))
        return None
    return parser


def from_files():
    findings, repos, seen = [], [], {}
    main_conf = '/etc/dnf/dnf.conf'
    sources = []
    main = {}
    if os.path.isfile(under_root(main_conf)):
        parser = read_ini(main_conf, findings)
        if parser is not None:
            if parser.has_section('main'):
                main = dict(parser.items('main'))
            sources.append((main_conf, parser))
    default_gpgcheck = flag(main.get('gpgcheck'), False)
    if main.get('reposdir') is not None:
        reposdir = [d for d in re.split(r'[\s,]+', main['reposdir']) if d]
    else:
        reposdir = DEFAULT_REPOSDIR
    for directory in reposdir:
        for path in sorted(glob.glob(os.path.join(under_root(directory), '*.repo'))):
            display = os.path.join(directory, os.path.basename(path))
            parser = read_ini(display, findings)
            if parser is not None:
                sources.append((display, parser))
    for path, parser in sources:
        for section in parser.sections():
            if path == main_conf and section == 'main':
                continue
            items = dict(parser.items(section))
            if section in seen:
                findings.append('Duplicate repository id %r in %s and %s'
                                % (section, seen[section], path))
            else:
                seen[section] = path
            repos.append({'id': section, 'file': path,
                          'enabled': flag(items.get('enabled'), True),
                          'gpgcheck': flag(items.get('gpgcheck'), default_gpgcheck),
                          'baseurl': ' '.join(items.get('baseurl', '').split()),
                          'mirrorlist': items.get('mirrorlist', '') or '',
                          'metalink': items.get('metalink', '') or ''})
    unresolved = [path for path in DNF5_ARTEFACTS if os.path.exists(under_root(path))]
    emit('files', repos, findings, complete=not unresolved, unresolved=unresolved)


try:
    if os.environ.get('OMNIA_REPO_PROBE_FORCE_FILES') == '1':
        raise ImportError('file resolution forced')
    import dnf  # noqa: F401  pylint: disable=unused-import
except ImportError:
    from_files()
else:
    from_api()
"""

EFFECTIVE_REPO_PROBE_COMMAND = (
    "for py in python3 /usr/libexec/platform-python; do "
    "command -v \"$py\" >/dev/null 2>&1 && exec \"$py\" -c "
    + shlex.quote(EFFECTIVE_REPO_PROBE_SCRIPT)
    + "; done; echo 'python3 is not available on the node' >&2; exit 127"
)


def _payload_error(payload: Any) -> Optional[str]:
    """Return why a probe payload cannot be trusted, or None when it is complete."""
    if not isinstance(payload, dict) or not isinstance(payload.get("repos"), list):
        return "Effective DNF repository probe returned an unexpected structure"
    if payload.get("source") not in ("dnf-api", "files"):
        return "Effective DNF repository probe reported an unknown source: not verified"
    if payload.get("complete") is not True:
        unresolved = ", ".join(str(p) for p in payload.get("unresolved") or []) or "unknown"
        return ("Effective DNF configuration cannot be resolved completely without the DNF "
                f"API (DNF5 artefacts present: {unresolved}): not verified")
    return None


def parse_effective_repo_probe(stdout: str) -> Tuple[Optional[List[Dict[str, Any]]], List[str]]:
    """Parse the effective repository probe output.

    Returns:
        Tuple of (repos or None when the output is unusable, findings). When repos is None the
        findings explain why the node is not verified.
    """
    payload_line = next(
        (line for line in str(stdout or "").splitlines()
         if line.startswith(EFFECTIVE_REPO_PROBE_MARKER)),
        "",
    )
    if not payload_line:
        return None, ["Effective DNF repository probe returned no result"]
    try:
        payload = json.loads(payload_line[len(EFFECTIVE_REPO_PROBE_MARKER):])
    except json.JSONDecodeError:
        return None, ["Effective DNF repository probe returned invalid JSON"]
    error = _payload_error(payload)
    if error:
        return None, [error]

    repos: List[Dict[str, Any]] = []
    for entry in payload["repos"]:
        if not isinstance(entry, dict) or not str(entry.get("id") or "").strip():
            return None, ["Effective DNF repository probe returned a malformed repository"]
        repos.append({
            "id": str(entry["id"]).strip(),
            "name": str(entry.get("name") or entry["id"]),
            "file": str(entry.get("file") or ""),
            "baseurl": str(entry.get("baseurl") or ""),
            "mirrorlist": str(entry.get("mirrorlist") or ""),
            "metalink": str(entry.get("metalink") or ""),
            "enabled": entry.get("enabled") is True,
            "gpgcheck": entry.get("gpgcheck") is True,
        })
    findings = [str(f) for f in payload.get("findings") or []]
    return repos, findings
