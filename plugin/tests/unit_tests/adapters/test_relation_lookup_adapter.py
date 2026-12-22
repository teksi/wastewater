from __future__ import annotations

from unittest.mock import Mock

from teksi_wastewater.hooks.adapters.tww_relation_lookup_adapter import (
    TwwRelationLookupAdapter,
)
from teksi_wastewater.interlis.interlis_model_mapping.model_tww_od import (
    ModelTwwOd,
)


def test_constructor_uses_session_manager():
    manager = Mock()
    adapter = TwwRelationLookupAdapter(
        schema="tww_od", session_manager=manager, classes_provider=ModelTwwOd().classes
    )
    assert adapter.schema == "tww_od"
    assert adapter.session_manager is manager


def test_clear_cache():
    adapter = TwwRelationLookupAdapter(
        schema="tww_od", session_manager=Mock(), classes_provider=ModelTwwOd().classes
    )
    adapter._canonical_objects_cache[("reach", "obj_id")] = ()
    adapter.clear_cache()
    assert adapter._canonical_objects_cache == {}
