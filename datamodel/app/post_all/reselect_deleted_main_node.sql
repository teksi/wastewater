CREATE OR REPLACE FUNCTION tww_app.reselect_deleted_main_node()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  -- Preserve intentional clearing while the previous node still exists.
  IF EXISTS (
    SELECT 1 FROM tww_od.wastewater_node WHERE obj_id = OLD.fk_main_wastewater_node
  ) THEN
    RETURN NEW;
  END IF;

  -- The previous main node was deleted; select a remaining node, if any.
  PERFORM tww_app.wastewater_structure_update_fk_main_wastewater_node(NEW.obj_id);
  RETURN NEW;
END;
$$;

CREATE TRIGGER reselect_deleted_main_node
AFTER UPDATE OF fk_main_wastewater_node ON tww_od.wastewater_structure
FOR EACH ROW
WHEN (OLD.fk_main_wastewater_node IS NOT NULL AND NEW.fk_main_wastewater_node IS NULL)
EXECUTE FUNCTION tww_app.reselect_deleted_main_node();
