"""Load demo settings from the checkout, with process settings taking precedence."""

import os
from pathlib import Path

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_project_env() -> None:
    for name, value in dotenv_values(PROJECT_ROOT / ".env", interpolate=False).items():
        if value:
            os.environ.setdefault(name, value)
