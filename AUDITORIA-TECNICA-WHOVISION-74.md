# WhoVision Cinema — revisão 74

## Evidência confirmada
Run 48173220252/job 147856362641: alteração de ETag rejeitada, leitura de corpo HTTP interrompida em 8000 ms, recuperação ativa no motor experimental 2206 ms (12 s antes da falha, checkpoint 13 s, retomada 13,5 s). Única falha do job: gate de banda, 14.937.373 > 13.495.580 bytes. Job 147856362077 E2E Cinema aprovado com ambos leitores, inclusive maratona, histórico e recuperação na abertura.
Run 48173602958/job 147857658764: E2E aprovado nos dois leitores. Cancelamento de retry após sair do player: 1 falha de mídia, zero autorizações tardias, canvas removido em ambos os modos. Reconexão de abertura 4973/5019 ms, histórico e maratona 10322/9822 ms. Job 147857658058 confirmou integridade HTTP e recuperação ativa experimental 2186 ms; gate de banda permanece vermelho.

## Mudanças
ea93bfa e 71ee3f7: test_vod_formats.py adiciona mídia TS sintética de 90 s, superior a 8 MiB, declarada TS no catálogo de fixture para Filme 5. No modo E2E limitado, reproduz até 12 s, interrompe sockets de leituras Range posteriores no servidor local, sem pause/seek, e restaura acesso à mídia somente após nova autorização real do catálogo descartável. Verifica fechamento do motor antigo, novo motor com quadros renderizados a partir do último quadro confirmado, requisições bloqueadas e autorização nova única. Não é simulação de estado do decoder; não é teste de Wi-Fi físico. Run 48174156559 iniciado para primeira alteração; resultado ainda pendente, assim como a revisão com metadata corrigida.

## Release
RC2 bloqueada: gate de banda, paridade no player distribuído, teste ativo integrado pendente, legendas/codecs e hardware MSX. Nenhum deploy, produção/TV ao vivo preservadas, nenhuma contratação.