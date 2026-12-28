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

"""Run the real Alembic env.py (offline mode) to check how it builds the database URL."""

import io
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

pytestmark = pytest.mark.unit

ALEMBIC_DIR = Path(__file__).parents[6] / "src/build_stream/app/infra/db/alembic"
NO_PASSWORD_URL = "postgresql://bsuser@omnia_postgres:5432/build_stream_db"


def _run_offline_upgrade(monkeypatch, database_url, vault_data=None):
    """Run 'upgrade head --sql' and return the URL env.py configured, plus the vault mock."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    # No ini file, so env.py skips fileConfig() and leaves the test logging alone.
    cfg = Config(output_buffer=io.StringIO())
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    with patch("api.vault_client.VaultClient.read_vault", return_value=vault_data or {}) as read:
        command.upgrade(cfg, "head", sql=True)
    return cfg.get_main_option("sqlalchemy.url"), read


def test_password_is_filled_in_from_the_vault_and_percent_is_escaped(monkeypatch):
    """A password with special characters, including '%', reaches Alembic intact."""
    url, read = _run_offline_upgrade(
        monkeypatch, NO_PASSWORD_URL, {"postgres_password": "p@ss/w:rd%1"}
    )
    parsed = make_url(url)
    assert parsed.password == "p@ss/w:rd%1"
    assert (parsed.username, parsed.host, parsed.database) == (
        "bsuser", "omnia_postgres", "build_stream_db"
    )
    assert read.call_count == 1


@pytest.mark.parametrize("database_url", [
    "postgresql://omnia_postgres:5432/build_stream_db",
    "postgresql://bsuser:pw@omnia_postgres:5432/build_stream_db",  # gitleaks:allow
])
def test_urls_that_need_no_password_do_not_touch_the_vault(monkeypatch, database_url):
    """A URL that already has a password, or has no user, is used as is."""
    url, read = _run_offline_upgrade(monkeypatch, database_url)
    assert url == database_url
    read.assert_not_called()
