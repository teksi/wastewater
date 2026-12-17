# -----------------------------------------------------------
#
# Profile
# Copyright (C) 2013  Matthias Kuhn
# -----------------------------------------------------------
#
# licensed under the terms of GNU GPL 2
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this progsram; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# ---------------------------------------------------------------------

"""
This module is used for logging in TWW.
"""

import logging

from qgis.core import Qgis, QgsApplication, QgsMessageLog

LOGFORMAT = "%(asctime)s:%(levelname)s:%(module)s:%(message)s"


def remove_owned_handler(logger, name):
    handler = getattr(logger, name, None)
    if handler is not None:
        logger.removeHandler(handler)
        handler.close()
        delattr(logger, name)


def configure_file_handler(logger, logfile):
    # Open the replacement before releasing the previous working handler.
    handler = None
    if logfile is not None:
        handler = logging.FileHandler(logfile)
        handler.setFormatter(logging.Formatter(LOGFORMAT))
    remove_owned_handler(logger, "twwFileHandler")
    if handler is not None:
        logger.addHandler(handler)
        logger.twwFileHandler = handler


class TwwQgsLogHandler(logging.Handler):
    """
    A class acting as a translator between pythons log system and the QGIS log
    system.
    """

    qgsMessageLog = QgsApplication.messageLog()

    def emit(self, record):
        """
        Will be called by pythons logging and is the actual bridge
        @param record: The record to be logged
        """

        # Translate Python logging levels to Qgis.MessageLevel enum values.
        # In QGIS4/Qt6, logMessage no longer accepts a raw int for the level.
        if record.levelno >= logging.CRITICAL:
            level = Qgis.MessageLevel.Critical
        elif record.levelno >= logging.WARNING:
            level = Qgis.MessageLevel.Warning
        else:
            level = Qgis.MessageLevel.Info
        QgsMessageLog.logMessage(record.name + ":" + record.msg, "tww", level)
