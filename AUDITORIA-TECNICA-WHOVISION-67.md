# WhoVision Cinema — revisão 67: integração TS ponta a ponta isolada

## Revisão anterior confirmada
Run 48168088857: servidor, protocolo nativo MSX e testes web unitários de recuperação/estabilidade/perfis aprovados. Browser job 147838318504: 15 testes em 77,417 s; falha obrigatória TS linear no player distribuído, HLS recuperação de segmento 594 ms e MP4 reabertura com retry automático de autorização 1558 ms, posição 17 s. O gate de banda experimental continua reprovado (15.068.445 bytes vs 13.495.580 bytes).

## Implementação desta rodada
72ff35c experimental/cinema_ts_bridge.js: candidato integrado ao HTML completo do Cinema em laboratório. Intercepta startFullMedia somente para MPEG-TS direto VOD por HTTP/HTTPS compatível com a página, após fluxo normal de autorização. Mantém HLS, MP4 e TV ao vivo na implementação original. Canvas e adaptador usam os botões originais; captura de escopo e saveConfirmedVodCheckpoint usam histórico real. Fechamento descarta motor e restaura handlers. Áudio experimental via diálogo existente; legendas não validadas. Retry manual reaproveita fluxo real, mas reconexão automática do candidato, maratona, comportamento completo de foco/idle/fit e segurança/performance física ainda não validados. Não é uma rota do backend normal, nem ativação em produção.

e3422ca test_vod_formats.py: somente WV_TS_E2E=1, Handler local substitui a página /tv por versão com ponte injetada, serve módulos de laboratório e bundle de dependência fixada. Usa DB temporário e backend real de ativação/autorização de catálogo, provedor sintético, TS de FFmpeg; testa botão Assistir, quadros reais, pause/seek, gravação em 18 s, reload e Continuar assistindo, segundo perfil criado e selecionado pela UI inicia do zero, retorno ao Principal mantém histórico. Asserções de origem TS e ausência de MP4/HLS no cenário. Fluxo padrão de teste continua sem injeção e com gate de paridade obrigatório.

27be331 workflow ts-browser-lab.yml: job dedicado cinema-ts-e2e com dependência mediabunny@1.66.5 somente no runner, sem alteração da infraestrutura. Run 48169174124 em execução na consulta. Nenhuma alegação de aprovação ponta a ponta antes do resultado.

## Release
RC2 bloqueada. Necessário verificar o novo job, corrigir problemas de integração, consumo de banda, testes de autorização/reconexão contínua, legendas e próximo episódio, recursos/foco e reprodução em MSX físico. Nenhuma publicação na homologação hospedada ou produção; nenhuma contratação, TV ao vivo inalterada.
