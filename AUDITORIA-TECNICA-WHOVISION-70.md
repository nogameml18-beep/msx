# WhoVision Cinema — revisão 70: reconexão integrada e qualificação de leitura

## Resultado confirmado
Run 48171065585/job 147848860406 (cinema-ts-e2e) success: recuperação automática após reset HTTP na abertura do filme salvo e status 503, uma requisição de mídia recusada, uma nova autorização Xtream, checkpoint 18 s, quadro 18,3 s, 5002 ms. Segundo perfil iniciou a 0,6 s; próximo episódio TS começou a 0,6 s. Não comprova queda durante reprodução ativa. Job 147848860050: transporte/controles/recuperação de laboratório passaram, gate de tráfego falhou (15.068.445 > 13.495.580 bytes); recuperação após falha durante busca 5169 ms. Protocolo nativo e testes web unitários aprovados na consulta.

## Alterações
bc9b358: compara três tamanhos de blocos (128, 64, 32 KiB) com orçamento de 7 MiB externo + 1 MiB interno, mesma mídia, mesmas posições e hashes, contabilidade independente de requisições. Gate de qualificação exige os três resultados e pelo menos uma configuração dentro do limite original de tamanho do arquivo; não equivale a aprovação de todas as configurações ou adoção no motor integrado. Run 48171551084 em andamento na última consulta.
eca6c18: adapter protege checkpoint de título concluído contra comandos sem novo quadro renderizado, limita gravações repetidas e exige quadro novo para reiniciar estado de conclusão; permite conclusão de títulos curtos. a06f9ab: cenário real de maratona TS cancela contagem por busca, retoma o episódio e espera nova contagem de 10 segundos sem clique em Próximo. Run 48171727190 em fila na consulta, sem resultado conclusivo.

## Release
RC2 continua bloqueada. Nenhum deploy, produção e TV ao vivo preservadas, nenhuma contratação. Ainda falta validar leitura eficiente no transporte integrado (a comparação é de acesso aleatório isolado), falha durante reprodução ativa, legendas e codecs, MSX físico e homologação hospedada.