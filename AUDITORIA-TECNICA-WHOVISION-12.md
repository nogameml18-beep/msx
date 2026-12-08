# WhoVision — ciclo 12: busca intuitiva e cursores consistentes
## Estado real do projeto
04d8f1248656db642abb11ea607d3ec5429c872e (ciclo 11): seis grupos aprovados (47985191005, 47985191020). Ciclos 10 e 11 já implementaram retorno ao pôster, temporada e episódio e validação das capas; não foram repetidos. Requisitos permanentes e critérios de homologação em nuvem continuam vigentes.

## Auditoria e implementação
- server.py (c97f4d9): pesquisa MSX mantinha o teclado e os resultados em grade, mas reiniciava a página no retorno do conteúdo e ao ampliar a busca. Agora registra a geração da consulta e a identidade do resultado em referência temporária delimitada pelo perfil, dispositivo, lista, modo e revisão. Retorna ao título exato sem refazer a consulta; invalida retorno de pesquisa antiga; preserva foco da tecla usada, página em falhas e leva ao primeiro resultado recém-carregado. Inclui indicador de página, deduplicação por identidade estruturada e limite existente de 600 resultados.
- test_msx_plugin.cjs (562558a): verifica retorno da reprodução em Xtream e M3U, seleção na segunda página, ausência de consulta adicional no retorno, restauração de foco, invalidação de referência de pesquisa anterior, falha 503 e recuperação.
- xtream_direct.py: revisado contrato do cursor progressivo (kind, category, offset), sem alterar backend. server.py (4db3f63): rejeita cursor repetido ou regressivo no Xtream e offset não crescente em M3U antes de incorporar os resultados. Mantém cursor e dados anteriores para nova tentativa; não mascara falhas nem cria dados fictícios. test_msx_plugin.cjs (1872bcf): cobre os três casos de cursor, inclusive recuperação.
- Preservada a grade horizontal existente (16x8), teclado, catálogo autorizado, funcionalidades, regras de negócio e dados. Não há mudança de schema, domínio, custo ou produção. Menos requisições no retorno demonstradas pelo teste; não é benchmark de latência.

## Validação
- 562558a5739bba8f905e01be4cab9d1cf03948c3: servidor, protocolo MSX e duas migrações aprovados, navegador e escala em execução na consulta (48063483076, 48063482877).
- 1872bcf4d242466c0173a522f00a654e6cd09e5b: CI iniciado (48063687226, 48063687223). Confirmar todos os grupos antes de declarar candidato aprovado.
- Testes MSX executados em simulador de protocolo, não Smart TV física; sem comparação direta com vídeos de referência neste ciclo.
- Auditoria deste ciclo é incremental e concentrada na busca e navegação; não constitui revisão integral de segurança de todo o código.

## Continuidade
1. Confirmar CI da revisão 1872bcf e do registro; corrigir falhas, se houver.
2. Revisar telas de detalhes e ações de favoritos/assistir mais tarde para manter o contexto de origem sem recriar desnecessariamente a navegação. Testar busca, catálogo e perfil com referências vencidas.
3. Consolidar candidato para homologação real em nuvem. Rever backup privado, patch pendente Railway e rollback conforme HOMOLOGACAO-NUVEM-WHOVISION.md antes de qualquer alteração crítica. Não afirmar fidelidade visual ou estabilidade universal sem homologação física. Desenvolvimento continua sem Windows.
