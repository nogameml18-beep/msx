"""Read-only public smoke check for the pinned WhoVision RC1 homologation.

Run: python verificar-homologacao-rc1.py
Self-test: python verificar-homologacao-rc1.py --self-test
No credentials, registration, POST, third-party requests or redirects.
"""
import argparse
import json
import sys
import unittest
from urllib.request import Request, build_opener, HTTPRedirectHandler

BASE = "https://app.whovision.online"
MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 12
PATHS = ("/health", "/msx/start.json", "/msx/plugin.html", "/tv")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(path):
    if path not in PATHS:
        raise ValueError("Rota fora da lista autorizada")
    request = Request(BASE + path, headers={"Accept": "*/*", "User-Agent": "WhoVision-RC1-Smoke/1.0"}, method="GET")
    with build_opener(NoRedirect()).open(request, timeout=TIMEOUT) as response:
        if response.status != 200:
            raise ValueError("HTTP diferente de 200")
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("Resposta excede limite de leitura")
        return response.headers.get_content_type(), body


def validate(path, content_type, body):
    if path in ("/health", "/msx/start.json"):
        if content_type != "application/json":
            raise ValueError("Content-Type JSON incorreto")
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError("Objeto JSON esperado")
        if path == "/health":
            if data.get("ok") is not True:
                raise ValueError("Health check inválido")
        elif data.get("name") != "WhoVision" or data.get("parameter") != "content:request:interaction:home@" + BASE + "/msx/plugin.html":
            raise ValueError("Entrada MSX incorreta")
    elif path in ("/msx/plugin.html", "/tv"):
        if content_type != "text/html":
            raise ValueError("Content-Type HTML incorreto")
        html = body.decode("utf-8")
        required = (
            ("Interface Cinema (experimental)", "/tv?from=msx", "function nav(")
            if path == "/msx/plugin.html"
            else ('id="searchShortcut"', 'id="profileShortcut"', 'id="exitMsx"', "function liveCinema(", "function directEpisodes(", "function nextSeriesEpisode(")
        )
        if not all(marker in html for marker in required):
            raise ValueError("Marcadores esperados da interface ausentes")
    else:
        raise ValueError("Rota fora da lista autorizada")


def run(probe=fetch, emit=print):
    failed = 0
    for path in PATHS:
        try:
            validate(path, *probe(path))
        except Exception as exc:
            failed += 1
            # Only exception class, never response bodies, URLs or credentials.
            emit("FALHA " + path + " (" + type(exc).__name__ + ")")
        else:
            emit("OK " + path)
    emit("Verificacoes publicas: " + str(len(PATHS) - failed) + "/" + str(len(PATHS)))
    emit("Nao valida login, licenca, reproducao, SHA implantado ou compatibilidade fisica.")
    return int(failed != 0)


class SmokeTests(unittest.TestCase):
    def fixture(self, path):
        if path == "/health":
            return "application/json", b'{"ok":true}'
        if path == "/msx/start.json":
            return "application/json", json.dumps({"name": "WhoVision", "parameter": "content:request:interaction:home@" + BASE + "/msx/plugin.html"}).encode()
        if path == "/msx/plugin.html":
            return "text/html", b"Interface Cinema (experimental) /tv?from=msx function nav("
        return "text/html", b'id="searchShortcut" id="profileShortcut" id="exitMsx" function liveCinema( function directEpisodes( function nextSeriesEpisode('

    def test_valid(self):
        self.assertEqual(run(self.fixture, lambda _: None), 0)

    def test_wrong_origin(self):
        with self.assertRaises(ValueError):
            validate("/msx/start.json", "application/json", b'{"name":"WhoVision","parameter":"https://invalid.example"}')

    def test_false_health(self):
        with self.assertRaises(ValueError):
            validate("/health", "application/json", b'{"ok":false}')

    def test_wrong_content_type(self):
        with self.assertRaises(ValueError):
            validate("/tv", "application/json", b"{}")

    def test_missing_interface(self):
        with self.assertRaises(ValueError):
            validate("/tv", "text/html", b"<html>error</html>")

    def test_failure_is_reported_without_body(self):
        messages = []
        def bad(path):
            if path == "/health":
                raise OSError("sensitive test value")
            return self.fixture(path)
        self.assertEqual(run(bad, messages.append), 1)
        self.assertNotIn("sensitive test value", " ".join(messages))

    def test_reject_redirect_and_unapproved_path(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://invalid.example"))
        with self.assertRaises(ValueError):
            fetch("/admin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    else:
        sys.exit(run())
