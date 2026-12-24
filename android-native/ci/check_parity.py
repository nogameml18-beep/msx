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
replica = read("NativeReplicaB.java")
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

# Pos-login: tela cheia "Quem vai assistir?" (modelo da referencia)
check("showProfilePicker" in main and "Quem vai assistir?" in main
      and "Gerenciar perfis" in main and "Adicionar" in main,
      "pos-login tela cheia Quem vai assistir com Adicionar/Gerenciar")
check("lastProfile" in main and "saveLastProfile" in main
      and "profileChosen=false;refreshProfiles(true)" in main,
      "ultimo perfil lembrado sem pular a tela de perfis")
check("cachedProfiles" in main and "profileOnlyRecords" in main,
      "perfis em cache local imediato, sync em segundo plano")
check("Quem está assistindo?" not in main,
      "sem dialogo simples antigo de perfis")

# Home: Hero real + Top 10 Filmes + Top 10 Series (+ continuar real)
check("addHero" in main and "hero_candidates" in main,
      "Home com hero real (hero_candidates/top), sem prateleira extra")
check("homeNeedsRetry" in main and "fetchHomeKind" in main,
      "Home retry em refreshing/cache=cold, Filmes e Series isolados")
check("continueCardVisible" in main and "enrichContinue" in main,
      "Continuar so com capa/titulo reais (nunca card preto vazio)")
check("navStacked" in main and "navLabelFits" in parity
      and "navAllVisible" in parity and "navDisplayLabel" in main,
      "nav 5 destinos sempre visiveis sem rolagem (Minha lista via avatar)")
check("DETAILS_TIMEOUT_MS" in main and "Tentar carregar a sinopse" in main
      and "detailsIo" in main,
      "detalhes premium com timeout+retry, sem carregando infinito")
check('"Top 10 filmes"' in main and '"Top 10 séries"' in main,
      "Home Top 10 Filmes e Series simultaneos")
check("homeSectionAllowed" in main, "Continuar so com itens reais")

# Top 10 numero so vazado, sem invadir a capa
check("Paint.Style.STROKE" in rank and "Paint.Style.FILL" not in rank,
      "numero Top 10 so contorno (vazado)")
check("clipRect" in rank and "rankColumnDp" in main
      and "setClipChildren(true)" in main,
      "numero vazado em coluna reservada e clipada, sem invadir capa/titulo")

# Capas inteiras 2:3 sem crop, aquecidas, cache/qualidade
check("posterArt" in main and "backdropArt" in main
      and "FrameLayout.LayoutParams(-1,-1)" in main,
      "v19: hero preenche inteiro igual web (capa retrato mobile, backdrop TV)")
check("setVerticalScrollBarEnabled(false)" in main
      and "android:scrollbars" in (ROOT / "android-native/app/src/main/res/values/styles.xml").read_text(encoding="utf-8"),
      "v19: sem linha lateral de subir/descer em nenhuma tela")
grid_src = read("NativePosterGrid.java")
check("setVerticalScrollBarEnabled(false)" in grid_src
      and "setFastScrollEnabled(false)" in grid_src,
      "auditoria v19: grade sem scrollbar/fast-scroll explicitos")
check("inFlight" in images and "RejectedExecutionException" in images
      and "DiscardOldestPolicy" not in images,
      "auditoria v19: capas dedupadas, sem descarte silencioso nem crash pos-close")
check("artCandidates" in main and "showAttempt" in images,
      "auditoria v19: capa com cadeia de reserva real")
check("gridCell" in main and "convertView" in main,
      "auditoria v19: grade recicla celulas (convertView)")
mac_src = read("DeviceMac.java")
check(".commit()" in mac_src, "auditoria v19: MAC fixo gravado com commit")
check("FIT_CENTER" in poster, "capa inteira FIT_CENTER")
check("posterHeight" in poster, "capa 2:3")
check("void warm(" in images and "warmArt" in main, "aquecimento de capas")
check("AbortPolicy" in images and "2048" in images,
      "fila de capas nao descarta silenciosamente")
check("DISK_BYTES = 48" in images, "cache de capas em disco ampliado")

# Ao vivo EPG + preview; fullscreen OSD
check("livePreviewPane" in main and "AGORA ·" in replica and "epgNextLabel" in replica,
      "Ao Vivo com preview e EPG agora/depois")
for token in ("Inteira", "PiP", "Qualidade", "Programação", "Guia",
              "ASSISTINDO", "panelScrim", "KEYCODE_CHANNEL_UP", "zap("):
    check(token in player, f"fullscreen OSD tem {token}")
check("supportsPictureInPicture" in manifest, "manifest declara PiP")
check('screenOrientation="landscape"' in manifest
      and "SCREEN_ORIENTATION_LANDSCAPE" in player,
      "fullscreen abre na horizontal imediato (sem letterbox vertical)")
check("setUseController(false)" in player and "exo_play_pause" not in player,
      "OSD unico premium, sem controlador Media3 duplicado")
check("loadingVisible" in player and "setKeepContentOnPlayerReset(true)" in player,
      "badge estavel com histerese e zap sem detach prematuro")
for token in ("Favoritar", "Anterior", "Recarregar", "Diagnóstico", "Zoom"):
    check(token in player, f"fullscreen OSD tem {token}")

# Catalogo: nunca infinito, cache instantaneo, Ao Vivo limpo
check("catalogIo" in main and "CATALOG_WATCHDOG_MS" in main and "showCatalogError" in main,
      "catalogo com executor dedicado, watchdog e erro com causa+retry")
check("catalogShouldRetry" in parity and "catalogFailure" in parity,
      "retry unico transiente e causa real do catalogo")
check("persistFirstPage" in main and "prefetchCatalog" in main and "prefetchNext" in main,
      "primeira pagina/categorias em cache e prefetch com capas")
check("liveSecondaryLabel" in main and "liveGuideDialog" in main
      and "addGuideSections" in main and "epgDayLabel" in parity
      and "Hoje" in parity and "Amanhã" in parity,
      "Ao Vivo titulo uma vez e programacao agrupada por dia da lista")
# Home captura MaxPro: nav 5 destinos (Minha lista via avatar/
# config), barra inferior mobile / topo D-pad TV sobre o hero,
# header logo/busca/avatar SOBRE a arte (sem faixa empurrando)
check('"mylist"' in main and '"Minha lista"' in main and "NAV_COUNT = 5" in parity
      and "navAllVisible" in parity and "headerFits" in parity
      and "heroArtHeightDp" in main and "overlay" in main
      and '"home","live","movie","series","sport"' in main,
      "nav 5 destinos, header sobre o hero, Minha lista via avatar")
check("globalSearchDialog" in main and "Configurações" in main
      and "Trocar perfil" in main and "clockTick" in main and "clockLabel" in main
      and "avatarMenu" in main and "headerClockWidthDp" in parity,
      "header referencia: logo esquerda, busca+avatar direita, relogio so TV, config no avatar")
check("⧉ Copiar" in main and "haveAccess.setNextFocusRightId" in main
      and "IME_ACTION_DONE" in main,
      "login MAC chip com copiar visivel, rodape no D-pad, IME proximo/pronto")
check("heroArtHeightDp" in main and "heroArtHeightDp" in parity
      and '"▶  Assistir"' in main and "Ver temporadas\"" not in main
      and "DA SEMANA" in parity and "heroSwipeDelta" in main
      and "heroSwipeDelta" in parity,
      "hero full-bleed topo-Continuar, badge TOP N DA SEMANA, swipe, Assistir")
check('"_season"' in main and '"season",season' in main
      and '"episode".equals(item.optString("kind"))' in main,
      "continuar episodio com T:E real do progresso, identidade preservada")
check("loadMyList" in main and "renderCollection" in main
      and "removeProgress" in main and "enrichCollection" in main,
      "Minha lista Favoritos+Continuar capas/progresso/remover (cloud)")
# H2: organizar so com ordens que o backend aceita, cache com ordem
check("sortOptions" in parity and "sortDialog" in main
      and '"provider"' in parity and '"recent"' in parity
      and "put(order)" in main,
      "organizar Padrao/A-Z/Z-A/Recentes conforme backend, cache key com ordem")
check('"order",order' in api and "Ordenação inválida" in api,
      "api envia order validado (vod-browse e xtream/page)")
# H2: hero carrossel Top 10/hero_candidates, dots, coracao, sem crop
check("buildHeroItems" in main and "heroTick" in main and "heroBadge" in parity
      and "Mais informações" in main and "Destaque " in main,
      "hero carrossel Top 1/Top 10 + hero_candidates com dots e coracao")
check("continueCard" in main and "continueRemainingLabel" in parity
      and "episodeLabel" in parity,
      "continuar paisagem com T:E, faltam min e barra de progresso")
# H2: EPG Hoje+7 so dias reais; relacionados reais; trailer condicional
check("epgSchedule" in api and '"days",7' in api and "liveGuideDays" in main,
      "EPG pede janela de 7 dias e mostra so dias reais retornados")
check("related_category" in main and "related_year" in main
      and "addRelatedRails" in main,
      "detalhes com relacionados reais do payload")
check("trailerUrl" in parity and "addTrailerButton" in main,
      "trailer so com campo real https (sem campo, sem botao)")
check("pageStack" in main and "de " in main,
      "paginacao fixa com faixa/total (sem flutuante)")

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

# Frente B: replica de referencia (sidebar/chips, preview lateral,
# busca inline, guia por datas, identidade WhoVision sem marca alheia)
check("categorySidebar" in main and "categoryChips" in main
      and "useSidebar" in replica and "previewBesideList" in replica,
      "replica B: categorias sidebar TV/chips mobile + preview lateral TV")
check("guideDayChip" in replica and "addGuideSections" in main,
      "replica B: programacao por datas reais do EPG da lista")
check("H2" not in main and "MaxPro" not in main and "MaxPro" not in replica,
      "replica B: sem marca H2/MaxPro nas telas do escopo")
check("contentColumns" in replica and "rowCardWidthDp" in replica,
      "replica B: grade/colecoes com largura exata sem corte")

# v18 Frente A: mesmo WhoVision nativo (sem WebView, sem versao
# reduzida), pacote preview2, nav referencia, busca global real
check("versionCode 20" in gradle and "nativepreview2" in gradle
      and "online.whovision.tv" in gradle,
      "v20: versionCode 20 no mesmo pacote nativepreview2")
frente_c = read("NativeFrenteC.java")
check("PROFILE_CHROME_DP = 68" in frente_c
      and "widthPixels-dp(40)" in main and "widthDp()-68" in main,
      "auditoria v19: perfis/login cabem no espaco util (root+caixa)")
all_java = "".join(p.read_text(encoding="utf-8") for p in JAVA.glob("*.java"))
check("android.webkit" not in all_java and "new WebView" not in all_java,
      "mesmo aplicativo nativo: zero WebView, so Views Android")
check('"Início","Ao vivo","Filmes","Séries","Futebol"' in main
      and "avatarMenu" in main and '"Minha lista"' in main,
      "nav inferior 5 destinos da referencia, Minha lista via avatar")
check("runGlobalSearch" in main and "Buscando" in main
      and '"movie","series","live"' in main
      and "globalSearchDialog" in main and "Nova busca" in main,
      "busca global real filmes+series+canais com loading e retry")
check('"▶  Assistir"' in main and '"Detalhes"' in main
      and "heroHeart" in main and "heroDot" in main
      and '"Continuar assistindo"' in main,
      "hero Assistir/Detalhes/coracao/dots e Continuar paisagem")

if failures:
    print(f"\n{len(failures)} invariante(s) quebrada(s)")
    sys.exit(1)
print("\nparidade: todas as invariantes ok")
