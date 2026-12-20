# Diagnóstico da abertura VOD 4K no MSX HTML
## Por que um 206 não confirma reprodução
`msx_vod relay` com `stage=PROGRESSIVE_VOD` confirma transporte de bytes do original. A requisição pode inclusive ser da inspeção pelo FFprobe ou da entrada do FFmpeg. Não confirma a presença de um pacote HLS válido nem que o decodificador da TV apresentou um quadro.

O fluxo anterior devolvia a URL do manifesto assim que o FFmpeg era criado. A requisição de mídia podia esperar até 12 segundos, mas o processo tinha outro prazo e a verificação de prontidão olhava apenas a existência do manifesto, não o init e o fragmento referenciado. O navegador não recebia um motivo seguro da falha e ainda podia esperar o timeout genérico de 25 s após tentar abrir o manifesto.

## Comportamento atual
- O remux só é entregue ao player após confirmar manifesto, init e primeiro fragmento não vazios. O backend limita a espera inicial do FFmpeg a 10 s; o frontend limita o preparo completo a 13 s e a tentativa de abertura por rota a 8 s. Nenhum 4K é recodificado.
- Na preparação ou abertura com falha, o frontend cancela a tentativa de remux. Quando o original autorizado é elegível, tenta a rota de bytes diretamente uma vez. É possível escolher **Original** manualmente na tela de erro quando a origem pode ser tentada, ou **Tentar novamente** para refazer a preparação com autorização nova. Não há retorno ao menu cinza.
- Sem suporte à camada base de Dolby Vision, não se rotula o arquivo como HEVC/HDR10 comum: a interface indica que é preciso uma versão HDR10/SDR compatível. A declaração do navegador sobre Main 10 não comprova reprodução do perfil, áudio ou contêiner exato.

## Após uma publicação autorizada
1. Reproduza o mesmo título no Fire TV pelo MSX HTML. Nos logs do Railway, procure `msx_vod remux` e confira `stage:probe`, depois `stage:start`, com `state:ready`, `failed` ou `stopped`. Em `failed`, anote o `diagnostic` (por exemplo, `probe_timeout`, `ffmpeg_unavailable`, `first_segment_empty` ou `dolby_vision_requires_decoder`). Um novo `PROGRESSIVE_VOD` pode ser o fallback Original.
2. Na tela de erro, abra **Diagnóstico → Copiar relatório**. Confira **Rota VOD**, o detalhe de **Remux/manifesto**, `media.error.code` com o motivo reconhecido, o erro fatal HLS quando houver e o **Primeiro quadro apresentado**. Envie somente esse relatório sanitizado, sem URLs de mídia, credenciais, tokens ou stderr bruto.
3. Confirme que Voltar limpa o processo e retorna ao catálogo; repita um título 1080p e um canal Ao Vivo para comparar.
