# WhoVision Cinema — ciclo 18: contenção de recursos Xtream

## Base
Ciclo 17 funcional 0765a4c6ff37476a85fd39ec267d24e58c395ffd, registro a8134a0858ee6b1108d7c88501691f3d5e598dd5. Última consulta dos runs 48080176270 e 48080176404: servidor, protocolo MSX e duas migrações aprovados; navegador e escala em execução. Não declarar aprovação integral antes de consultar novamente.

## Auditoria e implementação
- xtream_direct.py (c9cb439): além do teto de 24 MiB de payload, introduz teto de 2048 entradas para limitar overhead de metadados de respostas pequenas. Centraliza inserção e eviction LRU para refresh e consultas normais. Preserva TTL, isolamento por owner/revisão/fingerprint, invalidação e contabilidade de bytes.
- Limita a quatro consultas novas simultâneas por owner de catálogo, dentro do teto global de seis. Preserva hits e coalescência de consultas iguais. Mantém quatro workers da Home e disponibiliza capacidade para outros owners; não é limite por usuário ou por provedor físico, nem garantia de equidade absoluta. Refresh continua com seu limite separado existente.
- Diagnóstico agregado expõe os dois limites adicionais, sem credenciais.
- test_xtream_direct.py (7a55417): fixtures unitárias verificam teto de entradas, LRU, contagem de bytes, invalidação e capacidade para outra lista durante saturação de uma lista, inclusive entre revisões do mesmo owner.

## Evidências
Revisão funcional 7a554174eebc8e8550fb50331d103b1b6c7d74a0: [{"run":48080585759,"jobs":[{"name":"scale","status":"in_progress","conclusion":null},{"name":"migration (production)","status":"completed","conclusion":"success"},{"name":"migration (homologation)","status":"in_progress","conclusion":null}]},{"run":48080585943,"jobs":[{"name":"Media Station X native protocol","status":"completed","conclusion":"success"},{"name":"browser","status":"in_progress","conclusion":null},{"name":"server","status":"in_progress","conclusion":null}]}].
Nenhum benchmark comparativo ou teste físico, nenhuma alteração em schema, infraestrutura ou produção. Não houve auditoria integral de CVEs ou pentest.

## Continuidade
Confirmar seis gates nos ciclos 17 e 18. Avaliar limites de espera por owner e mapeamento de sobrecarga para resposta HTTP recuperável, auditoria de dependências e isolamento administrativo. Revisar backup real e candidato de homologação; não aplicar patch Railway antigo nem publicar sem gate de segurança.