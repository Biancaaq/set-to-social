"""Loopback-only worker entry point used by the isolated npm dev launcher."""

from app.worker import main

raise SystemExit(main(local=True))
