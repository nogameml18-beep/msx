# WhoVision Roku (beta nativo 0.1)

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
- Biblioteca autorizada M3U e Xtream: menu Início/Ao vivo/Filmes/Séries, categorias
  declaradas, chaves opacas originais, páginas limitadas, pôsteres de origem
  conhecida, foco e listas/grade nativos SceneGraph.
- Reprodução experimental por Video nativo para canais e filmes, mediante
  autorização do endpoint existente. Só aceita URLs HTTPS com extensão
  `.m3u8`, `.mp4` ou `.m4v`. A URL autorizada permanece transitória no player.
  Não fabrica URLs de mídia, não solicita relay adicional, não assume suporte
  a TS bruto, MKV, formatos sem extensão, HDR/4K ou DRM.
- Verificação de licença/revisão antes das consultas e da reprodução, e
  verificação periódica durante a sessão. Bloqueios/revogação interrompem
  a reprodução. Sem acesso a conteúdo adulto nesta versão: o cliente solicita
  filtro familiar, verifica marcadores de proteção e aplica uma checagem
  conservadora adicional de rótulos. Não há desbloqueio/PIN adulto.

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
fictícias e verificações de segurança/estrutura. Inclui seleção exata de
categoria, proteção de referências, filtro familiar, paginação, formatos
de mídia permitidos, estado bloqueado/sem lista, e preservação de categorias
opacas. O build usa BrighterScript apenas como compilador/validador e produz
`dist/WhoVision-Roku-beta.zip`, pacote de desenvolvimento **não assinado**.
Não configura publicação, IP de TV, credenciais de desenvolvedor ou deploy.

Com o modo de desenvolvimento habilitado voluntariamente pelo titular em um
Roku de teste, o ZIP pode ser carregado pelo instalador de desenvolvimento
do próprio Roku. Não usar uma conta/playlist de produção nesta primeira
homologação. Conferir cadastro, código recebido, navegação por controle,
categorias, paginação, mudança de lista, bloqueio e vídeo local autorizado
em 720p e 1080p. A validação em dispositivo real não ocorreu nesta rodada.

## Limitações e próximos passos antes da paridade/publicação

- Temporadas e episódios são identificados no catálogo; não reproduzidos.
  Busca, EPG detalhado, favoritos, continuar assistindo, checkpoint e perfis
  sincronizados ainda não foram implementados; não mostrar dados falsos.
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
