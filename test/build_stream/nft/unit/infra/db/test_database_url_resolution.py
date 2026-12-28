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

"""Unit tests for resolving the database password from the credentials vault."""

from unittest.mock import patch

import pytest
from sqlalchemy.engine import make_url

from api.vault_client import VaultDecryptError, VaultError, VaultNotFoundError
from infra.db import config as db_config_module
from infra.db.config import DatabaseConfig, resolve_database_url

pytestmark = pytest.mark.unit

NO_PASSWORD_URL = "postgresql://bsuser@omnia_postgres:5432/build_stream_db"


@pytest.fixture(autouse=True)
def _fast_retries(monkeypatch):
    monkeypatch.setenv("DB_VAULT_RETRIES", "3")
    monkeypatch.setenv("DB_VAULT_RETRY_DELAY", "0")


def _vault(*results):
    return patch("api.vault_client.VaultClient.read_vault", side_effect=list(results))


class TestResolveDatabaseUrl:
    @pytest.mark.parametrize("url", [
        "", "sqlite:///test.db", "postgresql://bsuser:pw@omnia_postgres:5432/db",  # gitleaks:allow
        "postgresql://omnia_postgres:5432/db",
    ])
    def test_urls_that_need_no_password_are_unchanged(self, url):
        with _vault() as read:
            assert resolve_database_url(url) == url
        read.assert_not_called()

    def test_password_is_inserted_from_the_vault(self):
        with _vault({"postgres_password": "s3cret"}):
            assert resolve_database_url(NO_PASSWORD_URL) == \
                "postgresql://bsuser:s3cret@omnia_postgres:5432/build_stream_db"  # gitleaks:allow

    def test_special_characters_are_encoded_and_round_trip(self):
        with _vault({"postgres_password": "p@ss/w:rd%1"}):
            url = resolve_database_url(NO_PASSWORD_URL)
        assert "p@ss" not in url
        assert make_url(url).password == "p@ss/w:rd%1"

    def test_missing_password_fails_without_retry(self):
        with _vault({"postgres_user": "bsuser"}) as read:
            with pytest.raises(ValueError, match="postgres_password"):
                resolve_database_url(NO_PASSWORD_URL)
        assert read.call_count == 1

    def test_transient_vault_errors_are_retried(self):
        with _vault(VaultDecryptError("x"), VaultDecryptError("x"),
                    {"postgres_password": "pw"}) as read:
            assert ":pw@" in resolve_database_url(NO_PASSWORD_URL)
        assert read.call_count == 3

    def test_gives_up_after_the_last_attempt(self):
        with _vault(*[VaultDecryptError("x")] * 3) as read:
            with pytest.raises(VaultDecryptError):
                resolve_database_url(NO_PASSWORD_URL)
        assert read.call_count == 3

    @pytest.mark.parametrize("error", [
        VaultNotFoundError("vault file missing"),
        VaultError("Vault password file not found"),
        VaultError("Vault operation timed out"),
    ])
    def test_permanent_vault_errors_are_not_retried(self, error):
        with _vault(error, {"postgres_password": "pw"}) as read:
            with pytest.raises(type(error)):
                resolve_database_url(NO_PASSWORD_URL)
        assert read.call_count == 1

    def test_default_retry_count_is_small(self, monkeypatch):
        monkeypatch.delenv("DB_VAULT_RETRIES")
        assert db_config_module.DEFAULT_VAULT_RETRIES == 3
        with _vault(*[VaultDecryptError("x")] * 3) as read:
            with pytest.raises(VaultDecryptError):
                resolve_database_url(NO_PASSWORD_URL)
        assert read.call_count == 3


class TestDatabaseConfig:
    def test_password_is_read_once_and_cached(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", NO_PASSWORD_URL)
        config = DatabaseConfig()
        with _vault({"postgres_password": "pw"}) as read:
            assert config.database_url == config.database_url
        assert read.call_count == 1

    def test_failure_is_not_cached(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", NO_PASSWORD_URL)
        config = DatabaseConfig()
        with _vault(*[VaultDecryptError("x")] * 3):
            with pytest.raises(VaultDecryptError):
                _ = config.database_url
        with _vault({"postgres_password": "pw"}):
            assert ":pw@" in config.database_url

    def test_validate_and_plain_urls_do_not_touch_the_vault(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///x.db")
        config = DatabaseConfig()
        with _vault() as read:
            config.validate()
            assert config.database_url == "sqlite:///x.db"
        read.assert_not_called()
        monkeypatch.setenv("DATABASE_URL", "")
        with pytest.raises(ValueError):
            DatabaseConfig().validate()


def test_module_exports_resolver():
    assert db_config_module.resolve_database_url is resolve_database_url
