from __future__ import annotations

import collections
import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from teksi_wastewater.hooks.adapters.tww_interlis_service_adapter import (
    TwwInterlisContext,
)
from teksi_wastewater.hooks.adapters.tww_quarantine_runner import (
    TwwQuarantineRunner,
)
from teksi_wastewater.hooks.services.tww_diff_schema_service import (
    TwwDiffSchemaService,
)
from teksi_wastewater.interlis import config
from teksi_wastewater.utils.database_utils import (
    DatabaseUtils,
)


DB_HOST = os.getenv(
    "PGHOST",
    "db",
)
DB_NAME = os.getenv(
    "PGDATABASE",
    "tww",
)
DB_USER = os.getenv(
    "PGUSER",
    "postgres",
)
DB_PASSWORD = os.getenv(
    "PGPASSWORD",
    "postgres",
)
DB_PORT = os.getenv(
    "PGPORT",
    "5432",
)

PLUGIN_ROOT = Path(
    "/usr/src/plugin",
)

TWW_TEST_LOG_DIR = Path(
    "/tmp/tww2ili",
)

DOCKERISED_TEST_DIR = (
    Path(
        __file__,
    )
    .resolve()
    .parents[
        1
    ]
)

# Existing QGIS-oriented test data. The hooks tests already run inside the
# container, so these are local filesystem paths, not Docker-host paths.
DATA_DIR = (
    DOCKERISED_TEST_DIR
    / "qgis"
    / "data"
)

# Fixtures specific to tests/dockerised/hooks.
HOOK_DATA_DIR = (
    Path(
        __file__,
    )
    .resolve()
    .parent
    / "data"
)

ORGANISATIONS_XTF = (
    HOOK_DATA_DIR
    / "test-dataset-organisations.xtf"
)

# Run the packaged hooks CLI with the same Python interpreter that runs
# pytest. In CI, this is expected to be
# /tmp/teksi-hooks-venv/bin/python.
IMPORTER_CLI_MODULE = (
    "teksi_wastewater.hooks.cli."
    "importer_exporter"
)

DB_ARGS = (
    "--pghost",
    DB_HOST,
    "--pgdatabase",
    DB_NAME,
    "--pguser",
    DB_USER,
    "--pgpass",
    DB_PASSWORD,
    "--pgport",
    DB_PORT,
)

REQUIRED_ORGANISATION_OIDS = frozenset(
    {
        "ch080qwzPR000017",
        "ch080qwzPR000018",
        "ch080qwzPR000020",
        "ch080qwzGE000001",
    }
)

_REVIEW_DIAGNOSTIC_EXAMPLE_LIMIT = 3
_REVIEW_DIAGNOSTIC_SIGNATURE_LIMIT = 5
_REVIEW_DIAGNOSTIC_REPR_LIMIT = 240


@dataclass(
    frozen=True,
    slots=True,
)
class DiffCounts:
    """
    Review-row counts for one persisted diff job.

    Counts remain separated by canonical class so a failing end-to-end test
    can report the exact classes that contributed rejected review features.
    """

    job_db_id: int

    row_counts_by_class: Mapping[
        str,
        int,
    ]

    rejected_counts_by_class: Mapping[
        str,
        int,
    ]

    @property
    def total_count(
        self,
    ) -> int:
        """
        Return the total number of persisted review features.
        """
        return sum(
            self.row_counts_by_class.values(),
        )

    @property
    def rejected_count(
        self,
    ) -> int:
        """
        Return the total number of rejected review features.
        """
        return sum(
            self.rejected_counts_by_class.values(),
        )

    @property
    def rejected_classes(
        self,
    ) -> tuple[
        str,
        ...,
    ]:
        """
        Return rejected canonical classes ordered by rejection count.
        """
        return tuple(
            class_id
            for (
                class_id,
                rejected_count,
            ) in sorted(
                self.rejected_counts_by_class.items(),
                key=lambda item: (
                    -item[
                        1
                    ],
                    item[
                        0
                    ],
                ),
            )
            if rejected_count
        )


def evaluate_diff_counts(
    *,
    diff_schema_service: TwwDiffSchemaService,
    job_db_id: int,
) -> DiffCounts:
    """
    Evaluate persisted review-row counts for one diff job.

    PostgreSQL inheritance and concrete review-table discovery are delegated
    to ``TwwDiffSchemaService`` so the test uses the same counting behavior
    as production code.
    """
    (
        row_counts_by_class,
        rejected_counts_by_class,
    ) = (
        diff_schema_service
        .review_counts_by_class(
            job_db_id=job_db_id,
        )
    )

    return DiffCounts(
        job_db_id=job_db_id,
        row_counts_by_class=dict(
            row_counts_by_class,
        ),
        rejected_counts_by_class=dict(
            rejected_counts_by_class,
        ),
    )


def format_rejected_review_diagnostics(
    counts: DiffCounts,
    *,
    schema: str = "tww_diff",
    example_limit: int = (
        _REVIEW_DIAGNOSTIC_EXAMPLE_LIMIT
    ),
    signature_limit: int = (
        _REVIEW_DIAGNOSTIC_SIGNATURE_LIMIT
    ),
) -> str:
    """
    Return concise diagnostics for rejected review features.

    The report includes, per canonical class:

    - rejected and total row counts;
    - effective operation counts;
    - changed-attribute signatures;
    - permission-finding codes;
    - validation-finding codes;
    - representative identities and old/new differences.
    """
    if not counts.rejected_classes:
        return (
            "No rejected review features."
        )

    lines = [
        (
            "Rejected review-feature "
            "diagnostics:"
        ),
    ]

    for class_id in counts.rejected_classes:
        rejected_count = (
            counts.rejected_counts_by_class[
                class_id
            ]
        )

        total_count = (
            counts.row_counts_by_class.get(
                class_id,
                0,
            )
        )

        lines.append(
            (
                f"- {class_id}: "
                f"{rejected_count}/{total_count} "
                "rejected"
            )
        )

        rows = _rejected_review_rows(
            schema=schema,
            table_name=class_id,
            job_db_id=counts.job_db_id,
        )

        if not rows:
            lines.append(
                (
                    "  no rejected rows could "
                    "be loaded from the concrete "
                    "review table"
                )
            )
            continue

        operation_counts: collections.Counter[
            str
        ] = collections.Counter()

        changed_attribute_counts: (
            collections.Counter[
                tuple[
                    str,
                    ...,
                ]
            ]
        ) = collections.Counter()

        permission_code_counts: (
            collections.Counter[
                str
            ]
        ) = collections.Counter()

        validation_code_counts: (
            collections.Counter[
                str
            ]
        ) = collections.Counter()

        for row in rows:
            operation_counts.update(
                (
                    _review_operation(
                        row,
                    ),
                )
            )

            changed_attribute_counts.update(
                (
                    _changed_attribute_signature(
                        row.get(
                            "changed_attributes",
                        )
                    ),
                )
            )

            permission_code_counts.update(
                _finding_codes(
                    row.get(
                        "permission_findings",
                    )
                )
            )

            validation_code_counts.update(
                _finding_codes(
                    row.get(
                        "validation_findings",
                    )
                )
            )

        lines.append(
            (
                "  operations: "
                + _format_counter(
                    operation_counts,
                    limit=signature_limit,
                )
            )
        )

        lines.append(
            (
                "  changed attributes: "
                + _format_attribute_signatures(
                    changed_attribute_counts,
                    limit=signature_limit,
                )
            )
        )

        if permission_code_counts:
            lines.append(
                (
                    "  permission findings: "
                    + _format_counter(
                        permission_code_counts,
                        limit=signature_limit,
                    )
                )
            )

        if validation_code_counts:
            lines.append(
                (
                    "  validation findings: "
                    + _format_counter(
                        validation_code_counts,
                        limit=signature_limit,
                    )
                )
            )

        for row in rows[
            :example_limit
        ]:
            lines.append(
                (
                    "  example: "
                    + _format_rejected_example(
                        row,
                    )
                )
            )

    return "\n".join(
        lines,
    )


def _rejected_review_rows(
    *,
    schema: str,
    table_name: str,
    job_db_id: int,
) -> list[
    dict[
        str,
        Any,
    ]
]:
    """
    Return rejected rows from one concrete review table.
    """
    query = DatabaseUtils.compose_sql(
        """
        SELECT
            identity,
            is_created,
            is_altered,
            is_deleted,
            changed_attributes,
            permission_findings,
            validation_findings
        FROM
            {schema}.{table_name}
        WHERE
            job_id = %s
            AND is_rejected
        ORDER BY
            diff_id;
        """,
        schema=DatabaseUtils.wrap_identifier(
            schema,
        ),
        table_name=(
            DatabaseUtils.wrap_identifier(
                table_name,
            )
        ),
    )

    return DatabaseUtils.fetchall_dict(
        query,
        (
            job_db_id,
        ),
    )


def _review_operation(
    row: Mapping[
        str,
        Any,
    ],
) -> str:
    """
    Return the review operation represented by boolean operation flags.
    """
    if row.get(
        "is_created",
    ):
        return "insert"

    if row.get(
        "is_altered",
    ):
        return "update"

    if row.get(
        "is_deleted",
    ):
        return "delete"

    return "unchanged"


def _changed_attribute_signature(
    changed_attributes: Any,
) -> tuple[
    str,
    ...,
]:
    """
    Return a sorted changed-attribute signature for one review feature.
    """
    normalized = _json_value(
        changed_attributes,
        default=(),
    )

    if (
        not isinstance(
            normalized,
            Sequence,
        )
        or isinstance(
            normalized,
            (
                str,
                bytes,
                bytearray,
            ),
        )
    ):
        return ()

    return tuple(
        sorted(
            str(
                attribute.get(
                    "attribute_name",
                    "<unknown>",
                )
            )
            for attribute in normalized
            if isinstance(
                attribute,
                Mapping,
            )
        )
    )


def _finding_codes(
    findings: Any,
) -> tuple[
    str,
    ...,
]:
    """
    Return finding codes from one persisted finding collection.
    """
    normalized = _json_value(
        findings,
        default=(),
    )

    if (
        not isinstance(
            normalized,
            Sequence,
        )
        or isinstance(
            normalized,
            (
                str,
                bytes,
                bytearray,
            ),
        )
    ):
        return ()

    return tuple(
        str(
            finding.get(
                "code",
                "<unknown>",
            )
        )
        for finding in normalized
        if isinstance(
            finding,
            Mapping,
        )
    )


def _format_counter(
    counter: collections.Counter,
    *,
    limit: int,
) -> str:
    """
    Format the most common counter values for CI output.
    """
    if not counter:
        return "none"

    return ", ".join(
        (
            f"{key}={count}"
        )
        for (
            key,
            count,
        ) in counter.most_common(
            limit,
        )
    )


def _format_attribute_signatures(
    counter: collections.Counter[
        tuple[
            str,
            ...,
        ]
    ],
    *,
    limit: int,
) -> str:
    """
    Format the most common changed-attribute combinations.
    """
    if not counter:
        return "none"

    return ", ".join(
        (
            (
                "+".join(
                    attributes,
                )
                if attributes
                else "<none>"
            )
            + f"={count}"
        )
        for (
            attributes,
            count,
        ) in counter.most_common(
            limit,
        )
    )


def _format_rejected_example(
    row: Mapping[
        str,
        Any,
    ],
) -> str:
    """
    Format one rejected review feature without flooding the CI log.
    """
    identity = _json_value(
        row.get(
            "identity",
        ),
        default={},
    )

    changed_attributes = _json_value(
        row.get(
            "changed_attributes",
        ),
        default=(),
    )

    differences: list[
        str
    ] = []

    if (
        isinstance(
            changed_attributes,
            Sequence,
        )
        and not isinstance(
            changed_attributes,
            (
                str,
                bytes,
                bytearray,
            ),
        )
    ):
        for attribute in changed_attributes[
            :5
        ]:
            if not isinstance(
                attribute,
                Mapping,
            ):
                continue

            differences.append(
                (
                    f"{attribute.get('attribute_name', '<unknown>')}: "
                    f"{_short_repr(attribute.get('old_value'))} -> "
                    f"{_short_repr(attribute.get('new_value'))}"
                )
            )

    permission_codes = _finding_codes(
        row.get(
            "permission_findings",
        )
    )

    validation_codes = _finding_codes(
        row.get(
            "validation_findings",
        )
    )

    return (
        f"identity={_short_repr(identity)}; "
        f"operation={_review_operation(row)}; "
        f"diffs=[{'; '.join(differences)}]; "
        f"permission={permission_codes!r}; "
        f"validation={validation_codes!r}"
    )


def _json_value(
    value: Any,
    *,
    default: Any,
) -> Any:
    """
    Return a decoded JSON value when a database driver returned text.

    Psycopg commonly decodes JSONB automatically, but this keeps the
    diagnostics usable with drivers or exports that return JSON strings.
    """
    if value is None:
        return default

    if isinstance(
        value,
        str,
    ):
        try:
            return json.loads(
                value,
            )
        except json.JSONDecodeError:
            return default

    return value


def _short_repr(
    value: Any,
    *,
    limit: int = (
        _REVIEW_DIAGNOSTIC_REPR_LIMIT
    ),
) -> str:
    """
    Return a bounded representation suitable for GitHub Actions logs.
    """
    representation = repr(
        value,
    )

    if len(
        representation,
    ) <= limit:
        return representation

    return (
        representation[
            : limit - 3
        ]
        + "..."
    )


@pytest.fixture(
    scope="session",
    autouse=True,
)
def ensure_interlis_log_dir() -> None:
    TWW_TEST_LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )


def run(
    command: Sequence[
        str,
    ],
    *,
    expected_returncode: int = 0,
    env: dict[
        str,
        str,
    ]
    | None = None,
) -> subprocess.CompletedProcess[
    str
]:
    result = subprocess.run(
        list(
            command,
        ),
        cwd=PLUGIN_ROOT,
        env=(
            env
            or os.environ.copy()
        ),
        capture_output=True,
        text=True,
        check=False,
    )

    print(
        "COMMAND"
    )
    print(
        shlex.join(
            command,
        )
    )
    print(
        "STDOUT"
    )
    print(
        result.stdout,
    )
    print(
        "STDERR"
    )
    print(
        result.stderr,
    )

    assert (
        result.returncode
        == expected_returncode
    ), (
        f"Command returned {result.returncode}; "
        f"expected {expected_returncode}.\n"
        f"Command: {shlex.join(command)}\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    return result


def run_interlis_cli(
    arguments: Sequence[
        str,
    ],
    *,
    expected_returncode: int = 0,
) -> subprocess.CompletedProcess[
    str
]:
    """
    Run the hooks CLI as an installed Python module.

    Module execution preserves the package context required by absolute
    ``teksi_wastewater`` imports.
    """
    environment = (
        os.environ.copy()
    )

    plugin_path = str(
        PLUGIN_ROOT,
    )

    existing_pythonpath = (
        environment.get(
            "PYTHONPATH",
            "",
        )
    )

    environment[
        "PYTHONPATH"
    ] = os.pathsep.join(
        path
        for path in (
            plugin_path,
            existing_pythonpath,
        )
        if path
    )

    return run(
        (
            sys.executable,
            "-m",
            IMPORTER_CLI_MODULE,
            *arguments,
        ),
        expected_returncode=(
            expected_returncode
        ),
        env=environment,
    )


@pytest.fixture(
    scope="session",
    autouse=True,
)
def wait_for_db() -> None:
    """
    Wait until PostgreSQL accepts direct container-to-container connections.
    """
    command = (
        "pg_isready",
        "-h",
        DB_HOST,
        "-p",
        DB_PORT,
        "-U",
        DB_USER,
        "-d",
        DB_NAME,
    )

    for attempt in range(
        1,
        31,
    ):
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )

        if result.stdout:
            print(
                result.stdout,
            )

        if result.stderr:
            print(
                result.stderr,
            )

        if result.returncode == 0:
            return

        if attempt < 30:
            time.sleep(
                2,
            )

    raise RuntimeError(
        (
            "Database did not become ready after "
            "60 seconds. "
            f"Command: {shlex.join(command)}"
        )
    )


@pytest.fixture(
    scope="session",
    autouse=True,
)
def configure_database(
    wait_for_db,
) -> None:
    """
    Configure DatabaseUtils for direct container-to-container access.
    """
    del wait_for_db

    DatabaseUtils.databaseConfig.PGSERVICE = (
        None
    )
    DatabaseUtils.databaseConfig.PGHOST = (
        DB_HOST
    )
    DatabaseUtils.databaseConfig.PGPORT = (
        DB_PORT
    )
    DatabaseUtils.databaseConfig.PGDATABASE = (
        DB_NAME
    )
    DatabaseUtils.databaseConfig.PGUSER = (
        DB_USER
    )
    DatabaseUtils.databaseConfig.PGPASS = (
        DB_PASSWORD
    )


@pytest.fixture(
    scope="module",
)
def clean_db_once(
    configure_database,
):
    """
    Reset adapter quarantine schemas once for the requesting test module.

    CI initializes the complete database before pytest starts. This fixture
    deliberately preserves the live ``tww_od`` state because every applied
    diff phase becomes the starting state for the next phase.
    """
    del configure_database

    schemas = [
        config.IMPORT_SCHEMA,
        config.EXPORT_SCHEMA,
    ]

    incremental_schema = getattr(
        config,
        "IMPORT_SCHEMA_INCR",
        None,
    )

    if (
        isinstance(
            incremental_schema,
            str,
        )
        and incremental_schema.strip()
        and incremental_schema
        not in schemas
    ):
        schemas.append(
            incremental_schema,
        )

    for schema_name in schemas:
        _drop_and_recreate_schema(
            schema_name,
        )

    # No teardown. The sequential workflow intentionally retains applied data.
    yield


@pytest.fixture(
    scope="module",
)
def imported_organisations(
    clean_db_once,
) -> None:
    """
    Bootstrap organisations required by the sequential diff workflow.

    The fixture is idempotent for local reruns against an initialized
    database. CI normally imports the fixture after a fresh PUM installation.
    """
    del clean_db_once

    assert (
        ORGANISATIONS_XTF.is_file()
    ), (
        "Missing organisation fixture: "
        f"{ORGANISATIONS_XTF}"
    )

    missing_before = (
        _missing_required_organisation_oids()
    )

    if missing_before:
        run_interlis_cli(
            (
                "interlis_import",
                "--xtf_file",
                str(
                    ORGANISATIONS_XTF,
                ),
                "--allow-schema-recreation",
                *DB_ARGS,
            )
        )

    missing_after = (
        _missing_required_organisation_oids()
    )

    assert not missing_after, (
        "Organisation bootstrap did not create "
        "all organisations required by the diff "
        "workflow. Missing canonical OIDs: "
        f"{sorted(missing_after)!r}."
    )


def _missing_required_organisation_oids() -> set[
    str
]:
    """
    Return required canonical organisation OIDs absent from ``tww_od``.
    """
    required_oids = tuple(
        sorted(
            REQUIRED_ORGANISATION_OIDS,
        )
    )

    if not required_oids:
        return set()

    placeholders = ", ".join(
        "%s"
        for _ in required_oids
    )

    rows = DatabaseUtils.fetchall(
        f"""
        SELECT obj_id
        FROM tww_od.organisation
        WHERE obj_id IN (
            {placeholders}
        );
        """,
        required_oids,
    )

    existing_oids = {
        str(
            row[
                0
            ]
        )
        for row in rows
    }

    return (
        set(
            required_oids,
        )
        - existing_oids
    )


def _drop_and_recreate_schema(
    schema_name: str,
) -> None:
    """
    Recreate one known quarantine schema using quoted SQL identifiers.
    """
    assert schema_name, (
        "Schema name must not be empty."
    )

    drop_schema = (
        DatabaseUtils.compose_sql(
            (
                "DROP SCHEMA IF EXISTS "
                "{} CASCADE;"
            ),
            DatabaseUtils.wrap_identifier(
                schema_name,
            ),
        )
    )

    create_schema = (
        DatabaseUtils.compose_sql(
            "CREATE SCHEMA {};",
            DatabaseUtils.wrap_identifier(
                schema_name,
            ),
        )
    )

    DatabaseUtils.execute(
        drop_schema,
    )

    DatabaseUtils.execute(
        create_schema,
    )


@pytest.fixture(
    scope="module",
)
def quarantine_runner() -> TwwQuarantineRunner:
    return TwwQuarantineRunner()


@pytest.fixture(
    scope="module",
)
def interlis_context() -> TwwInterlisContext:
    organisations_file = (
        DATA_DIR
        / "minimal-dataset-organisation-arbon-only.xtf"
    )

    assert (
        organisations_file.is_file()
    ), (
        "Missing organisation fixture: "
        f"{organisations_file}"
    )

    return TwwInterlisContext(
        schema=config.IMPORT_SCHEMA,
        srid=2056,
        logs_next_to_file=False,
        filter_nulls=True,
        import_orgs=True,
        orgs_path=organisations_file,
        allow_schema_recreation=True,
    )