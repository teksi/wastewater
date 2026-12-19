JSONB Mapping
=============

Complex source mappings can produce canonical effects through a projection-backed
class mapping. The current TWW integration includes a Python
``TwwCanonicalViewEffectProjector`` for canonical-view projections. Do not
assume that every complex mapping is executed by a row-level SQL function.

The JSON payload below illustrates the generic effect-document contract. It is
not evidence that the current projector calls a SQL function for each row.

Effect kinds
------------

``update_attribute``
   Updates one canonical attribute.

``enforce_exists``
   Enforces a row exists without overwriting existing attribute values.

``enforce_not_exists``
   Enforces a row does not exist without overwriting existing attribute values.

Example
-------

.. code-block:: json

   {
     "version": 1,
     "source": {
       "model": "agxx",
       "class_id": "GepKnoten",
       "object_id": "ch123456AG987654"
     },
     "effects": [
        {
          "kind": "update_attribute",
          "identity": {
            "class_id": "agxx_wastewater_node",
            "attributes": {
              "fk_wastewater_node": "ch123456AG987654"
            }
          },
          "attribute_id": "ag64_function",
          "value": 1234
        },
        {
          "kind": "enforce_exists",
          "identity": {
            "class_id": "agxx_wastewater_node",
            "attributes": {
              "fk_wastewater_node": "ch123456AG876543"
            }
          }
        },
        {
          "kind": "enforce_not_exists",
          "identity": {
            "class_id": "agxx_wastewater_node",
            "attributes": {
              "fk_wastewater_node": "ch123456AG765432"
            }
          }
        }
     ]
   }

