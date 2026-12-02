from pathlib import Path


CORE_VERSION = "3.0.0"

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parents[1]

HISTORY_DB = PACKAGE_ROOT / "core_history.sqlite3"

COMPONENTS = (
    "inventory",
    "integrity",
    "runtime",
    "testing",
    "security",
    "registration_map",
)

VALID_COMMANDS = (
    "full",
    "inventory",
    "integrity",
    "runtime",
    "testing",
    "security",
    "resources",
    "history",
    "help",
)

SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    "downloads",
    "cache",
    ".pytest_cache",
    "dist",
    "build",
}

BACKUP_SUFFIXES = {
    ".bak",
    ".old",
    ".backup",
    ".swp",
}
