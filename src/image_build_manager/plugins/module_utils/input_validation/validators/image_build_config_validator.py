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
Image build configuration validator.

This module validates image_build_config.yml for:
- S3 provider/endpoint consistency and the PowerScale CA file
- aarch64 build host dependencies
- External OCI registry (Harbor) settings
- Async job timing constraints
- Functional groups source/list consistency
- Build concurrency settings
"""
import os

from ansible.module_utils.input_validation.messages import (  # pylint: disable=E0401
    image_build_messages as msg,
)
from ansible.module_utils.powerscale_tls import (  # pylint: disable=E0401
    load_powerscale_ca,
    parse_endpoint,
)
from ansible.module_utils.tls_trust import TlsTrustError  # pylint: disable=E0401


def _validate_s3_config(config_data, errors, logger=None):
    """
    Validate S3 configuration logic.

    Rules:
    - If provider is 'powerscale', endpoint_url is required and must be
      https://<host>[:<port>], and ca_cert_path is required: an absolute path to
      a PEM file of CA certificates only (iPXE trusts CAs only), not group or
      world writable, with at least one currently valid CA. The endpoint itself
      is verified later (powerscale_trust), before any credential is sent.
    - If provider is 'minio', endpoint_url and ca_cert_path should not be set.
    """
    s3 = config_data.get("s3_configurations", {})
    provider = s3.get("provider", "")
    endpoint_url = s3.get("endpoint_url", "")
    ca_cert_path = s3.get("ca_cert_path", "")

    def _error(message):
        errors.append(message)
        if logger:
            logger.error(message)

    if provider == "powerscale":
        if not endpoint_url or not endpoint_url.strip():
            _error(msg.S3_ENDPOINT_REQUIRED_POWERSCALE_MSG)
        else:
            try:
                parse_endpoint(endpoint_url)
            except TlsTrustError:
                _error(msg.S3_ENDPOINT_HTTPS_REQUIRED_POWERSCALE_MSG)
        if not ca_cert_path or not ca_cert_path.strip():
            _error(msg.S3_CA_CERT_REQUIRED_POWERSCALE_MSG)
        else:
            try:
                load_powerscale_ca(ca_cert_path.strip())
            except TlsTrustError as exc:
                _error(msg.s3_ca_cert_invalid_msg(str(exc)))

    if provider == "minio" and logger:
        if endpoint_url:
            logger.warning(msg.S3_ENDPOINT_NOT_SET_MINIO_MSG)
        if ca_cert_path:
            logger.warning(msg.S3_CA_CERT_NOT_USED_MINIO_MSG)


def _validate_aarch64_config(config_data, errors, logger=None):
    """
    Validate aarch64 build configuration logic.

    Rules:
    - If aarch64_inventory_host_ip is set, aarch64_ssh_user must also be set.
    - aarch64_inventory_host_ip must not be a reserved address (loopback,
      unspecified, or broadcast).
    - aarch64_inventory_host_ip format is already validated by L1 schema regex.
    """
    host_ip = config_data.get("aarch64_inventory_host_ip", "")
    ssh_user = config_data.get("aarch64_ssh_user", "")

    if host_ip and host_ip.strip():
        # Check for reserved/unusable IPs
        reserved_ips = {"127.0.0.1", "255.255.255.255"}
        if host_ip.strip() in reserved_ips:
            error = msg.aarch64_reserved_ip_msg(host_ip.strip())
            errors.append(error)
            if logger:
                logger.error(error)

        if not ssh_user:
            errors.append(msg.AARCH64_SSH_USER_REQUIRED_MSG)
            if logger:
                logger.error(msg.AARCH64_SSH_USER_REQUIRED_MSG)


def _validate_external_oci_registry(config_data, errors, logger=None):
    """
    Validate the optional external OCI registry section.

    Rules:
    - registry_hostname must not contain empty labels ("..").
    - registry_protocol 'http' is accepted only with tls_verify false.
    - https with tls_verify false is accepted with a warning.
    - ca_cert_path, when set, must be an existing readable file.
    - Field types, enums and character sets are enforced by the L1 schema.
    """
    registry = config_data.get("external_oci_registry")
    if not registry:
        return

    hostname = str(registry.get("registry_hostname", ""))
    if ".." in hostname:
        error = msg.external_oci_hostname_invalid_msg(hostname)
        errors.append(error)
        if logger:
            logger.error(error)

    tls_verify = registry.get("tls_verify", True)
    if registry.get("registry_protocol") == "http" and tls_verify:
        errors.append(msg.EXTERNAL_OCI_HTTP_REQUIRES_NO_TLS_VERIFY_MSG)
        if logger:
            logger.error(msg.EXTERNAL_OCI_HTTP_REQUIRES_NO_TLS_VERIFY_MSG)
    elif not tls_verify and logger:
        logger.warning(msg.EXTERNAL_OCI_TLS_DISABLED_WARN_MSG)

    ca_cert_path = registry.get("ca_cert_path")
    if ca_cert_path and not (os.path.isfile(ca_cert_path) and os.access(ca_cert_path, os.R_OK)):
        error = msg.external_oci_ca_cert_invalid_msg(ca_cert_path)
        errors.append(error)
        if logger:
            logger.error(error)


def _validate_cleanup_flag(config_data, logger=None):
    """
    Warn when the local image cleanup flag is set without an external registry.

    Rules:
    - delete_local_registry_images_after_build true without external_oci_registry
      is accepted with a warning: the OCI image is not retained after the run.
    """
    if config_data.get("delete_local_registry_images_after_build") and not config_data.get(
        "external_oci_registry"
    ):
        if logger:
            logger.warning(msg.EXTERNAL_OCI_NOT_RETAINED_WARN_MSG)


def _validate_build_image_settings(config_data, errors, logger=None):
    """
    Validate build_image settings.

    Rules:
    - build_timeout must be >= 600 seconds (10 minutes minimum).
    """
    build_image = config_data.get("build_image", {})
    if not build_image:
        return

    build_timeout = build_image.get(
        "build_timeout", build_image.get("job_async", 7200)
    )

    if build_timeout < 600:
        error = msg.build_timeout_too_low_msg(build_timeout)
        errors.append(error)
        if logger:
            logger.error(error)


def _validate_functional_groups_source(config_data, errors, logger=None):
    """
    Validate functional_groups_source value.

    Rules:
    - functional_groups_source must be 'config' or 'catalog'.
    - In config mode, groups are derived from package_groups.yml keys (not from image_build_config.yml).
    - In catalog mode, groups are auto-detected from catalog layers.
    - The deprecated functional_groups[] list in image_build_config.yml is ignored.
    """
    source = config_data.get("functional_groups_source", "config")

    if source not in ("config", "catalog"):
        error = f"Invalid functional_groups_source: '{source}'. Must be 'config' or 'catalog'."
        errors.append(error)
        if logger:
            logger.error(error)

    fg_list = config_data.get("functional_groups", [])
    if fg_list and logger:
        logger.warning(
            "functional_groups[] in image_build_config.yml is deprecated and ignored. "
            "Groups are derived from package_groups.yml keys (config mode) or catalog layers (catalog mode)."
        )


def _validate_build_concurrency(config_data, errors, logger=None):
    """
    Validate build concurrency settings.

    Rules:
    - max_parallel must be 0 (unlimited) or a positive integer.
    """
    build_image = config_data.get("build_image", {})
    if not build_image:
        return

    max_parallel = build_image.get("max_parallel", 0)
    if not isinstance(max_parallel, int) or max_parallel < 0:
        errors.append(msg.MAX_PARALLEL_INVALID_MSG)
        if logger:
            logger.error(msg.MAX_PARALLEL_INVALID_MSG)


def validate(config_data, logger=None):
    """
    Run all L2 validation rules on image_build_config.yml data.

    Args:
        config_data (dict): Parsed image_build_config.yml content.
        logger: Optional logger instance.

    Returns:
        list: List of error message strings (empty if valid).
    """
    errors = []
    _validate_s3_config(config_data, errors, logger)
    _validate_aarch64_config(config_data, errors, logger)
    _validate_external_oci_registry(config_data, errors, logger)
    _validate_cleanup_flag(config_data, logger)
    _validate_build_image_settings(config_data, errors, logger)
    _validate_functional_groups_source(config_data, errors, logger)
    _validate_build_concurrency(config_data, errors, logger)
    return errors
