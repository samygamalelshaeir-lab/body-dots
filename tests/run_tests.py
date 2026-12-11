#!/usr/bin/env python3
"""Run every test. No pytest needed: python tests/run_tests.py"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MODULES = ("test_config", "test_text", "test_pose", "test_tracking", "test_render",
           "test_measure", "test_profile", "test_report", "test_app_loop",
           "test_security")


def main() -> int:
    passed = 0
    failures: list[tuple[str, str]] = []

    for module_name in MODULES:
        module = __import__(f"tests.{module_name}", fromlist=["*"])
        names = [name for name in dir(module) if name.startswith("test_")]
        print(f"\n{module_name}  ({len(names)} tests)")
        for name in names:
            try:
                getattr(module, name)()
            except AssertionError as exc:
                failures.append((f"{module_name}.{name}", str(exc) or "assertion failed"))
                print(f"  FAIL  {name}: {exc}")
            except Exception:
                failures.append((f"{module_name}.{name}", traceback.format_exc()))
                print(f"  ERROR {name}\n{traceback.format_exc()}")
            else:
                passed += 1
                print(f"  ok    {name}")

    print(f"\n{passed} passed, {len(failures)} failed")
    if failures:
        print("\nfailures:")
        for name, message in failures:
            print(f"  {name}: {message}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
