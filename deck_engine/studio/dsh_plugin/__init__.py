"""Register Deck Engine with DeepSeek Harness (MCP client + a skill).

Do not re-export install() here: the submodule is `dsh_plugin.install`, and a
function of the same name would shadow `python -m deck_engine.studio.dsh_plugin.install`.
"""

from .install import status, uninstall

__all__ = ["status", "uninstall"]
