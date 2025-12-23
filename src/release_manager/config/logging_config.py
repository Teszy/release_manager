"""Logging configuration module that sets up logging with icon-enhanced formatting based on log level."""

import logging


class IconFormatter(logging.Formatter):
    """Custom logging formatter that adds icons to log messages based on their severity level."""

    LEVEL_ICONS = {
        logging.DEBUG: "🔍",
        logging.INFO: "ℹ️",
        logging.WARNING: "⚠️",
        logging.ERROR: "❌",
        logging.CRITICAL: "❌🔥❌",
    }

    def format(self, record):
        """Prepend an icon corresponding to the log level to the log message."""
        icon = self.LEVEL_ICONS.get(record.levelno, "")
        record.msg = f"{icon} {record.msg}"
        return super().format(record)


def setup_logging():
    """Set up logging with icon-enhanced formatting using DEBUG as default level."""
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if not isinstance(handler.formatter, IconFormatter):
            handler.setFormatter(IconFormatter())
