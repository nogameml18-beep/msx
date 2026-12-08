# WhoVision — ciclo 08: navegação intuitiva de categorias MSX
## Base e regressão
27f851527f72cbe3ef4a1e589c119fd129b60635: cinco grupos aprovados, browser reprovado (47982453567). Logs confirmam 14 testes Python/Chromium aprovados, mas test_resume_player.cjs falhou por referência ao novo helper detailPlaybackStatus ausente no contexto VM, e asserção antiga de mensagem bruta.
- b3869c8: inclui helpers reais no teste isolado, verifica mensagem sanitizada, foco, resposta atrasada após seleção diferente e invalidação por token/perfil. A nova execução ainda não tinha conclusão de browser na consulta.
## Implementação
- server.py (337c5fe): categorias Xtream e M3U usam grade horizontal explícita de 16 x 8, duas colunas, 12 categorias por página, foco inicial em categoria ou Início se vazio, paginação, contagem e atalhos fixos Pesquisar, Minhas listas e Início. Preserva a ordem do provedor e os destinos autorizados, elimina IDs duplicados no Xtream. Não modifica layout da Home nem regras de reprodução.
- test_msx_plugin.cjs (6d13f40): valida grade sem sobreposição, três páginas para 25 categorias, foco, duplicatas, limites, atalhos e estado vazio; testes anteriores de M3U, perfis, reprodução e licença continuam executados.
## Evidências
- 6d13f40b268a47b85ca9bd91a3ace12a329c14c8: protocolo nativo MSX aprovado (47983284885); servidor, navegador, escala e migrações ainda pendentes na consulta (47983284913). Não houve teste físico ou comparação direta com referência visual.
- Nenhum deploy, alteração de produção ou custo adicional contratado. Bloqueadores de homologação mantidos no documento HOMOLOGACAO-NUVEM-WHOVISION.md.
## Próxima prioridade
Confirmar todos os grupos e corrigir regressões, especialmente teste isolado do player. Em seguida preservar página e foco da categoria ao voltar do catálogo MSX; testar seleção da segunda/terceira página, troca de lista e perfil. Prosseguir com visual de pôsteres e homologação em TV quando houver ambiente seguro.
