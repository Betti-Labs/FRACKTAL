"""Single entry point for standalone Fracktal executables (PyInstaller).

Supports both the normal CLI (``fracktal setup``, ``fracktal desktop``, ...)
and the module-style invocations written into agent configs
(``fracktal -m mcp_server.server``, ``fracktal -m fracktal.hooks session-start``)
so hooks and MCP configurations also work with the standalone executable.
"""

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    if getattr(sys, "frozen", False) and len(args) >= 2 and args[0] == "-m":
        module, rest = args[1], args[2:]
        if module == "mcp_server.server":
            from mcp_server.server import main as server_main

            sys.argv = [sys.argv[0], *rest]
            server_main()
            return
        if module == "fracktal.hooks":
            from fracktal.hooks import main as hooks_main

            sys.exit(hooks_main(rest))
        if module == "fracktal.cli":
            from fracktal.cli import main as cli_main

            sys.argv = [sys.argv[0], *rest]
            cli_main()
            return
    from fracktal.product_cli import register  # noqa: F401
    from fracktal.cli import main as cli_main

    cli_main()


if __name__ == "__main__":
    main()
