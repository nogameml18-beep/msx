# VOD 4K no WhoVision HTML

## O que os registros do PR #112 demonstram

`queued` e `consumed` registravam a emissão e consumo da ação do player,
não a requisição de mídia. O relay registrava somente GET progressivo
depois de validar o upstream; HEAD bem-sucedido e recusas antecipadas de
origem, token e Range não apareciam com aquele prefixo. Não havia
`do_OPTIONS`: um preflight recebia 501. Sem os registros da requisição
na TV, não é possível concluir se o player fez somente HEAD/OPTIONS, teve
a requisição recusada ou parou antes de fazer GET por falta de codec.

O plugin retornava a página intermediária **Voltar ao Cinema** na
transferência e, em algumas entradas, produzia o catálogo JSON antes de
abrir o HTML. Falhas de inicialização também podiam voltar no histórico
da WebView. Nos aparelhos alvo, o retorno fica no `/tv` ou oferece
**Tentar novamente** sem mostrar o catálogo JSON. Os fluxos explicitamente
excluídos mantêm o comportamento anterior.

## Reprodução e limites

- Instala FFmpeg e FFprobe na imagem do serviço. O FFprobe inspeciona
  o título autorizado com prazo de 5 s e reaproveita o resultado por
  revisão e origem.
- MP4 com codecs suportados segue pelo HTTPS. MKV compatível, HEVC
  que precisa de `hvc1` e áudio não compatível usam HLS/fMP4 dentro do
  `/tv`. Copia-se o vídeo (`-c:v copy`); o áudio incompatível vira AAC
  estéreo. Se o WebView não decodifica o vídeo, escolha uma versão
  compatível (por exemplo H.264/SDR). Remux não muda o codec de vídeo.
- O FFmpeg recebe apenas um caminho local autenticado. O relay valida
  os redirecionamentos e mantém as credenciais da origem no servidor.
  O diagnóstico registra método, resultado e etapa sem publicar tokens.
- Limite inicial: duas sessões de remux concorrentes por processo, uma
  por dispositivo. A playlist gira em uma janela curta; buscar fora
  dela inicia uma sessão na posição pedida, sujeita ao Range da origem
  e aos keyframes. Voltar ou trocar o vídeo cancela a sessão; há também
  expiração por inatividade. Não exige recompilar o APK.
- GET, HEAD e OPTIONS oficiais são identificáveis separadamente. Se a
  origem recusar HEAD com 405 ou 501, o relay usa um Range curto para
  descobrir o tamanho, sem baixar o filme.

## Homologação física

1. No MSX em Android 9/Chrome 138, abra `/tv`, entre com um perfil
   adicional e compare um MP4 AAC, um MKV AC3/EAC3 e um HEVC HDR.
2. Em um formato compatível, pause, avance para fora da janela atual e
   retorne à ficha. Abra novamente e confira a posição de retomada.
3. Em um aparelho sem HEVC, confira o aviso e o retorno à ficha, sem o
   menu antigo. Separadamente valide 1080p, Ao Vivo e EPG.
4. Nos logs, correlacione o horário do teste com método, status e etapa
   do relay. Não copie URLs de vídeo, tokens ou credenciais ao reportar.
