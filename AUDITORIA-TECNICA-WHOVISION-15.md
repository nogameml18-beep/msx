# WhoVision Cinema — ciclo 15: trilhos pessoais da Home

## Base verificada
Branch whovision-cinema-v1, revisão documental e410d651b63f2502cbdf7d5c95e1fc901d691c69. A revisão funcional de66b49a416ed162b48f271ced80ef5068cd2761 teve os dois workflows concluídos com sucesso (48068196275 e 48068196315). Os ciclos 13 e 14 não foram repetidos.

## Implementação
- server.py (040b5fa): acrescenta uma página pessoal com trilhos Continuar assistindo e Assistir mais tarde, mantendo a página Visto por último / Meus favoritos, o menu e a grade cinematográfica horizontal. Cada trilho mostra até oito registros, com Ver todos para a lista paginada existente. Reutiliza a identidade, metadados de episódio, progresso e escopo de dispositivo/lista/revisão/perfil. Conteúdo concluído fica fora de Continuar assistindo; não é apagado do histórico. Se ambas as novas listas estão vazias, não cria a página adicional.
- Resolução de capas: deduplicação por identidade, teto de 16 consultas pendentes por execução da resolução, quatro workers e timeout existente. Capas indisponíveis usam apresentação sem imagem. Sem mudança de persistência ou de regras comerciais.
- test_msx_plugin.cjs (65baca9, cf791d4): cobertura de grade, atalhos para listas completas, progresso de episódio, exclusão de concluídos e limite de consultas de resolução. Corrige comparação de arrays entre contextos VM no novo teste.

## Evidências
Revisão funcional cf791d48d1907c516d9867db07dfad0704d152f4: workflows 48070673573 e 48070673549 iniciados; conclusão integral pendente no momento deste registro. Não declarar aprovação antecipada. Sem teste físico de TV, benchmark de latência ou comparação visual direta nesta rodada.

## Continuidade
Confirmar os seis grupos na revisão funcional e corrigir eventuais regressões. Revisar retorno com foco exato para os trilhos pessoais na Home (a ação de retorno continua usando Home, não restauração individual de posição). Depois consolidar candidato para homologação em nuvem, com backup verificável e rollback, sem deploy de produção não autorizado.

Nenhum custo adicional contratado, nenhuma mudança de esquema, produção preservada.
