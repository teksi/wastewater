from __future__ import annotations

import shlex
from pathlib import Path

import pytest
from teksi_wastewater.hooks.adapters.tww_database_connection_factory import (
    TwwDatabaseConnectionFactory,
)
from teksi_wastewater.hooks.services.tww_diff_schema_service import (
    TwwDiffSchemaService,
)
from teksi_wastewater.utils.database_utils import (
    DatabaseUtils,
)

from ..helpers import (
    run_cli,
    run_interlis_import,
)
from .conftest import (
    DiffCounts,
    evaluate_diff_counts,
    format_rejected_review_diagnostics,
)


pytestmark = pytest.mark.no_qgis


DATA_DIR = (
    Path(
        __file__,
    ).parent
    / "data"
)

CONFIG_DIR = (
    Path(
        __file__,
    ).parent
    / "config"
)

ORGS_XTF = (
    DATA_DIR
    / "test-dataset-organisations.xtf"
)

BASELINE_DSS_XTF = (
    DATA_DIR
    / "test_baseline_import_DSS_2020_1_LV95.xtf"
)

BASELINE_AGXX_XTF = (
    DATA_DIR
    / "test_baseline_Genereller_Entwaesserungsplan_AG.xtf"
)

DIFF_CLI_PATH = Path(
    "/usr/src/plugin/"
    "teksi_wastewater/"
    "hooks/"
    "cli/"
    "diff_cli.py"
)

DBW_WI = "ch080qwzPR000017"
DBW_GEP = "ch080qwzPR000020"
FI_BU = "ch080qwzGE000001"
DATAOWNER_OID = "ch080qwzPR000018"

BASELINE_JOB_ID = (
    "pytest-trusted-baseline"
)

DB_ARGS = (
    "--pghost",
    "db",
    "--pgdatabase",
    "tww",
    "--pguser",
    "postgres",
    "--pgpass",
    "postgres",
    "--pgport",
    "5432",
)


@pytest.fixture(
    scope="module",
)
def connection_factory(
) -> TwwDatabaseConnectionFactory:
    """
    Return the database connection factory used by the diff-schema service.
    """
    return TwwDatabaseConnectionFactory()


@pytest.fixture(
    scope="module",
)
def diff_schema_service(
    connection_factory: TwwDatabaseConnectionFactory,
) -> TwwDiffSchemaService:
    """
    Return the diff-schema service used for persisted review diagnostics.
    """
    return TwwDiffSchemaService(
        connection_factory=connection_factory,
    )


def run_diff_cli(
    *arguments: str,
) -> None:
    """
    Run one command through the TWW diff-review CLI.
    """
    run_cli(
        shlex.join(
            [
                *arguments,
                *DB_ARGS,
            ]
        ),
        DIFF_CLI_PATH,
    )


def create_review_job(
    *,
    job_id: str,
    provider_oid: str,
    xtf_file: Path | None = None,
    incremental_xtf: Path | None = None,
    auto_apply: bool = False,
    skip_rights_evaluation: bool = False,
) -> None:
    """
    Create or replace one review job.

    A job may contain a base source, an incremental source, or both.
    """
    arguments = [
        "create",
        "--job-id",
        job_id,
        "--job-mode",
        "replace",
        "--provider-oid",
        provider_oid,
        "--dataowner-oid",
        DATAOWNER_OID,
        "--rights-profile",
        "CI",
        "--hook-config-dir",
        str(
            CONFIG_DIR,
        ),
        "--supersede-existing-diff-jobs",
    ]

    if xtf_file is not None:
        arguments += [
            "--xtf-input",
            str(
                xtf_file,
            ),
        ]

    if incremental_xtf is not None:
        arguments += [
            "--incremental-xtf",
            str(
                incremental_xtf,
            ),
        ]

    arguments += [
        "--orgs-path",
        str(
            ORGS_XTF,
        ),
    ]

    if skip_rights_evaluation:
        arguments.append(
            "--skip_rights_evaluation",
        )

    if auto_apply:
        arguments.append(
            "--auto-apply",
        )

    run_diff_cli(
        *arguments,
    )


def accept_job(
    job_id: str,
) -> None:
    """
    Accept one pending review job through the CLI.
    """
    run_diff_cli(
        "accept",
        "--job-id",
        job_id,
    )


def persist_job(
    job_id: str,
) -> None:
    """
    Persist one accepted review job through the CLI.
    """
    run_diff_cli(
        "persist",
        "--job-id",
        job_id,
        "--rights-profile",
        "CI",
        "--hook-config-dir",
        str(
            CONFIG_DIR,
        ),
    )


def assert_baseline_imported() -> None:
    """
    Assert that the trusted baseline populated canonical data.
    """
    row = DatabaseUtils.fetchone(
        """
        SELECT count(*)
        FROM tww_od.wastewater_structure;
        """
    )

    assert row is not None, (
        "Could not count wastewater structures "
        "after the DSS baseline import."
    )

    assert row[
        0
    ] > 0, (
        "The DSS baseline did not create "
        "wastewater structures."
    )

    row = DatabaseUtils.fetchone(
        """
        SELECT count(*)
        FROM tww_od.reach;
        """
    )

    assert row is not None, (
        "Could not count reaches after the "
        "DSS baseline import."
    )

    assert row[
        0
    ] > 0, (
        "The DSS baseline did not create reaches."
    )


def job_row(
    job_id: str,
) -> tuple:
    """
    Return the authoritative metadata row for one review job.

    Column positions:

    0: database ID
    1: external job ID
    2: job status
    3: validation success
    4: metadata
    """
    rows = DatabaseUtils.fetchall(
        """
        SELECT
            id,
            job_id,
            job_status,
            validation_success,
            metadata
        FROM
            tww_diff.tww_metadata
        WHERE
            job_id = %s;
        """,
        (
            job_id,
        ),
    )

    assert len(
        rows,
    ) == 1, (
        f"Expected one metadata row for "
        f"{job_id!r}, found {len(rows)}."
    )

    return rows[
        0
    ]


def assert_job_status(
    job_id: str,
    expected_status: str,
) -> None:
    """
    Assert one review job's authoritative lifecycle status.
    """
    row = job_row(
        job_id,
    )

    actual_status = row[
        2
    ]

    assert (
        actual_status
        == expected_status
    ), (
        f"Expected job {job_id!r} to "
        f"have status {expected_status!r}, "
        f"got {actual_status!r}."
    )


def assert_source_metadata(
    job_id: str,
    *,
    base_xtf: Path,
    incremental_xtf: Path,
) -> None:
    """
    Assert that base and incremental source metadata remain distinct.
    """
    row = job_row(
        job_id,
    )

    metadata = row[
        4
    ]

    assert (
        metadata[
            "base_import_schema"
        ]
        == "tww_app_xtf2pg"
    )

    assert (
        metadata[
            "incremental_import_schema"
        ]
        == "tww_app_xtf2pg_incr"
    )

    assert (
        Path(
            metadata[
                "base_source_xtf"
            ]
        ).name
        == base_xtf.name
    )

    assert (
        Path(
            metadata[
                "incremental_source_xtf"
            ]
        ).name
        == incremental_xtf.name
    )


def review_counts(
    *,
    diff_schema_service: TwwDiffSchemaService,
    job_id: str,
) -> DiffCounts:
    """
    Return persisted review-feature counts for one external job ID.
    """
    job_db_id = job_row(
        job_id,
    )[
        0
    ]

    return evaluate_diff_counts(
        diff_schema_service=(
            diff_schema_service
        ),
        job_db_id=job_db_id,
    )


def assert_pending_permitted_job(
    diff_schema_service: TwwDiffSchemaService,
    job_id: str,
) -> None:
    """
    Assert that one pending review job contains permitted changes.

    Rejected review features are reported by canonical class, operation,
    changed-attribute signature, finding code, and representative values.
    """
    row = job_row(
        job_id,
    )

    job_status = row[
        2
    ]

    validation_success = row[
        3
    ]

    assert (
        job_status
        == "pending"
    ), (
        f"Expected job {job_id!r} to be "
        f"pending, got {job_status!r}."
    )

    assert (
        validation_success
        is True
    ), (
        f"Expected validation to succeed "
        f"for job {job_id!r}, got "
        f"{validation_success!r}."
    )

    counts = review_counts(
        diff_schema_service=(
            diff_schema_service
        ),
        job_id=job_id,
    )

    assert (
        counts.total_count
        > 0
    ), (
        f"Job {job_id!r} did not produce "
        "review rows."
    )

    if counts.rejected_count:
        diagnostics = (
            format_rejected_review_diagnostics(
                counts,
            )
        )

        pytest.fail(
            (
                f"Expected job {job_id!r} to "
                "be fully permitted, but "
                f"{counts.rejected_count} of "
                f"{counts.total_count} rows "
                "were rejected.\n\n"
                f"{diagnostics}"
            ),
            pytrace=False,
        )


def create_and_apply_phase(
    *,
    diff_schema_service: TwwDiffSchemaService,
    allowed_provider: str,
    phase_identifier: str,
) -> None:
    """
    Create, accept and persist one permitted phase job.

    Each expensive XTF pair is imported and projected only once.
    Provider-right permutations belong in focused rights-evaluator tests
    rather than repeated end-to-end CLI imports.
    """
    base_xtf = (
        DATA_DIR
        / (
            f"test_{phase_identifier}_"
            "DSS_2020_1_LV95.xtf"
        )
    )

    incremental_xtf = (
        DATA_DIR
        / (
            f"test_{phase_identifier}_"
            "Genereller_Entwaesserungsplan_AG.xtf"
        )
    )

    job_id = (
        f"pytest-{phase_identifier}-job-"
        f"{allowed_provider}"
    )

    create_review_job(
        job_id=job_id,
        xtf_file=base_xtf,
        provider_oid=allowed_provider,
        incremental_xtf=incremental_xtf,
    )

    assert_pending_permitted_job(
        diff_schema_service,
        job_id,
    )

    assert_source_metadata(
        job_id,
        base_xtf=base_xtf,
        incremental_xtf=incremental_xtf,
    )

    accept_job(
        job_id,
    )

    assert_job_status(
        job_id,
        "accepted",
    )

    persist_job(
        job_id,
    )

    assert_job_status(
        job_id,
        "applied",
    )


@pytest.fixture(
    scope="module",
)
def imported_dss_baseline(
    imported_organisations,
) -> None:
    """
    Import the trusted DSS baseline before incremental review application.
    """
    del imported_organisations

    run_interlis_import(
        BASELINE_DSS_XTF,
        host_data_dir=DATA_DIR,
        container_data_dir=DATA_DIR,
    )

    assert_baseline_imported()


@pytest.fixture(
    scope="module",
)
def agxx_diff_applied(
    imported_dss_baseline,
) -> None:
    """
    Apply an incremental-only AGXX review job against the live DSS baseline.
    """
    del imported_dss_baseline

    create_review_job(
        job_id=BASELINE_JOB_ID,
        provider_oid=DBW_WI,
        incremental_xtf=BASELINE_AGXX_XTF,
        skip_rights_evaluation=True,
        auto_apply=True,
    )

    assert_job_status(
        BASELINE_JOB_ID,
        "applied",
    )

    row = DatabaseUtils.fetchone(
        """
        SELECT count(*)
        FROM tww_od.agxx_building_group;
        """
    )

    assert row is not None, (
        "Could not count AGXX building groups "
        "after applying the AGXX baseline."
    )

    assert row[
        0
    ] > 0, (
        "The AGXX baseline did not populate "
        "agxx_building_group."
    )


def test_diff_import_workflow(
    agxx_diff_applied,
    diff_schema_service: TwwDiffSchemaService,
) -> None:
    """
    Exercise trusted baseline and three permitted review lifecycles.
    """
    del agxx_diff_applied

    create_and_apply_phase(
        diff_schema_service=(
            diff_schema_service
        ),
        allowed_provider=DBW_WI,
        phase_identifier="phase1_dbw_wi",
    )

    create_and_apply_phase(
        diff_schema_service=(
            diff_schema_service
        ),
        allowed_provider=DBW_GEP,
        phase_identifier="phase2_dbw_gep",
    )

    create_and_apply_phase(
        diff_schema_service=(
            diff_schema_service
        ),
        allowed_provider=FI_BU,
        phase_identifier="phase3_fi_bu",
    )