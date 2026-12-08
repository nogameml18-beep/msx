# WhoVision Cinema — ciclo 19: recuperação de sobrecarga

## Base e regressão
Ciclo 17: seis grupos aprovados (48080176270, 48080176404). Ciclo 18: job servidor 147527235357 falhou em 1 de 90 testes. O teste de capacidade por owner repetia consulta depois de sair do contexto mock, recebendo dados da fixture normal em vez de []. Correção 20ed920: mantém a verificação de recuperação dentro do mock, sem relaxar as asserções ou limites de produção. Runs da correção 48080882415, 48080882517 iniciados.

## Implementação
- xtream_direct.py (cdb8e78): ProviderBusy, subclasse de ValueError, diferencia saturação temporária, limite de espera e timeout de espera de entradas inválidas. Preserva compatibilidade dos testes existentes e limites de cache, refresh, concorrência e espera.
- server.py (e85faa8): mapeia ProviderBusy para HTTP 503 com Retry-After: 2 e mensagem genérica. Não divulga detalhes internos. Erros de entrada continuam 400 e autorização/revisão preservam códigos anteriores.
- test_catalog_api.py (df28d29): integração HTTP com provedor de teste; verifica 503, cabeçalho, ausência de detalhes internos, recuperação 200 e 400/401/409 para erros distintos.

## Validação
Revisão funcional df28d2935bdc270c32d1e609633c7106511d01e6. Consulta dos workflows: [{"run":48081058208,"jobs":[{"name":"server","status":"in_progress","conclusion":null},{"name":"browser","status":"in_progress","conclusion":null},{"name":"Media Station X native protocol","status":"in_progress","conclusion":null}]},{"run":48081058204,"jobs":[{"name":"migration (production)","status":"completed","conclusion":"success"},{"name":"migration (homologation)","status":"completed","conclusion":"success"},{"name":"scale","status":"in_progress","conclusion":null}]}]. Se ainda não publicados ou em execução, confirmar no próximo ciclo. Não houve alteração em infraestrutura, banco de produção, layout ou regras comerciais. Nenhum custo adicional.

## Limites
Não implementa retry automático universal; clientes podem usar os fluxos existentes de nova tentativa. Sem validação física, benchmark comparativo ou auditoria integral de CVEs. Próxima prioridade: confirmar seis gates, auditar respostas de erro no player, dependências e sessões; manter backup real verificado como condição de homologação.
