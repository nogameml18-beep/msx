# WhoVision — ciclo 10: retorno ao título selecionado
## Base
1638ee1fe3caa1171edd03755abc7db367e7cf67: servidor, navegador, protocolo nativo MSX e ambas migrações aprovados (47983755836 e 47983755818); escala em execução na consulta.

## Implementação
- server.py (e5e7cef): retorno do player e da tela de temporadas ao catálogo Xtream (filmes, séries, canais) e M3U indexado por referência de sessão com rota original, ordenação, página e identificador do título. Foco explícito em um único item na resposta MSX, inclusive quando está na segunda ou terceira página visual do lote. Se o título não estiver mais presente no lote, foco no primeiro título disponível. Sem deslocar ou reordenar o catálogo. Referências continuam limitadas e isoladas por revisão, modo, dispositivo, perfil e lista.
- test_msx_plugin.cjs (2624709, 6d53702): casos de lote de 60 títulos para os três tipos, retorno do player e temporadas, foco único, M3U, retorno após falha de preparação, reordenação e remoção do título.
- Documentação consultada: https://www.msx.benzac.de/wiki/index.php?title=Content_Item_Object (focus), https://www.msx.benzac.de/wiki/index.php?title=Content_Root_Object (pages). O JSON contém foco explícito; seleção física entre páginas depende da implementação do MSX e ainda requer teste na TV.
- Nenhuma mudança no layout da Home, regra comercial, histórico, produção ou infraestrutura.

## Validação
26247098ac1b986f6676c2fb81d963ea3d754ca1: protocolo MSX e ambas migrações aprovados; servidor, navegador e escala ainda executando (47984019275 e 47984019207).
6d537025aa8798304ee7b5b876e2cdab1d5babf7: testes adicionais iniciados (47984090750 e 47984090733). Não declarar aprovação integral até conclusão.
Não houve teste físico ou comparação direta com vídeos de referência.

## Próximo passo
Confirmar CI da revisão funcional e deste registro, corrigir regressões. Estender restauração de foco para episódios e temporadas, incluindo página de origem, sem alterar o player ou suas permissões. Continuar refinamento de pôsteres e verificar candidato de homologação em nuvem com backup real antes de publicação autorizada.
