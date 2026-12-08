# WhoVision Cinema — revisão 68: retomada ponta a ponta e maratona experimental

## Evidência confirmada
Run 48169174124, job cinema-ts-e2e 147842152347: success. Página Cinema completa, backend descartável com autorização real de catálogo e mídia sintética, ponte experimental injetada pelo Handler do teste: checkpoint 18 s, retomada 18,3 s após reload pelo Continuar assistindo, segundo perfil iniciou a 0,6 s, isolamento confirmado e fonte MPEG-TS original sem requests HLS/MP4. Não é homologação hospedada ou hardware físico.
Job ts-decode 147842151920: controles originais e recuperação experimental aprovados (5153 ms após falha de socket durante busca), mas falha no gate de banda: 15.068.445 > 13.495.580 bytes. O player distribuído ainda utiliza motor anterior e não atende paridade TS.

## Alterações
7bb5d2d + 0c950b7: predicado compartilhado vodMediaEnded mantém semântica HTML5 original, permite que ponte de laboratório indique conclusão real do TS sem fabricar evento ended do vídeo HTML5. Maratona usa fluxo de autorização, seleção de episódio, contagem e licença já existentes. Evita recriar registro incompleto ao sair de episódio concluído; substitui listeners antigos de refresh quando a ponte está ativa. dcfd245 ajusta extração em testes unitários.
0163aaa + c0eabf5: callback de comando cancela contagem de próximo episódio na ponte experimental. ad51309: fixture de série TS, teste ponta a ponta busca aos 34 s, espera fim natural, painel próximo episódio, autorização e início efetivo do segundo episódio. Não declara aprovação até resultado. Run 48169835100 e Admin verification 48169834452 em fila na consulta.

## Pendências
Verificar nova CI; testar cancelamento de maratona e retomada de episódio após recarga, reconexão automática integrada, legendas, eficiência de banda, controles/foco visual e hardware MSX. O teste de fim natural depende do último quadro renderizado e relógio de áudio; não é finalização simulada. Não houve deploy na homologação hospedada, produção, alteração da TV ao vivo ou contratação. RC2 permanece bloqueada.
