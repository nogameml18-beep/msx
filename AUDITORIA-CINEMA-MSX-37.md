# WhoVision Cinema — revisão 37

## Evidência de integração
Revisão fe1909a, run 48138668334, job 147733965126: os 14 testes Python de navegador passaram (63.163s). Foram examinadas as miniaturas reais web-home-720p e web-live-epg-720p; o job gerou também home Full HD, TV ao vivo inicial e EPG Full HD. Catálogo, capas e vídeo de teste isolados, não conteúdo real de clientes.
O teste de piloto verifica que /tv?from=msx, sem token nativo, não registra dispositivo; com armazenamento compartilhado e token válido, reutiliza MAC/licença, preserva token web e permite retornar à página anterior. Isso não demonstra compartilhamento de armazenamento em um MSX físico nem navegação efetiva pelo link em todos os modelos.
Protocolo nativo, servidor, escala, migrações e auditorias aprovados na revisão fe1909a. O job browser não foi integralmente aprovado: o teste complementar Node de inicialização usava um delimitador removido durante alterações da barra superior, o que incluía o encerramento da IIFE na fatia de teste e causava SyntaxError.
Commit b44879d corrige o delimitador de extração e injeta contexto explícito msxCinema=false e stub refreshExpiry. Não remove as verificações de timeout, registro e revisão obsoleta. Nova execução 48139490893 ainda pendente na consulta inicial.

## Visual e limites
Menu compacto, avatar quadrado, banner com degradê e prévia limpa observados nas capturas. O banner da fixture usa arte sintética, não prova qualidade das imagens de um provedor real. Faltam validação de armazenamento e retorno no MSX real, integração entre históricos/perfis dos dois modos e refinamento do guia/lista de canais. O modo nativo permanece padrão. Não transmitir token na URL, não registrar automaticamente segundo aparelho, não unificar dados de perfis sem desenho de migração e testes de isolamento.
Nenhum deploy, mudança em produção, configuração Railway ou contratação adicional nesta rodada.
