# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""Tests for the dataset dependency lookup index migration."""

from importlib import import_module
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from pytest_mock import MockerFixture
from sqlalchemy import Column, create_engine, inspect, Integer, MetaData, String, Table
from sqlalchemy.dialects.mysql.base import MySQLDialect
from sqlalchemy.engine import Engine

migration: ModuleType = import_module(
    "superset.migrations.versions."
    "2026-08-25_18-00_8f31c5d726ab_index_dataset_dependency_lookups"
)

SLICE_INDEX: str = "ix_slices_datasource_type_datasource_id"
DASHBOARD_SLICE_INDEX: str = "ix_dashboard_slices_slice_id"


@pytest.fixture
def engine() -> Engine:
    """Create minimal pre-migration slices and dashboard_slices tables."""
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    Table(
        "slices",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("datasource_type", String(200)),
        Column("datasource_id", Integer),
    )
    Table(
        "dashboard_slices",
        metadata,
        Column("dashboard_id", Integer, primary_key=True),
        Column("slice_id", Integer, primary_key=True),
    )
    metadata.create_all(engine)
    return engine


def _indexes(engine: Engine) -> dict[str, list[str]]:
    inspector = inspect(engine)
    return {
        index["name"]: index["column_names"]
        for table in ("slices", "dashboard_slices")
        for index in inspector.get_indexes(table)
    }


def test_sqlite_upgrade_creates_indexes(engine: Engine) -> None:
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

    assert _indexes(engine) == {
        SLICE_INDEX: ["datasource_type", "datasource_id"],
        DASHBOARD_SLICE_INDEX: ["slice_id"],
    }


def test_sqlite_downgrade_drops_indexes(engine: Engine) -> None:
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
            migration.downgrade()

    assert _indexes(engine) == {}


def test_mysql_downgrade_keeps_foreign_key_index(mocker: MockerFixture) -> None:
    """
    MySQL uses the slice_id index for the slice_id foreign key and refuses to
    drop it (error 1553), so the downgrade must leave it in place there.
    """
    bind = MagicMock()
    bind.dialect = MySQLDialect()
    mocker.patch("superset.migrations.shared.utils.op.get_bind", return_value=bind)
    drop = mocker.patch.object(migration, "drop_index")

    migration.downgrade()

    drop.assert_called_once_with("slices", SLICE_INDEX)
