"""Check the isolated production filesystem, not imports from the checkout."""

import ast
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent


class DockerRuntimeTests(unittest.TestCase):
    def copy_instructions(self):
        # This small build uses shell-form COPY only. Fail rather than silently
        # guessing at extra syntax or context filtering in a future Dockerfile.
        for name in (".dockerignore", "Dockerfile.dockerignore"):
            path = ROOT / name
            if path.exists():
                rules = [
                    line.strip()
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip() and not line.lstrip().startswith("#")
                ]
                self.assertFalse(rules, f"Teach the COPY mirror about filtering by {name}")

        final_stage = False
        copies = []
        for instruction in (ROOT / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ").splitlines():
            words = shlex.split(instruction, comments=True)
            if not words:
                continue
            if words[0].upper() == "FROM":
                final_stage = True
                copies.clear()
            elif final_stage and words[0].upper() == "COPY":
                self.assertGreaterEqual(len(words), 3)
                copies.append(words[1:])
        return copies

    def test_all_transitive_local_modules_are_in_image(self):
        modules = {path.stem: path for path in ROOT.glob("*.py")}
        pending = ["server"]
        reachable = set()
        while pending:
            module = pending.pop()
            if module in reachable or module not in modules:
                continue
            reachable.add(module)
            for node in ast.walk(ast.parse(modules[module].read_bytes())):
                if isinstance(node, ast.Import):
                    pending.extend(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    pending.append(node.module.split(".")[0])

        copied = {
            source for *sources, destination in self.copy_instructions()
            if destination == "/app/" for source in sources
        }
        missing = sorted(f"{name}.py" for name in reachable if f"{name}.py" not in copied)
        self.assertFalse(missing, f"Local imports missing from /app: {', '.join(missing)}")

    def test_import_from_production_copy_only(self):
        copies = self.copy_instructions()
        self.assertIn(["--from=media", "/vendor", "/app/vendor"], copies)
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory) / "app"
            app.mkdir()
            for *sources, destination in copies:
                if sources[0].startswith("--"):
                    self.assertEqual((sources, destination), (["--from=media", "/vendor"], "/app/vendor"))
                    # The real bundles are built in the media stage and are
                    # checked separately by the Dockerfile, not repository files.
                    continue
                self.assertEqual(destination, "/app/")
                for source in sources:
                    self.assertEqual(Path(source).name, source)
                    self.assertTrue((ROOT / source).is_file(), source)
                    shutil.copyfile(ROOT / source, app / source)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(("WV_", "RAILWAY_", "PYTHON"))}
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-c",
                 "import sys; sys.path.insert(0, '.'); import server"],
                cwd=app, env=env, capture_output=True, text=True, timeout=40,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
