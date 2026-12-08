# WhoVision Cinema — ciclo 45: candidato de homologação

Candidato congelado: 98124d7862e45b8f3b78b83466981ef9ea3b40b0, branch homologacao-cinema-98124d7, SHA conferido após criação. Revisão 44: 8/8 jobs aprovados nos runs 48143407626, 48143407621, 48143407724; Chromium 14 testes em 69.070 s. Renderizador MSX oficial do mesmo server.py (ece75a2): run 48143359881 concluído com sucesso. Miniaturas reais Full HD da home e TV ao vivo analisadas no job 147750830324; dados de fixture, não acervo real. Revisão 43: escala e demais gates aprovados. Comparação contra homologação 26ef3f7: ahead 60, behind 0, 14 arquivos, sem alterações de dependências ou Dockerfile nessa comparação.

## Infraestrutura, leitura somente
Homologação whovision-teste: online, 1/1 réplica, zero alertas e falhas recentes informados, volume /data 500 MB. DNS propagado, domínio verificado e certificado válido (Railway). Deploy atual d978432b-57ed-4ec7-bd47-e5e0ce76f50b, commit 26ef3f74364e84bf6b9415000adb6db33f0e34e3, rollback disponível. Produção separada, serviço msx, commit 58e868f4978123ef3260d54f6c592ddfe060ca17, deploy SUCCESS, volume distinto, sem patch pendente. Não alterados.

## Bloqueadores
Existe patch STAGED antigo com alteração de credencial administrativa na homologação (somente nome WV_ADMIN_PASSWORD consultado; valor não consultado nem divulgado). Não aplicar nem descartar sem decisão explícita. Railway não lista backups de volume nem agendamentos; backup lógico anteriormente relatado não verificado independentemente. Não contratar backups pagos. Autorização anterior excepcional de publicação sem verificação de backup referia-se a outro candidato; não presumir extensão. Sem deploy neste ciclo.

## Gate de publicação
1. Resolver patch administrativo separadamente, preservando acesso.
2. Verificar backup lógico atual e possibilidade de restauração isolada, ou obter autorização específica para exceção apenas de homologação.
3. Confirmar fonte candidata e revisar patch sem alteração de volume, variáveis, domínio, plano ou produção.
4. Publicar exclusivamente homologação quando autorizado, confirmar commit/deploy/health e testar ativação, catálogo, modo nativo e Cinema, reprodução e retorno. Em regressão, rollback de código ao deploy anterior; rollback não equivale a restauração de dados.
5. Validar Smart TV física, com perfil e lista de teste autorizados. Não confundir teste em Chromium com compatibilidade de TV física. Dados de perfis entre modos permanecem separados.

Sem alterações de código funcional neste ciclo; branch de release criada e documento registrado. Próximo passo: resolver bloqueadores e publicar candidato autorizado, antes de ampliar escopo.