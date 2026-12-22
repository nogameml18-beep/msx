# Home Premium — Etapa 1 (backend)

Esta etapa parte do merge #166 e não altera HTML/JS da Home, APK, painel mensal, entrada/seleção de perfis, VOD/remux/relay ou workflows. A Etapa 2 deve consumir os novos campos e executar a validação de interface; não abrir PR antes dela.

## Arte da lista

- M3U `tvg-logo` e alternativos reais, Xtream `stream_icon`, `cover` e backdrop do provedor têm preferência. Grants opacos autorizados e vinculados à revisão preservam origem privada. O proxy converte formatos raster WebP/AVIF em JPEG quando habilitado. URL pública aprovada pelo operador permanece direta no modo estrito do #166; não reativar tráfego de proxy implicitamente.
- `poster_source`/`backdrop_source`: `playlist`, `tmdb_fallback` ou `none`; `artwork_pending` diferencia candidato ainda não verificado, transporte temporário, ou política sem proxy de ausência definitiva. `poster_available` e `backdrop_available` no catálogo Home indicam verificação. A API não considera HTTP 429, timeout ou fila como imagem definitivamente inválida. 404/403/5xx definitivo ou conteúdo não raster válido podem liberar fallback; a consulta de arte não substitui imagem válida da lista.
- A busca explícita por créditos de uma pessoa permanece distinta do enriquecimento automático do título; nenhum resultado fictício. Arte associada ao elenco também conserva a prioridade da lista. A Home verifica uma janela limitada de candidatos de forma assíncrona, evitando probes em massa; `hero_candidates` deve ser consumido quando houver arte real já validada. Se nenhum candidato puder ser verificado, não criar uma imagem fictícia; preservar Home navegável.

## EPG

`POST /api/device/catalog/epg` recebe token de sessão, revisão e referência `seq` do canal (e parâmetros de dia/fuso). Captura `url-tvg`/`x-tvg-url` no cabeçalho M3U, guarda fonte protegida vinculada à revisão, consulta XMLTV com prioridade de `tvg-id`, seguida de nome normalizado não ambíguo. Xtream mantém guia short/full real e fallback XMLTV do provedor. Sem programa, retorna lista vazia. Não transitam credenciais XMLTV para cliente. Listas M3U antigas precisam de reimportação para capturar o cabeçalho; o consumo visual no EPG da Home/Ao Vivo fica para Etapa 2.

## Catálogo Home e sincronização

As respostas de Home mantêm `items` por compatibilidade e acrescentam `shelves`, com referências aos itens do catálogo ativo (`top`, `releases`, `recently_added`, `categories`, `hero_candidates`), além de `hero_refreshing`. Não incluir canais na Home; categorias de ruído perdem prioridade no Hero quando há alternativas reais. Lista pequena permanece pequena, sem completar com conteúdo artificial. Ao terminar uma publicação no meio do polling, o backend reconcilia seleção/revisão no mesmo estado de dados atual, sem devolver a revisão anterior como a nova.
