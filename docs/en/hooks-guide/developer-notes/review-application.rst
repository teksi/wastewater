Review Application and Recovery
===============================

``DiffCreatorHook`` dispatches ``command`` values ``create``, ``accept``,
``reject`` and ``persist``. The latter three operate on an existing job; they
do not reimport the XTF. ``TwwReviewApplicationService.apply_job`` requires an
``accepted`` job and successful source validation before persistence.

``TwwReviewPersistenceService`` applies the retained baseline source first,
then the incremental source when present. It prepares quarantine phases and
invokes the quarantine-to-live importer. The importer owns its transaction;
the multi-source operation is **not** one distributed atomic transaction.

Before destructive preparation, the service backs up retained quarantine
schemas. On failure, it restores prepared quarantine schemas in reverse order.
Operators must inspect the job state and recovery results before retrying;
never assume that failure means no live phase was committed.

``TwwTrustedImportService`` is a separate no-review path. It registers a
trusted import in an applying state, prevents concurrent use of the same
quarantine schema and does not create per-class review features.
