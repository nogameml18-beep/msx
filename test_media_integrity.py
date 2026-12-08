"""Offline tests for media tarball validation; no registry or real player data."""
import base64
import hashlib
import io
import json
import os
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
            fake_npm = root / "npm"
            fake_npm.write_text("#!" + sys.executable + "\n" + """import json, os, pathlib, shutil, sys
root = pathlib.Path(os.environ['FIXTURES'])
metadata = json.loads((root / 'metadata.json').read_text())
command = sys.argv[1]
if command == 'pack':
    name, digest = metadata[sys.argv[4]]
    shutil.copyfile(root / name, name)
    if os.environ.get('MODE') == 'tamper' and name.startswith('mpegts'):
        with open(name, 'ab') as f: f.write(b'tampered')
elif command == 'view':
    name, digest = metadata[sys.argv[2]]
    if os.environ.get('MODE') == 'invalid' and name.startswith('mpegts'):
        digest = 'sha1-invalid'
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
            for mode in ("tamper", "invalid"):
                with self.subTest(mode=mode):
                    result = subprocess.run(["sh", str(BUILD), str(dest)], env=dict(env, MODE=mode), capture_output=True, text=True, timeout=15)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(sentinel.read_bytes(), b"previous working asset")
                    self.assertFalse((dest / "mpegts.min.js").exists())
            result = subprocess.run(["sh", str(BUILD), str(dest)], env=dict(env, MODE="valid"), capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sentinel.read_bytes(), b"hls.js@1.7.4")
            self.assertEqual((dest / "mpegts.min.js").read_bytes(), b"mpegts.js@1.8.2")
            self.assertEqual(result.stdout.count("sha512-"), 2)


if __name__ == "__main__":
    unittest.main()
