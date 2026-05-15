# -*- coding: utf-8 -*-
"""Load environment variables from .env file using stdlib only."""

import os


def load_env(env_file: str = ".env") -> dict:
    """Read .env file and update os.environ with values found.

    Format: KEY=value (one per line, lines starting with # are comments).
    Values may be quoted with single or double quotes.

    Returns:
        Dict of loaded key-value pairs.
    """
    loaded = {}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), env_file)

    if not os.path.exists(path):
        return loaded

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            # Remove surrounding quotes
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            os.environ[key] = value
            loaded[key] = value

    return loaded