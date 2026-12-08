# WhoVision Cinema — revisão 63: retomada TS e reutilização de cache

## Resultado confirmado
Run 48165003786/job 147827365835: subteste transporte contínuo aprovado. TS original, relógio a 19,001224 s com 40 quadros; pausa delta zero; avanço 29,001224 s e retrocesso 19,001224 s; troca de faixa e reprodução até 47,010113 s com último quadro 47 s. Nova instância retomou checkpoint, avançou até 47,510930 s e renderizou quadro 47,5 s. Busca mais recente 60 s, busca antiga rejeitada, fechamento durante busca rejeitado, encerramento aprovado. Pico 8 quadros/55 nós de áudio. Gate de banda continuou reprovado: 20.180.253 bytes recebidos para fonte de 13.495.580 bytes. Run 48164481330: servidor, protocolo MSX e testes unitários web aprovados; player distribuído reprovado pelo gate TS linear. HLS recuperação de segmento 611 ms e MP4 reabertura manual com retry automático de autorização 1573 ms aos 17 s.

## Alterações
d02ae5e: leitor experimental redistribui orçamento combinado de cache 8 MiB (7 MiB LRU explícito, 1 MiB interno Mediabunny), protege blocos de cabeçalho/final e reativa prefetch fileSystem. Mantém faixa máxima 128 KiB e gate de tráfego original; sem aumentar orçamento de caches, não equivale a limite total de RAM. CI 48166091200 em andamento na consulta.
cd92f07: transporte experimental reutiliza UrlSource e cache entre Inputs da mesma abertura do título, via Source.ref(), liberando a referência ao fechar, abrir fonte ou falhar. Inputs anteriores continuam sendo descartados, não compartilhar cache entre títulos ou instâncias. Não promete cancelamento imediato de cada requisição enquanto fonte ainda tem referência; teste físico e medição de tráfego do transporte pendentes.
6565ace: verifica reutilização da referência durante saltos, liberação ao fechar e nova referência na nova instância. CI 48166210549 em andamento na consulta. Referências: https://mediabunny.dev/api/SourceRef e https://mediabunny.dev/api/CustomSourceOptions.

## Release
Mudanças apenas no laboratório experimental. Gate de tráfego permanece sem aprovação da nova revisão, paridade integrada TS ainda bloqueada. Falta integrar controles do overlay, histórico por perfil, reconexão autorizada, legendas, próximo episódio e validar TV/projetor MSX. Sem deploy em homologação ou produção, TV ao vivo preservada, nenhum serviço adicional contratado.
