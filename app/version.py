"""Application version and automatic Git revision discovery."""

import re
import subprocess
from pathlib import Path

APP_VERSION = "1.0.0.dev0"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REVISION_FILE = Path(__file__).resolve().with_name(
    "revision.txt"
)

GIT_HASH_PATTERN = re.compile(
    r"(?:[0-9a-f]{40}|[0-9a-f]{64})"
)


def valid_revision(value: str) -> bool:
    return GIT_HASH_PATTERN.fullmatch(value) is not None


def resolve_git_revision() -> str:
    if (PROJECT_ROOT / ".git").exists():
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD"],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                encoding="ascii",
                timeout=3,
                check=True,
            )

            revision = result.stdout.strip()

            if valid_revision(revision):
                return revision

        except (
            OSError,
            subprocess.SubprocessError,
            UnicodeError,
        ):
            pass

    try:
        revision = REVISION_FILE.read_text(
            encoding="ascii",
        ).strip()

        if valid_revision(revision):
            return revision

    except (OSError, UnicodeError):
        pass

    return "unknown"
