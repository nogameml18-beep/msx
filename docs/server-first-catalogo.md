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

## Importação de catálogos grandes

Uma URL padrão de `get.php` com credenciais Xtream pode acionar a API
Xtream. A extensão da lista, sozinha, não identifica o importador usado.
As mensagens do painel e da sincronização que mencionam o limite do
catálogo correspondem ao código público `catalog_capacity`. Uma falta de
espaço físico ou de orçamento SQLite retorna `storage`.

O importador Xtream lê o JSON em blocos de até 64 KiB. Ele grava os
itens no SQLite a cada 2.000 vínculos ou ao atingir 2 MiB de dados
normalizados no lote. Cada vínculo válido aparece uma vez no índice.
O mesmo canal pode pertencer a vários grupos e conta uma vez no total
do tipo. A consulta sem filtro usa esse índice, sem criar outra cópia
do JSON. A M3U continua sendo lida por linha e gravada em lotes.

A revisão anterior fica acessível durante a sincronização. O servidor
confere o fim da transferência, a integridade dos dados comprimidos,
as contagens anunciadas pela origem e os vínculos gravados antes de
publicar. Se uma resposta geral opcional falhar, a nova tentativa por
categoria descarta os lotes parciais dessa resposta. Os catálogos
anteriores em páginas JSON seguem legíveis até uma nova importação.

### Configuração

As variáveis recebem inteiros positivos em base decimal. Valores vazios,
inválidos ou acima do máximo aceito usam o padrão. As colunas de tamanho
indicam bytes. Nenhum ajuste lógico amplia o volume.

| Variável | Padrão | Máximo aceito | O que mede |
| --- | ---: | ---: | --- |
| `WV_CATALOG_MAX_ITEMS` | 3000000 | 50000000 | Entradas recebidas na M3U ou soma dos IDs distintos por tipo no Xtream |
| `WV_CATALOG_M3U_MAX_BYTES` | 2147483648 | 68719476736 | Tamanho da M3U, com verificações de transporte e descompressão |
| `WV_CATALOG_M3U_MAX_LINE_BYTES` | 262144 | 8388608 | Linha física da M3U, incluindo quebra de linha |
| `WV_CATALOG_XTREAM_MAX_RESPONSE_BYTES` | 2147483648 | 68719476736 | Uma resposta de categorias ou itens do catálogo, inclusive após descompressão |
| `WV_CATALOG_XTREAM_MAX_RECORD_BYTES` | 2097152 | 16777216 | Um objeto JSON no array de categorias ou itens |
| `WV_CATALOG_XTREAM_MAX_CATEGORIES` | 50000 | 500000 | Soma dos grupos distintos de canais, filmes e séries |
| `WV_CATALOG_XTREAM_MAX_CATEGORY_BYTES` | 33554432 | 134217728 | Metadados normalizados de categorias por tipo |
| `WV_CATALOG_XTREAM_MAX_REQUESTS` | 10000 | 100000 | Consultas da preparação Xtream, incluindo tentativas do preparador |
| `WV_CATALOG_XTREAM_MAX_STAGED_BYTES` | 2147483648 | 68719476736 | Soma dos registros normalizados e das páginas de categorias |
| `WV_CATALOG_XTREAM_MAX_BUFFERED_BYTES` | 16777216 | 67108864 | Respostas pequenas lidas integralmente, como autenticação e consultas sob demanda |
| `WV_CATALOG_SYNC_SECONDS` | 3600 | 86400 | Prazo de leitura da M3U ou tempo ativo da preparação Xtream, sem as pausas coordenadas por origem |

O limite `WV_CATALOG_DISK_MB` continua em MB decimais. O cálculo considera
páginas em uso e arquivos auxiliares do SQLite. Os índices, as revisões
simultâneas e o WAL também ocupam disco. O mínimo de 64 MiB livres no
volume continua obrigatório. O número de itens, sozinho, não prevê o
espaço necessário. Consulte [Espaço do catálogo](HOMOLOGACAO.md#espaço-do-catálogo-em-volumes-railway).

### Diagnóstico no Railway

Filtre por `catalog_sync_limit`. Cada evento informa o ponto da medição,
o valor observado e o limite efetivo. O valor observado pode corresponder
ao primeiro bloco acima do teto, pois a leitura para naquele ponto.
Uma tentativa geral que exceda a cota pode gerar um aviso e ainda terminar
com sucesso mediante consultas separadas por categoria.

```json
{"event":"catalog_sync_limit","level":"warning","limit":"xtream_items","current":3000001,"ceiling":3000000,"unit":"items","stage":"staging","comparison":"maximum"}
```

Para `catalog_disk_bytes`, compare os bytes em uso com o orçamento. Para
`volume_free_bytes`, a comparação é com o **mínimo** que precisa ficar livre.
O evento não inclui URLs, identificadores de clientes, credenciais ou
corpos recebidos. Os registros históricos com apenas `catalog_capacity`
não identificam qual contador disparou.

### Testes de escala

Para reproduzir a importação sintética de 1,1 milhão de filmes Xtream em
uma única categoria, a leitura de 1,1 milhão de entradas M3U e o isolamento
de dois catálogos M3U, execute na raiz do repositório.

```sh
WV_SCALE_TEST=1 python -m unittest -v \
  test_catalog_large_sync.LargeCatalogTests.test_million_xtream \
  test_catalog_store.Tests.test_million \
  test_catalog_store.Tests.test_two_million_catalogs
```
