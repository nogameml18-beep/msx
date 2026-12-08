# WhoVision Cinema — QA visual nativa, ciclos 27–28

## Evidência anterior
Run 48112390202, job 147640673287: 16/16 capturas do renderizador oficial MSX. As oito miniaturas HD foram examinadas nos ciclos 27–28. Título e sinopse sobrepostos nas quatro variantes de home, botão Perfil cortado, texto de histórico sobre a imagem, categorias com contorno genérico e ausência de arte em vários cartões de fixture nas páginas de ranking. Não confundir captura concluída com aprovação visual. O fundo com ícone grande foi observado nas capturas físicas do proprietário, mas não reproduzido na configuração web de teste.

## Correções já versionadas
- d8fcdf2: título e sinopse em células independentes, menu sem marca duplicada, Perfil com duas colunas, preenchimento dos botões, fundo próprio, capas fit, progresso relativo 0..1, stamp em vez de texto sobreposto.
- 2d3de9f e 73407c4: atualização dos testes de contrato visual e menu; eb3bebb: entrega do PNG real no teste visual.
- 5b3fa98: mantém teste de retorno e restauração do foco usando stamp '2 min' e progresso positivo em vez de texto 'Parou'. Não desabilita casos de seleção ou isolamento. O PNG 16x9 foi decodificado e verificado no ambiente local.

## Verificação
Revisão anterior 73407c4: 7/9 jobs aprovados, protocolo nativo e renderização falharam no mesmo seletor obsoleto de teste (linha 411/412). O novo protocolo nativo da revisão 5b3fa98 foi aprovado no run 48114170433, job 147646947462. Geração de JSON também aprovada no run visual 48114170572, job 147646947769; renderização e inspeção das novas capturas ainda pendentes no momento do registro. Outros runs: 48114170401, 48114170452.

## Critérios
Aprovar visualmente título/sinopse sem colisão, rótulo Perfil completo, capas legíveis, fundo sem logo padrão, navegação e foco, estados vazios e ranking honesto. Verificar carregamento de todas as artes de fixture, pois primeira rodada exibiu alguns cartões sem imagem; não inferir falha de provedor real. Melhorias de composição e proporção restantes dependem das capturas novas. Usar documentação oficial https://www.msx.benzac.de/wiki/index.php?title=Content_Item_Object.
Nenhuma publicação, alteração de credenciais, infraestrutura ou produção nesta rodada.
