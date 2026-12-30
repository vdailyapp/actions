"""Runs the version script of release.yml against throwaway repositories."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/release.yml"
_block = WORKFLOW.read_text().split("        shell: python\n", 1)[1].split("        run: |\n", 1)[1]
SCRIPT = textwrap.dedent(_block.split("\n      - if:", 1)[0])


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.git("init", "-q")

    def git(self, *args):
        ident = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                 "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        return subprocess.run(["git", *ident, *args], cwd=self.repo, check=True,
                              capture_output=True, text=True).stdout

    def commit(self, message, **files):
        for name, text in files.items():
            (self.repo / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def bump(self, bump="auto", version="", files="auto"):
        out = self.repo / ".git/out"
        out.write_text("")
        env = {**os.environ, "BUMP": bump, "VERSION": version, "VERSION_FILES": files,
               "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": os.devnull}
        run = subprocess.run([sys.executable, "-c", SCRIPT], cwd=self.repo, env=env,
                             capture_output=True, text=True)
        if run.returncode:
            self.assertIn("::error::", run.stdout, run.stderr)
            return None
        return dict(line.split("=", 1) for line in out.read_text().splitlines())["version"]

    def test_first_release_keeps_the_declared_version(self):
        self.commit("init", **{"package.json": '{"name": "a", "version": "0.3.0"}'})
        self.assertEqual(self.bump(), "0.3.0")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_auto_follows_conventional_commits(self):
        for last, message, expected in [
            ("1.2.3", "fix: a", "1.2.4"), ("1.2.3", "feat(ui): a", "1.3.0"),
            ("1.2.3", "feat(api)!: a", "2.0.0"), ("1.2.3", "fix: a\n\nBREAKING CHANGE: b", "2.0.0"),
            ("0.2.3", "feat!: a", "0.3.0"), ("1.9.0", "docs: mention feat: x", "1.9.1"),
        ]:
            with self.subTest(message=message, last=last):
                self.setUp()
                self.commit("feat!: old")
                self.git("tag", f"v{last}")
                self.commit(message)
                self.assertEqual(self.bump(), expected)

    def test_latest_tag_is_chosen_by_version_and_skips_prereleases(self):
        self.commit("init")
        for tag in ("v1.9.0", "v1.10.0", "v2.0.0-rc.1", "v1"):
            self.git("tag", tag)
        self.commit("fix: a")
        self.assertEqual(self.bump(), "1.10.1")

    def test_refuses_empty_duplicate_and_invalid_releases(self):
        self.commit("init")
        self.git("tag", "v1.0.0")
        self.assertIsNone(self.bump())
        self.assertIsNone(self.bump(version="1.0.0"))
        self.assertIsNone(self.bump(version="1.0"))

    def test_updates_cargo_files_and_only_the_local_lock_entry(self):
        lock = ('[[package]]\nname = "app"\nversion = "0.1.0"\ndependencies = [\n "dep",\n]\n\n'
                '[[package]]\nname = "dep"\nversion = "0.1.0"\nsource = "registry+x"\n\n'
                '[[package]]\nname = "other"\nversion = "0.1.0"\n')
        self.commit("init", **{
            "Cargo.toml": '[package]\nname = "app"\nversion = "0.1.0"\n\n[dependencies]\ndep = { version = "0.1.0" }\n\n'
                          '[dependencies.x]\nversion = "0.1.0"\n', "Cargo.lock": lock})
        self.git("tag", "v0.1.0")
        self.commit("feat: a")
        self.assertEqual(self.bump(), "0.2.0")
        self.assertEqual((self.repo / "Cargo.toml").read_text().count("0.2.0"), 1)
        self.assertEqual((self.repo / "Cargo.lock").read_text(), lock.replace("0.1.0", "0.2.0", 1))
        self.assertEqual(self.git("diff", "--cached", "--name-only").split(), ["Cargo.lock", "Cargo.toml"])

    def test_updates_npm_and_python_files(self):
        self.commit("init", **{
            "package.json": '{\n  "name": "a",\n  "version": "1.0.0",\n  "dependencies": {"b": "1.0.0"}\n}\n',
            "package-lock.json": json.dumps({"name": "a", "version": "1.0.0", "packages": {
                "": {"version": "1.0.0"}, "node_modules/b": {"version": "1.0.0"}}}),
            "pyproject.toml": '[project]\nname = "a_b"\nversion = "1.0.0"\n',
            "uv.lock": '[[package]]\nname = "a-b"\nversion = "1.0.0"\nsource = { editable = "." }\n\n'
                       '[[package]]\nname = "c"\nversion = "1.0.0"\nsource = { registry = "x" }\n'})
        self.assertEqual(self.bump(version="v1.1.0-rc.1"), "1.1.0-rc.1")
        lock = json.loads((self.repo / "package-lock.json").read_text())
        self.assertEqual(lock["packages"][""]["version"], "1.1.0-rc.1")
        self.assertEqual(lock["packages"]["node_modules/b"]["version"], "1.0.0")
        self.assertIn('"dependencies": {"b": "1.0.0"}', (self.repo / "package.json").read_text())
        self.assertIn('version = "1.1.0-rc.1"', (self.repo / "pyproject.toml").read_text())
        self.assertEqual((self.repo / "uv.lock").read_text().count("1.1.0-rc.1"), 1)


if __name__ == "__main__":
    unittest.main()
