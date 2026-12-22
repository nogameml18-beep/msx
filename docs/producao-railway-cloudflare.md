# Implantação econômica Railway + Cloudflare

Este PR prepara o backend/web, sem alterar Android APK, assinatura, OTA, workflows ou produção. A base operacional continua sendo `creditos-revendas-v1`.

## Prioridade 1: proteger a sessão e o orçamento

- Quota do plano Railway é crédito/consumo, não teto automático. Use os alertas e, se apropriado, um limite de cobrança; atingir o limite pode interromper o serviço. Acompanhe uso de CPU, RAM, volume e egress. **Não configure CDN para servir streams de terceiros sem autorização do provedor**.
- Cliente recebe mídia diretamente apenas de origem HTTPS pública expressamente autorizada e compatível com o player, evitando exposição de senhas, tokens reutilizáveis e mixed content. Fontes protegidas/incompatíveis precisam do relay autenticado existente, ou de uma concessão temporária emitida pelo provedor. Desligar fallback pode tornar esses conteúdos indisponíveis. Não transformar a Railway em CDN de mídia.
- Configure uma réplica inicialmente para SQLite em `/data`; limite CPU/RAM após observar picos reais (ex.: 1 vCPU e 1 GB como teste, não garantia de custo). Evite guardar dumps no dispositivo. Volume exclusivo impede garantia de zero downtime durante cada deploy; healthcheck `/health` e timeout 300 s, sem chamadas a provedores, reduzem risco. Para múltiplas réplicas, primeiro migrar estado compartilhado e coordenação para serviços apropriados.

## Cache e rede

- Cloudflare: cache somente ativos estáticos versionados. Nunca use Cache Everything em `/api/*`, `/admin*`, `/tv`, `/msx/*`, tickets, manifestos privados, relay e imagens protegidas. Os ativos `?v=<hash>` correspondentes aos bytes servidos têm 1 ano e ETag/304; versão ausente/errada não é imutável. O HTML continua no-store para compatibilidade e ativação.
- Catálogo, EPG e páginas autorizadas permanecem privadas, com gzip negociado (Brotli opcional no edge). Não compartilhar catálogo autenticado, estado de sessão ou MSX por CDN. Autorização, bloqueio, vencimento, tombstone e seleção são verificados no banco; cache de metadados de exibição é vinculado à revisão/estado, não ao MAC como prova de identidade.
- `REDIS_URL` é opcional; só `redis://` ou `rediss://` para nome privado `*.railway.internal`. Cache compartilhado guarda apenas URL pública TMDB de pôster com chave hash e TTL (sem credenciais do provedor nem dados de sessão). Ausência/indisponibilidade Redis mantém cache local, sem bloquear autenticação. `WV_REDIS_ART_TTL_SECONDS=600` (60–3600).
- CORS do relay nativo permanece restrito à origem própria e MSX oficial, preflight de GET/HEAD/Range em HTTPS: 86400 s. Não use `*` com credenciais nem confie em origem ou IP encaminhado arbitrário.
- Respostas de catálogo têm paginação existente. Série excepcionalmente grande que exceder 1,8 MB retorna HTTP 413 tipado sem descartar episódios; não equivale a paginação de episódios, que ainda requer contrato cliente/servidor.

## Publicação

Aplique variáveis no Railway somente depois da homologação e com autorização do administrador. Não há merge/deploy neste PR. Valide `/health`, ativação, lista, Home, reprodução, favoritos/checkpoints e administração. Chromium/automação não substituem testes físicos em Android, Fire Stick, LG, Samsung e Media Station X. Monitorar tráfego e custo efetivos antes de aumentar concorrência.

## Variáveis de aplicação

- `LOG_LEVEL=WARNING` em produção; `INFO` temporariamente para diagnóstico sanitizado. Não registre URLs de upstream, senhas ou tokens.
- `WV_BOOTSTRAP_METADATA_TTL_SECONDS=600` (300–900): apenas informações de exibição; autorização continua consultando os dados atuais.
- `WV_TRUSTED_EDGE_CIDRS` vazio por padrão. Só configure CIDRs do **peer imediato comprovado** e que limpe `X-Real-IP`; não use CIDRs amplos. Se não houver cadeia confiável, o limite IP opera no endereço de transporte e pode agrupar clientes; monitore 429.
- `WV_RATE_<CLASSE>_IP` e `_SUBJECT` (1–9999), por classe `LOGIN`, `REGISTER`, `ENTRY`, `PROVIDER_LOGIN`, `PANEL_ACTIVATION`, `SEARCH`, `SYNC`, `SYNC_REFRESH`, `PLAYLIST_REFRESH`. Defaults por janela: login 8/8 em 600 s, entrada 900/120 em 60 s, painel 120/30 em 60 s, busca 600/120 em 60 s, sincronização 1200/100 em 60 s; outros protegidos conforme a rota. Não enfraquecer as proteções existentes.
- `WV_CATALOG_DISK_MB`: ajuste conforme espaço livre e requisitos do catálogo (ex. 2000 em volume 5 GB após medir); preserve reserva física. `WV_DIRECT_MEDIA_ORIGINS`, `WV_DIRECT_ARTWORK_ORIGINS`, `WV_MEDIA_RELAY_FALLBACK`, `WV_ARTWORK_PROXY_FALLBACK`, `WV_MEDIA_EGRESS_MB_PER_HOUR`: ver [entrega de mídia](../MEDIA_DELIVERY.md) para valores e limites. Com ambos os fallbacks false a origem precisa ser publicamente aprovada e compatível; não se expõe segredo em troca de redução de custo.
