"""Agent integration registry."""

from dkify.agents.claude import ClaudeIntegration
from dkify.agents.codex import CodexIntegration
from dkify.agents.gemini import GeminiIntegration
from dkify.agents.goose import GooseIntegration
from dkify.agents.opencode import OpenCodeIntegration
from dkify.agents.qwen import QwenIntegration

INTEGRATIONS = {
    "claude": ClaudeIntegration,
    "codex": CodexIntegration,
    "gemini": GeminiIntegration,
    "goose": GooseIntegration,
    "opencode": OpenCodeIntegration,
    "qwen": QwenIntegration,
}

__all__ = ["INTEGRATIONS"]
