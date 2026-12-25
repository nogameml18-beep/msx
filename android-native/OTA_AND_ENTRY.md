# Android Native preview 2.0.23 (prepared, not published)
- Native profile selection is a compact WhoVision-branded avatar grid, on entry and via the header avatar. The pencil enters profile editing; real existing cloud operations are preserved.
- On a new authorized revision, the native app waits if the server explicitly reports partial indexing, then prepares initial Home/live/movie/series pages and available metadata/art/EPG. It stores bounded revision-scoped data and does not download the entire large catalog or all artwork into a TV. Cached data is used on subsequent authorized openings; new data is refreshed in background. No locally invented content or completeness claim is made.
- Subscription notice uses only actual app/playlist validity, when the earlier known expiry is at most 3 days away, with account and acknowledge actions.
- Isolated nativepreview5 is a separately installable preview; the existing nativepreview4 stays installed. A new signing key can change ANDROID_ID/MAC on Android 8+, requiring legitimate account recovery or linking. Distribution APK must be signed with the persistent preview certificate (never the production key), not the ephemeral CI verification certificate.
- Native sideload update check (debug preview only): HTTPS GET /api/android/native/version?packageName=online.whovision.tv.nativepreview5&versionCode=36. Expected channel=native-preview, packageName, versionCode, versionName, apkUrl, sha256, optional changelog. The update requires a strictly newer version, the same package and installed signing certificate, mandatory SHA-256, allowed HTTPS origins, and the user confirms Android installation.
- This native update feed must be configured separately and enabled only after signed APK publication is explicitly authorized. Never use the existing legacy APK metadata route for native updates. Play Store AAB does not request sideload permission; Play delivery and publishing are separate. 

- The production service does not offer preview5 until a separately approved backend change and channel-specific release are published. The existing nativepreview4 OTA and stable Web OTA remain unchanged.

### Prévia 5 — abertura 2.0.20
A abertura usa um único painel nativo com Media3/SurfaceView e o clipe local
adequado ao formato da tela, sem uma segunda logomarca ou diálogo sobre a
Activity. O áudio original dos quatro clipes foi preservado. O log
`WhoVisionStartup` registra o tempo para o primeiro quadro e os contadores
de quadros decodificados/perdidos, sem dados de cliente.

A verificação do vínculo/credencial continua antes e durante o vídeo e
somente uma sessão autorizada pode consultar o catálogo. Na primeira
entrada, indexação e páginas iniciais usam o servidor; nas próximas
entradas, as páginas e destaques são consultados em paralelo com a abertura.
A interface e a decodificação intensiva de capas aguardam o fim da animação;
uma lista grande não é despejada no aparelho. O catálogo anterior da mesma
revisão permanece quando a resposta transitória está vazia.
A fluidez final precisa ser homologada em aparelho físico, inclusive Fire OS.

### Prévia 2.0.23 — catálogo unificado e qualidade em desenvolvimento

- Qualidade Ao Vivo e fontes reais com retorno em falha.
- Filmes/séries agrupados por identidade comprovada e variantes autorizadas.
- Carregamento progressivo e cache de capas/conteúdos de séries.

### Prévia 2.0.22 — VOD: correções homologadas

- Menu combinado de áudio e legendas; resolução de faixas disponíveis.
- Correções de carregamento e normalização de sinopse/elenco.

### Prévia 2.0.21 — VOD
Controles de transporte reorganizados, seleção real de áudio/legendas, histórico local instantâneo com sincronização, identidade de capas e ações contextuais de episódios.
