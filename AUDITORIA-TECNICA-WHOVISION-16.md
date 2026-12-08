# WhoVision Cinema — ciclo 16: foco nos trilhos pessoais e auditoria de infraestrutura

## Base e escopo
Ciclo 15 funcional cf791d48d1907c516d9867db07dfad0704d152f4: seis grupos CI aprovados (48070673573, 48070673549). Base documental 98c77aaa6b2c87092bd450996fb3843f55cd1444. Continuidade incremental, sem alterações comerciais ou de identidade visual.

## Implementação
- server.py (5f6d962): referências homeback com escopo existente de dispositivo, perfil, lista, revisão e modo. Restaura foco por chave do registro nos quatro trilhos pessoais; caso não esteja entre os oito visíveis, seleciona índice vizinho, ou Ver todos se o trilho estiver vazio mas a página permanecer. Se a página desaparecer, mantém foco padrão de Início. Remove foco concorrente da página inicial quando há foco pessoal. Reusa snapshot do catálogo quando válido (30 s), sem mudar a ordem das páginas. Elimina do cache de capas entradas fora dos registros visíveis antes de resolver novas capas; preserva teto existente de 16 pendências e quatro workers.
- test_msx_plugin.cjs (b516507, a25e011): valida foco único, retorno, reordenação, remoção, trilho vazio, isolamento de dispositivo e ausência de novas consultas /top durante retorno dentro do snapshot. Mantém testes de grade e demais regressões.
- Documentação MSX: https://benzac-de.github.io/msx-knowledge-base/main-api/content/content-item-object.html (focus: somente o primeiro item marcado recebe foco); comportamento físico ainda não verificado.

## Auditoria Railway, somente leitura
- Produção: serviço msx, branch creditos-revendas-v1, último deployment SUCCESS em 07/12/2026 01:49 UTC, volume /data de 500 MB. Sem patch pendente.
- Homologação: serviço whovision-teste, último deployment SUCCESS em 07/12/2026 00:50 UTC, volume /data de 500 MB. Quatro mudanças pendentes apontam para candidato antigo homologacao-candidato-790db3d; não aplicadas.
- app.whovision.online: domínio de homologação, CNAME propagado e certificado válido segundo Railway.
- Ambos serviços: zero backups de volume e zero agendamentos registrados no Railway. Cópias externas não verificadas. Backup real privado e rollback verificável permanecem gate de publicação.
- Não foram lidos valores de variáveis, alterados DNS, recursos, banco ou deploy. Não houve contratação.

## Evidências da revisão funcional a25e0119a5053d27e4157fddc4988873d482fa20
Workflows 48079383500 e 48079383376, consulta nesta rodada:
- browser: in_progress
- Media Station X native protocol: success
- server: in_progress
- scale: in_progress
- migration (production): success
- migration (homologation): success

## Limites e próximos passos
Auditoria incremental, não pentest, nem auditoria exaustiva de todo o código, dependências, segredos ou dados. Sem benchmark físico ou comparação visual direta com referências; testes de protocolo executam fixture VM. Confirmar CI integral; revisar cobertura adicional de trilhos, M3U, troca de perfil e expiração de snapshot. Revisar backlog de segurança, isolamento backend, dependências e backup/restore. Consolidar candidato aprovado, verificar backup privado real e revisar patch Railway antes de autorização e homologação física. Produção preservada.
