# WhoVision — ciclo 04: Home nativa MSX e continuidade de navegação
Base ab40ab571e9a65436a33f34305c6f4a288e714ba: seis grupos aprovados nas execuções 47977447963 e 47977447983.

## Implementação
- server.py (4ff7d4e, 53c714a): ranking de filmes/séries não é mais pré-requisito para consultar destaques autorizados; filtra itens de categoria de mídia incorreta e duplicatas; define foco inicial em Início quando não houver foco explícito de retorno; preserva a seleção e avisos de ranking durante navegação de banner em falha parcial, por cache delimitado a dispositivo/perfil/lista; detecta mudanças de dispositivo/lista/modo mesmo com revisão idêntica no polling e solicita atualização da Home.
- test_msx_plugin.cjs (08119f7, f3fe718, b3bd7e3): testes de fallback de ranking, foco inicial e manual, deduplicação, mudança de dispositivo/lista com revisão idêntica, falha parcial de ranking sem repetição de consultas Top 10.
- Layout horizontal e funcionalidades aprovadas preservados. Não foi feita comparação visual direta com os vídeos de referência nesta rodada. Nenhuma alteração em produção, infraestrutura, dados reais ou custos.

## Evidências
- 08119f7 e f3fe718: protocolo nativo MSX e ambas as migrações aprovados.
- b3bd7e3447f07172aadf5d6f6a158d64028c836f: protocolo nativo MSX e migração de produção aprovados na consulta; demais grupos ainda em execução (47979533188 e 47979533110).
- Teste de protocolo executa o JavaScript com fixtures e inspeciona estrutura de layout e ações; não é teste físico de Smart TV, nem medição de desempenho real.

## Próximo passo exato
Consultar conclusão dos seis grupos da revisão b3bd7e3 e deste registro; corrigir falhas, se houver. Depois revisar fluxo de reprodução nativa e retorno ao conteúdo após erro, com teste determinístico de falha do provedor e nova tentativa, preservando autorização e isolamento. Em paralelo, preparar homologação em nuvem com backup verificado e revisão das alterações pendentes no Railway. Não publicar em produção sem autorização e sem mecanismo seguro de recuperação.
