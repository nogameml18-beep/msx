# Catálogo Server-First no WhoVision

O painel atual envia o cadastro ou a renovação com nova M3U como trabalho
assíncrono. O retorno de enfileiramento não representa pagamento nem catálogo
pronto. O servidor confere novamente acesso do operador, titular, Senha do MAC,
revisão e regras mensais antes de concluir a operação. Uma lista inválida não
prorroga a licença; um catálogo anteriormente publicado continua acessível.
A interface anterior da API administrativa mantém seu contrato de validação
síncrona quando a opção Server-First não é enviada.

A ingestão grava em staging e publica uma primeira dobra limitada conforme
conhece títulos e categorias reais. Grupos adultos não entram nessa prévia,
antes da escolha de perfil. `bootstrap_snapshot` é exclusivo da sessão ativa
que solicitou a prévia e nunca serve para reproduzir, aprovar dispositivos
ou trocar a lista selecionada. Nenhum link de reprodução ou credencial de
origem integra o manifesto. A publicação completa troca a revisão de modo
atômico no índice. Jobs que já estavam na fila para a mesma origem exata
podem aproveitar o resultado sem repetir o download; as permissões e as
revisões continuam separadas.

A interface HTML solicita revisões e páginas curtas. Não pede o catálogo
inline completo, mesmo nas contas antigas atendidas pelo adaptador de
paginação. Um catálogo já autorizado pode ser aberto sem esperar o job
pendente. Em caso de processamento longo, a entrada encerra sua espera
em até sete segundos e mostra uma prévia não reproduzível ou uma Home
provisória, sem inventar conteúdo. Quando não existe catálogo e o provedor
responde com 429, a interface preserva a sessão e mostra a espera real
informada pelo servidor. Esse prazo não é promessa de que o provedor
vai entregar uma lista nova por completo em sete segundos.

## Homologação

- O painel deve responder à inclusão de uma M3U antes de a origem terminar
  a transferência. Depois de validação, confira a nova revisão e o extrato;
  uma lista inválida não deve alterar a licença existente.
- Sob staging, confirme que a primeira dobra não abre a reprodução. Após
  publicação, as páginas e a reprodução passam a usar a revisão publicada.
- Em 360×800, 1280×720 e 1920×1080, verifique Home sem canais ao vivo,
  abertura da revisão preservada, espera sanitizada de 429 e limite de
  tempo da entrada. O dispositivo não deve solicitar o dump de catálogo.
- O teto de armazenamento continua configurável por
  `WV_CATALOG_DISK_MB`; veja [Homologação](HOMOLOGACAO.md).
