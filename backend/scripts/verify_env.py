
"""Verify the backend Python environment and core dependencies."""

import platform
import sys
from importlib.metadata import PackageNotFoundError, version

REQUIRED_PACKAGES = [
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic-settings",
    "pytest",
    "pytest-cov",
    "pytest-asyncio",
    "httpx",
    "ruff",
    "mypy",
]


def verify_environment() -> bool:
    """Check Python compatibility and required packages."""

    print("=" * 60)
    print("AGENTIC AI BI - ENVIRONMENT VERIFICATION")
    print("=" * 60)

    print(f"Python version : {platform.python_version()}")
    print(f"Operating system: {platform.system()}")
    print(f"Python executable: {sys.executable}")

    python_valid = sys.version_info[:2] == (3, 12)

    print("\nChecking Python compatibility...")

    if python_valid:
        print("[PASS] Python 3.12 detected.")
    else:
        print("[FAIL] Expected Python 3.12.")

    print("\nChecking required packages:")
    print("-" * 60)

    failed_packages: list[str] = []

    for package in REQUIRED_PACKAGES:
        try:
            package_version = version(package)
            print(f"[PASS] {package:<22} {package_version}")

        except PackageNotFoundError:
            print(f"[FAIL] {package} is not installed.")
            failed_packages.append(package)

    success = python_valid and not failed_packages

    print("=" * 60)

    if success:
        print("SUCCESS: Backend development environment is ready.")
    else:
        print("FAILED: Environment verification was unsuccessful.")

        if failed_packages:
            print(f"Missing packages: {', '.join(failed_packages)}")

    print("=" * 60)

    return success


if __name__ == "__main__":
    sys.exit(0 if verify_environment() else 1)
