# Android Native preview 2.0.27 (prepared, not published)
- Native profile selection is a compact WhoVision-branded avatar grid, on entry and via the header avatar. The pencil enters profile editing; real existing cloud operations are preserved.
- On a new authorized revision, the native app waits if the server explicitly reports partial indexing, then prepares initial Home/live/movie/series pages and available metadata/art/EPG. It stores bounded revision-scoped data and does not download the entire large catalog or all artwork into a TV. Cached data is used on subsequent authorized openings; new data is refreshed in background. No locally invented content or completeness claim is made.
- Subscription notice uses only actual app/playlist validity, when the earlier known expiry is at most 3 days away, with account and acknowledge actions.
- Isolated nativepreview5 is a separately installable preview; the existing nativepreview4 stays installed. A new signing key can change ANDROID_ID/MAC on Android 8+, requiring legitimate account recovery or linking. Distribution APK must be signed with the persistent preview certificate (never the production key), not the ephemeral CI verification certificate.
- Preview5 OTA is optional and private, checked after the intro and a verified device session. POST `/api/device/android/native-preview5/version` with the authorized session token, package, installed version code and certificate SHA-256. Response must identify the exact preview5 package/channel, newer version, signed APK SHA-256, certificate SHA-256, exact byte size and optional (not mandatory) offer. GET `/api/device/android/native-preview5/download` requires the same bearer and exact offered hash, package, installed code and certificate hash in headers. Both calls use HTTPS to the fixed WhoVision origin, no redirects, and no credentials in URLs.
- "Atualizar agora" downloads into the app cache, verifies size, SHA-256, exact package/version and identical installed signing certificate before invoking the OS installer, which requires user consent. "Continuar" declines only the offered version; manual checking can show it again, and a newer version can be offered automatically. No silent installation, broad permissions, or stable/preview4 fallback.
- This private preview5 server feed and APK access must be independently configured and enabled only after signed APK publication is explicitly authorized. No publicly downloadable preview5 APK, GitHub credentials in the app, or production/stable modifications. Existing preview4 and stable Web OTA unchanged; store builds use their store, not sideloading.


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

### Prévia 2.0.27 — apresentação do Ao Vivo

- Tela cheia compacta com ações, EPG e reprodução originais preservados; a prévia Media3 já autorizada pode transferir o mesmo player, seletor, MediaItem e conexão para fullscreen, sem uma nova autorização.
- PiP oficial do Android com vídeo sozinho, aspecto real e redimensionamento do sistema quando disponível. Sem segunda prévia competindo pela reprodução; motores alternativos seguem seu fluxo original.
- Zoom automático limitado ao aspecto real; imagem inteira, preencher e 110/120/130/150 manuais sem deformação.
- Teste do caminho real com fixture sintética, contador de autorizações, superfície e PiP.

### Prévia 2.0.26 — fontes VOD e recuperação

- As fontes verificadas do mesmo título aparecem mesmo sem rótulo de idioma ou resolução; rótulos do catálogo são separados das faixas e dimensões reais do Media3.
- Uma falha HTTP de origem permite apenas uma nova autorização do mesmo item, respeitando Retry-After e bloqueios. Outras fontes só são abertas por escolha expressa do usuário e autorização própria; nenhuma troca implícita por título.
- Em caso de falha antes da primeira reprodução, uma fonte alternativa explicitamente escolhida começa do início e só é confirmada após READY e quadro efetivamente decodificado. Não altera a versão assinada anterior.

### Prévia 2.0.25 — sincronização
- Primeira abertura/revisão espera confirmação do índice completo do servidor, sem transferir todo o catálogo ao aparelho. Aberturas seguintes reutilizam apenas o cache autorizado coerente da mesma revisão e perfil.
- Telas prioritárias em paralelo, capas verificadas por papel, sinopses/metadados e EPG em filas próprias durante o aquecimento. Limite de espera da interface não limita banda: os resultados reais continuam em segundo plano e a interface informa pendências sem alegar que todas as capas do provedor estão disponíveis.
