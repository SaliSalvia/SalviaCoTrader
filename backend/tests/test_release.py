"""Release metadata tests: version consistency gate (stdlib only)."""
from __future__ import annotations

import importlib.util
import io
import contextlib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check_versions.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("check_versions", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class TestVersionGate(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_script()

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.mod.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_repository_versions_are_consistent(self) -> None:
        versions, errors = self.mod.collect_versions(REPO_ROOT)
        self.assertEqual(errors, [])
        self.assertRegex(versions["version_name"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(versions["app_version"], versions["version_name"])
        self.assertEqual(versions["engine_version"], versions["version_name"])
        self.assertGreaterEqual(versions["version_code"], 3)

    def test_tag_must_equal_v_version_name(self) -> None:
        versions, _ = self.mod.collect_versions(REPO_ROOT)
        version = versions["version_name"]
        rc_ok, out_ok, _ = self._run(["--print-version", "--tag", f"v{version}"])
        self.assertEqual(rc_ok, 0)
        self.assertEqual(out_ok.strip(), version)
        rc_bad, _, err_bad = self._run(["--tag", "v999.0.0"])
        self.assertNotEqual(rc_bad, 0)
        self.assertIn("VERSION_CHECK FAILED", err_bad)


if __name__ == "__main__":
    unittest.main()
