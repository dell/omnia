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
# pylint: disable=too-many-branches,too-many-locals
"""
Catalog validation: JSON schema validation and business rule checks.
"""

import json
import logging
import re

logger = logging.getLogger(__name__)

VALID_PACKAGE_TYPES = {'rpm', 'tarball', 'image', 'rpm_repo', 'git', 'manifest', 'pip_module'}
IMAGE_DIGEST_RE = re.compile(r'^sha256:[a-f0-9]{64}$')


def _validate_schema(catalog, schema):
    """
    Validate catalog against JSON schema.

    Returns:
        list: List of issue dicts {'severity': 'error', 'message': ...}
    """
    issues = []
    try:
        import jsonschema
        jsonschema.validate(instance=catalog, schema=schema)
    except ImportError:
        issues.append({
            'severity': 'error',
            'message': 'Schema validation requires the jsonschema library; '
                       'install it in the Python environment running this command and retry'
        })
    except jsonschema.ValidationError as e:
        issues.append({
            'severity': 'error',
            'message': f"Schema validation failed: {e.message}"
        })
    except jsonschema.SchemaError as e:
        issues.append({
            'severity': 'error',
            'message': f"Invalid schema: {e.message}"
        })
    return issues


def _validate_referential_integrity(catalog):
    """
    Check referential integrity between layers, groups, and packages.

    Returns:
        list: List of issue dicts.
    """
    issues = []
    cat = catalog.get('catalog', {})
    functional_layers = cat.get('functionallayer', [])
    groups = cat.get('groups', {})
    packages = cat.get('packages', {})

    # Check functional layer references
    for layer in functional_layers:
        layer_name = layer.get('name', '<unnamed>')
        for ref in layer.get('components', []):
            if ref not in groups:
                issues.append({
                    'severity': 'error',
                    'message': f"FunctionalLayer '{layer_name}' references missing group '{ref}'"
                })

    # Check group references
    for group_key, group in groups.items():
        for ref in group.get('components', []):
            if ref not in packages:
                issues.append({
                    'severity': 'error',
                    'message': f"Group '{group_key}' references missing package '{ref}'"
                })

    return issues


def _validate_business_rules(catalog):
    """
    Check business rules for functional layers, packages, and groups.

    Returns:
        list: List of issue dicts.
    """
    issues = []
    cat = catalog.get('catalog', {})
    functional_layers = cat.get('functionallayer', [])
    groups = cat.get('groups', {})
    packages = cat.get('packages', {})
    
    # Check functional layers are not empty
    if not functional_layers:
        issues.append({
            'severity': 'error',
            'message': 'Catalog must have at least one functional layer'
        })
    
    # Check each functional layer
    for layer in functional_layers:
        layer_name = layer.get('name', '<unnamed>')
        components = layer.get('components', [])
        
        # Check components are not empty
        if not components:
            issues.append({
                'severity': 'error',
                'message': f"Functional layer '{layer_name}' has no components"
            })
        
        # Check for exactly one baseos group in components
        baseos_count = 0
        for comp_ref in components:
            comp_group = groups.get(comp_ref, {})
            if comp_group.get('type') == 'baseos':
                baseos_count += 1
        
        if baseos_count == 0:
            issues.append({
                'severity': 'error',
                'message': f"Functional layer '{layer_name}' must have exactly one baseos group (found 0)"
            })
        elif baseos_count > 1:
            issues.append({
                'severity': 'error',
                'message': f"Functional layer '{layer_name}' must have exactly one baseos group (found {baseos_count})"
            })

    # Check for duplicate entries in group components
    for group_key, group in groups.items():
        components = group.get('components', [])
        seen = set()
        for comp in components:
            if comp in seen:
                issues.append({
                    'severity': 'error',
                    'message': f"Group '{group_key}' has duplicate component '{comp}'"
                })
            seen.add(comp)

    # Check baseos groups have os and os_version
    for group_key, group in groups.items():
        if group.get('type') == 'baseos':
            if not group.get('os'):
                issues.append({
                    'severity': 'error',
                    'message': f"baseos group '{group_key}' missing 'os' field"
                })
            if not group.get('os_version'):
                issues.append({
                    'severity': 'error',
                    'message': f"baseos group '{group_key}' missing 'os_version' field"
                })

    # Check packages
    for pkg_key, pkg in packages.items():
        pkg_type = pkg.get('packagetype', '')
        sources = pkg.get('sources', [])

        # Every package must have at least one source
        if not sources:
            issues.append({
                'severity': 'error',
                'message': f"Package '{pkg_key}' has no sources"
            })

        # Package type must be valid
        if pkg_type not in VALID_PACKAGE_TYPES:
            issues.append({
                'severity': 'error',
                'message': f"Package '{pkg_key}' has invalid packagetype '{pkg_type}'"
            })

        # Type-specific checks
        if pkg_type in ('rpm', 'rpm_repo'):
            for src in sources:
                if not src.get('reponame'):
                    issues.append({
                        'severity': 'error',
                        'message': f"Package '{pkg_key}' ({pkg_type}) source missing 'reponame'"
                    })

        if pkg_type == 'tarball':
            for src in sources:
                if not src.get('url'):
                    issues.append({
                        'severity': 'error',
                        'message': f"Package '{pkg_key}' (tarball) source missing 'url'"
                    })

        if pkg_type == 'image':
            if not pkg.get('tag'):
                issues.append({
                    'severity': 'error',
                    'message': f"Package '{pkg_key}' (image) missing 'tag'"
                })
            digest = pkg.get('digest')
            if digest is None:
                issues.append({
                    'severity': 'warning',
                    'message': f"Package '{pkg_key}' (image) is not pinned by 'digest'"
                })
            elif not IMAGE_DIGEST_RE.fullmatch(str(digest)):
                issues.append({
                    'severity': 'error',
                    'message': f"Package '{pkg_key}' (image) has an invalid 'digest'; "
                               f"expected sha256:<64 lowercase hex characters>"
                })
            for src in sources:
                if not src.get('registry'):
                    issues.append({
                        'severity': 'error',
                        'message': f"Package '{pkg_key}' (image) source missing 'registry'"
                    })

        if pkg_type == 'git':
            for src in sources:
                if not src.get('url'):
                    issues.append({
                        'severity': 'error',
                        'message': f"Package '{pkg_key}' (git) source missing 'url'"
                    })

        if pkg_type == 'manifest':
            for src in sources:
                if not src.get('url'):
                    issues.append({
                        'severity': 'error',
                        'message': f"Package '{pkg_key}' (manifest) source missing 'url'"
                    })

    # Check for orphan packages (in packages{} but unreferenced by any group)
    all_referenced = set()
    for group in groups.values():
        all_referenced.update(group.get('components', []))
    for pkg_key in packages:
        if pkg_key not in all_referenced:
            issues.append({
                'severity': 'warning',
                'message': f"Orphan package '{pkg_key}' not referenced by any group"
            })

    # Check for orphan groups (in groups{} but unreferenced by any functional layer)
    fl_referenced = set()
    for layer in functional_layers:
        fl_referenced.update(layer.get('components', []))
    for group_key in groups:
        if group_key not in fl_referenced:
            issues.append({
                'severity': 'warning',
                'message': f"Orphan group '{group_key}' not referenced by any functional layer"
            })

    return issues


def validate_catalog(catalog, schema_path=None):
    """
    Validate a catalog with all validation layers.

    Args:
        catalog: Catalog dict (with 'catalog' root key).
        schema_path: Optional path to JSON schema file. When supplied, failure
            to read the schema or load jsonschema is a validation error.

    Returns:
        list: List of issue dicts {'severity': 'error'|'warning', 'message': ...}
    """
    issues = []

    # Layer 1: Schema validation
    if schema_path:
        try:
            with open(schema_path, 'r', encoding='utf-8') as fh:
                schema = json.load(fh)
            issues.extend(_validate_schema(catalog, schema))
        except FileNotFoundError:
            issues.append({
                'severity': 'error',
                'message': f"Schema file not found: {schema_path}"
            })
        except OSError:
            issues.append({
                'severity': 'error',
                'message': f"Schema file could not be read: {schema_path}"
            })
        except json.JSONDecodeError as e:
            issues.append({
                'severity': 'error',
                'message': f"Invalid schema JSON: {e}"
            })

    # Layer 2: Referential integrity
    issues.extend(_validate_referential_integrity(catalog))

    # Layer 3: Business rules
    issues.extend(_validate_business_rules(catalog))

    return issues


def format_issues(issues):
    """Format issues for display."""
    lines = []
    errors = [i for i in issues if i['severity'] == 'error']
    warnings = [i for i in issues if i['severity'] == 'warning']

    for issue in errors:
        lines.append(f"[ERROR] {issue['message']}")
    for issue in warnings:
        lines.append(f"[WARNING] {issue['message']}")

    lines.append(f"\nSummary: {len(errors)} error(s), {len(warnings)} warning(s)")
    return '\n'.join(lines)
