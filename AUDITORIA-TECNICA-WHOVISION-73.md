# WhoVision Cinema — revisão 73: recuperação ativa comprovada e cancelamento de retry

## Evidência confirmada
Run 48173060169/job 147855797304: subteste ACTIVE_RECOVERY aprovado. Reprodução contínua original TS até 12 s, requisições HTTP posteriores interrompidas sem comando de busca/pausa, último quadro confirmado 13 s, retomada 13,5 s após uma autorização de fixture, 2206 ms medidos a partir da chamada de recuperação, 12 requisições bloqueadas, 16 quadros renderizados desde o início da interrupção (inclui antes e depois da recuperação). Leitor limitado, TsRecovery, Chromium e loopback; não é perda física de Wi-Fi nem recuperação ativa comprovada na página completa. Job geral ainda reprovado no gate de banda/qualificação de prefetch. Job 147855797791 Cinema E2E aprovado em ambos modos; leitor limitado 2.020.061 bytes para fonte 2.020.060, recuperação de abertura 5061 ms, histórico de dois perfis e maratona 10329 ms. Não extrapolar para filmes longos.

## Alterações
c3cd536: bridge de laboratório salva checkpoint confirmado antes de retryPlayback invalidar playSerial; evita callbacks de sessão que falhou e fecha AudioContext quando falha antes de criar motor. 0998594: cenário E2E interrompe mídia na reabertura, aguarda mensagem de reconexão, sai antes do retry e abre perfis; verifica ausência de autorização tardia e de canvas reaberto. Run 48173602958 em fila na última consulta. Run 48173220252 (integridade HTTP/ETag e prazo de leitura) em andamento. Não declarar aprovação dos novos testes antes de resultado.

## Release
RC2 bloqueada por banda e paridade no player distribuído. Próximas prioridades: verificar testes novos, reproduzir perda ativa na integração completa, otimizar tráfego em fonte longa, legendas e codecs, hardware físico e homologação hospedada. Nenhum deploy, contratação, alteração da TV ao vivo ou produção.
