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
Ansible filter plugins for security operations.
"""

import secrets
import re
import ipaddress


def secure_random_password(_value, length=32):
    """
    Generate a cryptographically secure random password.

    Args:
        _value: Input value (ignored, required for Jinja2 filter syntax)
        length: Length of password (default 32)

    Returns:
        Secure random password string
    """
    alphabet = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    return ''.join(secrets.choice(alphabet) for _ in range(int(length)))


def sanitize_log_message(message):
    """
    Sanitize log messages to prevent information disclosure.
    
    Args:
        message: Original log message
        
    Returns:
        Sanitized log message
    """
    if not message:
        return ""

    # Remove absolute paths
    sanitized = re.sub(r'/[a-zA-Z0-9/_\-\.]+', '<path>', str(message))

    # Remove IP addresses
    sanitized = re.sub(r'\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b', '<ip>', sanitized)

    # Remove hostnames (but preserve error types)
    sanitized = re.sub(r'\b[a-z0-9\-]+\.[a-z0-9\-\.]+\b', '<host>', sanitized)

    # Truncate if too long
    if len(sanitized) > 200:
        sanitized = sanitized[:200] + "..."

    return sanitized


def validate_nfs_input(value, input_type='server'):
    """
    Validate NFS-related input for security.

    Args:
        value: Input value to validate
        input_type: Type of input ('server' or 'path')

    Returns:
        Validation result dict with 'valid' and 'message' keys
    """
    result = {'valid': True, 'message': 'Valid'}

    if not value:
        return {'valid': False, 'message': f'NFS {input_type} cannot be empty'}

    if input_type == 'server':
        # Check for command injection characters
        dangerous_chars = [';', '&', '|', '`', '$', '(', ')', '<', '>', '\n', '\r']
        if any(char in value for char in dangerous_chars):
            return {'valid': False, 'message': 'NFS server contains invalid characters'}

        # Validate hostname or IP pattern
        hostname_pattern = (
            r'^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?'
            r'(\.[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?)*$'
        )
        ipv4_pattern = (
            r'^((25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}'
            r'(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$'
        )

        if not (re.match(hostname_pattern, value) or re.match(ipv4_pattern, value)):
            return {'valid': False, 'message': 'NFS server format is invalid'}

    elif input_type == 'path':
        # Check for command injection characters
        dangerous_chars = [';', '&', '|', '`', '$', '(', ')', '<', '>', '\n', '\r', '*', '?']
        if any(char in value for char in dangerous_chars):
            return {'valid': False, 'message': 'NFS path contains invalid characters'}

        # Must be absolute path
        if not value.startswith('/'):
            return {'valid': False, 'message': 'NFS path must be absolute'}

        # Check for path traversal
        if '..' in value:
            return {'valid': False, 'message': 'NFS path cannot contain ..'}

    return result


def _parse_port(port_str):
    """Return int port if valid ASCII digits 1-65535, else None."""
    if not (port_str and port_str.isascii() and port_str.isdigit()):
        return None
    port = int(port_str)
    return port if 1 <= port <= 65535 else None


def _is_allowed_s3_ipv6(host_part):
    """Return True if host_part is a global-unicast or unique-local IPv6 address without zone ID."""
    if "%" in host_part:
        return False
    try:
        addr = ipaddress.IPv6Address(host_part)
    except (ipaddress.AddressValueError, ValueError):
        return False
    if addr.ipv4_mapped is not None or addr.is_unspecified or addr.is_loopback:
        return False
    if addr.is_link_local or addr.is_multicast or addr.is_reserved:
        return False
    first_byte = addr.packed[0]
    return (0x20 <= first_byte <= 0x3F) or (first_byte in (0xFC, 0xFD))


def _is_valid_s3_host(host_part):
    """Return True if host_part is a valid IPv4 address or RFC 1123 hostname."""
    if re.fullmatch(r"[0-9.]+", host_part):
        try:
            ipaddress.IPv4Address(host_part)
            return True
        except (ipaddress.AddressValueError, ValueError):
            return False
    hp = host_part[:-1] if host_part.endswith(".") and len(host_part) > 1 else host_part
    pattern = (
        r'^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?'
        r'(\.[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?)*$'
    )
    return bool(re.match(pattern, hp) and '..' not in hp and len(hp) <= 253)


def validate_s3_host_base(value):
    """
    Validate .s3cfg host_base form (FR-2.4, ER-UTIL-002).

    Accepts:
    - Hostname with optional port (e.g. omniacp.omnia.test:9000, omniacp.omnia.test)
    - IPv4 address with optional port (e.g. 172.16.107.254:9000, 172.16.107.254)
    - Bracketed IPv6 address with optional port (e.g. [fd00::200]:9021, [fd00::200])

    Rejects:
    - Empty or whitespace-only value
    - Unbracketed IPv6 literal (e.g. fd00::200:9021, fd00::200)
    - Disallowed IPv6 classes (link-local, loopback, multicast, etc.)
    - Malformed values and non-ASCII ports
    """
    result = {
        'valid': False,
        'is_empty': False,
        'is_unbracketed_ipv6': False,
        'is_ipv6': False,
        'message': '',
    }
    if not value or not str(value).strip():
        result['is_empty'] = True
        result['message'] = 'key host_base is empty or missing'
        return result

    v = str(value).strip()

    # Bracketed IPv6
    if v.startswith('['):
        if ']' not in v:
            result['message'] = f"key host_base '{v}' is malformed"
            return result
        closing_idx = v.index(']')
        host_part = v[1:closing_idx]
        rest = v[closing_idx + 1:]

        if not _is_allowed_s3_ipv6(host_part):
            result['message'] = f"key host_base '{v}' has disallowed IPv6 class or is malformed"
            return result

        if rest:
            if not rest.startswith(':') or _parse_port(rest[1:]) is None:
                result['message'] = f"key host_base '{v}' is malformed"
                return result

        result['valid'] = True
        result['is_ipv6'] = True
        result['message'] = 'Valid'
        return result

    # Unbracketed IPv6: multiple colons without brackets
    if v.count(':') >= 2:
        result['is_unbracketed_ipv6'] = True
        result['is_ipv6'] = True
        result['message'] = (
            f"key host_base '{v}' is an unbracketed IPv6 address; "
            f"an IPv6 host_base must be bracketed"
        )
        return result

    # IPv4 or hostname with optional port
    if ':' in v:
        host_part, port_str = v.split(':', 1)
        if _parse_port(port_str) is None:
            result['message'] = f"key host_base '{v}' is malformed"
            return result
    else:
        host_part = v

    if _is_valid_s3_host(host_part):
        result['valid'] = True
        result['message'] = 'Valid'
        return result

    result['message'] = f"key host_base '{v}' is malformed"
    return result


class FilterModule:
    """Ansible filter plugin class."""
    def filters(self):
        """Return filter mappings."""
        return {
            'secure_random_password': secure_random_password,
            'sanitize_log_message': sanitize_log_message,
            'validate_nfs_input': validate_nfs_input,
            'validate_s3_host_base': validate_s3_host_base,
        }
