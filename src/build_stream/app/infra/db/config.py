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

"""Database configuration module."""

import os
import time
from typing import Optional

from sqlalchemy.engine import make_url

DEFAULT_VAULT_RETRIES = 3
DEFAULT_VAULT_RETRY_DELAY = 1.0


def _read_postgres_password() -> str:
    """Read postgres_password from the credentials vault.

    Only a failed decrypt is retried: a playbook can briefly decrypt the
    credentials file in place. A missing vault or key file, or a timeout,
    fails immediately.
    """
    # Imported here so this module loads without the API package (e.g. SQLite dev mode).
    # pylint: disable=import-outside-toplevel
    from api.logging_utils import log_secure_info
    from api.vault_client import VaultClient, VaultDecryptError

    attempts = max(1, int(os.getenv("DB_VAULT_RETRIES", str(DEFAULT_VAULT_RETRIES))))
    delay = float(os.getenv("DB_VAULT_RETRY_DELAY", str(DEFAULT_VAULT_RETRY_DELAY)))
    client = VaultClient()
    for attempt in range(1, attempts + 1):
        try:
            data = client.read_vault(client.auth_config_vault_path)
            break
        except VaultDecryptError:
            if attempt == attempts:
                log_secure_info("error", "Could not read the database password from the vault")
                raise
            log_secure_info(
                "warning",
                "Vault decrypt for the database password failed "
                f"(attempt {attempt}/{attempts}); retrying",
            )
            time.sleep(delay * 2 ** (attempt - 1))
    password = data.get("postgres_password")
    if not password:
        raise ValueError("postgres_password is not set in the build_stream credentials vault")
    return str(password)


def resolve_database_url(raw_url: str) -> str:
    """Return the URL with the Postgres password filled in from the vault.

    Only a PostgreSQL URL that has a user but no password is changed. Any other
    URL (SQLite, a URL that already carries a password, empty) is returned as is.
    """
    if not raw_url:
        return raw_url
    url = make_url(raw_url)
    if not url.drivername.startswith("postgresql") or not url.username or url.password is not None:
        return raw_url
    return url.set(password=_read_postgres_password()).render_as_string(  # gitleaks:allow
        hide_password=False
    )


class DatabaseConfig:
    """Database configuration from environment variables."""

    def __init__(self):
        self._raw_database_url: str = os.getenv("DATABASE_URL", "")
        self._database_url: Optional[str] = None
        self.pool_size: int = int(os.getenv("DB_POOL_SIZE", "20"))
        self.max_overflow: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
        self.pool_recycle: int = int(os.getenv("DB_POOL_RECYCLE", "3600"))
        self.echo: bool = os.getenv("DB_ECHO", "false").lower() == "true"

    @property
    def database_url(self) -> str:
        """Database URL with the password resolved on first use (failures are not cached)."""
        if self._database_url is None:
            self._database_url = resolve_database_url(self._raw_database_url)
        return self._database_url

    def validate(self) -> None:
        """Validate required configuration."""
        if not self._raw_database_url:
            raise ValueError("DATABASE_URL environment variable is required")


# Global config instance
db_config = DatabaseConfig()
