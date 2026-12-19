Review Job Lifecycle
====================

Review creation and live persistence are separate operations.

#. ``create`` imports and validates the source, projects effects, classifies
   changes and creates a pending review job.
#. ``accept`` marks an eligible pending review job as accepted; it does not
   itself apply the changes to the live schema.
#. ``reject`` rejects a pending review job instead of applying it.
#. ``persist`` applies an accepted, successfully validated review job through
   ``TwwReviewApplicationService``.

A separate ``DiffPersistorHook`` is also available for application. The review
sync hook supports the review workflow. Do not rerun ``create`` merely to apply
an accepted job.

Application can span a baseline and an incremental source. These are persisted
in that order. Quarantine backups support recovery, but the complete operation
is not a single atomic transaction. If application fails, inspect job state,
backups and the persistence log before retrying. A trusted import is a distinct
workflow that bypasses review-feature generation and acceptance.
