# Homologação de VOD 4K no Media Station X

## Diagnóstico

Um HTTP 200/206 confirma que os bytes chegaram ao cliente, não que o
decodificador aceitou o vídeo. O fluxo anterior abria o VOD no WebView,
tentava recuperar falhas do motor HTML e, em certos casos, encaminhava a
escolha para o menu nativo. Essa seleção só reconhecia o perfil Principal
e catálogos Xtream. O encerramento da sessão web e a vida da sessão de vídeo
precisam ser independentes: o player nativo faz novos pedidos HTTP, inclusive
de faixa de bytes, e não herda a sessão de JavaScript.

## Checklist depois de publicar em homologação

1. Abra o **Media Station X** em uma TV, entre no WhoVision pelo parâmetro
   normal e escolha um perfil adicional. Use apenas vídeos e listas de teste
   autorizados. Anote modelo, versão do sistema e versão do MSX.
2. Abra um filme 4K/MKV por Xtream e um episódio 4K por M3U. O player nativo
   deve abrir sem tentar primeiro o player HTML e sem ir a Configurações.
   Em cada caso, confirme **imagem e som**, pause/retome e avance para outro
   ponto, incluindo um ponto próximo do fim do vídeo.
3. Observe o relay sem copiar URLs completas para tickets ou chats. Para
   arquivos com suporte a faixas no servidor de origem, o player deve obter
   `206`, `Content-Range`, `Accept-Ranges: bytes` e o tipo do arquivo
   (por exemplo, `video/x-matroska` ou `video/mp4`). Não deve haver
   transcodificação no servidor. A ausência de suporte a faixas na origem
   não deve ser mascarada com um `206` inventado.
4. Aperte **Voltar** no player. Confirme o retorno à mesma tela e ao mesmo
   controle/cartão, com foco branco e **Modo Desempenho** preservado.
   Repita com o modo ligado e desligado.
5. Confira um MP4 H.264/AAC 1080p e um canal ao vivo com guia. O VOD compatível
   deve continuar no caminho normal e o Ao Vivo não deve perder a prévia,
   EPG, navegação ou controles.
6. Repita em Samsung, LG e Android TV/Fire TV. Diferencie falha de rede,
   ausência da ponte MSX e codec não suportado pelo próprio aparelho.
   A ação nativa não adiciona codecs, não converte áudio DTS e não torna
   um dispositivo Full HD capaz de decodificar todo arquivo 4K.

A ação `video:<URL>` é documentada na [API do MSX](https://msx.benzac.de/wiki/index.php?title=Actions).
Em Samsung compatível, o [player Tizen do MSX](https://msx.benzac.de/wiki/index.php?title=Tizen_Player)
usa AVPlay nas versões suportadas. Testes automatizados com ponte
simulada não substituem esses testes físicos.

## Retomada no player nativo

No MSX com suporte a [retomada nativa](https://msx.benzac.de/wiki/index.php?title=Extended_Properties),
o URL HTTPS pode mudar a cada reprodução sem que o player perca a referência
de retomada. O /tv entrega uma chave local estável por instalação, perfil e
item da revisão de catálogo. Episódios diferentes não compartilham a posição.
Se o vídeo HTML precisar ser transferido depois de já ter começado, o /tv
pode informar o ponto que já foi reproduzido, sem revogar o acesso nativo.

Na TV, assista a mais de dez segundos, aperte Voltar e volte ao mesmo título.
Repita com outro perfil para conferir que a posição não é compartilhada.
Após publicar uma nova revisão da lista, a posição antiga não deve aparecer
em um item possivelmente diferente.

O laboratório também usa uma mídia **sintética** MKV 3840×2160, HEVC Main 10
e áudio E-AC-3. O teste verifica os bytes de três faixas após redirecionamento
e decodifica ambas as faixas em software. O FFmpeg só prepara e valida a
amostra de teste; não participa da reprodução em produção.
