#!/usr/bin/env python3
"""Static parity invariants for the Android native app.

Runs without an Android SDK (CI runs it before Gradle; developers can run
it anywhere). It checks the P0 parity rules that must never regress and
that no backend/panel/MSX file was touched by this front. Behavioural
rules live in NativeParity + NativeParityTest (JUnit, run by Gradle).
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
JAVA = ROOT / "android-native/app/src/main/java/online/whovision/tv/nativeapp"

failures = []


def check(condition, message):
    print(("ok  " if condition else "FAIL") + " " + message)
    if not condition:
        failures.append(message)


def read(name):
    return (JAVA / name).read_text(encoding="utf-8")


main = read("NativeMainActivity.java")
api = read("NativeApi.java")
player = read("NativePlayerActivity.java")
images = read("NativeImages.java")
rank = read("NativeRankView.java")
poster = read("NativePosterImageView.java")
parity = read("NativeParity.java")
manifest = (ROOT / "android-native/app/src/main/AndroidManifest.xml").read_text()
gradle = (ROOT / "android-native/app/build.gradle").read_text()

# Login provedor: codigo + usuario + senha, aparelho novo, senha preservada
check("providerLogin" in api and "/api/device/provider/connect" in api,
      "login provedor usa provider/connect")
check("claim_proof" in api and '"claim"' in api,
      "importacao com poll + claim de sessao")
check("clearPassword" in parity and "upstream_406" in parity,
      "senha preservada em indisponibilidade (406), limpa so na recusa")
check("Etapa:" in parity, "erro de login nomeia etapa e causa")
check("logoText" in main and "footerLink" in main and "loginField" in main,
      "tela inicial: logomarca grande centralizada, provedor/usuario/senha/MAC, rodape discreto")
check("setSaveEnabled(false)" in main, "senha nao e salva no estado da tela")

# Home: so Top 10 Filmes + Top 10 Series (+ continuar real)
check("heroCard" not in main and "DESTAQUE" not in main,
      "Home sem hero/prateleira extra")
check('"TOP 10 FILMES"' in main and '"TOP 10 SÉRIES"' in main,
      "Home Top 10 Filmes e Series simultaneos")
check("homeSectionAllowed" in main, "Continuar so com itens reais")

# Top 10 numero so vazado, sem invadir a capa
check("Paint.Style.STROKE" in rank and "Paint.Style.FILL" not in rank,
      "numero Top 10 so contorno (vazado)")

# Capas inteiras 2:3 sem crop, aquecidas, cache/qualidade
check("CENTER_CROP" not in main + poster + player, "nenhuma capa com crop")
check("FIT_CENTER" in poster, "capa inteira FIT_CENTER")
check("posterHeight" in poster, "capa 2:3")
check("void warm(" in images and "warmArt" in main, "aquecimento de capas")
check("DiscardOldestPolicy" in images and "2048" in images,
      "fila de capas nao descarta silenciosamente")
check("DISK_BYTES = 48" in images, "cache de capas em disco ampliado")

# Ao vivo EPG + preview; fullscreen OSD
check("livePreviewPane" in main and "AGORA ·" in main,
      "Ao Vivo com preview e EPG agora/depois")
for token in ("Inteira", "PiP", "Qualidade", "Programação", "Guia",
              "ASSISTINDO", "panelScrim", "KEYCODE_CHANNEL_UP", "zap("):
    check(token in player, f"fullscreen OSD tem {token}")
check("supportsPictureInPicture" in manifest, "manifest declara PiP")
check("sensorLandscape" in manifest, "fullscreen abre na horizontal")

# Parental desbloqueio real
check('"unlock"' in api and "parental_grant" in api,
      "desbloqueio parental com grant do servidor")
check("Desbloquear com PIN" in main, "UI de desbloqueio parental")

# Favoritos/continuar/busca com capas e progresso; temporadas premium
check("progressFraction" in main, "progresso em continuar/favoritos")
check("Resultados da busca" in main and "warmArt(list)" in main,
      "busca com capas")
check("Temporada " in main and "episodesBox" in main,
      "temporadas premium com episodios")

# MAC/sessao Fire API 22; toque celular
check("minSdk 22" in gradle, "minSdk 22 (Fire OS 5)")
check("SDK_INT>=26" in main, "autofill guardado por API")
check("java.util.function" not in main + player, "sem APIs Java 8+ do Android 24+")
check("../android-tv" not in gradle, "branding autossuficiente (sem android-tv)")
check((ROOT / "android-native/app/src/main/res/drawable/wv_icon.xml").exists()
      and (ROOT / "android-native/app/src/main/res/drawable-xhdpi/wv_tv_banner.png").exists(),
      "icone e banner dentro de android-native")

# Escopo: nada fora de android-native/ e dos workflows do nativo
try:
    changed = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT,
        capture_output=True, text=True, timeout=30).stdout.splitlines()
    outside = []
    for line in changed:
        path = line[3:].strip().strip('"')
        if path.startswith("android-native/"):
            continue
        if path in (".github/workflows/build-android-native-preview.yml",
                    ".github/workflows/test-android-native-emulators.yml"):
            continue
        outside.append(path)
    check(not outside, f"sem tocar backend/painel/MSX (fora do escopo: {outside})")
except Exception as exc:  # git unavailable: scope check is best-effort here
    print(f"skip escopo git: {exc}")

# Sem credenciais reais nos fixtures
tests = "".join(p.read_text(encoding="utf-8")
                for p in (ROOT / "android-native/app/src/test").rglob("*.java"))
check(not re.search(r"(?i)(password|senha)\s*=\s*\"(?!senha-fixture|p\")", tests),
      "fixtures sinteticas, sem credenciais reais")

if failures:
    print(f"\n{len(failures)} invariante(s) quebrada(s)")
    sys.exit(1)
print("\nparidade: todas as invariantes ok")
