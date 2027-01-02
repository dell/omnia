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

#!/usr/bin/python

"""
Input Validation Module for Ansible.

This module validates input configuration files using:
- L1 Validation: JSON Schema validation
- L2 Validation: Business logic validation

Usage:
    validate_input:
        omnia_base_dir: /path/to/omnia
        project_name: input
        tag_names: [local_repo]
        module_utils_path: /path/to/module_utils
"""

import logging
import os
import re
import csv

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.repo_manager.path_resolver import is_path_within
from ansible.module_utils.repo_manager.standard_logger import (
    SecureFileHandler,
    secure_log_file,
)

DOCUMENTATION = r"""
---
module: validate_input
short_description: Validate input configuration files
description:
  - This module validates input configuration files against schemas.
  - It performs comprehensive validation of repo_manager configuration.
version_added: "1.0.0"
options:
    omnia_base_dir:
      description: Omnia data directory
      required: true
      type: str
    project_name:
      description: Project input directory name
      required: true
      type: str
    tag_names:
      description: Operation tags selecting input contracts
      required: true
      type: list
      elements: str
    subscription_enabled:
      description: Shared repository subscription decision
      required: false
      type: bool
    subscription_repository_ids:
      description: Repo IDs discovered by the shared RHSM inventory check
      required: false
      type: list
      elements: str
    catalog_execution_contexts:
      description: Ordered catalog contexts resolved by Repo Manager setup
      required: false
      type: list
      elements: dict

author:
  - Dell Technologies (@dell)
"""

EXAMPLES = r"""
- name: Validate repo_manager configuration
  validate_input:
    config_path: "{{ omnia_base }}/input/repo_manager_config.yml"
    strict: true
  register: validation_result
"""

RETURN = r"""
valid:
  description: Whether configuration is valid
  type: bool
  returned: always
errors:
  description: List of validation errors
  type: list
  returned: on_error
warnings:
  description: List of validation warnings
  type: list
  returned: always
"""




def validate_csv_structure(csv_file_path, logger=None, allowed_dir=None):
    """
    Validate CSV structure for PXE mapping files.

    Args:
        csv_file_path (str): Path to the CSV file to validate
        logger: Logger instance for logging
        allowed_dir (str, optional): If provided, the CSV file must reside
            within this directory (realpath containment check).

    Returns:
        bool: True if validation passes

    Raises:
        ValueError: If CSV structure validation fails
    """
    try:
        if not os.path.exists(csv_file_path):
            error_msg = f"CSV ERROR: File not found - {csv_file_path}"
            if logger:
                logger.error(error_msg)
            raise ValueError(error_msg)

        real_csv = os.path.realpath(csv_file_path)
        if os.path.islink(csv_file_path):
            error_msg = f"CSV ERROR: Symbolic links are not allowed - {csv_file_path}"
            if logger:
                logger.error(error_msg)
            raise ValueError(error_msg)

        if allowed_dir:
            real_allowed = os.path.realpath(allowed_dir)
            if not is_path_within(real_csv, real_allowed):
                error_msg = (
                    f"CSV ERROR: Path escapes the allowed directory - {csv_file_path}"
                )
                if logger:
                    logger.error(error_msg)
                raise ValueError(error_msg)

        with open(real_csv, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            try:
                header = next(reader)
            except StopIteration as exc:
                error_msg = f"CSV ERROR: Empty file - {csv_file_path}"
                if logger:
                    logger.error(error_msg)
                raise ValueError(error_msg) from exc

            expected_columns = len(header)
            line_num = 2

            for row in reader:
                if len(row) != expected_columns:
                    error_msg = (
                        f"CSV ERROR: {csv_file_path}: Line {line_num} has {len(row)} columns, "
                        f"expected {expected_columns}. Missing values in CSV row. "
                        f"Ensure each row has the correct number of values separated by commas."
                    )
                    if logger:
                        logger.error(error_msg)
                        logger.error(f"Problem row: {','.join(row)}")
                    raise ValueError(error_msg)
                line_num += 1

        success_msg = f"CSV validation passed - {line_num - 2} rows validated"
        if logger:
            logger.info(success_msg)
        print(success_msg)
        return True

    except (ValueError, OSError, csv.Error) as e:
        if isinstance(e, ValueError) and not isinstance(e, UnicodeError):
            detail = str(e)
        else:
            detail = type(e).__name__
        error_msg = f"CSV validation error: {detail}"
        if logger:
            logger.error(error_msg)
        raise ValueError(error_msg) from e
    except Exception as e:  # pylint: disable=broad-exception-caught
        error_msg = "CSV validation error: unexpected error"
        if logger:
            logger.error(error_msg)
        raise ValueError(error_msg) from e


def is_valid_project_name(name):
    """Return True when name is a single safe path segment."""
    return bool(
        name
        and name not in (".", "..")
        and os.path.basename(name) == name
        and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,254}', name)
    )


def createlogger(project_name, log_dir, tag_name=None):
    """
    Creates a logger object for the given project name and tag name.

    Args:
        project_name (str): The name of the project.
        log_dir (str): Directory path where log file should be created.
        tag_name (str, optional): The name of the tag.

    Returns:
        logging.Logger: The logger object.
    """
    if not is_valid_project_name(project_name):
        raise ValueError("project_name is not a valid single-segment name")
    if tag_name is not None and not is_valid_project_name(tag_name):
        raise ValueError("tag_name is not a valid single-segment name")

    if tag_name:
        log_filename = f"{tag_name}_validation_omnia_{project_name}.log"
    else:
        log_filename = f"validation_omnia_{project_name}.log"

    log_file_path = os.path.realpath(os.path.join(log_dir, project_name, log_filename))
    if not is_path_within(log_file_path, os.path.realpath(log_dir)):
        raise ValueError(
            f"Log path escapes the log directory: {log_file_path}"
        )
    os.makedirs(os.path.dirname(log_file_path), exist_ok=True)
    root_logger = logging.getLogger()
    if root_logger.handlers:
        secure_log_file(log_file_path)
    else:
        file_handler = SecureFileHandler(log_file_path, mode="w")
        file_handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        root_logger.addHandler(file_handler)
    logger = logging.getLogger(tag_name if tag_name else project_name)
    logger.setLevel(logging.DEBUG)
    return logger


def main():
    """
    Main function that runs the input validation.

    This function:
    1. Initializes the logger
    2. Verifies the existence of the specified directory
    3. Retrieves the list of JSON and YAML files
    4. Runs L1 (schema) and L2 (logic) validation for each file
    """
    module_args = {
        "omnia_base_dir": {"type": "str", "required": True},
        "project_name": {"type": "str", "required": True},
        "input_project_dir": {"type": "str", "required": False},
        "tag_names": {"type": "list", "required": True},
        "module_utils_path": {"type": "str"},
        "csv_file_path": {"type": "str", "required": False},
        "subscription_enabled": {"type": "bool", "required": False},
        "subscription_repository_ids": {
            "type": "list", "elements": "str", "required": False,
            "default": [],
        },
        "catalog_execution_contexts": {
            "type": "list", "elements": "dict", "required": False,
            "default": [],
        },
    }

    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    module_utils_base = module.params["module_utils_path"]
    omnia_base_dir = module.params["omnia_base_dir"]
    project_name = module.params["project_name"]
    input_project_dir = module.params.get("input_project_dir", "")
    tag_names = module.params["tag_names"]
    csv_file_path = module.params.get("csv_file_path", "")

    # Validate project_name is a single safe path segment to prevent
    # path traversal via crafted values like "../../etc".
    if not is_valid_project_name(project_name):
        module.fail_json(
            msg="project_name is not a valid single-segment name"
        )

    # Set runtime environment before importing path-dependent module utilities.
    # REPO_MANAGER_BASE_DIR is the source checkout and must not be derived from
    # the runtime data directory.
    os.environ.setdefault("OMNIA_DATA_PATH", omnia_base_dir)
    if input_project_dir:
        os.environ.setdefault("REPO_MANAGER_INPUT_PROJECT_DIR", input_project_dir)
    # Import modules after setting environment variable
    # pylint: disable=no-name-in-module,E0401
    global config, file_utils, validation_engine, msg

    # Import from new reorganized structure
    from ansible.module_utils.input_validation.core import config
    from ansible.module_utils.input_validation.core import file_utils
    from ansible.module_utils.input_validation.core import validation_engine
    from ansible.module_utils.input_validation.messages import common_messages as msg

    schema_base_file_path = os.path.join(module_utils_base, 'input_validation', 'schema')
    if input_project_dir:
        input_dir_path = os.path.realpath(input_project_dir)
        # Derive omnia_base_dir and project_name for any legacy consumers
        normalized_input_dir = input_dir_path.rstrip("/") or input_dir_path
        omnia_base_dir = os.path.dirname(normalized_input_dir)
        project_name = os.path.basename(normalized_input_dir)
        if not is_valid_project_name(project_name):
            module.fail_json(
                msg="project_name is not a valid single-segment name"
            )
        # Confine input_dir_path: must not be a dangerous system root (CG-134)
        if omnia_base_dir in ("", "/", "/opt", "/var", "/etc", "/usr", "/root", "/home", "/tmp"):  # nosec B108
            module.fail_json(
                msg=f"input_project_dir resolves to an unsafe base directory: {omnia_base_dir}"
            )
    else:
        input_dir_path = os.path.join(omnia_base_dir, project_name)
    input_files = []

    input_file_inventory = config.input_file_inventory
    passwords_set = config.passwords_set
    extensions = config.extensions

    validation_status = {"tag": tag_names, "Passed": [], "Failed": []}
    vstatus = []

    logger = createlogger(project_name, config.INPUT_VALIDATOR_LOG_PATH)

    # Start validation execution
    logger.info(msg.get_header())

    # Check if the specified directory exists
    if not file_utils.directory_exists(input_dir_path, module, logger):
        error_message = f"The input directory {input_dir_path} does not exist."
        module.fail_json(msg=error_message)

    input_files = file_utils.files_recursively(omnia_base_dir + "/" + project_name, extensions['json'])
    input_files = input_files + file_utils.files_recursively(omnia_base_dir + "/" + project_name, extensions['yml'])

    input_file_dict = {file_utils.file_name_from_path(file_path): file_path for file_path in input_files}

    if not input_files:
        error_message = f"yml and json files not found in directory: {input_dir_path}"
        logger.error(error_message)
        module.fail_json(msg=error_message)

    # Run L1 and L2 validation
    error_bucket = []

    # Check if build_stream is enabled to determine if GitLab validation should run
    skip_gitlab_validation = False
    build_stream_config_path = os.path.join(omnia_base_dir, project_name, "build_stream_config.yml")
    if os.path.exists(build_stream_config_path):
        try:
            build_stream_data, _ = file_utils.input_data(
                build_stream_config_path, omnia_base_dir, project_name, logger, module
            )
            if build_stream_data:
                enable_build_stream = build_stream_data.get("enable_build_stream", False)
                if not enable_build_stream:
                    skip_gitlab_validation = True
                    logger.info("build_stream is disabled, skipping gitlab_config.yml validation")
        except Exception:  # pylint: disable=broad-exception-caught
            logger.warning("Failed to check build_stream status from build_stream_config.yml")

    operation_tags = config.operation_tags
    optional_files = config.optional_files
    unknown_tags = sorted(
        set(tag_names) - set(input_file_inventory) - operation_tags
    )
    if unknown_tags:
        error_message = (
            f"Unknown tag(s) provided: {unknown_tags}. "
            f"Valid tags are: {sorted(set(input_file_inventory) | operation_tags)}."
        )
        logger.error(error_message)
        module.fail_json(msg=error_message)

    known_tags = [tag for tag in tag_names if tag in input_file_inventory]
    if not known_tags and not csv_file_path:
        error_message = (
            f"No input validation contract for tag(s): {tag_names}. "
            f"Validation tags are: {sorted(input_file_inventory)}."
        )
        logger.error(error_message)
        module.fail_json(msg=error_message)

    for tag_name in known_tags:
        for name in input_file_inventory[tag_name]:
            fname, _ = os.path.splitext(name)

            schema_file_path = schema_base_file_path + "/" + fname + extensions['json']

            if not file_utils.file_exists(schema_file_path, module, logger):
                error_message = (
                    f"The file schema: {fname}.json does not exist "
                    f"in directory: {schema_base_file_path}."
                )
                logger.info(error_message)
                module.fail_json(msg=error_message)

            input_file_path = input_file_dict.get(name)

            # Skip gitlab_config.yml validation if build_stream is disabled
            if skip_gitlab_validation and name == "gitlab_config.yml":
                logger.info("Skipping gitlab_config.yml validation (build_stream disabled)")
                continue

            # The inventory entry identifies the internal schema only. The
            # catalog input itself can have any basename and must be selected
            # exclusively through CATALOG_FILE_PATH.
            if name == config.files["catalog_config"]:
                catalog_file_path = config.CATALOG_FILE_PATH
                if not catalog_file_path:
                    error_message = "CATALOG_FILE_PATH environment variable is not set."
                    logger.error(error_message)
                    module.fail_json(msg=error_message)

                catalog_file_path = os.path.normpath(catalog_file_path)
                if os.path.splitext(catalog_file_path)[1] != extensions['json']:
                    error_message = (
                        "CATALOG_FILE_PATH must reference a .json file: "
                        f"{catalog_file_path}"
                    )
                    logger.error(error_message)
                    module.fail_json(msg=error_message)

                if not os.path.isfile(catalog_file_path):
                    error_message = (
                        "Catalog file configured by CATALOG_FILE_PATH was not "
                        f"found or is not a regular file: {catalog_file_path}"
                    )
                    logger.error(error_message)
                    module.fail_json(msg=error_message)

                input_file_path = catalog_file_path
                logger.info("Using catalog from CATALOG_FILE_PATH: %s", input_file_path)
            elif input_file_path is None and name in optional_files:
                logger.info("Optional file %s not present; skipping validation", name)
                continue
            elif input_file_path is None:
                error_message = (
                    f"{fname} file not found in directory: {omnia_base_dir}/{project_name}"
                )
                logger.error(error_message)
                module.fail_json(msg=error_message)

            # L1 Validation: Schema validation
            l1_errors = validation_engine.schema({
                "input_file_path": input_file_path,
                "schema_file_path": schema_file_path,
                "passwords_set": passwords_set,
                "omnia_base_dir": omnia_base_dir,
                "project_name": project_name,
                "logger": logger,
                "module": module,
            })

            if l1_errors:
                error_bucket = error_bucket + l1_errors
                schema_status = False
            else:
                schema_status = True

            # L2 Validation: Logic validation (only if L1 passed)
            logic_status = True
            if schema_status:
                l2_errors = validation_engine.logic({
                    "input_file_path": input_file_path,
                    "module_utils_base": module_utils_base,
                    "omnia_base_dir": omnia_base_dir,
                    "project_name": project_name,
                    "logger": logger,
                    "module": module,
                })
                if l2_errors:
                    error_bucket = error_bucket + l2_errors
                    logic_status = False
                else:
                    logic_status = True

            # Append the validation status
            if schema_status and logic_status:
                validation_status["Passed"].append(input_file_path)
            else:
                validation_status["Failed"].append(input_file_path)

            vstatus.append(schema_status)
            vstatus.append(logic_status)

    # Optional CSV validation
    if csv_file_path:
        try:
            validate_csv_structure(csv_file_path, logger, allowed_dir=input_dir_path)
            validation_status["tag"].append("csv_structure")
            vstatus.append(True)
        except ValueError as csv_error:
            error_bucket = error_bucket + [str(csv_error)]
            validation_status["Failed"].append(csv_file_path)
            vstatus.append(False)

    if not vstatus:
        message = (
            "No validation has been performed. "
            f"Tag(s) provided: {tag_names}. "
            "Please provide valid tags or include individual file names."
        )
        logger.error(message)
        module.fail_json(msg=message)

    logger.error(msg.get_footer())

    log_file_name = os.path.join(
        config.INPUT_VALIDATOR_LOG_PATH,
        project_name,
        f"validation_omnia_{project_name}.log"
    )

    status_bool = bool(vstatus) and all(vstatus)
    status_str = "completed" if status_bool else "failed"

    message = [
        f"Input validation {status_str} for: {project_name} input configuration(s).",
        f"Tag(s) run: {tag_names}. ",
        f"Look at the logs for more details: filename={log_file_name}"
    ]

    module.exit_json(
        changed=False,
        validation_failed=not status_bool,
        error_msg=message,
        log_file=log_file_name,
        errors=error_bucket,
        valid_files=list(set(validation_status['Passed'])),
        invalid_files=list(set(validation_status['Failed'])),
        tags=tag_names
    )


if __name__ == "__main__":
    main()
