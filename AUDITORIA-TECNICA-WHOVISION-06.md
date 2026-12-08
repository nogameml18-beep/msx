# WhoVision — ciclo 06: reconexão manual e retomada nativa
Base fecf6c89f3c70dba3445184ef6de7be1dc8f65e7: seis grupos aprovados (47980719713 e 47980719663).

## Implementação
- server.py (1f047dc): botão Reconectar vídeo nas telas de reprodução autorizada Xtream e M3U indexado; reconsulta licença, resolve o conteúdo novamente e prepara nova URL/sessão sem alterar a chave de retomada do MSX. Checkpoints de 10% a 90% e evento de retorno acrescentados aos eventos existentes para registrar observações de progresso do VOD. Não inicia vídeo sem ação do usuário.
- test_msx_plugin.cjs (893a4c2): cobertura de nova URL, chave estável, nova sessão, eventos de progresso e reconexão de filmes, episódios e M3U.
- server.py (5d9b9b3) e test_msx_plugin.cjs (85d9ece): mantém referências transitórias somente quando dispositivo, perfil, lista, revisão, estado verificado e modo continuam compatíveis; falha temporária de consulta de licença apresenta retry contextual sem solicitar vídeo; nova tentativa exige status válido. Bloqueio, alteração real de licença/identidade/lista e substituição do token continuam invalidando referências.
- Não alterado o layout horizontal da Home, catálogo, regras comerciais, dados ou ambiente de produção.

## Documentação oficial
https://msx.benzac.de/wiki/index.php?title=Extended_Properties
https://msx.benzac.de/wiki/index.php?title=Internal_Actions
https://msx.benzac.de/wiki/index.php?title=Attached_Data_Examples
A documentação descreve a retomada por chave e os triggers de progresso/retorno. Não foi encontrado evento de falha universal que permita prometer reconexão automática durante reprodução. O botão novo atua após retorno à tela de preparação; funcionamento de eventos e retomada real dependem da versão e do player da TV. Não confundir simulação com teste físico.

## Validação
- 893a4c294b2fda55e62430980c54a02a7093cf05: protocolo nativo e ambas migrações aprovados; servidor, navegador e escala pendentes na última consulta (47981421935, 47981422167).
- 85d9ece59d20a2de0e54b1eacfb4928d90ba28c6: execução iniciada (47981552854, 47981552596); verificar conclusão antes de promover.
- Não realizada comparação visual direta com os vídeos de referência, teste de TV física nem medição de desempenho nesta rodada.

## Próximo passo
Confirmar CI da revisão 85d9ece e deste relatório. Corrigir regressões. Preparar homologação em nuvem: revisar as alterações pendentes e o procedimento de backup/restauração sem modificar produção ou criar custos; depois validar reprodução, retomada e layout horizontal em aparelho físico. Avançar no player web e nas categorias premium enquanto não houver autorização para publicação crítica.
