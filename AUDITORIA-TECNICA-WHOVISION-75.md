# WhoVision Cinema — revisão 75: faixas de áudio e recuperação

## Base verificada
Run 48174226351/job 147859858307: gate de banda continua reprovado (14.937.373 bytes versus 13.495.580 bytes). O job cinema-ts-e2e 147859858751 ainda estava em execução na última consulta; não declarar recuperação ativa integrada aprovada antes do resultado. Evidência anterior de recuperação ativa isolada, maratona, histórico e cancelamento mantém-se documentada nas revisões 72–74.

## Implementação experimental
7dd3b14: TsTransport consulta idioma e capacidade real de decodificação de cada faixa de áudio; seleciona a primeira faixa suportada, rejeita seleção incompatível. 7872048 + f7adabc: ponte do laboratório apresenta idioma e estado de seleção, desabilita faixas incompatíveis, tenta preservar índice/idioma da faixa na reautorização do mesmo título, e informa quando a anterior ficou indisponível. A preferência é temporária, não é configuração de perfil persistida. 383295e: novo teste E2E gera mídia TS longa com dois áudios (por/eng), seleciona Inglês pela interface, interrompe requisições durante reprodução contínua e exige retomada com a faixa 1/eng. Run 48174651402 iniciou; revisão posterior f7adabc também disparou CI, sem conclusão na consulta. A seleção real de áudio após recuperação ainda depende desses resultados.

## Limitação confirmada
Documentação oficial https://mediabunny.dev/guide/reading-media-files declara que faixas de legenda ainda não são suportadas para leitura; não é suficiente para cumprir a exigência de legendas incorporadas em TS. Necessário investigar demux/decoder de legendas separado ou outro motor com suporte efetivo, sem falsificar disponibilidade. Não houve melhoria de banda medida nesta revisão.

## Release
RC2 bloqueada. Sem deploy em homologação hospedada ou produção, sem alterações na TV ao vivo ou contratação. Próximas prioridades: resultados de recuperação ativa integrada, banda, legendas incorporadas, validação física MSX.