"""Single entry point for standalone Fracktal executables (PyInstaller)."""

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    from fracktal.product_cli import register
    from fracktal.cli import main as cli_main

    cli_main()


if __name__ == "__main__":
    main()
