Canonical-View Projection
=========================

The current integration implements ``TwwCanonicalViewEffectProjector`` and
injects it into ``TwwQuarantineEffectProjector``. The quarantine projector
chooses between attribute-backed and projection-backed class mappings using
``class_mapping.is_attribute_backed`` and ``is_projection_backed``.

A projection-backed class is processed as a complete source-class projection.
The canonical-view projector uses ``TwwProjectionContext`` with resolved source
references, canonical rows, canonical OIDs and value candidates. It supports
AG-XX-specific projections including ``GepKnoten``, ``GepHaltung`` and
``Ueberlauf``/``Foerderaggregat`` paths.

The projection context resolves database-dependent information before projecting
individual rows. Source ``t_id`` references must be converted to canonical
identities before constructing effects. Generated effects are returned through
``EffectProjectionResult`` and combined into the quarantine effect document.

Do not document this path as a SQL JSONB function invocation. The generic JSONB
effect representation remains relevant, but execution is through the injected
projector in this implementation.

Tests should cover source-reference lookup, absent or ambiguous references,
canonical lookup, source-to-canonical identity conversion, value candidates,
source-class alignment and null-versus-omitted effects.
