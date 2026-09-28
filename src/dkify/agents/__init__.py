"""Agent integration registry."""

from dkify.agents.claude import ClaudeIntegration
from dkify.agents.codex import CodexIntegration
from dkify.agents.goose import GooseIntegration

INTEGRATIONS = {
    "claude": ClaudeIntegration,
    "codex": CodexIntegration,
    "goose": GooseIntegration,
}

__all__ = ["INTEGRATIONS"]
