# WhoVision Cinema — revisão 80: qualificação de idioma e mídia de maior bitrate

## Evidência verificada
Run 48176236669/job 147866876701: ts-decode success. PMT extraiu eng e por de mídia FFmpeg real, rejeitou CRC corrompido e prefixo truncado. Confirma parser isolado, não a associação ao PID no Cinema. Busca 512 KiB novamente 7.597.341 bytes vs 15.068.445 original, todas as comparações de quadro aprovadas. Recuperação ativa isolada 12,3 -> 12,8 s em 2226 ms. Job E2E ainda não concluído na consulta. Run 48176540657 (política 512 KiB no Cinema e medição integrada) em execução; não declarar resultado.

## Nova alteração
a2980c8 test_ts_browser_decode.py: nova mídia sintética de 90 s, 480x270 a 24 fps, H.264 Main, dois B-frames, GOP 192 quadros (8 s), dois áudios AAC, TS muxrate 4 Mbps, maior que 8 MiB. Compara janela de 5 MiB e 512 KiB nas posições 81, 4, 47, 18 s, quatro hashes de quadros decodificados contra referência local, precisão temporal, limite de cache e bytes medidos. Exige que a janela menor não exceda tamanho da fonte e reduza tráfego frente à referência. Run 48176836295 em fila na consulta. Não significa qualificação de todos os codecs ou bitrates.

## Release
RC2 bloqueada: testes integrados pendentes, solução de seek sustentável (propriedade interna da dependência), legendas incorporadas, compatibilidade física MSX. Nenhuma publicação, mudança em TV ao vivo, produção ou infraestrutura, nem contratação.