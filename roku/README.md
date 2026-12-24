# WhoVision Roku (beta nativo 0.1 • fase 4)

Aplicação independente para Roku OS, construída com SceneGraph clássico e
BrightScript. Não usa navegador embutido, WebView, APK Android, Media Station X
nem RSG 2.0. A interface usa coordenadas FHD e áreas de segurança de TV; a
escala e a navegação ainda precisam ser confirmadas em Roku físico.

## O que esta versão implementa

- Cadastro de instalação na API WhoVision, com consentimento pelo botão
  **Cadastrar aparelho**. O identificador exibido é retornado pelo servidor;
  não é o MAC de outro aparelho e não usa a ponte Android.
- Token de instalação armazenado na seção privada de registro Roku (com
  `Flush()`), reutilizado nas próximas aberturas. O token de instalação
  permanece na Task de rede e não é impresso/retornado à tela.
- Exibição do identificador/código de vínculo e dos estados pendente, vencido,
  bloqueado ou aguardando lista. A instalação só acessa o catálogo V3 ativo
  autorizado. Erros/revogação não geram novo cadastro automático.
- Home Cinema nativa com destaque de pôster/backdrop autorizado e Top 10 filmes/séries do endpoint existente `catalog/home`; cards numerados usam exclusivamente referências reais de cada revisão, não inventam títulos, imagens ou canais e mantêm cache em memória de até 90 segundos. A seleção retorna ao card após Voltar.
- Biblioteca autorizada M3U e Xtream: menu Início/Ao vivo/Filmes/Séries, favoritos, continuar assistindo e perfis da nuvem; categorias
  declaradas, chaves opacas originais, páginas limitadas, pôsteres de origem
  conhecida, foco e listas/grade nativos SceneGraph.
- Reprodução experimental por Video nativo para canais e filmes, mediante
  autorização do endpoint existente. Só aceita URLs HTTPS com extensão
  `.m3u8`, `.mp4` ou `.m4v`. A URL autorizada permanece transitória no player.
  Também permite episódios autorizados de M3U/Xtream, com seleção de temporada e retorno à seleção após reprodução. Não fabrica URLs de mídia, não solicita relay adicional, não assume suporte
  a TS bruto, MKV, formatos sem extensão, HDR/4K ou DRM.
- Verificação de licença/revisão antes das consultas e da reprodução, e
  verificação periódica durante a sessão. Bloqueios/revogação interrompem
  a reprodução. Sem acesso a conteúdo adulto nesta versão: o cliente solicita
  filtro familiar, verifica marcadores de proteção e aplica uma checagem
  conservadora adicional de rótulos. Não há desbloqueio/PIN adulto.

- Guia curto oficial do canal (agora, a seguir e progresso calculado pelo horário
  real do programa), carregado separadamente sem bloquear a ação Assistir.
  Guia Hoje/Amanhã usa a resposta de dois dias da API, com fuso do Roku
  e deslocamento UTC como fallback; navegável por controle remoto.
- Busca global com teclado nativo Roku, consultas reais de filmes/séries/canais,
  e cursor de paginação do servidor. A busca Xtream examina no máximo quatro
  categorias por operação e permite continuar quando houver mais resultados;
  lista M3U usa a página de busca indexada. Categorias sem correspondências não
  são confundidas com fim do catálogo.
- Perfis existentes lidos do perfil-cloud com autenticação Bearer, seleção
  explícita, favoritos reais e leitura de continuar assistindo. Retoma a
  posição autorizada quando o Video nativo reporta duração disponível.
- Checkpoints de filmes/episódios a cada 15 segundos e nas pausas/saída,
  somente após seleção de perfil na nuvem. Escritas usam HTTP PUT (presença usa POST), conforme a API existente. Atualizações usam a referência
  e carimbo de revisão do serviço; em conflito, suspendem as escritas da
  sessão em vez de sobrescrever o progresso de outro aparelho. Não há
  registros de mídia fictícios.
- Presença de perfil consultada antes da seleção explícita: alerta se outro
  aparelho usa o mesmo perfil, com escolha de usar mesmo assim ou voltar.
  Lease de sessão aleatório (UUID v4 do Roku), confirmação, manutenção a cada
  30 s, tentativa de recuperação sem sobrescrever um conflito e liberação
  na saída pelo Voltar; em fechamento abrupto o servidor expira o lease.
  Esta presença é consultiva, como no backend atual, e não impede playback.

Os dados vêm exclusivamente dos endpoints existentes em
`https://tv.whovision.online/api/device/`. Não há credencial de provedor,
token real, lista de canais de exemplo, chamada de produção feita nos testes
ou implantação/alteração de servidor neste diretório.

## Compilar e testar localmente

Instalar Node.js e executar dentro de `roku/`:

```sh
npm ci
npm test
npm run build
```

O teste executa o contrato BrightScript em um interpretador com respostas
fictícias e verificações de segurança/estrutura. Inclui seleção exata de categoria, proteção de referências, filtro familiar,
paginação, formatos de mídia, estado bloqueado/sem lista, episódios com
parentesco e revisão verificáveis, perfis cloud, favorito com concorrência,
progresso dentro da duração real, EPG de dois dias, busca global com cursor e contrato de presença de perfil. Após npm ci, os testes
isolam o sistema de arquivos do interpretador para evitar confusão com XML
de dependências. O build usa BrighterScript apenas como compilador/validador e produz
`dist/WhoVision-Roku-beta.zip`, pacote de desenvolvimento **não assinado**.
Não configura publicação, IP de TV, credenciais de desenvolvedor ou deploy.

Com o modo de desenvolvimento habilitado voluntariamente pelo titular em um
Roku de teste, o ZIP pode ser carregado pelo instalador de desenvolvimento
do próprio Roku. Não usar uma conta/playlist de produção nesta primeira
homologação. Conferir cadastro, código recebido, navegação por controle,
categorias, paginação, mudança de lista, bloqueio e vídeo local autorizado
em 720p e 1080p. A validação em dispositivo real não ocorreu nesta rodada.

## Limitações e próximos passos antes da paridade/publicação

- O guia mostra Hoje e Amanhã para o canal selecionado, não uma matriz de
  toda a programação de todos os canais em sete dias. Edição/criação de
  perfis, reprodução automática de episódios,
  acessibilidade completa e fila offline de checkpoints ainda precisam ser
  implementados/homologados. Presença é consultiva; não cria exclusão
  obrigatória de sessões simultâneas.
- A integração perfil-cloud/favoritos/progresso foi validada com respostas
  fictícias e contratos exatos, não com uma conta real. Nenhuma gravação
  de produção foi executada nesta rodada.
- O controle remoto, áudio/legendas, buffers/reconexão e compatibilidade
  detalhada de codecs requerem testes no firmware real. A simples compilação
  não substitui testes de renderização, rede e reprodução.
- A seção do registro é destinada a esta aplicação, mas não é um Keystore
  Android; não tratar como equivalente em segurança. Revogação é conservadora.
- Tipos do catálogo com metadados incompletos, formatos não suportados ou
  autorização insuficiente podem ser omitidos/recusados; não há fallback
  para transporte HTTP ou proxy inventado.
- Precisa de identidade/plataforma nativa explicitamente homologada no
  backend e validação do painel, fluxo de vinculação definitivo em Roku,
  requisitos de certificação, autenticação/contas, acessibilidade, privacidade,
  direitos de distribuição e assinatura de publicação.
- Isto não é um canal pronto para Roku Channel Store. Nenhum envio à loja
  ou assinatura de distribuição foi realizado.

## Referências oficiais

- [SceneGraph clássico](https://developer.roku.com/dev/docs/scenegraph)
- [Task](https://developer.roku.com/dev/docs/task)
- [roUrlTransfer e TLS](https://developer.roku.com/dev/docs/rourltransfer)
- [MarkupGrid](https://developer.roku.com/dev/docs/markupgrid)
- [roRegistrySection](https://developer.roku.com/dev/docs/roregistrysection)
- [Manifest e resoluções](https://developer.roku.com/dev/docs/channel-manifest)

### Futebol e esportes
A entrada nativa **Futebol / Esportes** usa somente as categorias ao vivo da lista autorizada, com normalização de acentos para a taxonomia WhoVision e filtragem da categoria real (ID e chave, quando disponível). A reprodução nativa, proteção parental, EPG e paginação permanecem os mesmos do Ao vivo. Se nenhuma categoria corresponder, a tela informa isso; não há partidas simuladas, consulta de placares externos nem liberação de conteúdo adulto. Validado por contrato local e compilação; ainda requer teste em Roku físico.

A FHD tem grade de 5 × 2 cards numerados, duas escolhas de Top 10 e destaque cinematográfico, margens de segurança, bordas de foco de alto contraste e títulos com altura reservada. A geometria dos cards é verificada em teste estático; a renderização e a resposta ao controle físico ainda precisam ser homologadas.
