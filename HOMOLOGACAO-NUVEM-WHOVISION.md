# WhoVision — roteiro de homologação em nuvem, sem Windows
Este roteiro substitui a preparação local do documento HOMOLOGACAO-CINEMA-RC6.md; preserva os critérios físicos de aceitação. Não é autorização de deployment.

## Situação verificada
- Railway whovision-teste: último deployment SUCCESS em 07/12/2026 00:50 UTC, volume /data de 500 MB.
- Quatro alterações pendentes: branch creditos-revendas-v1 para homologacao-candidato-790db3d, commit SHA, remoção de configuração de imagem e atualização de repositório. O candidato pendente é antigo. Não aplicar o patch como está.
- Nenhum backup de volume ou agendamento registrado em produção ou homologação. Isso não prova ausência de cópias externas. Não foi autenticado um backup real nesta rodada.

## Etapas e critérios de segurança
1. Selecionar SHA com seis grupos CI aprovados; fixar candidato em branch imutável por convenção. Conferir fonte, volume, domínio, variáveis necessárias (somente nomes) e diff de configuração. Não registrar senhas, tokens, chave de criptografia de fontes ou URLs privadas.
2. Antes de substituir uma implantação com dados, obter backup de volume ou exportação criptografada via /admin/backup em HTTPS confirmado, se a versão atualmente hospedada oferecer esse recurso. Exportações exigem senha administrativa e frase secreta independente. Guardar em armazenamento privado; nunca GitHub, chat ou logs. Preservar a chave de criptografia de fontes separadamente, pois a exportação de SQLite não inclui automaticamente as variáveis de ambiente.
3. Verificar arquivo real em ambiente privado confiável: python secure_backup.py ARQUIVO --verify-only (entrada interativa de frase secreta; não em argumentos de linha de comando). Para ensaio de restauração usar pasta nova com o comando python secure_backup.py ARQUIVO PASTA_NOVA. Ambos os bancos devem passar na validação; o ensaio nunca substitui /data existente. A execução pode ocorrer em ambiente cloud privado autorizado; não enviar arquivos reais para runners públicos. Testes de fixture não substituem a verificação do arquivo real.
4. Manter produção intocada. Se não houver backup verificado ou ambiente isolado adequado, não aplicar configuração pendente. Qualquer recurso pago adicional ou alteração crítica depende de autorização. Identificar também versão anterior para rollback e compatibilidade de dados.
5. Após autorização e aprovação CI, publicar somente o candidato revisado no ambiente de homologação existente, com catálogo de teste autorizado e dispositivo próprio; validar health, HTTPS, painel, JSON de início e plugin MSX. Não compartilhar credenciais entre produção e homologação.
6. Pelo celular: entrar no painel de homologação, cadastrar/liberar a TV de teste e selecionar catálogo de mídia autorizada. Na TV: anotar parâmetro anterior do Media Station X e inserir endereço de início do ambiente homologado, confirmado após publicação. Restaurar parâmetro anterior no fim. Não há Windows ou Docker local.
7. Executar os casos físicos de HOMOLOGACAO-CINEMA-RC6.md e acrescentar reconexão: iniciar filme, avançar, sair, selecionar Reconectar vídeo, verificar retomada; simular perda de rede de forma segura no aparelho de teste; validar recuperação e licença bloqueada. Registrar modelo/versão MSX, resolução e resultado, sem dados sensíveis. Comparar com referências aprovadas. Repetir com TV ao vivo, episódio e M3U.
8. Aprovação física e autorização de produção são separadas. Após publicação autorizada, validar novamente o serviço real e acionar rollback caso necessário.

## Limite
Nenhum deployment ou backup real foi realizado por este documento. O fluxo depende de backup privado verificável, revisão do patch existente e autorização para operações críticas.
