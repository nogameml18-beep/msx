# Vídeo direto, capas e teto de egress

O Railway continua entregando autorização, API, catálogo e painel. O cliente
recebe mídia diretamente só em um namespace HTTPS público e deliberadamente
aprovado. O CDN público do TMDB entrega imagens w185/w780 diretamente.
A origem privada nunca vira pública só por usar HTTPS: URLs Xtream, M3U com
senha ou queries opacas continuam protegidas pelo relay compatível.

| Variável | Padrão | Ação |
| --- | --- | --- |
| WV_DIRECT_MEDIA_ORIGINS | Vazia | Até 32 namespaces HTTPS públicos separados por vírgula, por exemplo https://media.exemplo.com/public-media/. Aceita arquivos MP4, M4V, WEBM, TS e HLS diretamente abaixo do caminho permitido. |
| WV_DIRECT_ARTWORK_ORIGINS | Vazia | Mesmo formato para JPG, PNG, WEBP, AVIF ou SVG. Os tamanhos públicos do TMDB independem desta lista. |
| WV_MEDIA_RELAY_FALLBACK | true | Preserva as fontes protegidas ou HTTP, sem entregar as credenciais ao cliente. Em false, não emite, renova nem serve o relay; também não inicia remux. |
| WV_ARTWORK_PROXY_FALLBACK | true | Mantém miniaturas controladas de fontes não diretas. Em false, permanece a arte pública aprovada ou a Home com títulos reais sem capa. |
| WV_MEDIA_EGRESS_MB_PER_HOUR | Vazio | Teto opcional por processo em MiB por janela de uma hora. Conta payload de relay, remux público, thumbnails e teste manual de rede. 0 bloqueia esse tráfego. Valor inválido falha fechado. |

Use apenas namespaces de CDN público controlado. Em HLS, as variantes,
segmentos, chaves e redirecionamentos precisam ser públicos e compatíveis com
HTTPS/CORS. Não são aceitos credenciais embutidas, query, porta separada,
redirecionamento inferido como confiável ou curingas. Uma URL assinada
arbitrária não é convertida em origem pública.

O orçamento contabiliza payload, não TLS/cabeçalhos ou a cobrança total do
Railway. Reinícios zeram a janela e cada réplica mantém seu próprio contador.
Um stream ativo do relay pode ser interrompido ao esgotar o orçamento, sem
derrubar autenticação, catálogo ou painel. Após validar a cobertura direta,
desabilite ambos os fallbacks para zero proxy de vídeo e imagens. Se a fonte
exigir segredo reutilizável e não tiver origem direta deliberadamente pública,
o modo zero não reproduz esse conteúdo nem expõe sua credencial.

### Cache de capas por revisão

Com volume persistente, o cache de JPEG usa `artwork-cache-v1.sqlite3` (64 MiB de conteúdo por padrão; `WV_ARTWORK_CACHE_MB` entre 8 e 256 MiB, mais pequena margem SQLite). Mapeamentos de URLs/credenciais são criptografados com a chave de origem existente; a interface recebe somente o ticket opaco. A sessão, licença, lista selecionada e revisão são revalidadas em cada GET/304. Troca/exclusão elimina os registros da revisão anterior; dados antigos são inacessíveis mesmo se a manutenção falhar. A política LRU (4096 registros) e a reserva física de 128 MiB limitam o crescimento; sem espaço ou sem volume, usa-se o cache transitório já existente. Capas JPEG até 320×480 e destaques até 1280×720 mantêm o tamanho de rede ≤480 KiB com qualidade adaptativa; imagens pequenas não são ampliadas artificialmente. O operador continua podendo desabilitar o proxy de imagens com `WV_ARTWORK_PROXY_FALLBACK=false`; nesse caso o cache da CDN/origem externa não pode ser garantido pelo WhoVision. Nenhum fluxo de vídeo usa este cache.
