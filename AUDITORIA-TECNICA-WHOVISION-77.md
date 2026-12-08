# WhoVision Cinema — revisão 77: investigação de custo de seek

## Estado
Na consulta, runs 48175315872 e 48175149389 ainda não concluíram o E2E de recuperação ativa sem erros de página e preservação do áudio. Não declarar aprovação. A última aprovação funcional de recuperação ativa isolada não equivale à aprovação do Cinema completo.

## Nova hipótese mensurável
A versão fixada Mediabunny 1.66.5 usa seekChunkSize de 5 MiB em MpegTsDemuxer, inclusive na busca binária seguida de refinamento. Referência: https://raw.githubusercontent.com/Vanilagy/mediabunny/v1.66.5/src/mpeg-ts/mpeg-ts-demuxer.ts .
ab246a2: experimental/ts_seek_probe.mjs altera somente em laboratório a janela interna, com verificação explícita da estrutura privada e valor original esperado. Não é API pública, não é mudança de dependência distribuída e não pode ser promovida sem solução sustentável.
b6cd68c: compara janela original 5 MiB contra 1 MiB, 512 KiB e 256 KiB, mantendo Range de 128 KiB, cache combinado 8 MiB, mesmas posições 65/15/45 s, hashes reais contra referência local e limite de tráfego original. Exige quatro medições válidas; nenhuma configuração é aprovada se os quadros divergirem. 4b9ac14: gatilho CI para módulo de laboratório. Run 48175643642 em fila na última consulta.

## Release
Nenhuma publicação, contratação, mudança de TV ao vivo, produção ou homologação hospedada. RC2 bloqueada. Próximo: confirmar E2E da revisão 76; avaliar experimento de seek (inclusive latência e generalização para GOP/bitrate variados); caso aprovado, procurar ajuste suportado upstream em vez de adotar internals privados; idioma via descritores PMT/PID continua pendente, assim como legendas e MSX físico.