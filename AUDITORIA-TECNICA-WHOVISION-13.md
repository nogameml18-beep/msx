# WhoVision — ciclo 13: salvar títulos sem interromper a navegação
## Base
a3a0dc691ac77a1440f2fb4c5e00c97445563780: seis grupos CI aprovados (48063825060, 48063825146).

## Implementação e revisão
- server.py (ccacd15): salva/remover favoritos e Assistir mais tarde preservando a tela de detalhes, a página de temporadas ou a tela de preparação de reprodução. Atualiza o texto e o foco do botão acionado. Reutiliza os metadados da tela de detalhes durante salvamento, sem consultar novamente o provedor. Temporadas já carregadas não são solicitadas novamente. Limite de armazenamento e falha de escrita exibem erro, não sucesso.
- test_msx_plugin.cjs (8b7533c): testes de contexto, foco e contagem de requisições. A primeira execução MSX (147478729992) identificou regressão: reabrir a preparação após salvar substituía a sessão de histórico e descartava a observação anterior.
- server.py (11a43e4): corrige a causa. Mantém o botão de reprodução e a sessão existente em uma referência temporária da última preparação, protegida pelo escopo já verificado na navegação. Nova preparação invalida ações de salvamento da anterior. O salvamento não solicita nova URL nem inicia reprodução. Reconectar continua solicitando uma nova URL. A URL e a sessão permanecem em memória volátil, nunca nos registros persistentes de favoritos/Assistir mais tarde.
- test_msx_plugin.cjs (34d2262): simula falha de armazenamento, confirma ausência de novo pedido de reprodução e identidade da sessão após salvar. Mantidos os testes de histórico, perfis e autorização.
- Ações de mensagem success/error conferidas na documentação MSX: https://msx.benzac.de/wiki/index.php?title=Actions
## Evidências
34d226238313bc5e12dcaf8f809ae7e8dedbc2e7: teste do protocolo MSX aprovado após correção (48066974824). Servidor, navegador e demais gates ainda precisam de confirmação integral na consulta final (48066974799). Simulação não comprova foco ou playback na Smart TV física.
## Continuidade
Confirmar CI desta revisão e do registro. Revisar paginação e foco das listas pessoais após remover títulos, inclusive a última entrada de uma página. Depois consolidar candidato aprovado e preparar homologação em nuvem com backup real verificado, revisão do patch Railway e rollback. Layout horizontal existente, regras de negócio, produção e custos preservados. Não houve comparação visual direta com vídeos de referência ou benchmark de latência neste ciclo.
