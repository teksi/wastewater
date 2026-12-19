from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, case, func, inspect, join, or_, select
from sqlalchemy.orm import ColumnProperty
from sqlalchemy.sql import ColumnElement
from teksi_hooks.capabilities.relation_lookup import (
    RelationLookupCapability,
)
from teksi_hooks.models.canonical_object import (
    CanonicalObject,
    CanonicalObjectIdentity,
)
from teksi_wastewater.hooks.adapters.tww_session_manager import (
    TwwSessionManager,
)


@dataclass(
    slots=True,
)
class TwwRelationLookupAdapter(
    RelationLookupCapability,
):
    """
    ORM-backed TEKSI Wastewater relation lookup implementation.

    The adapter resolves canonical relationships and current canonical objects
    through the reflected canonical ORM model (``ModelTwwOd``).

    Reads are issued as SQLAlchemy column-level selects against the live
    session of a managed projection scope. Joined-table inheritance is
    resolved by the ORM itself: inherited attributes such as
    ``fk_dataowner``, ``fk_provider``, ``fk_owner``, and ``fk_operator``
    physically stored on superclass tables (for example
    ``wastewater_structure`` or ``wastewater_networkelement``) are returned
    on subclass objects exactly as the heritage importer persists them.

    Because canonical values span several physical tables, every statement
    carries an explicit ``FROM`` expression joining the inheritance chain of
    the mapped class. Without it, a select mixing child and parent columns
    would render an implicit cross join.

    Geometry columns are returned as GeoAlchemy2 spatial values, in parity
    with the canonical ORM staging layer. When callers only need scalar
    attributes (for example rights evaluation), ``include_geometry=False``
    avoids loading heavy geometry payloads at scale.

    The adapter does not commit, roll back, or close sessions or underlying
    connections. Session lifecycle is owned by ``TwwSessionManager``.
    """

    schema: str

    session_manager: TwwSessionManager = field(
        repr=False,
    )

    classes_provider: Callable[[], Mapping[str, type]]

    logger: logging.Logger = field(
        default_factory=lambda: logging.getLogger(
            __name__,
        ),
        repr=False,
    )

    _canonical_objects_cache: dict[
        tuple[
            str,
            str,
            str,
            str,
            Any,
        ],
        tuple[
            CanonicalObjectIdentity,
            ...,
        ],
    ] = field(
        default_factory=dict,
        init=False,
        repr=False,
    )

    _class_cache: dict[
        str,
        type,
    ] = field(
        default_factory=dict,
        init=False,
        repr=False,
    )

    def clear_cache(
        self,
    ) -> None:
        """
        Clear lookup results and resolved classes.
        """

        self._canonical_objects_cache.clear()
        self._class_cache.clear()

    def canonical_objects(
        self,
        local_class_id: str,
        related_class_id: str,
        local_attribute: str,
        related_attribute: str,
        value: Any,
    ) -> Sequence[CanonicalObjectIdentity,]:
        """
        Return related canonical object identities.

        Results are cached for the lifetime of this relation-lookup adapter.
        Missing results are cached as empty tuples.

        ``local_class_id`` and ``local_attribute`` remain part of the cache key
        because they describe the semantic relation being evaluated, even
        though the lookup only uses the related side.
        """

        cache_key = (
            local_class_id,
            related_class_id,
            local_attribute,
            related_attribute,
            value,
        )

        cached = self._canonical_objects_cache.get(
            cache_key,
        )

        if cached is not None:
            return cached

        related_class = self._mapped_class(
            related_class_id,
        )

        related_mapper = inspect(
            related_class,
        )

        related_attribute_property = self._column_property(
            related_class,
            related_attribute,
        )

        identity_attribute = self._column_property(
            related_class,
            "obj_id",
        )

        statement = (
            select(
                identity_attribute.expression,
            )
            .select_from(
                self._mapper_from(
                    related_mapper,
                )
            )
            .where(
                related_attribute_property.expression == value,
            )
        )

        with self.session_manager.projection_scope() as session_context:
            obj_ids = session_context.live.scalars(
                statement,
            ).all()

        result = tuple(
            CanonicalObjectIdentity(
                class_id=related_class_id,
                attributes={
                    "obj_id": obj_id,
                },
            )
            for obj_id in obj_ids
        )

        self._canonical_objects_cache[cache_key] = result

        return result

    def current_object(
        self,
        identity: CanonicalObjectIdentity,
    ) -> CanonicalObject | None:
        """
        Return the current canonical object matching an identity.

        Identity attributes are excluded from the returned object values
        because they are already represented by
        ``CanonicalObject.identity``.
        """

        self.logger.debug(
            "Fetching current canonical object: " "class_id=%r, identity_attributes=%r.",
            identity.class_id,
            dict(
                identity.attributes,
            ),
        )

        return self.current_objects(
            (identity,),
        ).get(
            identity.key(),
        )

    def current_objects(
        self,
        identities: Sequence[CanonicalObjectIdentity,],
        *,
        batch_size: int = 2000,
        include_geometry: bool = True,
    ) -> dict[
        tuple,
        CanonicalObject | None,
    ]:
        """
        Return current canonical objects for several identities.

        Results are keyed by ``CanonicalObjectIdentity.key()`` because an
        identity may contain a mutable and unhashable attribute mapping.

        Identities are grouped by canonical class and identity-attribute
        shape. Each group is loaded in batches. Single-``obj_id`` identity
        shapes use an ``IN`` predicate; other shapes use one disjunction of
        ``IS NOT DISTINCT FROM`` conjunctions per identity, preserving the
        previous null-safe matching semantics.

        Missing canonical objects are represented by ``None``.

        ``include_geometry=False`` omits geometry-typed columns from the
        loaded values. Callers that only evaluate scalar attributes should
        prefer this at scale; callers that compare geometry updates must
        load with the default.
        """

        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero.")

        identities_by_key: dict[
            tuple,
            CanonicalObjectIdentity,
        ] = {}

        for identity in identities:
            if not identity.attributes:
                raise ValueError(
                    "Canonical object identity must contain at "
                    "least one attribute for class "
                    f"{identity.class_id!r}."
                )

            identity_key = identity.key()

            existing_identity = identities_by_key.get(
                identity_key,
            )

            if existing_identity is not None and existing_identity != identity:
                raise ValueError(
                    "Several canonical identities produced the "
                    f"same identity key {identity_key!r}."
                )

            identities_by_key[identity_key] = identity

        results: dict[
            tuple,
            CanonicalObject | None,
        ] = {identity_key: None for identity_key in identities_by_key}

        if not identities_by_key:
            return results

        identities_by_lookup_shape: dict[
            tuple[
                str,
                tuple[
                    str,
                    ...,
                ],
            ],
            list[CanonicalObjectIdentity,],
        ] = {}

        for identity in identities_by_key.values():
            identity_attribute_names = tuple(
                sorted(
                    identity.attributes,
                )
            )

            lookup_shape = (
                identity.class_id,
                identity_attribute_names,
            )

            identities_by_lookup_shape.setdefault(
                lookup_shape,
                [],
            ).append(
                identity,
            )

        with self.session_manager.projection_scope() as session_context:
            session = session_context.live

            for (
                class_id,
                identity_attribute_names,
            ), grouped_identities in identities_by_lookup_shape.items():
                for batch_start in range(
                    0,
                    len(
                        grouped_identities,
                    ),
                    batch_size,
                ):
                    identity_batch = grouped_identities[batch_start : batch_start + batch_size]

                    batch_results = self._current_objects_batch(
                        session=session,
                        class_id=class_id,
                        identity_attribute_names=(identity_attribute_names),
                        identities=identity_batch,
                        include_geometry=include_geometry,
                    )

                    results.update(
                        batch_results,
                    )

        self.logger.debug(
            "Loaded %s canonical objects for %s requested " "identities using %s lookup groups.",
            sum(result is not None for result in results.values()),
            len(
                results,
            ),
            len(
                identities_by_lookup_shape,
            ),
        )

        return results

    def _current_objects_batch(
        self,
        *,
        session,
        class_id: str,
        identity_attribute_names: tuple[
            str,
            ...,
        ],
        identities: Sequence[CanonicalObjectIdentity,],
        include_geometry: bool,
    ) -> dict[
        tuple,
        CanonicalObject | None,
    ]:
        """
        Load one batch sharing a canonical class and identity shape.
        """

        if not identities:
            return {}

        if not identity_attribute_names:
            raise ValueError(
                "Bulk canonical lookup requires at least one "
                f"identity attribute for class {class_id!r}."
            )

        mapped_class = self._mapped_class(
            class_id,
        )

        mapper = inspect(
            mapped_class,
        )

        identity_properties = [
            self._column_property(
                mapped_class,
                attribute_name,
            )
            for attribute_name in identity_attribute_names
        ]

        selected: list[
            tuple[
                str,
                Any,
            ]
        ] = [
            (
                attribute_name,
                column_property.expression,
            )
            for (
                attribute_name,
                column_property,
            ) in zip(
                identity_attribute_names,
                identity_properties,
                strict=True,
            )
        ]

        last_modification_property = mapper.attrs.get(
            "last_modification",
        )

        if isinstance(
            last_modification_property,
            ColumnProperty,
        ):
            selected.append(
                (
                    "last_modification",
                    last_modification_property.expression,
                ),
            )

        for column_property in mapper.column_attrs:
            attribute_name = column_property.key

            if attribute_name in identity_attribute_names or attribute_name == "last_modification":
                continue

            if self._is_geometry(
                column_property,
            ):
                if not include_geometry:
                    continue

                expression = self._harmonize_geometry(
                    column_property,
                )
            else:
                expression = column_property.expression

            selected.append(
                (
                    attribute_name,
                    expression,
                ),
            )

        statement = select(*(expression for _, expression in selected)).select_from(
            self._mapper_from(
                mapper,
            )
        )

        if identity_attribute_names == ("obj_id",):
            statement = statement.where(
                identity_properties[0].expression.in_(
                    [identity.attributes["obj_id"] for identity in identities]
                ),
            )

        else:
            statement = statement.where(
                or_(
                    *(
                        and_(
                            *(
                                column_property.expression.is_not_distinct_from(
                                    identity.attributes[attribute_name]
                                )
                                for (
                                    attribute_name,
                                    column_property,
                                ) in zip(
                                    identity_attribute_names,
                                    identity_properties,
                                    strict=True,
                                )
                            )
                        )
                        for identity in identities
                    )
                ),
            )

        self.logger.debug(
            "Bulk-loading %s canonical objects from %r.%r " "using identity attributes %r.",
            len(
                identities,
            ),
            self.schema,
            class_id,
            identity_attribute_names,
        )

        column_names = tuple(name for name, _ in selected)

        identities_by_values: dict[
            tuple,
            CanonicalObjectIdentity,
        ] = {}

        for identity in identities:
            if identity.class_id != class_id:
                raise ValueError(
                    "Bulk canonical lookup received an identity "
                    f"for class {identity.class_id!r} in a "
                    f"{class_id!r} batch."
                )

            values_key = tuple(
                identity.attributes[attribute_name] for attribute_name in identity_attribute_names
            )

            existing_identity = identities_by_values.get(
                values_key,
            )

            if existing_identity is not None and existing_identity != identity:
                raise ValueError(
                    "Several canonical identities produced the "
                    f"same identity values {values_key!r}."
                )

            identities_by_values[values_key] = identity

        results: dict[
            tuple,
            CanonicalObject | None,
        ] = {identity.key(): None for identity in identities}

        matched_values_keys: set[tuple,] = set()

        for result_row in session.execute(
            statement,
        ):
            values_key = tuple(
                result_row[index]
                for index in range(
                    len(
                        identity_attribute_names,
                    )
                )
            )

            identity = identities_by_values.get(
                values_key,
            )

            if identity is None:
                raise RuntimeError(
                    "Bulk canonical object query returned an "
                    f"unexpected identity {values_key!r} for "
                    f"class {class_id!r}."
                )

            if values_key in matched_values_keys:
                raise ValueError(
                    "Canonical identity matched several live "
                    f"rows for class {class_id!r}: "
                    f"{dict(identity.attributes)!r}."
                )

            matched_values_keys.add(
                values_key,
            )

            row = dict(
                zip(
                    column_names,
                    result_row,
                    strict=True,
                )
            )

            values = {
                key: value
                for (
                    key,
                    value,
                ) in row.items()
                if (key not in identity_attribute_names and key != "last_modification")
            }

            results[identity.key()] = CanonicalObject(
                identity=identity,
                values=values,
                last_modification=row.get(
                    "last_modification",
                ),
            )

        return results

    @staticmethod
    def _mapper_from(
        mapper,
    ):
        """
        Return the explicit FROM expression selecting against one mapper.

        For mappers using joined-table inheritance, the chain from the local
        table to the inheritance root is joined on each mapper's inherit
        condition. Without an explicit FROM, a select mixing child and parent
        columns renders an implicit cross join, repeating every matched child
        row once per parent row.
        """

        selectable = mapper.local_table

        current_mapper = mapper

        while current_mapper.inherits is not None:
            parent_mapper = current_mapper.inherits

            onclause = current_mapper.inherit_condition

            if onclause is None:
                onclause = TwwRelationLookupAdapter._shared_key_join(
                    child_table=current_mapper.local_table,
                    parent_table=parent_mapper.local_table,
                )

                TwwRelationLookupAdapter._warn_inherit_condition_fallback(
                    mapper=current_mapper,
                )

            selectable = join(
                selectable,
                parent_mapper.local_table,
                onclause,
            )

            current_mapper = parent_mapper

        return selectable

    @staticmethod
    def _shared_key_join(
        *,
        child_table,
        parent_table,
    ):
        """
        Fall back to a primary-key equality join between child and parent.

        This is only used when a mapper has no inherit condition, which
        should not occur for correctly configured joined-table inheritance.
        """

        conditions = [
            child_column == parent_table.c[child_column.name]
            for child_column in child_table.columns
            if child_column.name in parent_table.c
            and parent_table.c[child_column.name].primary_key
        ]

        if not conditions:
            raise RuntimeError(
                "Cannot join inherited table "
                f"{child_table.fullname!r} to "
                f"{parent_table.fullname!r}: no shared "
                "primary-key column found."
            )

        return and_(
            *conditions,
        )

    def _warn_inherit_condition_fallback(
        self,
        *,
        mapper,
    ) -> None:
        """
        Warn when a mapper lacks an explicit inherit condition.

        The relation-context provider's inheritance detection also degrades
        without an inherit condition, so this situation deserves attention.
        """

        self.logger.warning(
            "Canonical mapper %r has no inherit condition; "
            "falling back to shared primary-key join.",
            mapper.class_.__name__,
        )

    def _mapped_class(
        self,
        class_id: str,
    ) -> type:
        """
        Return the canonical ORM class for a canonical class identifier.

        The canonical class identifier corresponds to the physical table
        name in the canonical schema, matching
        dictionary_od_table.tablename.
        """

        cached = self._class_cache.get(
            class_id,
        )

        if cached is not None:
            return cached

        registry = self._orm_registry()

        matching_mappers = [
            orm_mapper
            for orm_mapper in registry.mappers
            if orm_mapper.local_table is not None
            and orm_mapper.local_table.name == class_id
            and orm_mapper.local_table.schema == self.schema
        ]

        if not matching_mappers:
            raise ValueError(
                f"No canonical ORM class is mapped to table " f"{self.schema!r}.{class_id!r}."
            )

        if (
            len(
                matching_mappers,
            )
            > 1
        ):
            raise RuntimeError(
                "Several canonical ORM classes map to table " f"{self.schema!r}.{class_id!r}."
            )

        mapped_class = matching_mappers[0].class_

        self._class_cache[class_id] = mapped_class

        return mapped_class

    def _orm_registry(self):
        """
        Return the declarative registry of the canonical ORM model.

        Tolerates ``classes_provider`` being a callable (bound
        ``ModelBase.classes`` method), the automap ``Properties``
        collection returned by that method, or any Mapping of class ids
        to mapped classes.
        """

        source = self.classes_provider

        classes = source() if callable(source) else source

        if not classes:
            raise RuntimeError("The canonical ORM model has no mapped classes.")

        sample = None

        values = getattr(
            classes,
            "values",
            None,
        )

        if callable(
            values,
        ):
            try:
                sample = next(
                    iter(
                        values(),
                    )
                )

            except (
                StopIteration,
                TypeError,
            ):
                sample = None

        if sample is None:
            for entry in classes:
                if isinstance(
                    entry,
                    type,
                ):
                    sample = entry

                    break

                try:
                    candidate = classes[entry]

                except (
                    TypeError,
                    KeyError,
                ):
                    continue

                if isinstance(
                    candidate,
                    type,
                ):
                    sample = candidate

                    break

        if sample is None or not isinstance(
            sample,
            type,
        ):
            raise RuntimeError(
                "Could not obtain a sample canonical ORM class " "from the classes provider."
            )

        return inspect(
            sample,
        ).registry

    def _column_property(
        self,
        mapped_class: type,
        attribute_name: str,
    ) -> ColumnProperty:
        """
        Return the column property for one canonical attribute.

        Inherited attributes are resolved through the subclass mapper,
        mirroring the heritage importer semantics.
        """

        column_property = inspect(
            mapped_class,
        ).attrs.get(
            attribute_name,
        )

        if isinstance(
            column_property,
            ColumnProperty,
        ):
            return column_property

        raise ValueError(
            "Canonical class "
            f"{mapped_class.__name__!r} has no column "
            f"attribute {attribute_name!r}."
        )

    @staticmethod
    def _is_geometry(
        column_property: ColumnProperty,
    ) -> bool:
        """
        Return whether the property maps a PostGIS geometry column.
        """

        return any(
            hasattr(
                column.type,
                "geometry_type",
            )
            for column in column_property.columns
        )

    def _harmonize_geometry(
        self,
        column_property: ColumnProperty,
    ) -> ColumnElement:
        """
        Return a harmonized PostGIS geometry column, snapped to 1 mm and in 2D.
        This equals the precision in the INTERLIS definitions
        """
        return self._normalized_geometry_expression(column_property.expression)

    def _normalized_geometry_expression(
        self,
        column: ColumnElement,
    ) -> ColumnElement:
        geometry_2d = func.ST_Force2D(column)

        return func.ST_AsEWKB(
            case(
                (
                    func.ST_HasArc(column),
                    geometry_2d,
                ),
                else_=func.ST_SnapToGrid(
                    geometry_2d,
                    0.001,
                ),
            ),
            "NDR",
        )
