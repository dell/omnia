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
Common utility functions for repo_manager operations.

This module provides:
- Vault encryption/decryption operations
- File permission management
- Configuration file handling
- Common validation and helper functions
"""

import os
import shutil
import subprocess
import stat
import string
import secrets
import tempfile
import base64
import tomllib as toml
from pathlib import Path

import yaml

from ansible.module_utils.repo_manager.secure_path import open_secure_directory
from ansible.module_utils.repo_manager.yaml_safety import load_runtime_yaml


def load_yaml_file(path):
    """
    Load literal runtime YAML from a given file path.

    Args:
        path (str): The path to the YAML file.

    Returns:
        dict: The loaded YAML data.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    data, _ = load_runtime_yaml(path)
    return data


def is_encrypted(file_path):
    """
    Check if a file encrypted at the given path.

    Args:
        file_path (str): The path to the file.

    Returns:
        bool: True if the file encrypted, False otherwise.
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        first_line = f.readline()
    return "$ANSIBLE_VAULT" in first_line


def run_vault_command(command, file_path, vault_key):
    """
    Run ansible-vault command at the given path.

    Args:
        command (str): Command to execute
        file_path (str): The path to the file.
        vault_key (str): key string

    Returns:
        bool: True/False based on execute command.
    """
    cmd = [
        "ansible-vault",
        command,
        file_path,
        "--vault-password-file", vault_key
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False, shell=False)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def process_file(file_path, vault_key, mode):
    """
    Encrypt or decrypt a file using Ansible Vault.

    Args:
        file_path (str): The path to the file.
        vault_key (str): The path to the Ansible Vault key.
        mode (str): The mode of operation, either 'encrypt' or 'decrypt'.

    Returns:
        tuple: A tuple containing a boolean indicating whether the
        operation was successful and a message.
    """
    if not os.path.isfile(file_path):
        return False, f"File not found: {file_path}"

    currently_encrypted = is_encrypted(file_path)
    success = False
    message = ""

    if mode == 'encrypt':
        if currently_encrypted:
            success, message = True, f"Already encrypted: {file_path}"
        else:
            code, _, err = run_vault_command('encrypt', file_path, vault_key)
            if code == 0:
                success, message = True, f"Encrypted: {file_path}"
            else:
                message = f"Failed to encrypt {file_path}: {err}"

    elif mode == 'decrypt':
        if not currently_encrypted:
            success, message = True, f"Already decrypted: {file_path}"
        else:
            parent_dir = os.path.dirname(os.path.abspath(file_path))
            temp_fd, temp_path = tempfile.mkstemp(
                prefix=".vault_decrypt_", dir=parent_dir
            )
            try:
                os.close(temp_fd)
                shutil.copy2(file_path, temp_path)
                os.chmod(temp_path, 0o600)
                code, _, err = run_vault_command('decrypt', temp_path, vault_key)
                if code == 0:
                    os.replace(temp_path, file_path)
                    success, message = True, f"Decrypted: {file_path}"
                else:
                    message = f"Failed to decrypt {file_path}: {err}"
            finally:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
    else:
        message = f"Invalid mode for {file_path}"

    return success, message


def load_vault_yaml(file_path, vault_key):
    """
    Load YAML from a file, decrypting it with ansible-vault when necessary.

    Args:
        file_path (str): The path to the YAML file.
        vault_key (str): The path to the Ansible Vault password file.

    Returns:
        dict: The loaded YAML data. Returns an empty dict if the file does not exist.
    """
    if not os.path.isfile(file_path):
        return {}

    if is_encrypted(file_path):
        env = os.environ.copy()
        env["ANSIBLE_VAULT_PASSWORD_FILE"] = vault_key
        result = subprocess.run(
            ["ansible-vault", "view", file_path],
            capture_output=True,
            text=True,
            check=True,
            shell=False,
            env=env
        )
        return yaml.safe_load(result.stdout)

    return yaml.safe_load(Path(file_path).read_text(encoding="utf-8"))


def load_pulp_config(path):
    """
    Load Pulp CLI configuration from a TOML file.

    Args:
        path (str): Path to the Pulp CLI config file.

    Returns:
        dict: A dictionary containing the following keys:
            - username (str): Pulp username
            - password (str): Pulp password (Base64 encoded).
            - base_url (str): Base URL for Pulp API.
    """
    # Securely read file using pathlib
    content = Path(path).read_text(encoding="utf-8")
    config = toml.loads(content)

    cli_config = config.get("cli", {})

    password_plain = cli_config.get("password", "")
    # Encode password using Base64
    password_encoded = base64.b64encode(password_plain.encode()).decode()

    return {
        "username": cli_config.get("username", ""),
        "password": password_encoded,
        "base_url": cli_config.get("base_url", "")
    }


def _open_vault_key_directory(directory_path):
    """Open and validate the directory used for a certificate vault key (private, created 0700)."""
    directory_descriptor = open_secure_directory(directory_path, create=True, mode=0o700)
    directory_status = os.fstat(directory_descriptor)
    if (
            not stat.S_ISDIR(directory_status.st_mode)
            or directory_status.st_uid != os.geteuid()
            or directory_status.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
    ):
        os.close(directory_descriptor)
        raise PermissionError("Certificate vault-key directory is not trusted")
    return directory_descriptor


def _open_or_create_vault_key(directory_descriptor, key_name):
    """Return the no-follow key descriptor and whether it was newly created."""
    if not hasattr(os, "O_NOFOLLOW"):
        raise OSError("Secure certificate vault-key creation is unavailable")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    flags |= getattr(os, "O_CLOEXEC", 0)
    try:
        return os.open(
            key_name,
            flags,
            stat.S_IRUSR | stat.S_IWUSR,
            dir_fd=directory_descriptor,
        ), True
    except FileExistsError:
        flags = os.O_RDONLY | os.O_NOFOLLOW
        flags |= getattr(os, "O_CLOEXEC", 0)
        return os.open(
            key_name, flags, dir_fd=directory_descriptor
        ), False


def _validate_vault_key_descriptor(key_descriptor):
    """Reject an existing key that is not a privately owned regular file."""
    key_status = os.fstat(key_descriptor)
    if (
            not stat.S_ISREG(key_status.st_mode)
            or key_status.st_uid != os.geteuid()
            or key_status.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
    ):
        raise PermissionError("Certificate vault key is not trusted")


def _write_new_vault_key(key_descriptor, key_text=None):
    """Write and synchronize a certificate vault key (a new random one by default)."""
    if key_text is None:
        alphabet = string.ascii_letters + string.digits
        key_text = ''.join(secrets.choice(alphabet) for _ in range(32)) + "\n"
    key_data = memoryview(key_text.encode("ascii"))
    while key_data:
        written = os.write(key_descriptor, key_data)
        if written == 0:
            raise OSError("Unable to write certificate vault key")
        key_data = key_data[written:]
    os.fsync(key_descriptor)


def generate_vault_key(key_path):
    """Create or securely reuse the certificate Ansible Vault key."""
    directory_path = os.path.dirname(os.path.abspath(key_path))
    key_name = os.path.basename(key_path)
    if not key_name:
        return None

    directory_descriptor = None
    key_descriptor = None
    created = False
    try:
        directory_descriptor = _open_vault_key_directory(directory_path)
        key_descriptor, created = _open_or_create_vault_key(
            directory_descriptor, key_name
        )
        _validate_vault_key_descriptor(key_descriptor)
        os.fchmod(key_descriptor, stat.S_IRUSR | stat.S_IWUSR)
        if created:
            _write_new_vault_key(key_descriptor)
            os.fsync(directory_descriptor)
        return key_path

    except OSError:
        if created and directory_descriptor is not None:
            try:
                os.unlink(key_name, dir_fd=directory_descriptor)
            except OSError:
                pass
        return None
    finally:
        if key_descriptor is not None:
            os.close(key_descriptor)
        if directory_descriptor is not None:
            os.close(directory_descriptor)


def migrate_legacy_vault_key(legacy_key_path, key_path):
    """Move a certificate vault key out of a directory that others can write.

    Earlier releases kept the key next to ``repo_manager_config.yml``. Build Stream makes that
    directory group-writable, so the key now lives in a private directory. An existing key at
    ``key_path`` wins. A legacy key is moved only when it is a regular file owned by the
    effective user that no other user can write.

    Returns:
        True when the key was moved, False when there was nothing to move.

    Raises:
        OSError: When the legacy key is not trusted or the new key cannot be written.
    """
    if os.path.lexists(key_path) or not os.path.lexists(legacy_key_path):
        return False
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    legacy_descriptor = os.open(legacy_key_path, flags)
    try:
        _validate_vault_key_descriptor(legacy_descriptor)
        key_text = os.read(legacy_descriptor, 4096).decode("ascii")
    finally:
        os.close(legacy_descriptor)

    directory_path = os.path.dirname(os.path.abspath(key_path))
    directory_descriptor = _open_vault_key_directory(directory_path)
    try:
        key_descriptor, created = _open_or_create_vault_key(
            directory_descriptor, os.path.basename(key_path)
        )
        try:
            if created:
                os.fchmod(key_descriptor, stat.S_IRUSR | stat.S_IWUSR)
                _write_new_vault_key(key_descriptor, key_text)
                os.fsync(directory_descriptor)
        finally:
            os.close(key_descriptor)
    finally:
        os.close(directory_descriptor)
    os.unlink(legacy_key_path)
    return True
