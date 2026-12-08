# WhoVision — ciclo 03: isolamento de consultas administrativas
## Base
b6df16d403d725ca291847c63fb6ef45815c19ea: workflow Admin verification 47976919826 aprovado (servidor, navegador e MSX); migrações de produção e homologação aprovadas em 47976919501. Escala ainda em execução na consulta deste ciclo.

## Auditoria e implementação
- Revisadas as rotas GET de faturamento, Pix, modalidades, convites, conta e grupos. Algumas validavam a sessão antes da consulta protegida, sem revalidar estado, geração e grupo no mesmo snapshot SQLite.
- server.py (0ced4684c833b73cd5897f12169461e29371645d): helper snapshot_identity_valid; sete rotas passam a confirmar a validade da sessão e, para revendas, estado da conta, geração e grupo dentro da mesma transação de leitura das informações protegidas: pix-settings, billing, trial, monthly, reseller-requests, account, client-groups. Billing rejeita parâmetros repetidos e group_id vazio. Consultas iniciadas antes de uma revogação ainda podem terminar usando seu snapshot consistente; não se promete cancelamento instantâneo de todas as requisições em trânsito.
- test_catalog_api.py (40a5094a1ae1c26b2092ebf11955bc4a871101d9): teste HTTP com revogação determinística após identidade inicial e antes da consulta protegida, para as sete rotas; caminho válido e parâmetros ambíguos também cobertos.
- Revisado fluxo de emissão/recebimento manual Pix em pix_payload.py e credits.py: credor direto, deduplicação e escopo de faturas já contam com testes existentes. Não foi alterada regra de negócio nem introduzida conciliação bancária automática.
- Sem mudanças de schema, DNS, produção, identidade visual ou custos. Nenhum benchmark de ganho de desempenho foi executado; foco em consistência e isolamento.

## Validação
Revisão funcional 40a5094a1ae1c26b2092ebf11955bc4a871101d9.
Workflows 47977373603 e 47977373569 iniciados, ainda sem conclusão na última consulta. Revisão estática confirmou sete chamadas do helper; não equivale a execução dos novos testes.

## Próxima prioridade
1. Confirmar todas as conclusões de CI, corrigir falhas, registrar SHA aprovado.
2. Revisar outras consultas que usam bancos distintos e concorrência de operações financeiras, incluindo idempotência e visibilidade de recibos.
3. Elaborar procedimento de backup verificável em nuvem e revisão do patch Railway pendente, sem alterações críticas sem autorização.
4. Retomar testes e acabamento cinematográfico da TV/MSX, preservando perfil, trilhos, histórico, foco e referências originais.
