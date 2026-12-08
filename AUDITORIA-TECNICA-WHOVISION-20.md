# WhoVision Cinema — ciclo 20: recuperação de navegação sob falhas transitórias

## Base confirmada
Ciclo 18 corrigido (20ed9204dd02d54faced946e29b98a6c0bbb17d7): 6/6 aprovados nos runs 48080882415 e 48080882517. Ciclo 19 (df28d2935bdc270c32d1e609633c7106511d01e6): 6/6 aprovados nos runs 48081058208 e 48081058204. Não repetir correções validadas.

## Implementação
- server.py (17a48ab): preserva códigos HTTP 4xx/5xx mesmo quando proxy retorna corpo vazio ou não JSON; resposta bem-sucedida malformada é 502. Nova recuperação manual para falhas 429/5xx em categorias Xtream, páginas Xtream e M3U, e referências de retorno existentes quando sincronização de licença falha transitoriamente. Preserva página, offset, ordenação e alvo de foco. Referências temporárias reutilizam escopo de dispositivo/lista/revisão/perfil. Revalida licença antes da próxima operação. Erros de autorização não recebem botão de repetição da consulta. Nenhum retry automático de operações mutáveis.
- test_msx_plugin.cjs (05ae1b4): simula 503 sem JSON, recuperação de página e ordenação, falha de sincronização, troca de dispositivo, 403 sem corpo e recuperação M3U.

## Evidências
Revisão funcional 05ae1b475b95cfa5689fee1765e18acf6912196c; runs 48081633467 e 48081633286. Consulta: [{"name":"migration (homologation)","status":"completed","conclusion":"success"},{"name":"scale","status":"in_progress","conclusion":null},{"name":"migration (production)","status":"completed","conclusion":"success"},{"name":"Media Station X native protocol","status":"completed","conclusion":"success"},{"name":"server","status":"in_progress","conclusion":null},{"name":"browser","status":"in_progress","conclusion":null}].

## Limites e continuidade
Não é retry automático universal; demais telas e operações mantêm tratamento existente. Sem teste físico ou benchmark comparativo; sem auditoria integral de dependências e sessões. Próximo ciclo: confirmar seis gates, corrigir regressões, revisar sessões administrativas e dependências. Backup real privado e verificado continua obrigatório antes de homologação. Nenhuma alteração de infraestrutura, layout aprovado, regras comerciais ou produção; nenhum custo adicional.
