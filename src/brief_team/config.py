"""Configuration: model ID, quality-loop limits, project paths, API key policy."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Exact ID from the Gemini API models page (ai.google.dev). Override with BRIEF_TEAM_MODEL.
DEFAULT_MODEL = os.environ.get("BRIEF_TEAM_MODEL", "gemini-4-neon")
MAX_QUALITY_ROUNDS = 2
PASS_SCORE_THRESHOLD = 85
# The Checker can run on a different model than the other agents (independent judge).
CHECKER_MODEL = os.environ.get("BRIEF_TEAM_CHECKER_MODEL", DEFAULT_MODEL)
CHECKER_TEMPERATURE = 0.0
TEAM_VERSION = os.environ.get("BRIEF_TEAM_VERSION", "v3")
# v3 feature: Quick-Approve Scorecard above section 1. Set BRIEF_TEAM_SCORECARD=off to reproduce v2 output.
SCORECARD_ENABLED = os.environ.get("BRIEF_TEAM_SCORECARD", "on").lower() != "off"
APP_NAME = "brief_team"


class MissingApiKeyError(RuntimeError):
    pass


def get_api_key() -> str:
    """Read the Gemini API key ONLY from the environment. Never stored, never printed."""
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise MissingApiKeyError(
            "No API key found. Set it in your shell first, e.g. PowerShell:\n"
            '  $env:GEMINI_API_KEY = "<your key>"\n'
            "The key is read from the environment only."
        )
    return key


def has_api_key() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


@dataclass(frozen=True)
class TeamPaths:
    root: Path

    @property
    def memory(self) -> Path:
        return self.root / "memory.md"

    @property
    def runs_log(self) -> Path:
        return self.root / "runs.jsonl"

    @property
    def briefs_dir(self) -> Path:
        return self.root / "briefs"


def default_paths() -> TeamPaths:
    return TeamPaths(root=Path(os.environ.get("BRIEF_TEAM_HOME", Path.cwd())))
