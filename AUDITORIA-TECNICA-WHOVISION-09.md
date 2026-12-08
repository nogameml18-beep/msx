# WhoVision — ciclo 09: retorno intuitivo às categorias
## Validação anterior
fa3667b4599bb02a7e89d7b711539dc190d7fd73: servidor, navegador (incluindo correção do teste isolado do player), protocolo MSX e ambas migrações aprovados; escala em execução na última consulta (47983359845, 47983359765).

## Implementação
- server.py (8ccdc6b): controle Categorias nos catálogos nativos de filmes, séries, TV ao vivo e M3U indexado retorna à categoria selecionada. O destino utiliza referência em memória delimitada por revisão, modo, dispositivo, perfil e lista. Recalcula posição na lista atual de categorias e foca somente a categoria selecionada; se a categoria não existir mais, retorna à primeira página. Não reutiliza referência expirada após mudança de escopo. Mantém grade horizontal 16 x 8, paginação de 12 categorias e ordem do provedor.
- test_msx_plugin.cjs (d8f607a): retorno da categoria 18 na segunda página de 25 categorias, foco único, rejeição de referência de outro dispositivo e retorno/foco de categoria M3U. Demais testes existentes continuam executados.
- Não alteradas Home, identidade visual, dados, pagamentos ou produção. Não medido desempenho; a melhoria reduz navegação repetitiva por construção.

## Evidências
d8f607acb0fe278da96ae440f96bd7825bce94da: protocolo nativo MSX e ambas migrações aprovados (47983662758, 47983662551). Servidor, navegador e escala em execução na última consulta. Teste MSX simulado, não teste em Smart TV. Sem comparação direta com vídeos de referência.

## Próximo passo exato
Confirmar seis grupos das revisões funcional e documental. Depois preservar foco do pôster/canal ao retornar da preparação de reprodução para a grade de títulos, inclusive quando a grade possui várias páginas internas. Verificar mecanismo nativo de foco inicial por página, testar referências obsoletas e preservação da seleção sem alterar o layout aprovado. Homologação em nuvem ainda depende do procedimento HOMOLOGACAO-NUVEM-WHOVISION.md e de backup verificado.
