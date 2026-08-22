"""Run dedicated Mak'Gora damage source-kind validation suite."""

from __future__ import annotations

import sys

from source_kind_validation_suite import run_all
from terminal_output import fail_text, pass_text


if __name__ == "__main__":
    results = run_all()
    failed = [entry for entry in results if not entry[1]]

    for name, ok, reason in results:
        if ok:
            print(f"{pass_text()}: {name}")
        else:
            print(f"{fail_text()}: {name} -> {reason}")

    if failed:
        sys.exit(1)

    print(f"All {len(results)} source-kind validation scenarios passed.")
