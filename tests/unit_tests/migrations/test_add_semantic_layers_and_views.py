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
"""Exercise the chart datasource constraint step of the semantic layers migration."""

from collections.abc import Iterator
from importlib import import_module
from types import ModuleType

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

migration: ModuleType = import_module(
    "superset.migrations.versions."
    "2025-11-04_11-26_33d7e0e21daa_add_semantic_layers_and_views"
)


@pytest.fixture
def engine() -> Iterator[Engine]:
    """Give each test an empty SQLite database."""
    sqlite: Engine = sa.create_engine("sqlite://")
    yield sqlite
    sqlite.dispose()


def _create_old_schema(connection: Connection, constraint_name: str | None) -> None:
    """Create the tables the migration touches, as earlier migrations left them.

    ``constraint_name`` is the name of the chart datasource constraint that
    7e67aecbf3f1 added, or None for a database that does not have it.
    """
    connection.exec_driver_sql("CREATE TABLE ab_user (id INTEGER PRIMARY KEY)")
    constraint: str = (
        f", CONSTRAINT {constraint_name} CHECK (datasource_type in ('table'))"
        if constraint_name
        else ""
    )
    connection.exec_driver_sql(
        "CREATE TABLE slices ("
        "id INTEGER NOT NULL PRIMARY KEY, datasource_type VARCHAR(200), "
        "datasource_id INTEGER, "
        "CONSTRAINT ck_datasource_id CHECK (datasource_id > 0)"
        f"{constraint})"
    )


def _insert_chart(connection: Connection, datasource_type: str) -> None:
    """Insert one chart row with plain SQL, as the database sees it."""
    connection.execute(
        sa.text("INSERT INTO slices (datasource_type) VALUES (:datasource_type)"),
        {"datasource_type": datasource_type},
    )


@pytest.mark.parametrize(
    "old_constraint_name",
    [
        # as 7e67aecbf3f1 names it
        "ck_chart_datasource",
        # MySQL older than 8.0.16 parsed the CHECK clause and ignored it
        None,
        # MySQL generated a name when the table was rebuilt
        "slices_chk_1",
    ],
)
def test_upgrade_replaces_chart_datasource_constraint(
    engine: Engine, old_constraint_name: str | None
) -> None:
    """Upgrade leaves one datasource constraint, whatever the old one was called."""
    with engine.begin() as connection:
        _create_old_schema(connection, old_constraint_name)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert {
            constraint["name"]
            for constraint in sa.inspect(connection).get_check_constraints("slices")
        } == {"ck_chart_datasource", "ck_datasource_id"}
        _insert_chart(connection, "table")
        _insert_chart(connection, "semantic_view")
        with pytest.raises(IntegrityError):
            _insert_chart(connection, "query")
