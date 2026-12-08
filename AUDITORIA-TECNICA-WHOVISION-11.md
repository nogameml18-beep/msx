# WhoVision — ciclo 11: retorno a temporadas e episódios, capas e estados vazios
## Base verificada
d43edaa267ea7f265e693e38e6adab7b5699ff3c (ciclo 10): seis grupos aprovados nas execuções 47984143662 e 47984143610. Retorno ao pôster já implementado; não repetido.

## Implementação
- server.py (f0b1289): seleção inicial explícita nas telas de temporadas e episódios. Voltar do episódio (inclusive após falha ou reconexão) preserva página e foco do episódio; Voltar às temporadas preserva temporada. Parâmetro de foco opcional, limitado aos índices da página e da sessão de série atual; índices inválidos retornam ao primeiro item. Referências antigas continuam sujeitas à invalidação da sessão de série, lista, perfil, dispositivo e licença.
- test_msx_plugin.cjs (f71ef5d): testa retorno ao episódio 18 na segunda página, falha e reconexão, foco da temporada 2, índice inválido e sessão expirada.
- server.py (de5337b e ee1fdbf): validação única de imagens HTTPS para banner e pôsteres nativos, com rejeição de caracteres incompatíveis, credenciais embutidas indicadas por @ e URLs extensas; mantém títulos e ações quando imagem não é utilizável. Catálogos vazios focam o botão Categorias. Sem mudança de tamanho ou identidade do layout.
- test_msx_plugin.cjs (686c59f): testa seis casos de capas inválidas/ausentes, preservação de ações, catálogos vazios e retorno à temporada 18 da segunda página de 25 temporadas.
## Testes
- f71ef5ddb7523876b56255dac9b75047fcbae725: protocolo MSX e servidor aprovados (47984830896).
- 686c59f: MSX falhou na Home (47985007259): helper safeArt estava restrito ao escopo de nativeHome. Movido ao escopo compartilhado, sem alterar sua regra de validação.
- ee1fdbf00bdeefc27aacbbe35e30c6508f10b037: novo teste MSX aprovado (47985111068); servidor, navegador, migrações e escala ainda precisam de confirmação (47985111153).
- Testes de protocolo com fixtures; não comprovam funcionamento em TV física. Não houve comparação visual direta com vídeos originais nesta rodada.
## Continuidade
Confirmar CI da revisão funcional ee1fdbf e deste registro. Depois revisar navegação de busca e retorno de resultados ao título selecionado, mantendo as referências por perfil/lista e preservando o layout. Homologação em nuvem exige backup real verificado e revisão das configurações pendentes. Nenhuma publicação, mudança de produção, dependência de Windows ou contratação adicional efetuada.
