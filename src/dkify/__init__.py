"""dkify — the spec-driven delivery harness for multi-agent codebases.

`dkify` scaffolds a `.dk/` tree into a repository and renders one canonical command
pipeline into every agent runtime the project uses, so the same `/dk.specify →
/dk.plan → /dk.tasks → /dk.implement` road works from Claude Code, Codex, goose,
Cursor, Gemini, Qwen, or opencode.

The CLI itself lives in `dkify.cli`; this module holds only the two values every
other module needs and nothing imports back into, which is what keeps the package
free of an import cycle.
"""

__version__ = "1.0.0.dev0"

BANNER = r"""
     _ _    _  __
  __| | | _(_)/ _|_   _
 / _` | |/ / | |_| | | |
| (_| |   <| |  _| |_| |
 \__,_|_|\_\_|_|  \__, |
                   |___/
"""

__all__ = ["__version__", "BANNER"]
