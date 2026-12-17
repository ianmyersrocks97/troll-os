"""Unit tests for scaffold.hive_root: Windows/POSIX defaults, env overrides,
derived HIVE_SRC / HIVE_PKG / HIVE_EXECUTOR_SRC paths."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.hive_root import (  # noqa: E402
    HIVE_EXECUTOR_SRC,
    HIVE_PKG,
    HIVE_ROOT,
    HIVE_SRC,
    resolve_executor_src,
    resolve_hive_root,
)


class HiveRootResolveTest(unittest.TestCase):
    def test_windows_default(self):
        root = resolve_hive_root(env={}, os_name="nt")
        self.assertEqual(root, Path("D:/Repos/hive-ai"))

    def test_posix_default(self):
        root = resolve_hive_root(env={}, os_name="posix")
        self.assertEqual(root, Path("/mnt/d/Repos/hive-ai"))

    def test_env_override(self):
        root = resolve_hive_root(env={"HIVE_REPO_ROOT": "C:/custom/repo"})
        self.assertEqual(root, Path("C:/custom/repo"))

    def test_env_empty_string_uses_default(self):
        root = resolve_hive_root(env={"HIVE_REPO_ROOT": ""}, os_name="nt")
        self.assertEqual(root, Path("D:/Repos/hive-ai"))

    def test_module_constants_match_resolvers(self):
        expected_root = resolve_hive_root()
        self.assertEqual(HIVE_ROOT, expected_root)
        self.assertEqual(HIVE_SRC, expected_root / "src")
        self.assertEqual(HIVE_PKG, expected_root / "src" / "hive")
        self.assertEqual(HIVE_EXECUTOR_SRC, resolve_executor_src())

    def test_executor_src_env_override(self):
        src = resolve_executor_src(env={"HIVE_EXECUTOR_SRC": "C:/other/project_run.py"})
        self.assertEqual(src, Path("C:/other/project_run.py"))

    def test_executor_src_default_derives_from_root(self):
        src = resolve_executor_src(env={}, os_name="nt")
        self.assertEqual(src, Path("D:/Repos/hive-ai/scripts/project_run.py"))

    def test_executor_src_posix_default(self):
        src = resolve_executor_src(env={}, os_name="posix")
        self.assertEqual(src, Path("/mnt/d/Repos/hive-ai/scripts/project_run.py"))

    def test_executor_src_empty_env_uses_default(self):
        src = resolve_executor_src(env={"HIVE_EXECUTOR_SRC": ""}, os_name="nt")
        self.assertEqual(src, Path("D:/Repos/hive-ai/scripts/project_run.py"))

    def test_both_envs_together(self):
        env = {"HIVE_REPO_ROOT": "X:/repo", "HIVE_EXECUTOR_SRC": "X:/repo/scripts/custom.py"}
        root = resolve_hive_root(env=env)
        src = resolve_executor_src(env=env)
        self.assertEqual(root, Path("X:/repo"))
        self.assertEqual(src, Path("X:/repo/scripts/custom.py"))


if __name__ == "__main__":
    unittest.main()
