"""Include ABM reproduction tests in backend test discovery."""

import unittest

from pathlib import Path


# ============================================================
# 1. Test discovery paths
# ============================================================

BACKEND_DIR = Path(__file__).resolve().parents[1]

ABM_TEST_DIR = (
    BACKEND_DIR
    / "app"
    / "abm_reproduction"
)

ABM_TEST_PATTERN = "test_*.py"


# ============================================================
# 2. ABM test discovery
# ============================================================

def load_tests(loader, standard_tests, pattern):
    """Include ABM reproduction tests in the backend test suite.

    A separate TestLoader is used because the ABM tests have
    a different top-level discovery directory.
    """

    if not ABM_TEST_DIR.is_dir():

        raise FileNotFoundError(
            f"ABM test directory not found: {ABM_TEST_DIR}"
        )

    abm_loader = unittest.TestLoader()

    abm_tests = abm_loader.discover(
        start_dir=str(ABM_TEST_DIR),
        pattern=ABM_TEST_PATTERN,
        top_level_dir=str(BACKEND_DIR),
    )

    if abm_loader.errors:

        details = "\n".join(
            abm_loader.errors
        )

        raise RuntimeError(
            f"ABM test discovery failed:\n{details}"
        )

    if abm_tests.countTestCases() == 0:

        raise RuntimeError(
            "No ABM reproduction tests were discovered."
        )

    standard_tests.addTests(
        abm_tests
    )

    return standard_tests


# ============================================================
# 3. Independent execution
# ============================================================

if __name__ == "__main__":

    unittest.main()