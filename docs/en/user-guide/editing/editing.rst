.. _editing-data:

Editing of existing data
========================

This represents a guide on how to edit existing data in TWW.

Demo project
------------

* Make sure you have imported the demo project with TMMT (see the :ref:`database-initialization` chapter)

* Open the demo project by going to the main menu and press **Project** --> **Open**  or by pressing ``CTRL``
  + ``O`` at the same time.

.. versionchanged:: 2027.0

.. figure:: images/tww_demoproject.png
   :scale: 50 %


* You should now have the demo project loaded

.. versionchanged:: 2027.0

.. figure:: images/tww_demoproject_overview.png

* The project consists of different layers. Depending on your task what to edit or add you choose the layer.

Layers
------

* TWW has different predefined layers. For explanations, see the :ref:`layer-explanation` chapter.


Changing attributes of point elements (manholes / special structures)
---------------------------------------------------------------------

 * To change an attribute you first need to select the **vw_tww_wastewater_structure** layer.
 * **Toogle Editing** or start the **TWW Wizard** and click on **Start Data Entry**.
 * Then click on the **Identify features** button and click on the element you want to edit.

 .. figure:: images/identify_feature_tool.jpg

 * The **vw_tww_wastewater_structure** form will open.

 .. figure:: ../digitizing/images/wizard_wastewater_structure_manhole_form_data_ok3.jpg

 * On the first tab (General) you can change the most common attributes
 * Main Cover and Main Node are the first cover / node defined for the wastewater structure.
 * Additional attributes of table wastewater structure and for the selected subclass can be changed on tab Wastewater structure
 * To change attributes of related tables (e.g. cover) you need to select the correspondent tab.
 * In **Structure parts** tab you can add further parts such as **access aids**, **backflow prevention**, **dryweather flume** etc.

 .. figure:: images/form_vw_tww_wastewater_structure_structure_parts.jpg

 * The **covers** and **wastewater nodes** tab allows you to look to all nodes or covers of a wastewater structure and to add further elements. See the :ref:`Adding-additional-covers-and-nodes-to-an-existing-wastewater-structure` chapter below.

.. note:: **additional fields** means, that some fields of the class are in the general tab, others are in separat tabs. The fields of the general tab are not repeated, because Multiedit does not work correct when using a field on more than one tab.


Synchronize Identifiers of Manholes
-------------------------------------------------

.. versionadded:: 2026.0

This feature adapts the synchronization of identifiers, following the idea that identifiers should never be null.

For Wastewater structure / Cover / Wastewater nodes, they are kept in sync:

    INSERT
		if only main is provided, all 3 get the same value

    UPDATE
		if they were the same and the main changes => all changes

Implemented behavior for covers:

    INSERT
        if cover with same identifier doesn't exist, then it's created
        if cover with same identifier already exist with identifier, no creation + notification

    UPDATE
        if linked cover exists, it's updated (but it's not yet checked if the identifier is updated to an already existing one)

        if linked cover doesn't exists
            if cover with same identifier doesn't exist, then it's created
            if cover with same identifier already exist with identifier, no creation + notification

Plus in general, if there is no cover data, no cover is created.


Changing attributes of linear elements (channels)
-------------------------------------------------

 * To change an attribute you first need to select **vw_tww_reach**
 * Switch to the edit mode.
 * Then click on the **Identify features** button and click the reach you want to edit.
 * The **vw_tww_reach** feature attributs window will open.

  .. figure:: images/form_vw_tww_reach.jpg

 * On the first tab (**General**) you can change the most common attributes.
 * To change additional attributes of related tables (e.g. **reach points**) select the correspondent tab.

  .. figure:: images/form_vw_tww_reach_reachpoints.jpg

Change reach direction
----------------------

.. note:: The definition in VSA-DSS is, that reaches have to be defined in the flow direction (the start node is where the water comes from, the end node is where the water flows).

TWW has a tool to change the reach direction. With this tool you can change all selected reaches at once.
Do not use the **Reverse line** button of QGIS, because this button do not change the reach points and their connection to wastewater network elements.

* To start you have to select all reaches that you want to change. There is no need to select the vw_tww_reach layer or to set this layer to the edit mode.

* Open the **Processing Toolbox**

.. figure:: images/toolbox.jpg

* Double click the **Change reach direction** tool

.. figure:: images/tww_toolbox.jpg

* In the tool window you have to choose the **vw_tww_reach** - Layer and then click on **Run**

* If you zoom in or out, you see, that the slope-arrow and the slope has changed. The reach points level have not changed.

* Refresh network topology.

* You can save now the change.


Snap reach geometry
-------------------
This tool snaps reaches graphically to the wastewater network element they are connected to. So they are not only logically, but also graphically connected.

* To start you have to select all reaches that you want to snap. There is no need to select the vw_tww_reach layer or to set this layer to the edit mode.

* Open the **Processing Toolbox**

.. figure:: images/toolbox.jpg

* Double click the **Snap reach geometry** tool

.. figure:: images/tww_toolbox2.jpg

* In the tool window you have to choose the **vw_tww_reach** - layer and the **vw_wastewater_node** - layer, then click on **Run**

* If you zoom in or out, you see the changes.

* If the result is not what you expect, try with a greater snapping distance

If there are connections from reach to reach, the reach point moves at right angles to the other reach. If there is no way to do a right angle, it moves to the next end point of the reach.

.. attention:: If there is snapping from reach to reach, you will get not the expected result, if the first reach snaps to a second reach, and afterwards this second reach snaps to a node or a third reach. There will be no more graphical connection between reach 1 and reach 2. You have to re-run the command.

Working with codes of value list
--------------------------------

* The values of fields with value list are stored in the database with codes.

 .. note:: The codes are unique, also if there is the same text in different value lists. E.g. the code for "surface_wastewater" in the vl_channel_usage_current and in the vl_channel_usage_planned is different.

* In a tww project with correct configuration you see in the table view or the form view the values in your language and not the codes.
* But if you want to define a selection by expression or if you want to define a rule-based symbology for your layer, you have to know the codes or you use the following expression: **represent_value("field")**


Examples for using **represent_value**

* Search all primary wastewater facility reaches (function_hierarchic starts with pwwf)

 .. figure:: images/represent_value1.jpg

* Search all reaches, that have not the same usage_planned as usage_current

 .. figure:: images/represent_value2.jpg

.. note:: The expression `"ch_usage_current" <> "ch_usage_planned"` does not work because of the unique codes!

.. note:: In the demo-project is no use of represent_value for rule-based symbols, because the rules will otherwise only work for one language.


An other way to choose an object
--------------------------------

* With the **Identify feature** tool activated, right clicking an element outputs a selection of all existing objects at this place.

 .. figure:: images/tww_info_button_rightclick.jpg

 * You can select then the object you want. This will get you to the correspondent form to see the details.


.. _extend_selection_tool:

.. versionadded:: 2026.0

Extend selection tool
---------------------

With the extend selection tool allows users to expand a selection made on the vw_tww_reach layer to related objects in:
- vw_tww_wastewater_node
- vw_tww_wastewater_structure
- vw_tww_catchment_area


**Features**

.. figure:: images/selection_extender_only.jpg

A new dock widget has been added (right-side panel) allowing users to:

- Choose the selection mode:
  - Add          -> Union
  - Replace      -> Overwrite
  - Remove       -> Difference
  - Intersect    -> Intersection


- Choose the status for catchment selection:

  * Current      -> use fk_wastewater_networkelement_ww_current and fk_wastewater_networkelement_rw_current
  * Planned      -> use fk_wastewater_networkelement_ww_planned and fk_wastewater_networkelement_rw_planned

To use this tool, make a selection in layer vw_tww_reach, choose the selection type and catchment status and click on select.

Repeat this steps as many time as you want. Every step will combine the last selection of reaches, structures and catchment with the new selection depending on your choice.

Example:
There is already a selection of catchments:

.. figure:: images/selection_extender_0.png

1.	You want to add to this catchments all catchments, that are connected to one of the selected reaches:

- Select the reaches and  choose "Add", "Planned"

.. figure:: images/selection_extender_1.png

and click "Select"

In the Messages, you can see, how many records are selected now

.. figure:: images/selection_extender_2.png

2.	But there are now too many reaches selected.

- Select the reaches, that should not be in the selection and choose "Remove", "Planned"

.. figure:: images/selection_extender_3.png

and click "Select"

.. figure:: images/selection_extender_4.png

Now you have all reaches, that were selected with step 1, but have not been selected in step 2.

And you have all nodes and catchments, that are connected with these reaches and the records, that were selected before you started to use the Selection extender Tool.

If you want to start with a new selection of reaches, then click on "Reset reaches memory".

.. figure:: images/selection_extender_5.png

If you then choose "Replace",

- you will clear also the selection of wastewater structures and catchments with your next select,
- otherwise you can work again with the old selection of structures and catchments.




.. _Adding-additional-covers-and-nodes-to-an-existing-wastewater-structure:

Adding additional covers and nodes to an existing wastewater structure
----------------------------------------------------------------------

If a wastewater structure does not have a cover yet, one can add a cover by filling a **co_** attribute in **vw_tww_wastewater_structure**. The cover is then created at the location of the **vw_tww_wastewater_structure**.


.. note:: The following description is for an additional cover. It works similar for additional wastewater nodes.

The TWW project is configured that you can add an additional cover with the **Add Point Child Feature** button.

* select layer vw_tww_wastewater_structure
* Switch to the edit mode
* click the manhole you want to add a cover with the **Identify feature** tool
* Go to tab **covers** and click the Add Point Child Feature-button. Now you can digitize a new cover for the wastewater structure.

.. figure:: images/new_cover_childpoint.jpg

.. figure:: images/new_cover_childpoint_message.jpg


Adding a wastewater node to an existing reach
---------------------------------------------

In some cases, you need to add a wastewater node between two or more reaches, although there is no manhole at this place.

.. note:: This cases are mainly in pwwf_channels (primary wastewater facilities) if there is e.g. a change of slope or a change of the material or if there is a connection of two channels without manhole (in German: Blindanschluss).

In the data model, you can connect a node between reaches to a channel (because also a channel is a wastewater structure). There is in the moment a discussion, if it is necessary or optional or even forbidden to define a connection to a wastewater structure.

In TWW, there is in the moment no tool, that helps you to connect a wastewater node to a channel. So you just connect the reaches (reach points) to the node.

.. note:: If you really want to connect the node to a channel, then type the obj_id of the channel manually in the fk_wasterwater_structure field of the node.


Change multiple records at once
--------------------------------
There are several QGIS-possibilitys to change multiple records at the same time. QGIS **Multiedit** changes multiple fields of multiple records at the same, but there is no progress indicator. With QGIS **field calculator** one field can be change at once and there is a progress indicator.

If there are lot of records (several hundred to several thousand) a multiple record change can take a long time (several minutes), if there are a lot records and if there are views changed, that have lots of fields from different tables.
Special the TWW-main-views (vw_tww_wastewater_structure and vw_tww_reach) have this problem. Therefore, it is always better not to multi-edit these large views, but rather to edit the table in question directly if a large number of data records are to be changed at the same time. That's why it is good to know, in which table is our field (perhaps the fieldname-prefix helps) and you may need to add this table to your TWW-project.
To explain, that it really matters, there was the following test:

Change for 500 reaches out of 1'653 the field rv_construction_type. It's a field with a value list. In vw_tww_reach, the fields name is ws_rv_construction_type, means the table of the field is wastewater_structure (ws).

How long did we wait:

- Use field calculator with vw_tww_reach: more than 2:24 minutes!

- Use field calculator with vw_channel: 33 seconds


Why is vw_tww_reach so slow: there are triggers in the database, that updates for every record the calculated fields of the connected manholes and nodes, that this themes symbology is always up-to-date.

TWW has a function to disable / enable symbology triggers (chapter how to)

See :ref:`disable_enable_symbology_triggers` in the User Guide - How to Chapter

- Use field calculator with vw_tww_reach, symbology trigger disabled: about 15 seconds.



Saving changes
--------------

* Click **Save** and then deactivate the edit mode or click on **Stop data entry** if you have worked with the TWW **Wizard**.


Changing Wastewater Structure Type (ws_type)
------------------------------------------------

In the vw_tww_wastewater_structure form, you can change the subclass of the wastewater structure (e.g. from manhole to special structure or to infiltration installation) with the field **ws_type**. The old subclass-record will be deleted and you must enter those attributes, that are subclass specific. But all connections (they are defined to the class wastewater_structure and not to the subclass) or the obj_id or the identifier will not change.

.. note:: You can not change a point - wastewater structure (e.g. manhole) to a line wastewater structure (channel) or vice versa.


.. _visualize_profile_geometry:

.. versionadded:: 2026.0.1

Changing and visualizing a profile_geometry
-------------------------------------------

Profile geometries can be defined for pipe profiles of **type** special, mouth or open.

The detailpoints can be visualized with a sql-expression, that is already saved in the project.

- right click on any layer an choose "Execute SQL..."

- delete the sql-expression, that is already written in the field and choose in the rightmost tool **visualize profile_geometry**

.. figure:: images/profile_geometry_stored_sql.jpg
   :scale: 50 %


- choose Execute, Load as new layer and enable the Geometry column

.. figure:: images/profile_geometry_load_layer.jpg
   :scale: 50 %


- Load Layer creates a new point layer with the detailpoints. Zoom to the new layer


.. note:: Make sure your new point layer is not in a layer group that is not visible! Else move the layer out of the layer group or turn on visibility.



Split a reach (channel) into different reaches
-----------------------------------------------

This is a quite complex function. In the actual version of TWW there is just a simple solution with the standard QGIS-tool **Split Features** implemented. To use this tool is in the moment the best solution, but there are manual additions necessary.

The result when spliting a reach are two reaches and two channels with duplication of all fields exept the reach_point.level(s) and the reach_point.fk_wastewater_networkelement(s) and of course the identifier and obj_id (that have to be unique).
After spliting a reach, you will have to control the two parts of the "old" reach.

The upper part of the reach will have all old values, so you have to adjust the to_reach_point.level and the to_reach_point.connection(fk_wastewater_networkelement). The upper part also keeps all maintenance events and all connections of other reaches to the splitted reach.

In the lower (new) part of the reach, you will have to adjust both reach_point levels and both reach_point-connections. Control (and add if necessary) the maintenace-events and the connections of other reaches. Change identifiers (reach, channel) if necessary. And add and connect a new wastewater_node between the reaches, if it is a primary channel.

Second solution: Change the existing reach and draw the second reach manually. Control the connections.

There will be later a tool in TWW to split reaches. The user has to decide, if splitting concerns only class reach or also the class channel, if there a new wastewater node shall be added and connected. The tool shall be able to calculate the new reachpoint - levels and should change the existing network-element-connections if necessary.
