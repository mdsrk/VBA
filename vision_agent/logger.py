import logging
import os
from logging.handlers import TimedRotatingFileHandler
from datetime import datetime

from colorama import init, Fore, Style

init(autoreset=True)

from config import LOG_FILE, SCREENSHOT_DIR


def _level_color(level_name: str) -> str:
    """Return ANSI color for a given log level name."""
    colors = {
        "INFO": Fore.CYAN,
        "WARN": Fore.YELLOW,
        "WARNING": Fore.YELLOW,
        "ERROR": Fore.RED,
        "DEBUG": Style.RESET_ALL,
    }
    return colors.get(level_name, Style.RESET_ALL)


class ColoredFormatter(logging.Formatter):
    """Console formatter that colors log levels. Never emits ANSI codes for file handlers."""

    def format(self, record: logging.LogRecord) -> str:
        color = _level_color(record.levelname)
        msg = f"{color}[{record.created:%Y-%m-%d %H:%M:%S}][{record.levelname}][{record.module}]{Style.RESET_ALL} {record.getMessage()}"
        return msg


def setup_logger(name: str = "vision_agent") -> logging.Logger:
    """Create and configure the vision_agent logger with console and file handlers.

    - Console handler: INFO+, colored, never mixed with ANSI in file logs.
    - File handler: DEBUG+, TimedRotatingFileHandler (daily rollover, 7-day retention).
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    # Prevent duplicate handlers if called multiple times
    if logger.handlers:
        return logger

    # ---- Console handler (INFO+) ----
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(ColoredFormatter())
    logger.addHandler(console)

    # ---- File handler (DEBUG+, daily rotation, keep 7) ----
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    file_handler = TimedRotatingFileHandler(
        LOG_FILE,
        when="midnight",
        backupCount=7,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_formatter = logging.Formatter(
        "[%(created)s][%(levelname)s][%(module)s] %(message)s",
    )
    # Convert timestamp to readable format
    class TimestampFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            ts = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
            return f"[{ts}][{record.levelname}][{record.module}] {record.getMessage()}"

    file_handler.setFormatter(TimestampFormatter())
    logger.addHandler(file_handler)

    return logger