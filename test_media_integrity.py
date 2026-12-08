"""Offline tests for media tarball validation; no registry or real player data."""
import base64
import hashlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

BUILD = Path(__file__).resolve().with_name("build_media_assets.sh")
PACKAGES = {
    "hls.js@1.7.4": ("hls.js-1.7.4.tgz", "package/dist/hls.min.js"),
    "mpegts.js@1.8.2": ("mpegts.js-1.8.2.tgz", "package/dist/mpegts.js"),
}


class MediaIntegrityTests(unittest.TestCase):
    def test_build_checks_both_archives_before_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixtures = root / "fixtures"
            fixtures.mkdir()
            metadata = {}
            for spec, (name, bundle) in PACKAGES.items():
                archive = fixtures / name
                with tarfile.open(archive, "w:gz") as output:
                    for path, data in ((bundle, spec.encode()), ("package/LICENSE", b"fixture license")):
                        member = tarfile.TarInfo(path)
                        member.size = len(data)
                        output.addfile(member, io.BytesIO(data))
                digest = base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
                metadata[spec] = [name, "sha512-" + digest]
            (fixtures / "metadata.json").write_text(json.dumps(metadata))
            # Exercise the production verifier with disposable fixture pins.
            script = BUILD.read_text()
            for spec, (name, digest) in metadata.items():
                pattern = r"(?m)^verify_package " + re.escape(spec) + " " + re.escape(name) + r" 'sha512-[A-Za-z0-9+/]{86}=='$"
                script, count = re.subn(pattern, lambda _: "verify_package " + spec + " " + name + " '" + digest + "'", script)
                self.assertEqual(count, 1)
            fixture_build = root / "build_media_assets.sh"
            fixture_build.write_text(script)
            fake_npm = root / "npm"
            fake_npm.write_text("#!" + sys.executable + "\n" + """import base64, hashlib, json, os, pathlib, shutil, sys
root = pathlib.Path(os.environ['FIXTURES'])
metadata = json.loads((root / 'metadata.json').read_text())
command = sys.argv[1]
if command == 'pack':
    name, digest = metadata[sys.argv[4]]
    shutil.copyfile(root / name, name)
    if os.environ.get('MODE') in ('tamper', 'forged') and name.startswith('mpegts'):
        with open(name, 'ab') as f: f.write(b'tampered')
elif command == 'view':
    name, digest = metadata[sys.argv[2]]
    if os.environ.get('MODE') == 'invalid' and name.startswith('mpegts'):
        digest = 'sha1-invalid'
    if os.environ.get('MODE') == 'forged' and name.startswith('mpegts'):
        digest = 'sha512-' + base64.b64encode(hashlib.sha512(pathlib.Path(name).read_bytes()).digest()).decode()
    print(json.dumps(digest))
else:
    raise SystemExit('unexpected npm command')
""")
            fake_npm.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"], FIXTURES=str(fixtures))
            dest = root / "vendor"
            dest.mkdir()
            sentinel = dest / "hls.min.js"
            sentinel.write_bytes(b"previous working asset")
            for mode in ("tamper", "invalid", "forged"):
                with self.subTest(mode=mode):
                    result = subprocess.run(["sh", str(fixture_build), str(dest)], env=dict(env, MODE=mode), capture_output=True, text=True, timeout=15)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(sentinel.read_bytes(), b"previous working asset")
                    self.assertFalse((dest / "mpegts.min.js").exists())
            result = subprocess.run(["sh", str(fixture_build), str(dest)], env=dict(env, MODE="valid"), capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sentinel.read_bytes(), b"hls.js@1.7.4")
            self.assertEqual((dest / "mpegts.min.js").read_bytes(), b"mpegts.js@1.8.2")
            self.assertEqual(result.stdout.count("sha512-"), 2)


if __name__ == "__main__":
    unittest.main()
