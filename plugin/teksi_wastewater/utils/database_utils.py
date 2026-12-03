from __future__ import annotations

import collections
import configparser
import os
import re
from collections.abc import Mapping, Sequence
from sqlalchemy.orm import Session
from enum import StrEnum
from typing import Any

from .issues import Issue, IssueLevel
from .plugin_utils import logger

try:
    import psycopg
    from psycopg import sql

    PSYCOPG_VERSION = 3
    DEFAULTS_CONN_ARG = {"autocommit": True}
except ImportError:
    import psycopg2 as psycopg
    from psycopg2 import sql

    PSYCOPG_VERSION = 2
    DEFAULTS_CONN_ARG = {}




class DatabaseQueryMode(
    StrEnum,
):
    NONE = "none"
    FETCHONE = "fetchone"
    FETCHALL = "fetchall"
    FETCHALL_DICT = "fetchall_dict"

class DatabaseConfig:
    def __init__(self) -> None:
        self.PGSERVICE = None  # overriden by PG* settings below
        self.PGHOST = os.getenv("PGHOST", None)
        self.PGPORT = os.getenv("PGPORT", None)
        self.PGDATABASE = os.getenv("PGDATABASE", None)
        self.PGUSER = os.getenv("PGUSER", None)
        self.PGPASS = os.getenv("PGPASS", None)


class DatabaseUtils:

    databaseConfig = DatabaseConfig()

    class PsycopgConnection:
        def __init__(self) -> None:
            self.connection = None

        def __enter__(self):
            self.connection = psycopg.connect(
                DatabaseUtils.get_pgconf_as_psycopg_dsn(),
                **DEFAULTS_CONN_ARG,
            )

            if PSYCOPG_VERSION == 2:
                self.connection.set_session(
                    autocommit=True,
                )

            return self.connection

        def __exit__(
            self,
            exc_type,
            exc_val,
            exc_tb,
        ) -> bool:
            if self.connection is None:
                return False

            try:
                if not self.connection.autocommit:
                    if exc_type is None:
                        self.connection.commit()
                    else:
                        self.connection.rollback()
            finally:
                self.connection.close()

            # Never suppress the original exception.
            return False

    @staticmethod
    def wrap_identifier(identifier: str) -> Any:
        """
        Safely wrap an identifier (e.g., table or column name) for use in SQL.
        Works with both psycopg2 and psycopg3.
        """
        return sql.Identifier(identifier)

    @staticmethod
    def wrap_literal(value: Any) -> Any:
        """
        Safely wrap a literal value for use in SQL.
        Works with both psycopg2 and psycopg3.
        """
        return sql.Literal(value)

    @staticmethod
    def compose_sql(query: str, *args: Any, **kwargs: Any) -> Any:
        """
        Safely compose an SQL query with identifiers and values.
        Works with both psycopg2 and psycopg3.
        """
        return sql.SQL(query).format(*args, **kwargs)

    @staticmethod
    def join_sql(
        separator: str,
        expressions: Sequence[sql.Composable,],
    ) -> sql.Composed:
        """
        Join composable SQL expressions using a static SQL separator.
        """

        return sql.SQL(
            separator,
        ).join(
            expressions,
        )

    @staticmethod
    def fetchone(
        query: str | sql.Composable,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ):
        with DatabaseUtils.PsycopgConnection() as connection:
            cursor = connection.cursor()

            DatabaseUtils._execute_cursor(
                cursor,
                query,
                params,
            )

            return cursor.fetchone()

    @staticmethod
    def fetchall(
        query: str | sql.Composable,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ):
        with DatabaseUtils.PsycopgConnection() as connection:
            cursor = connection.cursor()

            DatabaseUtils._execute_cursor(
                cursor,
                query,
                params,
            )

            return cursor.fetchall()

    @staticmethod
    def fetchall_dict(
        query: str | sql.Composable,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        with DatabaseUtils.PsycopgConnection() as connection:
            cursor = connection.cursor()

            DatabaseUtils._execute_cursor(
                cursor,
                query,
                params,
            )

            rows = cursor.fetchall()
            column_names = [column[0] for column in cursor.description]

        return [
            dict(
                zip(
                    column_names,
                    row,
                )
            )
            for row in rows
        ]

    @staticmethod
    def execute(
        query: str | sql.Composable,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
        session: Session | None = None,
        mode: DatabaseQueryMode | None = DatabaseQueryMode.NONE,
    ) -> None:
        """
        Execute one statement.

        A supplied SQLAlchemy session participates in the caller-owned
        transaction. Otherwise, a standalone Psycopg connection is used.
        """
        if session is not None:
            return DatabaseUtils._execute_session_cursor(
                session=session,
                query=query,
                params=params,
                mode=mode,
            )
        
        with DatabaseUtils.PsycopgConnection() as connection:
            cursor = connection.cursor()

            return DatabaseUtils._execute_cursor(
                cursor,
                query,
                params,
                mode,
            )

    @staticmethod
    def get_psycopg_connection():
        connection = psycopg.connect(
            DatabaseUtils.get_pgconf_as_psycopg_dsn(),
            **DEFAULTS_CONN_ARG,
        )

        if PSYCOPG_VERSION == 2:
            connection.set_session(
                autocommit=True,
            )

        return connection

    @staticmethod
    def read_pgservice(service_name):
        """
        Returns a config object from a pg_service name (parsed from PGSERVICEFILE).
        """

        # Path for pg_service.conf
        if os.environ.get("PGSERVICEFILE"):
            PG_CONFIG_PATH = os.environ.get("PGSERVICEFILE")
            logger.debug(f"PGSERVICEFILE:  {PG_CONFIG_PATH}")
        elif os.environ.get("PGSYSCONFDIR"):
            PG_CONFIG_PATH = os.path.join(os.environ.get("PGSYSCONFDIR"), "pg_service.conf")
            logger.debug(f"PGSYSCONFDIR:  {PG_CONFIG_PATH}")
        else:
            if os.name == "nt":  # Windows
                config_file = "pg_service.conf"
            else:  # Unix-like (Linux, macOS)
                config_file = ".pg_service.conf"
            PG_CONFIG_PATH = os.path.expanduser(f"~/{config_file}")
            logger.debug(f"PG_CONFIG_PATH:  {PG_CONFIG_PATH}")

        parsed_config = configparser.ConfigParser()
        if os.path.exists(PG_CONFIG_PATH):
            parsed_config.read(PG_CONFIG_PATH)

        if service_name not in parsed_config:
            logger.warning(f"Service `{service_name}` not found in {PG_CONFIG_PATH}.")
            return {}

        return parsed_config[service_name]

    @staticmethod
    def get_pgconf():
        """
        Returns the postgres configuration (parsed from the config.PGSERVICE service and overriden by config.PG* settings)
        """

        if DatabaseUtils.databaseConfig.PGSERVICE:
            pgconf = DatabaseUtils.read_pgservice(DatabaseUtils.databaseConfig.PGSERVICE)
        else:
            pgconf = {}

        if DatabaseUtils.databaseConfig.PGHOST:
            pgconf["host"] = DatabaseUtils.databaseConfig.PGHOST
        if DatabaseUtils.databaseConfig.PGPORT:
            pgconf["port"] = DatabaseUtils.databaseConfig.PGPORT
        if DatabaseUtils.databaseConfig.PGDATABASE:
            pgconf["dbname"] = DatabaseUtils.databaseConfig.PGDATABASE
        if DatabaseUtils.databaseConfig.PGUSER:
            pgconf["user"] = DatabaseUtils.databaseConfig.PGUSER
        if DatabaseUtils.databaseConfig.PGPASS:
            pgconf["password"] = DatabaseUtils.databaseConfig.PGPASS

        return collections.defaultdict(
            str,
            {key: str(value) for key, value in pgconf.items() if value is not None},
        )

    @staticmethod
    def get_pgconf_as_psycopg_dsn() -> list[str]:
        """Returns the pgconf as a psycopg connection string"""

        pgconf = DatabaseUtils.get_pgconf()
        parts = []
        for key in pgconf:
            parts.append(f"{key}={pgconf[key]}")
        dsn_masked_pwd = re.sub(r"(password=).+", r"\1[PASSWORD]", " ".join(parts))
        logger.debug(f"psycopg dsn: {dsn_masked_pwd}")
        return " ".join(parts)

    @staticmethod
    def disable_symbology_triggers():
        logger.info("Disable symbology triggers")
        DatabaseUtils.execute("SELECT tww_app.alter_symbology_triggers('disable');")

    @staticmethod
    def enable_symbology_triggers():
        logger.info("Enable symbology triggers")
        DatabaseUtils.execute("SELECT tww_app.alter_symbology_triggers('enable');")

    @staticmethod
    def check_symbology_triggers_enabled():
        logger.info("Check symbology triggers enabled")
        row = DatabaseUtils.fetchone("SELECT tww_app.check_symbology_triggers_enabled();")
        return row[0]

    @staticmethod
    def update_symbology():
        with DatabaseUtils.PsycopgConnection() as connection:
            cursor = connection.cursor()

            logger.info("update_wastewater_node symbology for all datasets - please be patient")
            cursor.execute("SELECT tww_app.update_wastewater_node_symbology(NULL, True);")
            logger.info("update_wastewater_structure label for all datasets - please be patient")
            cursor.execute("SELECT tww_app.update_wastewater_structure_label(NULL, True);")

    @staticmethod
    def disable_modification_triggers():
        logger.info("Disable modification triggers")
        DatabaseUtils.execute("SELECT tww_app.alter_modification_triggers('disable');")

    @staticmethod
    def enable_modification_triggers():
        logger.info("Enable modification triggers")
        DatabaseUtils.execute("SELECT tww_app.alter_modification_triggers('enable');")

    @staticmethod
    def check_modification_triggers_enabled():
        logger.info("Check if modification triggers are enabled")
        row = DatabaseUtils.fetchone("SELECT tww_app.check_modification_enabled();")
        return row[0]

    @staticmethod
    def check_oid_prefix() -> list[Issue]:
        """Check whether the oid_prefix is set up for production"""
        logger.info("Checking setup of oid prefix")
        prefixes = DatabaseUtils.fetchall("SELECT prefix FROM tww_sys.oid_prefixes WHERE active;")

        issues = []
        if len(prefixes) > 1:
            issues.append(
                Issue(
                    "More than one oid_prefix set to active. Generation of "
                    "Object-ID will not work. Set the OID prefix for your "
                    "production database to active.",
                    IssueLevel.ERROR,
                )
            )

        if len(prefixes) > 0:
            active_pref = prefixes[0][0]
            if active_pref == "ch000000":
                issues.append(
                    Issue(
                        "OID prefix set to 'ch000000'. Database not safe for production.",
                        IssueLevel.ERROR,
                    )
                )

        return issues

    @staticmethod
    def check_fk_defaults() -> list[Issue]:
        """Check whether the database is set up for production"""
        logger.info("Checking setup of default_values")

        defaults = []
        vals = []
        for item in DatabaseUtils.fetchall(
            "SELECT fieldname,value_obj_id from tww_od.default_values;"
        ):
            defaults.append(item[0])
            vals.append(item[1])

        msg_list = []
        if None in vals:
            msg_list.append(
                Issue(
                    "There is an undefined default value in tww_od.default_values",
                    IssueLevel.ERROR,
                )
            )
        elif not all(x in defaults for x in ["fk_provider", "fk_dataowner"]):
            msg_list.append(
                Issue(
                    "'fk_provider' or 'fk_dataowner' not set in tww_od.default_values",
                    IssueLevel.ERROR,
                )
            )

        return msg_list

    @staticmethod
    def refresh_network_simple():
        logger.info("Refreshing network")
        DatabaseUtils.execute("SELECT tww_app.network_refresh_network_simple();")

    @staticmethod
    def refresh_matviews():
        logger.info("Refreshing materialized views")
        DatabaseUtils.execute("SELECT tww_app.refresh_materialized_views('tww_app', NULL, True);")

    @staticmethod
    def _execute_session_cursor(
        *,
        session: Session,
        query: str | sql.Composable,
        params: (
            Sequence[
                Any,
            ]
            | Mapping[
                str,
                Any,
            ]
            | None
        ) = None,
        mode: DatabaseQueryMode | None = DatabaseQueryMode.NONE,
    ) -> None:
        """
        Execute SQL through the DBAPI connection owned by a session.

        This method does not commit, roll back or close the connection.
        Transaction ownership remains with the session's caller.
        """
        session.flush()

        sqlalchemy_connection = (
            session.connection()
        )

        dbapi_connection = (
            DatabaseUtils._dbapi_connection(
                sqlalchemy_connection,
            )
        )

        with dbapi_connection.cursor() as cursor:
            return DatabaseUtils._execute_cursor(
                cursor,
                query,
                params,
                mode,
            )

    @staticmethod
    def _dbapi_connection(
        sqlalchemy_connection,
    ):
        """
        Return the driver-level connection owned by SQLAlchemy.

        SQLAlchemy 2 exposes the DBAPI connection through
        ``driver_connection``. The ``connection`` fallback supports older
        SQLAlchemy pool proxies.
        """
        connection_fairy = (
            sqlalchemy_connection.connection
        )

        driver_connection = getattr(
            connection_fairy,
            "driver_connection",
            None,
        )

        if driver_connection is not None:
            return driver_connection

        driver_connection = getattr(
            connection_fairy,
            "connection",
            None,
        )

        if driver_connection is not None:
            return driver_connection

        raise RuntimeError(
            "Could not access the DBAPI connection "
            "owned by the SQLAlchemy session."
        )

    @staticmethod
    def _execute_cursor(
        cursor,
        query: str | sql.Composable,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
        mode: DatabaseQueryMode | None = DatabaseQueryMode.NONE,
    ) -> None:
        """
        Execute SQL with optional parameters.

        Both psycopg 3 and psycopg2 use ``%s`` placeholders for positional
        parameters. Named parameters use ``%(name)s`` placeholders.
        """
        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)

        if mode == DatabaseQueryMode.NONE:
            return None

        if mode == DatabaseQueryMode.FETCHONE:
            return cursor.fetchone()

        if mode == DatabaseQueryMode.FETCHALL:
            return cursor.fetchall()

        if mode == DatabaseQueryMode.FETCHALL_DICT:
            rows = cursor.fetchall()

            if cursor.description is None:
                return []

            column_names = [
                DatabaseUtils._column_name(
                    column,
                )
                for column in cursor.description
            ]

            return [
                dict(
                    zip(
                        column_names,
                        row,
                        strict=True,
                    )
                )
                for row in rows
            ]