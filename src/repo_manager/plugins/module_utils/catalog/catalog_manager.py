#!/usr/bin/env python3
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
"""
Catalog Manager CLI - Entry point for catalog operations.

Usage:
    catalog_manager.py generate --input <file> --output <file> [options]
    catalog_manager.py add --input <file> --catalog <file> [--output <file>] [options]
    catalog_manager.py delete --input <file> --catalog <file> [--output <file>]
    catalog_manager.py validate --catalog <file> [--schema <file>]
"""

import argparse
import json
import logging
import os
import sys

# Add parent directory to path for module imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# pylint: disable=wrong-import-position
from catalog.parser import parse_input_file, parse_delete_file
from catalog.catalog_io import (
    read_catalog, write_catalog, new_catalog as create_new_catalog, catalog_exists,
    CatalogPathError, LegacyCatalogError, find_path_collisions,
)
from catalog.mutator import upsert_packages, delete_packages
from catalog.validator import validate_catalog, format_issues
from catalog.transformer import detect_schema_version, transform, write_keymap
from catalog.optimizer import optimize
from catalog.differ import diff_catalogs, serialize_ops, CatalogFormatError, ReversibilityError
from catalog.report_renderer import (
    summarize, collect_warnings, render_changelog_text, render_html, detect_os_version_cutover,
)
from repo_manager.security_utils import redact_url_credentials

LOG_FILE_MODE = 0o640


class _UrlCredentialRedactionFilter(logging.Filter):  # pylint: disable=too-few-public-methods
    """Remove URL user information before a record is written to the log file."""

    def filter(self, record):
        record.msg = redact_url_credentials(record.getMessage())
        record.args = ()
        return True


_CATALOG_FAILURE_MESSAGES = {
    "catalog_read": "Failed to read catalog.",
    "catalog_legacy": ("Catalog uses the legacy Schema 1.0 format ('Catalog' root key). "
                       "Run 'catalog_manager.py transform' to convert it first."),
    "delete_parse": "Failed to parse delete file.",
    "input_json_parse": "Failed to parse input JSON.",
    "input_parse": "Failed to parse input file.",
    "optimize_schema": "Failed to detect catalog schema version for optimization.",
    "transform_schema": "Failed to detect input catalog schema version.",
}


def _log_catalog_failure(logger, operation):
    """Log a stable failure message without formatting exception-controlled data."""
    logger.error(_CATALOG_FAILURE_MESSAGES[operation])


def _catalog_read_failure(exc):
    """Return the failure-message key for a read_catalog exception."""
    return "catalog_legacy" if isinstance(exc, LegacyCatalogError) else "catalog_read"


def setup_logging(log_dir=None, log_file='catalog_manager.log'):
    """Setup logging configuration."""
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter('%(message)s'))
    logger.addHandler(console)

    # File handler if log_dir provided
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, log_file)
        file_handler = logging.FileHandler(log_path)
        try:
            os.chmod(log_path, LOG_FILE_MODE)
        except OSError:
            pass
        file_handler.setLevel(logging.DEBUG)
        file_handler.addFilter(_UrlCredentialRedactionFilter())
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s'
        ))
        logger.addHandler(file_handler)
        logging.info("Log file: %s", log_path)

    return logger


def cmd_generate(args):
    """Generate a new catalog from input file."""
    logger = logging.getLogger(__name__)

    if catalog_exists(args.output) and not args.force:
        logger.error("Output file '%s' already exists. Use --force to overwrite.", args.output)
        return 1

    try:
        parsed = parse_input_file(
            args.input,
            default_arch=args.default_arch,
            default_os=args.default_os,
            default_os_version=args.default_os_version
        )
    except (FileNotFoundError, ValueError):
        _log_catalog_failure(logger, "input_parse")
        return 1

    catalog = create_new_catalog(
        args.name,
        parsed['groups'],
        parsed['packages'],
        functional_layers=parsed.get('functional_layers', [])
    )
    write_catalog(catalog, args.output)

    # Optional validation
    if args.validate and args.schema:
        issues = validate_catalog(catalog, args.schema)
        if issues:
            print(format_issues(issues))
            errors = [i for i in issues if i['severity'] == 'error']
            if errors:
                logger.warning("Catalog generated with validation errors")

    fl_count = len(parsed.get('functional_layers', []))
    group_count = len(parsed['groups'])
    pkg_count = len(parsed['packages'])
    print(f"Catalog generated: {fl_count} functional layers, {group_count} groups, "
          f"{pkg_count} packages -> {args.output}")
    return 0


def cmd_add(args):
    """Add packages to existing catalog."""
    logger = logging.getLogger(__name__)

    try:
        catalog = read_catalog(args.catalog)
    except (FileNotFoundError, ValueError) as exc:
        _log_catalog_failure(logger, _catalog_read_failure(exc))
        return 1

    try:
        parsed = parse_input_file(
            args.input,
            default_arch=args.default_arch,
            default_os=args.default_os,
            default_os_version=args.default_os_version
        )
    except (FileNotFoundError, ValueError):
        _log_catalog_failure(logger, "input_parse")
        return 1

    summary = upsert_packages(catalog, parsed)
    output_file = args.output or args.catalog

    # Validate before writing -- an edit that fails schema validation must
    # never be written to disk (only reported), not written-then-reported.
    if args.validate and args.schema:
        issues = validate_catalog(catalog, args.schema)
        errors = [i for i in issues if i['severity'] == 'error']
        if errors:
            print(format_issues(issues))
            logger.error("Add rejected: catalog would fail schema validation. "
                         "File left unmodified.")
            return 1
        if issues:
            print(format_issues(issues))

    try:
        write_catalog(catalog, output_file, allowed_root=args.catalog_root)
    except CatalogPathError as exc:
        logger.error("Add rejected: %s", exc)
        return 1
    print(f"Added: {summary['added']}, Updated: {summary['updated']}, "
          f"Groups created: {summary['groups_created']} -> {output_file}")
    return 0


def cmd_delete(args):
    """Delete packages from catalog."""
    logger = logging.getLogger(__name__)

    try:
        catalog = read_catalog(args.catalog)
    except (FileNotFoundError, ValueError) as exc:
        _log_catalog_failure(logger, _catalog_read_failure(exc))
        return 1

    try:
        parsed_delete = parse_delete_file(args.input)
    except (FileNotFoundError, ValueError):
        _log_catalog_failure(logger, "delete_parse")
        return 1

    summary = delete_packages(catalog, parsed_delete)
    output_file = args.output or args.catalog

    # Validate before writing -- an edit that fails schema validation must
    # never be written to disk (only reported), not written-then-reported.
    if args.validate and args.schema:
        issues = validate_catalog(catalog, args.schema)
        errors = [i for i in issues if i['severity'] == 'error']
        if errors:
            print(format_issues(issues))
            logger.error("Delete rejected: catalog would fail schema validation. "
                         "File left unmodified.")
            return 1
        if issues:
            print(format_issues(issues))

    try:
        write_catalog(catalog, output_file, allowed_root=args.catalog_root)
    except CatalogPathError as exc:
        logger.error("Delete rejected: %s", exc)
        return 1
    print(f"Deleted: {summary['deleted']}, Groups removed: {summary['groups_removed']}, "
          f"Skipped: {summary['skipped']} -> {output_file}")
    return 0


def cmd_validate(args):
    """Validate a catalog."""
    logger = logging.getLogger(__name__)

    try:
        catalog = read_catalog(args.catalog)
    except (FileNotFoundError, ValueError) as exc:
        _log_catalog_failure(logger, _catalog_read_failure(exc))
        return 1

    issues = validate_catalog(catalog, args.schema)
    print(format_issues(issues))

    errors = [i for i in issues if i['severity'] == 'error']
    return 1 if errors else 0


def cmd_transform(args):  # pylint: disable=too-many-locals,too-many-branches,too-many-statements
    """Transform catalog from 1.0 to 2.0 format."""
    logger = logging.getLogger(__name__)

    # Check if output file exists
    output_file = args.output
    if catalog_exists(output_file) and not args.force:
        logger.error("Output file '%s' already exists. Use --force to overwrite.",
                     output_file)
        return 1

    # Read input file
    try:
        with open(args.input, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        logger.error("Input file '%s' not found", args.input)
        return 1
    except json.JSONDecodeError:
        _log_catalog_failure(logger, "input_json_parse")
        return 1

    # Detect schema version
    try:
        version = detect_schema_version(data)
    except ValueError:
        _log_catalog_failure(logger, "transform_schema")
        return 1

    if version == '2.0':
        logger.warning("Input catalog is already Schema 2.0 - no transformation needed")
        return 0

    # Transform
    print("═══ Catalog Transform: 1.0 → 2.0 ═══")
    print(f"Input:   {args.input}  (Schema {version} detected)")
    print(f"Output:  {output_file}")

    old_catalog = data['Catalog']
    catalog_data, key_map, warnings = transform(old_catalog)

    # Write output
    write_catalog(catalog_data, output_file)

    # Write keymap
    keymap_path = output_file + ".keymap.json"
    total_groups = len(catalog_data['catalog']['groups'])
    total_layers = len(catalog_data['catalog']['functionallayer'])
    write_keymap(key_map, args.input, output_file, keymap_path,
                 total_groups, total_layers)
    print(f"Keymap:  {keymap_path}")

    # Print package transformation report
    print("\n── Package Transformation ──")
    total_packages = len(catalog_data['catalog']['packages'])
    print(f"  Total packages: {total_packages}")

    # Count by type
    type_counters = {}
    for pkg in catalog_data['catalog']['packages'].values():
        ptype = pkg['packagetype']
        type_counters[ptype] = type_counters.get(ptype, 0) + 1

    for ptype in sorted(type_counters.keys()):
        print(f"  {ptype:12s}: {type_counters[ptype]}")

    # Print group creation report
    print("\n── Group Creation ──")
    baseos_groups = [k for k, v in catalog_data['catalog']['groups'].items()
                     if v['type'] == 'baseos']
    other_groups = [k for k, v in catalog_data['catalog']['groups'].items()
                    if v['type'] != 'baseos']
    print(f"  BaseOS groups:          {len(baseos_groups)} "
          f"({', '.join(baseos_groups)})")
    print(f"  FunctionalLayer groups: {len(other_groups)}")

    # Print functional layer rewiring
    print("\n── FunctionalLayer Rewiring ──")
    print(f"  Layers rewired: {total_layers}")
    if baseos_groups:
        print(f"  Each layer includes: {', '.join(baseos_groups)} + "
              "layer-specific group")

    # Print warnings
    print("\n── Warnings ──")
    if warnings:
        print(f"  {len(warnings)} warning(s)")
        for w in warnings[:10]:  # Limit to first 10
            print(f"  - {w}")
        if len(warnings) > 10:
            print(f"  ... and {len(warnings) - 10} more (see log)")
    else:
        print("  No warnings")

    # Auto-validate if schema provided
    print("\n── Post-Transform Validation ──")
    if args.schema:
        issues = validate_catalog(catalog_data, args.schema)
        errors = [i for i in issues if i['severity'] == 'error']
        if errors:
            print(f"  ⚠ Validation found {len(errors)} error(s) - review recommended")
            for issue in errors[:5]:
                print(f"    - {issue['message']}")
            if len(errors) > 5:
                print(f"    ... and {len(errors) - 5} more")
        else:
            print("  ✔ Validation passed")
    else:
        print("  (skipped - no schema provided)")

    print("\n✔ Transform complete")
    return 0


def cmd_optimize(args):  # pylint: disable=too-many-statements
    """Optimize catalog by extracting common packages."""
    logger = logging.getLogger(__name__)

    # Read catalog
    try:
        catalog = read_catalog(args.catalog)
    except (FileNotFoundError, ValueError) as exc:
        _log_catalog_failure(logger, _catalog_read_failure(exc))
        return 1

    # Verify 2.0 format
    try:
        version = detect_schema_version(catalog)
        if version != '2.0':
            logger.error("Optimize requires a Schema 2.0 catalog (found %s)", version)
            return 1
    except ValueError:
        _log_catalog_failure(logger, "optimize_schema")
        return 1

    print("═══ Catalog Optimize ═══")
    print(f"Input:   {args.catalog}")
    print(f"Output:  {args.output}")
    print(f"Threshold: {args.threshold} common packages\n")

    # Optimize
    optimized_catalog, summary = optimize(catalog, args.threshold)

    # Check if any changes were made
    if summary.get('message') and 'nothing to optimize' in summary['message'].lower():
        print(summary['message'])
        # Write unchanged catalog to output
        if args.output != args.catalog:
            write_catalog(catalog, args.output)
        return 0

    msg = summary.get('message', '')
    if msg and ('already exists' in msg or 'already covers' in msg):
        print(summary['message'])
        # Write unchanged catalog to output
        if args.output != args.catalog:
            write_catalog(catalog, args.output)
        return 0

    # Write optimized catalog
    write_catalog(optimized_catalog, args.output)

    # Print detailed report
    print("── Optimization Summary ──")
    print(f"  Iterations: {summary['iterations']}")
    print(f"  Shared groups created: {len(summary['shared_groups_created'])}")
    for sg in summary['shared_groups_created']:
        print(f"    - {sg}")

    print("\n── Common Packages ──")
    print(f"  Total unique common packages extracted: "
          f"{summary['total_common_packages']}")

    print("\n── Group Refactoring ──")
    print(f"  Groups refactored: {summary['groups_refactored']}")
    if summary['groups_removed']:
        removed_groups = ', '.join(summary['groups_removed'])
        print(f"  Groups removed (empty): {len(summary['groups_removed'])} "
              f"({removed_groups})")

    print("\n── Duplication Reduction ──")
    print(f"  Component references before: {summary['before_refs']}")
    print(f"  Component references after:  {summary['after_refs']}")
    print(f"  Reduction: {summary['reduction_pct']}%")

    print("\n✔ Optimization complete")
    return 0


def cmd_diff(args):  # pylint: disable=too-many-locals
    """Diff two catalogs: emit forward/reverse machine-readable diffs plus a
    human-readable changelog (text and, when jinja2 is available, HTML).
    """
    logger = logging.getLogger(__name__)

    collisions = find_path_collisions({
        "current catalog": args.current,
        "future catalog": args.future,
        "forward diff output": args.output_forward,
        "reverse diff output": args.output_reverse,
        "changelog output": args.output_changelog,
        "HTML output": args.output_html,
    })
    if collisions:
        for label_a, label_b, path in collisions:
            logger.error("Diff rejected: '%s' and '%s' resolve to the same path (%s). "
                         "An output cannot overwrite an input or another output.",
                         label_a, label_b, path)
        return 1

    try:
        current_catalog = read_catalog(args.current)
        future_catalog = read_catalog(args.future)
    except (FileNotFoundError, ValueError) as exc:
        _log_catalog_failure(logger, _catalog_read_failure(exc))
        return 1

    if args.schema:
        for label, catalog in (("current", current_catalog), ("future", future_catalog)):
            issues = validate_catalog(catalog, args.schema)
            errors = [i for i in issues if i['severity'] == 'error']
            if errors:
                print(f"Diff rejected: '{label}' catalog fails schema validation.")
                print(format_issues(issues))
                return 1

    try:
        result = diff_catalogs(current_catalog, future_catalog)
    except CatalogFormatError as exc:
        logger.error("%s", exc)
        return 1
    except ReversibilityError as exc:
        logger.error("Reversibility check failed: %s", exc)
        return 1

    with open(args.output_forward, 'w', encoding='utf-8') as fh:
        json.dump(serialize_ops(result['forward_diff']), fh, indent=2)
    with open(args.output_reverse, 'w', encoding='utf-8') as fh:
        json.dump(serialize_ops(result['reverse_diff']), fh, indent=2)

    summary = summarize(current_catalog['catalog'], future_catalog['catalog'],
                         result['forward_diff'])
    cutover = detect_os_version_cutover(current_catalog['catalog'], future_catalog['catalog'])
    warnings = collect_warnings(current_catalog['catalog'], future_catalog['catalog'],
                                 result['forward_diff'])
    if not args.schema:
        # --allow-schemaless was required to get here without --schema (see
        # main()'s argument validation) -- disclose the degradation in the
        # artifact itself, not just on stdout, so a reader of the changelog
        # later can't mistake this for a schema-validated semantic diff.
        warnings.insert(0, {
            "constraint_id": "SCHEMA-DEGRADED",
            "severity": "warning",
            "message": (
                "No catalog schema was supplied (--allow-schemaless). This diff could not "
                "distinguish set-like arrays from ordered arrays and did not validate any "
                "semantic catalog field -- treat it as a text-only comparison, not a "
                "schema-validated semantic diff."
            ),
        })
        logger.warning("Degraded mode: diffing without a schema (--allow-schemaless). "
                       "Set-like vs ordered arrays could not be distinguished and no "
                       "semantic catalog-field validation was performed.")
    current_name = current_catalog['catalog'].get('name', args.current)
    future_name = future_catalog['catalog'].get('name', args.future)

    changelog_text = render_changelog_text(current_name, future_name,
                                            result['schema_version'], summary, warnings, cutover)
    if args.output_changelog:
        with open(args.output_changelog, 'w', encoding='utf-8') as fh:
            fh.write(changelog_text)
    else:
        print(changelog_text)

    if args.output_html:
        html = render_html(current_name, future_name, result['schema_version'],
                            summary, warnings, cutover)
        if html is None:
            logger.warning("HTML report requested but jinja2 is not installed -- skipped")
        else:
            with open(args.output_html, 'w', encoding='utf-8') as fh:
                fh.write(html)

    blocking = [w for w in warnings if w['severity'] == 'blocking']
    print(f"\nDiff complete: {len(result['forward_diff'])} forward op(s), "
          f"{len(warnings)} warning(s) ({len(blocking)} blocking) -> "
          f"{args.output_forward}, {args.output_reverse}")
    return 0


def main():
    """Main entry point."""
    # Get CATALOG_FILE_PATH environment variable as default
    catalog_file_path = os.environ.get('CATALOG_FILE_PATH', '')
    
    parser = argparse.ArgumentParser(
        description='Catalog Manager - Generate, modify, and validate service catalogs',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--log-dir', help='Directory for log files')

    subparsers = parser.add_subparsers(dest='command', required=True)

    # Generate command
    gen_parser = subparsers.add_parser('generate',
                                       help='Generate new catalog from input file')
    gen_parser.add_argument('--input', '-i', help='Input file path')
    gen_parser.add_argument('--output', '-o', default=catalog_file_path,
                            help=f'Output catalog file path '
                                 f'(default: $CATALOG_FILE_PATH={catalog_file_path})')
    gen_parser.add_argument('--name', '-n', default='default', help='Catalog name')
    gen_parser.add_argument('--force', '-f', action='store_true',
                            help='Overwrite existing file')
    gen_parser.add_argument('--default-arch', default='x86_64',
                            help='Default architecture')
    gen_parser.add_argument('--default-os', default='rhel', help='Default OS')
    gen_parser.add_argument('--default-os-version', default='10.0',
                            help='Default OS version')
    gen_parser.add_argument('--schema', help='Schema file for validation')
    gen_parser.add_argument('--validate', action='store_true', default=True,
                            help='Validate after generation')
    gen_parser.set_defaults(func=cmd_generate)

    # Add command
    add_parser = subparsers.add_parser('add',
                                       help='Add packages to existing catalog')
    add_parser.add_argument('--input', '-i', help='Input file with packages to add')
    add_parser.add_argument('--catalog', '-c', default=catalog_file_path,
                            help=f'Existing catalog file '
                                 f'(default: $CATALOG_FILE_PATH={catalog_file_path})')
    add_parser.add_argument('--output', '-o',
                            help='Output file (default: overwrite catalog)')
    add_parser.add_argument('--default-arch', default='x86_64',
                            help='Default architecture')
    add_parser.add_argument('--default-os', default='rhel', help='Default OS')
    add_parser.add_argument('--default-os-version', default='10.0',
                            help='Default OS version')
    add_parser.add_argument('--schema', help='Schema file for validation')
    add_parser.add_argument('--validate', action='store_true', default=True,
                            help='Validate after add')
    add_parser.add_argument('--catalog-root',
                            help='Catalog repository root the resolved --output/--catalog '
                                 'path must stay inside; the write is rejected (nothing '
                                 'written) if it resolves outside this root, including via '
                                 'a symlink. Omit to skip this check (e.g. one-off tooling).')
    add_parser.set_defaults(func=cmd_add)

    # Delete command
    del_parser = subparsers.add_parser('delete',
                                       help='Delete packages from catalog')
    del_parser.add_argument('--input', '-i',
                            help='Input file with packages to delete')
    del_parser.add_argument('--catalog', '-c', default=catalog_file_path,
                            help=f'Existing catalog file '
                                 f'(default: $CATALOG_FILE_PATH={catalog_file_path})')
    del_parser.add_argument('--output', '-o',
                            help='Output file (default: overwrite catalog)')
    del_parser.add_argument('--schema', help='Schema file for validation')
    del_parser.add_argument('--validate', action='store_true', default=True,
                            help='Validate after delete')
    del_parser.add_argument('--catalog-root',
                            help='Catalog repository root the resolved --output/--catalog '
                                 'path must stay inside; the write is rejected (nothing '
                                 'written) if it resolves outside this root, including via '
                                 'a symlink. Omit to skip this check (e.g. one-off tooling).')
    del_parser.set_defaults(func=cmd_delete)

    # Validate command
    val_parser = subparsers.add_parser('validate', help='Validate a catalog')
    val_parser.add_argument('--catalog', '-c', default=catalog_file_path,
                            help=f'Catalog file to validate '
                                 f'(default: $CATALOG_FILE_PATH={catalog_file_path})')
    val_parser.add_argument('--schema', '-s', help='JSON schema file')
    val_parser.set_defaults(func=cmd_validate)

    # Transform command
    trans_parser = subparsers.add_parser('transform',
                                         help='Transform catalog from 1.0 to 2.0 format')
    trans_parser.add_argument('--input', '-i', required=True,
                              help='Input 1.0 catalog file')
    trans_parser.add_argument('--output', '-o', required=True,
                              help='Output 2.0 catalog file')
    trans_parser.add_argument('--schema', '-s',
                              help='Schema file for post-transform validation')
    trans_parser.add_argument('--force', '-f', action='store_true',
                              help='Overwrite existing output file')
    trans_parser.set_defaults(func=cmd_transform)

    # Optimize command
    opt_parser = subparsers.add_parser('optimize',
                                       help='Optimize catalog by extracting common packages')
    opt_parser.add_argument('--catalog', '-c', required=True,
                            help='Input 2.0 catalog file')
    opt_parser.add_argument('--output', '-o', required=True,
                            help='Output optimized catalog file')
    opt_parser.add_argument('--threshold', '-t', type=int, default=10,
                            help='Minimum number of common packages to extract '
                                 '(default: 10)')
    opt_parser.set_defaults(func=cmd_optimize)

    # Diff command
    diff_parser = subparsers.add_parser(
        'diff', help='Diff two catalogs (reversible machine-readable diff + changelog)')
    diff_parser.add_argument('--current', required=True, help='Current catalog file')
    diff_parser.add_argument('--future', required=True, help='Future catalog file')
    diff_parser.add_argument('--schema', '-s',
                             help='Schema file for semantic comparison; rejects the diff if '
                                  'either catalog fails. Required unless --allow-schemaless '
                                  'is passed.')
    diff_parser.add_argument('--allow-schemaless', action='store_true',
                             help='Explicitly permit a schema-less diff. Without a schema, '
                                  'the diff cannot distinguish set-like arrays from ordered '
                                  'arrays or validate semantic catalog fields; the resulting '
                                  'changelog is a disclosed, degraded text-only comparison, '
                                  'not a schema-validated semantic diff. Without this flag, '
                                  '--schema is required.')
    diff_parser.add_argument('--output-forward', required=True,
                             help='Output file for the forward diff (current -> future)')
    diff_parser.add_argument('--output-reverse', required=True,
                             help='Output file for the reverse diff (future -> current)')
    diff_parser.add_argument('--output-changelog',
                             help='Output file for the plain-English changelog '
                                  '(default: stdout)')
    diff_parser.add_argument('--output-html',
                             help='Output file for the rich HTML changelog report '
                                  '(requires jinja2)')
    diff_parser.set_defaults(func=cmd_diff)

    args = parser.parse_args()

    # Validate required arguments
    if args.command == 'generate':
        if not args.input:
            parser.error("generate: --input is required")
        if not args.output:
            parser.error("generate: --output is required "
                         "(set CATALOG_FILE_PATH or use -o)")
    elif args.command in ('add', 'delete'):
        if not args.input:
            parser.error(f"{args.command}: --input is required")
        if not args.catalog:
            parser.error(f"{args.command}: --catalog is required "
                         "(set CATALOG_FILE_PATH or use -c)")
    elif args.command == 'validate':
        if not args.catalog:
            parser.error("validate: --catalog is required "
                         "(set CATALOG_FILE_PATH or use -c)")
    elif args.command == 'diff':
        if not args.schema and not args.allow_schemaless:
            parser.error("diff: --schema is required for a schema-validated semantic diff; "
                         "pass --allow-schemaless to explicitly accept a degraded, "
                         "text-only comparison instead")

    setup_logging(args.log_dir)

    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
