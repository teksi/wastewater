.. _interlis-io:

INTERLIS Data exchange
======================

This represents a guide on how to import/export data between TWW and `INTERLIS 2 Transfer Format (XTF) <https://www.interlis.ch>`_.


General
^^^^^^^^^^^^^

The TWW plugin includes an INTERLIS import/export feature.
It is currently capable of importing and exporting the following models:

* SIA405_ABWASSER_2020_1_LV95
* DSS_2020_1_LV95
* VSA_KEK_2020_1_LV95
* SIA405_Base_Abwasser_1_LV95 (to export your own additional organisations that are not part of the centralized VSA Organisation dataset)

Note that currently, exports are possible in German only. Translated exports are on the roadmap, let us know if you are interested in this feature.

Prerequisites
^^^^^^^^^^^^^^

Java
--------
You need java on your system.

Windows : `Java for windows download <https://javadl.oracle.com/webapps/download/AutoDL?BundleId=245058_d3c52aa6bfa54d3ca74e617f18309292>`_
MacOS : `Java for MacOS download <https://javadl.oracle.com/webapps/download/AutoDL?BundleId=245051_d3c52aa6bfa54d3ca74e617f18309292>`_
Linux : use the package manager

Python libraries
-----------------
You need `sqlalchemy` and `geoalchemy2`.

To install : before launching QGIS, open OSGeo4W Shell

.. figure:: images/osgeo4wshell.jpg

and type::

   >>> pip3 install "sqlalchemy~=2.0.36" "geoalchemy2>=0.14.7"

If the command fails, try::

   >>> pip3 install --upgrade pip

.. note::
   If pip cannot be found, make sure you’ve installed the python3-pip package using the OSGeo4W network installer (if you’ve installed the standalone version of QGIS, it should be included).

If this command still fails, try::

  >>> pip3 install --target=c:\somewhere\other\than\the\default --upgrade pip

where ``c:\somewhere\other\than\the\default`` is the path to your current pip package

The same `--target` flag can be added to install `sqlalchemy` and `geoalchemy2` in another location.


TWW Version
-------------
The export only supports up-to-date TWW data model (`2020.1 <https://www.vsa.ch/models/2020_1>`_ at the time of writing). Ensure your TWW data model is fully updated before trying to import/export.


Usage (GUI)
^^^^^^^^^^^

Enable admin mode
-----------------

In the `plugin>TWW>settings` dialog, under the `Developer options` tab, ensure `Admin mode` is enabled. Restart QGIS.

.. figure:: images/settings_dialog.png

You should now see new `import` and `export` buttons in the TWW toolbar.

.. figure:: images/toolbar.png

.. _interlis_export:

INTERLIS Export
^^^^^^^^^^^^^^^

Launch export wizard
--------------------

.. figure:: images/tww_interlis_export_button.png

To export your TWW data, click on the `INTERLIS export` button.


The following dialog will appear.

.. figure:: images/tww_interlis_export.png

Export model
------------
At first, select the export model.

If you have an active selection in the nodes and/or reaches layer, you can choose to restrict the export to that selection. This is especially useful in combination with the upstream/downstream selection or `extend selection tools (see :ref:`extend_selection_tool`).

.. figure:: images/tww_interlis_export_selection.png

.. note::
   If you choose to export only a selection, some labels may not be included in the export; this is because TWW only processes labels for the data you have explicitly selected — not for items such as manholes that might be included in the export simply because a connected reach was selected. See next chapter Label Export

Label export
------------

As a rule, labels are not included during data exchange. They may be necessary, however, when data is submitted to a "RegioGIS platform" that is intended to display labels but does not generate them itself.

Important: Unlike the data export process—which exports all data from the database for the selected model — only those labels that are visible in the project at the time of export are included (WYSIWYG).

TWW uses the standard QGIS function to store data from QGIS’s automatic labeling feature. This process involves preparing all labels present in the QGIS project. However, only labels from the layers `vw_tww_wastewater_structure`, `vw_tww_reach`, and `vw_tww_catchment_area` are required for the export. It is advisable to disable (turn off) all other labels (such as those from the official cadastral survey) before performing the export; otherwise, these labels will still be processed — even though they are not exported—which unnecessarily increases processing time.

To test which labels are exported, it is much faster to use the QGIS "extract labels" processing tool - rather than repeatedly performing the full export of all data.

The export tools is capable of exporting label positions for different scales. You can choose which scales you are interested in exporting by selected/deselecting them.

.. note::
   Only choose either Werkplan 1:500 or Werkplan 1:250. The latter may give you a more accurarte placement while printing labels in the scale 1:500. Choosing both scales will give you duplicate label positions - so avoid this! You will not be able to distinguish anymore which are the labels for 1:250 and 1:500 in the exported xtf file as both will get the plantype = "Werkplan" (currently VSA-DSS / SIA405 Abwasser 2020.x only supports one scale - this might change in a future release).

.. note::
   Labels are only extracted/exported if the opacity is set to 100% in the layer properties under Symbology / Layer Rendering!

.. figure::  images/label_export_layer_must_be_100percent.png

File name and location
----------------------

Then, confirm the dialog and choose where to save the `.xtf` file.

.. note::
   Note that windows file pathes with empty strings in the directory path or filename are not supported at the moment.

.. note::
   Note that for large/full exports, the command can take a long time.

.. note::
   Note that QGIS standard behaviour for too long labels is to turn them horizontally (orientation = 0). You can adjust the properties of the vw_tww_reach layer - Symbology - Placement - Label overrun from "no overrun" to e.g. 7 mm (Millimeter)

.. figure:: images/layer_vw_tww_reach_label_overrun.png


.. note::
   Note that remark fields are truncated to 80 characters on INTERLIS Export, as the INTERLIS definition is like this. If you have remark fields with more text then consider to move this data to documentation with the classes "file" and "data_media" so it can be exported to INTERLIS completely where you can add any document, photo or video to a class.

.. note::
   More information on `QGIS label export <https://docs.qgis.org/3.44/en/docs/user_manual/processing_algs/qgis/cartography.html#extract-labels>`_

Validation pre-processing
-------------------------

The following validations are run as pre-process:

* Validate subclasses before export (_check_subclass_counts): The total of the subclass entries over alls subclasses must be equal to the numer of entries in the superclass.
* Identifier NULL check (_check_identifier_null): As identifier is mandatory in the INTERLIS models, we check whether every identifier field has an entry (NOT NULL). If you have data, where you do not want to create your own identifiers, copy the obj_id as identifier (e.g. for reach_points). This is also the standard behaviour when you add new data. If you have copied data from elsewhere (not created in TEKSI), you might have to clean up this, else your INTERLIS export will stop.
* Check references to the class organisation (_check_fk_owner_null, _check_fk_operator_null, _check_fk_dataowner_null, _check_fk_provider_null): Owner, Operator and the metainformation about dataowner and provider are MANDATORY in a INTERLIS Export file. Therefor these pre-checks make sure they are filled in. If you don't know, choose the Organisation 'unknown', that is also an entry in the organisation dataset.
* Check references to classes that are MANDATORY (e.g. _check_fk_reach_point_from_null, ...): References that are MANDATORY in INTERLIS will be pre-checked to avoid crash during export.

You will get a new summary window that tells you, if any of these pre-checks failed:

.. figure:: images/interlis_export_precheck_results.png

You can choose to continue export, if you think the pre-check results will not be relevant for your export (e.g. if you export SIA405 Abwaser, but there are reference check errors that are within the VSA-DSS part that are beyond SIA405 Abwasser).

Validation Post-processing ilivalidator
---------------------------------------


Exports include also a validation step at the end using `ilivalidator`, which will inform you whether the export contains INTERLIS model validation errors.

If the export was successful a green success message appears.
If the export is not successfull you will get either error messages during the export process or an error warning at the end of the process.


Error logs
----------

You can check the protocol window and the text logs for further details.


.. list-table:: There are four different log files:
   :widths: 25 50 25
   :header-rows: 1

   * - Heading Export step
     - Heading Description
     - Heading Log File
   * - Export schema
     - Creation of export schema with ili2db and the selected INTERLIS model file
     - ``*.ili2pg-schemaimport.log``
   * - Data export intermediatary schema
     - Export of data from tww_od to the new intermediary schema, translation from English to German
     - \*.tww2ili-export.log
   * - Data export to xtf
     - Data export from intermediary schema to INTERLIS Transfer file (xtf)
     - ``*.ili2pg-export-MODELNAME.log``
   * - INTERLIS validation
     - Validation of the created xtf file(s) with ilivalidator
     - ``*.ilivalidator-MODELNAME.log``

.. versionadded:: 2027.0

   * - INTERLIS validation IliVErrors xtflog
     - Validation of the created xtf file(s) with ilivalidator
     - ``*.ilivalidator-MODELNAME.log.xtf``

Visualize IliVErrors xtflog with QGIS XTFLog-Checker Plugin
----------------------------------------------------------------

.. figure:: images/ilivalidation_failed_xtferrorlog.png

Displaying with `QGIS XTFLog-Checker Plugin <https://github.com/GeoWerkstatt/qgis-xtf-log-checker/>`_ (Release 1.4.0 or later)

.. figure:: images/displaying_xtflogchecker_errors_with_plugin.png

Opening the object on vw_tww_wastewater_structure or vw_tww_reach allows easy correction of the cover diameter:

.. figure:: images/view_and_correct_with_qgisxtflogchecker_plugin.png


Comparison of error log formats (left log / right xtf ilivalidator error log model)

.. figure:: images/comparison_errorlogs_format_log_xtflog.png

For more information about xtf error log see the `Ilivalidator documentation <https://github.com/claeis/ilivalidator/blob/master/docs/ilivalidator.rst>`_

Export extra organisations
--------------------------

.. figure:: images/tww_interlis_export_organisation.jpg

Since Release 2025.x you can also export additional organisations that are not maintained as part of the `VSA organisation dataset <https://vsa.ch/models/organisation/vsa_organisationen_2020_1.xtf>`_ and that you are maintaining yourself. For a general introduction on how organisation are maintained by the Verband Schweizer Abwasser & Gewässerschutzfachleute (VSA) `check this documentation <https://vsa.ch/fachbereiche-cc/siedlungsentwaesserung/generelle-entwaesserungsplanung/datenmanagement/#Organisationstabelle>`_.

Extra organisations could be for example bigger private organisations that are ususally summarized as 'Privat' when publishing to others, but they are relevant for you to be distinguised. For an export they need to be flagged as ``tww_local_extension = True``

.. figure:: images/organisation_tww_local_extension.png




.. _interlis_import:

INTERLIS Import
^^^^^^^^^^^^^^^

.. figure:: images/tww_interlis_import_button.png

To import `xtf`files, click on the `INTERLIS import` button and navigate to the `.xtf` file.

.. note::
   Note that windows file pathes with empty strings in the directory path or filename are not supported at the moment.

.. note::
   There is an option to avoid overwriting of data when there are NULL values of attributes in the import data set. This will keep your existing values that you already have in the database.

.. figure:: images/interlis_import_options.png

**Organisations before data !**

.. note::
   Starting with DSS version 2020 all organisations are in a separated dataset and need to be imported first, else a bunch of errors will be thrown on all references like fk_dataowner, fk_owner, fk_provider, etc. Download the VSA Organisation data set from https://www.vsa.ch/models/organisation/vsa_organisationen_2020_1.xtf and start with importing that data set. This data set is updated regularly - so please come back and check (and maybe re-import) at a later stage to have access to all available organisation.

If you have organisations that are not yet in that data set `please inform the VSA and hand in an application to be added <https://vsa.ch/fachbereiche-cc/siedlungsentwaesserung/generelle-entwaesserungsplanung/datenmanagement/#Organisationstabelle>`_.


If you have additional own local organisations that are not (yet) in the VSA organisation data set continue with importing those before you start importing your network data. TV inspection data usually comes last, as it references your network data.

After launching the import process your data set will be validated and imported in a intermediatary schema. Then the following dialog will appear.

.. figure:: images/tww_import_dialog.png

The left part of this dialog lists all elements that are going to be imported from the `.xtf` file, allowing to review what is going to be imported and to deselect elements you may want to skip.
You can see, if there is already a dataset with the same obj_id in the state attribute: (EXISTING) means that the import will not change anything, (MODIFIED) tells you that some attributes have been changed. For details see on the right side, where you can compare the values for each attribute.

The second colums also shows the validation status of each object (VALID), showing whether further action is needed (INVALID) or recommended (WARNING) prior to importing.

The right part of this dialog shows a form specific to the type of element selected in the list, allowing to adapt the import.

.. note::
   Currently de-selecting and selecting objects might take a long time depending how many data sets are in that respective class.


Once you're happy with the import options, confirm the dialog to persist the changes to your database.

If the import was successful a green success message appears.

If you imported an (organisation) dataset, TWW automatically sets the ``tww_active`` flag on those organisations that have been used by any foreign key to the class organisation.

If you import the organisation dataset before any network data (as proposed), you will not see any organisation in the layer organisations. You have to turn off the pre-defined filter ``tww_active``.

.. figure:: images/organisation_tww_active.png


Usage (command line)
^^^^^^^^^^^^^^^^^^^^^^

For advanced usage, the import/export tool can also be used as a command line tool.

Dependencies
--------------

The QGIS python classes must be available in the python interpreter.

* On windows you can use the OSGeo4W environment
* On linux you can extend the PYTHONPATH pointing to you QGIS installation, for example: `export PYTHONPATH="$PYTHONPATH:/usr/share/qgis/python"`

Import
--------

Import example

.. code-block:: shell-session

   $ python3 plugin/tww_cmd.py interlis_import --xtf_file plugin/teksi_wastewater/tests/data/minimal-dataset-SIA405-ABWASSER.xtf --pgservice pg_tww

Full usage

.. code-block:: shell-session

   $ python3 plugin/tww_cmd.py interlis_export --help

   usage: tww_cmd.py interlis_export [-h] --xtf_file XTF_FILE [--selection SELECTION] [--export_model {SIA405_ABWASSER_2020_1_LV95,DSS_2020_1_LV95,VSA_KEK_2020_1_LV95}] [--logs_next_to_file]
                                                  [--label_scale_pipeline_registry_1_1000] [--label_scale_network_plan_1_250] [--label_scale_network_plan_1_500] [--label_scale_overviewmap_1_10000] [--label_scale_overviewmap_1_5000]
                                                  [--label_scale_overviewmap_1_2000] [--selected_ids SELECTED_IDS] [--pgservice PGSERVICE] [--pghost PGHOST] [--pgport PGPORT] [--pgdatabase PGDATABASE]
                                                  [--pguser PGUSER] [--pgpass PGPASS]

   options:
     -h, --help            show this help message and exit
     --xtf_file XTF_FILE   XTF outup file
     --selection SELECTION
                           if provided, limits the export to networkelements that are provided in the selection (comma separated list of ids)
     --export_model {SIA405_ABWASSER_2020_1_LV95,DSS_2020_1_LV95,VSA_KEK_2020_1_LV95}
                           Model to export (default: DSS_2020_1_LV95)
     --logs_next_to_file   Put log files next to XTF output file
     --label_scale_pipeline_registry_1_1000
                           Export labels in scale 1:1'000, can be combined with other scales (Leitungskataster/Cadastre des conduites souterraines)
     --label_scale_network_plan_1_250
                           Export labels in scale 1:250, should not be combined with other scales of Werkplan (Werkplan/Plan de reseau)
     --label_scale_network_plan_1_500
                           Export labels in scale 1:500, should not be combined with other scales of Werkplan (Werkplan/Plan de reseau)
     --label_scale_overviewmap_1_10000
                           Export labels in scale 1:10'000, can be combined with other scales (Uebersichtsplan/Plan d'ensemble)
     --label_scale_overviewmap_1_5000
                           Export labels in scale 1:5'000, can be combined with other scales (Uebersichtsplan/Plan d'ensemble)
     --label_scale_overviewmap_1_2000
                           Export labels in scale 1:2'000, can be combined with other scales (Uebersichtsplan/Plan d'ensemble)
     --selected_ids SELECTED_IDS
                           If provided, limits the export to networkelements that are provided in the selection (comma separated list of ids)
     --pgservice PGSERVICE
                           Postgres service name
     --pghost PGHOST       Postgres host
     --pgport PGPORT       Postgres port
     --pgdatabase PGDATABASE
                           Postgres database
     --pguser PGUSER       Postgres user
     --pgpass PGPASS       Postgres password

Export
--------

Export example

.. code-block:: shell-session

   python3 plugin/tww_cmd.py interlis_export --xtf_file "output.xtf" --pgservice pg_tww

Full usage

.. code-block:: shell-session

   $ python3 plugin/tww_cmd.py interlis_export --help

   usage: tww_cmd.py interlis_export [-h] --xtf_file XTF_FILE [--selection SELECTION] [--export_model {SIA405_ABWASSER_2020_1_LV95,DSS_2020_1_LV95,VSA_KEK_2020_1_LV95}] [--logs_next_to_file]
                                                  [--label_scale_pipeline_registry_1_1000] [--label_scale_network_plan_1_250] [--label_scale_network_plan_1_500] [--label_scale_overviewmap_1_10000] [--label_scale_overviewmap_1_5000]
                                                  [--label_scale_overviewmap_1_2000] [--selected_ids SELECTED_IDS] [--pgservice PGSERVICE] [--pghost PGHOST] [--pgport PGPORT] [--pgdatabase PGDATABASE]
                                                  [--pguser PGUSER] [--pgpass PGPASS]

   options:
     -h, --help            show this help message and exit
     --xtf_file XTF_FILE   XTF outup file
     --selection SELECTION
                           if provided, limits the export to networkelements that are provided in the selection (comma separated list of ids)
     --export_model {SIA405_ABWASSER_2020_1_LV95,DSS_2020_1_LV95,VSA_KEK_2020_1_LV95}
                           Model to export (default: DSS_2020_1_LV95)
     --logs_next_to_file   Put log files next to XTF output file
     --label_scale_pipeline_registry_1_1000
                           Export labels in scale 1:1'000, can be combined with other scales (Leitungskataster/Cadastre des conduites souterraines)
     --label_scale_network_plan_1_250
                           Export labels in scale 1:250, can be combined with other scales (Werkplan/Plan de reseau)
     --label_scale_network_plan_1_500
                           Export labels in scale 1:500, can be combined with other scales (Werkplan/Plan de reseau)
     --label_scale_overviewmap_1_10000
                           Export labels in scale 1:10'000, can be combined with other scales (Uebersichtsplan/Plan d'ensemble)
     --label_scale_overviewmap_1_5000
                           Export labels in scale 1:5'000, can be combined with other scales (Uebersichtsplan/Plan d'ensemble)
     --label_scale_overviewmap_1_2000
                           Export labels in scale 1:2'000, can be combined with other scales (Uebersichtsplan/Plan d'ensemble)
     --selected_ids SELECTED_IDS
                           If provided, limits the export to networkelements that are provided in the selection (comma separated list of ids)
     --pgservice PGSERVICE
                           Postgres service name
     --pghost PGHOST       Postgres host
     --pgport PGPORT       Postgres port
     --pgdatabase PGDATABASE
                           Postgres database
     --pguser PGUSER       Postgres user
     --pgpass PGPASS       Postgres password


Quality control
^^^^^^^^^^^^^^^^

Quality control with VSA online checker (Fachprüfung mit VSA Checker (online))
-----------------------------------------------------------------------------------

.. figure:: https://vsa.ch/wp-content/uploads/2020/04/Daten-checker-d-f-it.jpg

`For details see explanation on the VSA Homepage <https://vsa.ch/fachbereiche-cc/siedlungsentwaesserung/generelle-entwaesserungsplanung/datenmanagement/#GEP-Datachecker>`_


`Information about access and licensing you can get here <https://vsa.ch/Mediathek/gep-datachecker-jahresgebuehr/?media_filter_two=lizenzen-software>`_

Translating an INTERLIS transfer file into another language
================================================================

Motivation
----------

So far, TEKSI Wastewater only is able to import INTERLIS data in german. For any non-german speaking user, this means that any incoming INTERLIS delivery has to be translated into german before starting the import.

The following description relies heavily on `sjib's blog post in 2022  <https://www.sjib.ch/wie-uebersetze-ich-eine-interlis-transferdatei-in-eine-andere-sprache/>`_, where the process was described in German:

Step by step
------------

Download and install a `current ili2pg version <https://www.interlis.ch/downloads/ili2db>`_, version 4.9.0 or newer. The following example uses a small Windows batch file. Its header defines the database, password, PostgreSQL installation path, local INTERLIS model directory, port, host, and user:

.. code-block:: batch

   set db=dss_translate
   set pwd=mypassword
   set PATH=%PATH%;C:/Program Files/PostgreSQL/18/bin
   set port=5432
   set host=localhost
   set user=postgres
   set dbschema=sdee_traduction_f_d

   set ili2pg_path=C:/Daten/ili2pg-4.9.0/ili2pg-4.9.0.jar
   set xtf_path=%userprofile%/Downloads/
   set xtf_filename=SDEE_2020_1_LV95.xtf

.. note::

   For the process to work correctly, the model directory must contain all INTERLIS model files in both German and French.

The following sections describe the required steps.

1. Create the empty schema
~~~~~~~~~~~~~~~~~~~~~~~~~~~

This example uses ``SDEE_2020_1_LV95`` and its corresponding French model, ``DSS_2020_1_LV95``.

.. code-block:: batch

   java -jar %ili2pg_path% ––schemaimport ––importTid ––sqlEnableNull ––createEnumTabs ––createBasketCol  ––createFk ––noSmartMapping ––defaultSrsAuth EPSG ––defaultSrsCode 2056 ––dbhost %host% ––dbport %port% ––dbdatabase %db% ––dbschema %dbschema% ––dbusr %user% ––dbpwd %pwd% ––log %xtf_path%%dbschema%_schemaimport.log ––trace ––models SDEE_2020_1_LV95; DSS_2020_1_LV95;

Normally, only one model version is passed to the ``–models`` parameter. For a translation, both language versions are required: ``–models SDEE_2020_1_LV95; DSS_2020_1_LV95;``


2. Import the French transfer dataset into the schema
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: batch

   java -jar %ili2pg_path% ––disableValidation ––import ––deleteData ––modeldir %ilimodelpath% ––trace ––sqlEnableNull ––createEnumTabs ––createBasketCol ––createFk ––defaultSrsCode 2056 ––noSmartMapping ––dbhost %host% ––dbport %port% ––dbdatabase %db% ––dbschema %dbschema% ––dbusr %user% ––dbpwd %pwd% ––log %xtf_path%%dbschema%_import.log %xtf_path%%xtf_filename%

The data is now stored in French in the PostgreSQL schema.

3. Export the data and translate it into German
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The target language is selected with the following parameters: ``--export ––models DSS_2020_1_LV95 ––exportModels DSS_2020_1_LV95``.
The basket name can be found in the original transfer dataset.

.. code-block:: batch

   set xtf_filename=DSS_2020_1_LV95.xtf
   set baskets=BASKET_1
   java -jar %ili2pg_path% ––export ––models DSS_2020_1_LV95 ––exportModels DSS_2020_1_LV95 ––baskets %baskets% ––skipReferenceErrors ––sqlEnableNull ––createEnumTabs ––createFk ––noSmartMapping ––defaultSrsAuth EPSG ––defaultSrsCode 2056 ––dbhost %host% ––dbport %port% ––dbdatabase %db% ––dbschema %dbschema% ––dbusr %user% ––dbpwd %pwd% ––log %xtf_path%%dbschema%_export.log ––trace %xtf_path%%xtf_filename%.xtf

The generated transfer dataset now contains the data in German, except for free-text attributes such as names, labels, or comments.
