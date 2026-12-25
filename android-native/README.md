# WhoVision Native — prévia de desenvolvimento e preparação das lojas

Projeto Android independente, com interface Java nativa e Media3/ExoPlayer.
Não substitui o APK estável `android-tv`, não altera o portal web/MSX nem o
pipeline de atualização/assinatura em produção. O projeto não contém os
assets HTML/Capacitor do APK anterior. A identidade visual do APK existente
(ícone e banner de TV) é reutilizada como fonte de recursos, sem modificar
a origem. A política de rede desta prévia é própria, restrita a HTTPS.

**Estado:** prévia para desenvolvimento e homologação. Um build aprovado é
necessário, mas não equivale a aprovação da loja ou garantia de funcionamento
em todos os dispositivos. Nenhum envio às lojas, assinatura de produção ou
instalação em aparelho de cliente ocorre automaticamente.

## Funcionalidades da prévia

Tela nativa de vínculo por MAC, catálogo autenticado com categorias, páginas, capas, Top 10 e reprodução Media3 HTTPS; layout automático por tamanho e tipo de aparelho. A fase 3 acrescenta gestão real de perfis, presença, favoritos e progresso na nuvem (PUT), recuperação por código, seleção e atualização de listas autorizadas, configuração de PIN no servidor (o catálogo desta prévia continua filtrado, sem liberar conteúdo restrito), busca global, sinopse/elenco reais, temporadas, guia de programação e aba Futebol/Esportes com categorias reais da lista. Não são inventados eventos nem horários. Continuam pendentes homologação em aparelhos físicos e a paridade de funções avançadas, incluindo desbloqueio parental nativo, algumas fontes/formatos legados e acesso ao catálogo em situações de ativação pendente. O identificador do pacote debug é separado e precisa de vínculo próprio para usar uma lista autorizada.

## Compilar

Requisitos: JDK 21, Android SDK 36, Build Tools 36.0.0 e os SDK/platform-tools
instalados; `ANDROID_HOME` ou `ANDROID_SDK_ROOT` configurados. Executar
na raiz do repositório. Use Gradle 8.14.3 (o CI instala via setup-gradle); o projeto é
 autossuficiente, inclusive ícone/banner, e compila de qualquer branch. Não é necessário instalar Capacitor
nem Node.js para compilar o Android nativo.

```sh
gradle -p android-native --no-daemon \
  :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease :app:bundleRelease
python3 android-native/ci/check_parity.py   # invariantes de paridade, sem SDK
```

| Arquivo (relativo ao repositório) | Uso |
|---|---|
| `android-native/app/build/outputs/apk/debug/app-debug.apk` | Prévia instalável via ADB: `online.whovision.tv.nativepreview`. Não sobrescreve o APK estável. Assinatura de debug, não usar para publicação. |
| `android-native/app/build/outputs/apk/release/app-release-unsigned.apk` | Candidato Fire OS, **sem assinatura**. Após homologação, deve receber assinatura autorizada antes da submissão. |
| `android-native/app/build/outputs/bundle/release/app-release.aab` | Candidato Google Play, **sem assinatura** e não instalável diretamente. Requer chave de upload autorizada antes da submissão. |

O workflow `Android native preview` roda testes e builds isolados na revisão
do PR, verifica os manifests do APK e bundle, e disponibiliza apenas
artefatos de desenvolvimento. Não usa segredos de assinatura, Play Console,
Amazon Developer Console ou Railway. A release usa o applicationId
`online.whovision.tv` e o versionCode provisório 10; confirme o último
versionCode usado em cada loja e aumente-o se necessário antes de publicar.
A resolução de dependências e a mesclagem de manifest devem passar com
minSdk 22 — **não** contornar a exigência de SDK mínimo de dependências com
`tools:overrideLibrary`.

## Paridade com MSX/Android atual (frente paridade-nativos)

Regra: nativo com as mesmas funções/layouts, sem versão reduzida.
Entregue nesta frente (aguardando CI + validação em aparelho físico):

- **Login provedor**: código do provedor + usuário + senha na tela inicial;
  aparelho novo é vinculado/ativado pelo MAC fixo sem pré-cadastro no
  painel (connect → poll da importação → claim da sessão). Senha mascarada
  com olho, nunca persistida; preservada em indisponibilidade do provedor
  (HTTP 406/429/5xx/rede) e limpa só na recusa da credencial ou no sucesso,
  com mensagem de etapa + causa (mesma regra do cliente web atual).
- **Home**: só Top 10 Filmes + Top 10 Séries na mesma tela, número grande
  só vazado (contorno) na coluna própria sem invadir a capa; Continuar
  assistindo apenas com itens reais de progresso (capa + barra). Sem hero,
  sem canais ao vivo, sem prateleiras extras.
- **Capas**: todas aquecidas (fila profunda sem descarte silencioso),
  inteiras em 2:3 sem crop (`FIT_CENTER`), decode sem reduzir abaixo da
  qualidade alvo, cache RAM/disco ampliados e escopados por sessão/lista/
  perfil.
- **Ao Vivo**: preview do canal selecionado com arte inteira, EPG da lista
  (agora/a seguir + barra de progresso) e botão Assistir; selecionar na
  lista (toque ou D-pad) atualiza o preview, OK de novo/Assistir abre.
- **Fullscreen**: horizontal imediato, título + categoria no topo,
  programa atual com barra embaixo, fileira de botões circulares com
  rótulo (Pausar, Inteira/Preencher sem corte, PiP onde suportado,
  Qualidade pelas renditions reais, Guia, Programação, Canal −/+),
  guia lateral com badge ASSISTINDO, zapping por guia/CH+/CH−/D-pad e
  fechar painel tocando na tela que está reproduzindo.
- **Controle dos pais**: configurar/ativar/alterar/desativar e
  **desbloquear com PIN** (grant do servidor em memória, TTL curto,
  injetado nas chamadas; Home continua sempre filtrada) e bloquear agora.
- **Favoritos/Continuar/Busca**: grade com capas (e progresso), não lista
  de texto. **Temporadas premium**: capa inteira, chips de temporada,
  episódios com arte, E##, duração e sinopse reais da lista.
- **Navegação**: ícones nas abas/busca/ajustes, Voltar fecha coleção/busca
  antes de sair; toque no celular e D-pad na TV/Fire (minSdk 22).

Restante conhecido (não fingir pronto): preview de **vídeo** ao vivo
embutido na lista (hoje preview é arte + EPG; o vídeo abre no fullscreen),
homologação em aparelhos físicos (Fire OS 5/API 22, Android TV, celular),
build/assinatura de loja e validação do PiP/qualidade com fontes reais.

## Réplica Frente A (login / perfis / Home)

Login premium com logomarca grande centralizada, Provedor/Usuário/Senha,
chip do MAC fixo com "Copiar" visível e rodapé discreto Já tenho
acesso/Recuperar (alcançável no D-pad, IME próximo/pronto). Pós-login
"Quem vai assistir?" com logomarca no topo, avatares grandes, Adicionar
tracejado e Gerenciar perfis. Home: header com logo à esquerda e
busca+avatar à direita (relógio só na TV; Configurações no menu do
avatar), hero full-bleed com arte inteira ancorada no topo (sem crop),
badge do rank real + Filme/Série, título, ano · categoria, Assistir em
destaque/Detalhes/coração e dots do carrossel; Continuar paisagem com
T:E real do progresso, faltam min e barra; Top 10 Filmes + Séries com
número só vazado em coluna reservada; nav de 6 destinos sempre visível.
O badge não diz "da semana": o ranking do backend não é contagem
semanal, e dado fictício não entra.

## Fase 4: experiência Cinema Premium

A interface ganhou Hero cinematográfico com gradiente leve e ações reais,
logo em dois tons, navegação compacta, pôsteres medidos em 2:3, títulos
legíveis, Top 10 com números separados e foco de alto contraste. A grade
nativa de TV possui cursor D-pad determinístico e testes de direção/OK.
O player Media3 mantém o motor e os controles reais, com cabeçalho, título,
indicador ao vivo, barra de progresso roxa, foco visível, retrocesso/avanço
VOD e tela de erro com tentativa explícita.

A nova homologação de reprodução usa um MP4 AVC de 24s, 320×180, formado
por desenho geométrico original e sem conteúdo de terceiro, armazenado
exclusivamente no APK de testes. O modo de mídia local é uma função privada
de instrumentação do build debug; no release permanece a política HTTPS.
São verificados decodificação e os controles reais do Media3. Isso não
substitui reprodução de fontes autorizadas em aparelhos físicos.

## Homologação automatizada da interface

O workflow separado `Android native emulator UI` utiliza emuladores reais
do Android SDK: smartphone API 35, tablet API 35, Android TV API 22 (imagem
TV, x86) e Android TV API 36 (imagem TV, x86_64). São testes instrumentados
da Activity nativa, incluindo Home, catálogo, categorias, detalhes, séries,
Ao vivo, Futebol, proporção de grade, foco D-pad e ausência de WebView.
A sessão é uma fixture sintética injetada localmente exclusivamente no build
debug; nenhuma credencial, sessão ou catálogo real é usado. São preservadas
capturas da interface e relatórios do Android Test Runner quando disponíveis.
A execução de emulador não substitui testes físicos Fire OS, Android TV,
Google TV, Roku, especialmente decodificadores, Wi-Fi e controle remoto.


## Compatibilidade: Android / Google TV / Fire OS

- SDK mínimo 22 (Android 5.1 / Fire OS 5), compilação e alvo 36. O Android
  precisa executar em smartphones e tablets com toque, e em Android TV /
  Google TV e Fire TV com controle remoto. O alvo moderno não implica que
  APIs modernas estejam disponíveis em aparelhos antigos.
- Manifest inclui launchers tradicionais e Leanback; touchscreen e
  Leanback não são requisitos obrigatórios. Não usa serviços Google para
  login ou playback.
- Verificar no build compilado o manifesto mesclado, permissões, arquitetura
  de bibliotecas nativas (se acrescentadas), APK/AAB reais e ausência de
  instalador, atualização independente e assets WebView.
- Android 16: edge-to-edge exige tratamento de insets. O opt-out temporário
  de predictive back preserva navegação durante a prévia; validar e migrar
  para APIs modernas de Back quando a navegação estiver pronta.
- Cache de capas: memória e disco limitados, reaproveitados apenas no
  escopo autorizado (sessão, lista/revisão e perfil quando informado).
  A identidade opaca de um ticket de imagem pode mudar sem mudança de
  capa; nesse caso o cliente solicita novamente a imagem real. Não se
  associa uma capa antiga a outro título por nome/URL da lista. Para
  reaproveitar entre tickets seria necessário um identificador de arte
  estável e verificável fornecido pelo servidor, não uma heurística.
- Fire TV Stick 1ª geração / AFTM: **teste físico obrigatório**. A instalação
  prevista pelo minSdk não demonstra capacidade de decodificar todos os
  formatos. Testar Wi-Fi, limite de memória, 720p/1080p, HLS/TS e MP4
  autorizados, codec suportado, foco, pausa, retorno, saída de tela cheia,
  recuperação após desconexão e retomada do app. Não prometer 4K em
  hardware sem suporte.
- Fire OS 5/6/7/8/14/16 devem ser avaliados com dispositivos representativos,
  respeitando diferenças de TLS, certificados, decodificadores e rede.
- **Fire TV Vega OS não é Android**. Este APK não cobre Fire TVs que usam
  Vega; precisam de uma versão própria, com VPKG. Exemplos: 4K Select (AFTCA002), HD 2026 (AFTCL001), 4K 3ª geração 2026 (AFTCR001). Confirmar o modelo/OS
  na seleção de dispositivos Amazon, sem anunciar compatibilidade universal.

O VPKG ainda não foi criado: o ambiente de desenvolvimento atual não dispõe do VDT oficial e não satisfaz o requisito de sistema Linux suportado, espaço e simulador. Desenvolver e testar em Ubuntu 20.04/22.04/24.04 x86_64 ou macOS compatível, com o SDK oficial e aparelho Vega. Usar armazenamento protegido da plataforma, foco D-pad e API nativa de mídia; não reaproveitar APK ou gravar credenciais em AsyncStorage.

Referências oficiais:
[Instalar Vega SDK](https://developer.amazon.com/docs/vega/latest/install-vega-sdk), [Identificação dos dispositivos](https://developer.amazon.com/docs/device-specs/identify-fire-tv-devices), [Fire OS Overview](https://developer.amazon.com/docs/fire-tv/fire-os-overview),
[Fire OS 16](https://developer.amazon.com/docs/fire-tv/fire-os-16),
[Requisitos multimídia Fire TV](https://developer.amazon.com/docs/fire-tv/multimedia-app-requirements),
[Android 16: mudanças de comportamento](https://developer.android.com/about/versions/16/behavior-changes-16),
[Vega OS e testes](https://developer.amazon.com/docs/vega/latest/run-apps).

## O que falta antes de publicar

### Bloqueios comuns às três lojas

- [ ] Homologação de todas as telas, acessibilidade, controles, rolagem,
  login/vínculo, expiração, perfis, retomada, lista autorizada, EPG e
  player em **dispositivos físicos**. Testes com ambiente de homologação ou
  conteúdo licenciado, sem senhas/reais do cliente em logs ou artefatos.
- [ ] Confirmar licenças de transmissão, catálogo, canais, marcas, capas,
  sinopses, imagens, países e direitos de distribuição. A capacidade
  técnica de reproduzir uma lista M3U não confere esses direitos. Não
  usar material de terceiros na ficha das lojas sem autorização; preparar
  comprovantes para revisão. Conferir também avisos de licença das
  bibliotecas (Media3 e dependências) e de recursos utilizados.
- [ ] Política de privacidade publicada com URL funcional e acesso no app.
  Mapear identificador de aparelho/MAC derivado, token de sessão,
  perfis, histórico/retomada/favoritos, diagnósticos, URLs e dados de rede,
  fornecedores e compartilhamentos efetivamente realizados. Declarar
  finalidade, retenção, segurança e solicitação de exclusão (incluindo
  exclusão de conta onde aplicável). Verificar se fontes de mídia HTTP
  escolhidas pelo usuário exigem divulgação adicional; jamais transmitir
  token/credencial WhoVision por HTTP. A ficha de dados depende da versão
  final e dos servidores; não declarar ausência de coleta sem auditoria.
- [ ] Conta de revisão/homologação fornecida pelos responsáveis com conteúdo
  autorizado, válido e sem necessidade de intervenção manual. Classificação
  indicativa, suporte e canal para denúncia de direitos autorais. Rever
  pagamentos/assinaturas conforme o modelo permitido por cada loja; não
  incluir contratação externa no app sem avaliar as regras de pagamentos.
- [ ] Ícone, banner, imagens reais do aplicativo, nome/descrição, contato
  de suporte, classificação de conteúdo e territórios de distribuição.
  Confirmar que a descrição não promete serviços ou compatibilidade que
  não foram testados.

### Google Play (Android, Android TV e Google TV)

- [ ] Conta de desenvolvedor verificada, ficha de loja, formulários App
  Content/Data safety e políticas acima. Verificar ao submeter a regra
  vigente de target API: API 36 é a meta deste candidato.
- [ ] AAB de release assinado com a chave de upload aprovada. Configurar
  Play App Signing e liberar Android TV como formato suportado; validar
  requisitos de qualidade, navegação D-pad, banner e todas as telas.
  Validar 16 KB/64 bits caso haja bibliotecas nativas: inspecionar APK/AAB,
  alinhamento ELF/ZIP e executar em dispositivo/emulador 16 KB compatível.
- [x] **MAC fixo por aparelho:** o MAC virtual é resolvido uma vez e
  gravado em preferências próprias (`wv_device_identity`, nunca apagadas
  por logout/limpeza de sessão); o valor gravado sempre vence, então
  atualizar o app ou trocar de lista/vínculo no painel não muda o MAC.
  Na primeira instalação ele deriva do ANDROID_ID normalizado — desde o
  Android 8 escopado por usuário + aparelho + chave de assinatura, não
  pelo pacote —, logo prévia e oficial com a mesma chave geram o mesmo
  MAC e reinstalar com a mesma chave o regenera. Sem ANDROID_ID
  utilizável (Fire/TV antigos), um MAC local aleatório é gerado uma vez
  e persistido. Sem IMEI/serial. **Limite:** desinstalar + limpar dados
  + chave de assinatura diferente (ou reset de fábrica) pode gerar outro
  MAC; o vínculo se refaz pelo login com código do provedor + usuário +
  senha ou pelo código de recuperação, sem perder lista/licença.
  Confirmar a assinatura de produção compatível e versionCode antes de
  qualquer lançamento. Nunca trocar chaves nem reatribuir clientes
  automaticamente. Guardar a keystore somente no ambiente autorizado.
- [ ] Teste interno, fechado e aprovação. Para **contas pessoais abertas
  após 13/11/2023**, normalmente é exigido teste fechado com pelo menos
  12 participantes inscritos continuamente por 14 dias antes de pedir
  acesso à produção; verificar a elegibilidade real da conta no Console.
- [ ] Só enviar para análise/publicação após autorização do proprietário.

Fontes oficiais:
[Target API](https://support.google.com/googleplay/android-developer/answer/11926878),
[Qualidade Android TV](https://developer.android.com/develop/adaptive-apps/quality-guidelines/tv-app-quality),
[16 KB](https://developer.android.com/guide/practices/page-sizes),
[Play App Signing](https://support.google.com/googleplay/android-developer/answer/9842756),
[ANDROID_ID](https://developer.android.com/reference/android/provider/Settings.Secure#ANDROID_ID),
[Teste fechado](https://support.google.com/googleplay/android-developer/answer/14151465),
[Data safety](https://support.google.com/googleplay/android-developer/answer/10787469),
[Dados do usuário](https://support.google.com/googleplay/android-developer/answer/10144311),
[Exclusão de conta](https://support.google.com/googleplay/android-developer/answer/13327111),
[Propriedade intelectual](https://support.google.com/googleplay/android-developer/answer/9888072).

### Amazon Appstore (Fire TV com Fire OS)

- [ ] Conta Amazon Developer do proprietário. APK release assinado com a
  assinatura autorizada; conferir versionCode e identidade/MAC após
  instalação ou atualização. Selecionar os modelos Fire OS homologados.
- [ ] Ficha, dados/privacidade, classificação, material de revisão
  licenciado e teste de certificação multimídia. Testar os aparelhos
  reais, sobretudo AFTM antigo e Fire OS moderno, antes de afirmar suporte.
- [ ] Para Vega OS: preparar VPKG separado e selecionar track adequada;
  não enviar um APK como se fosse compatível com Vega.
- [ ] Só submeter após autorização do proprietário.

Fontes oficiais:
[Fluxo de submissão](https://developer.amazon.com/docs/app-submission/submitting-apps-to-amazon-appstore),
[Testes Amazon](https://developer.amazon.com/docs/app-submission/test-criteria),
[Privacidade e conformidade](https://developer.amazon.com/docs/app-submission/add-policy-and-compliance-details),
[Propriedade intelectual](https://developer.amazon.com/docs/policy-center/intellectual-property),
[Vega: submissão](https://developer.amazon.com/docs/vega/2.0/app-submission).

### Roku Streaming Store

Roku tem projeto nativo próprio (SceneGraph/BrightScript), reprodução e
empacotamento próprios. Não reutiliza APK, AAB, WebView/Capacitor,
Gradle nem chaves Android. Verificar o pacote Roku separadamente.

- [ ] Testar interface 10-foot, teclas e retorno, estados de loading, rede,
  formatos compatíveis com Video node, autenticação/autorização, retomada
  e limites de desempenho. Usar beta em dispositivo real.
- [ ] Empacotar no Roku Developer Mode, assinar com chave Roku independente,
  preencher metadados de loja, fornecer dados de revisão, direitos,
  política de privacidade, classificar conteúdo, e implementar integração
  adicional exigida pela certificação (incluindo deep linking quando
  aplicável).
- [ ] Rodar Static Analysis e App Behavior Analysis, revisar todos os
  critérios e somente publicar com autorização do proprietário.

Fontes oficiais:
[App Publishing](https://developer.roku.com/dev/docs/channel-publishing-guide),
[Certification criteria](https://developer.roku.com/dev/docs/certification),
[App Behavior Analysis](https://developer.roku.com/dev/docs/channel-behavior-analysis-tool).

## Funcionalidades H2 (frente MainActivity, mobile + TV)

Adaptadas da referência enviada por Kauan, com identidade roxa
WhoVision e as regras fixas (Home só Top 10 Filmes + Top 10 Séries +
Continuar real, sem canais ao vivo na Home, nada fictício):

- **Navegação (decisão, Frente A)**: os 5 destinos da referência na
  mesma ordem (Início/Ao vivo/Filmes/Séries/Futebol) **mais Minha
  lista como aba real** entre Séries e Futebol — 6 destinos, **todos
  sempre visíveis, sem faixa rolável** escondendo destino fora da
  tela. No mobile é uma barra inferior fixa de 6 colunas iguais
  (ícone sobre rótulo, só o ativo com pill roxo); "Minha lista"
  quebra em duas linhas ("Minha"/"lista", altura de rótulo fixa)
  em vez de cortar em 320–390dp. Na TV os 6 ficam no topo com
  cadeia D-pad esquerda/direita explícita. Minha lista não fica
  escondida no avatar/configurações (também há atalho nas
  Configurações). Geometria testada em `NativeParity`
  (`navAllVisible`/`navLabelFits`/`headerFits`).
- **Header**: logo limpa à esquerda (sem subtítulo, tamanho pela
  geometria para não elipsizar em 320dp); relógio + data atualizando
  a cada 15s (TV numa linha, mobile empilhado); busca global,
  configurações (⚙) e avatar do perfil (inicial) à direita, ícones
  sem caixa. O relógio/data também aparece no título do
  catálogo/Ao Vivo/Minha lista.
- **Home**: hero full-bleed de ponta a ponta (sem card/raio, sangra
  até as bordas e funde no fundo embaixo) com backdrop real inteiro
  (sem crop, sem letterbox preto — degradê roxo da marca atrás),
  badge `TOP N · Filme/Série` com o rank real (sem "da semana": o
  ranking do backend é editorial/recência, não contagem semanal) e
  dots na linha do topo, título grande, metadados reais
  (ano/gênero/duração/nota/categoria), Assistir em destaque,
  Detalhes e coração de favorito (Minha lista). Carrossel automático
  (6s, pausa após toque/foco) entre Top 1 Filme, Top 1 Série,
  `hero_candidates` e o restante dos Top 10, com dots
  tocáveis/focáveis no D-pad e foco preservado ao trocar de
  destaque/favoritar. Depois Continuar assistindo (cards paisagem
  16:9, título, `T:E` quando o registro traz temporada/episódio,
  "Faltam X min" e barra de progresso sobre a base da arte; toque
  retoma), Top 10 Filmes e Top 10 Séries numerados (número só
  vazado em coluna própria, capa uniforme inclusive no nº 10, peek
  do próximo card sinalizando a rolagem sem sobreposição).
- **Minha lista**: aba real com Favoritos + Continuar assistindo do
  perfil ativo (mesma coleção na nuvem dos atalhos de Configurações),
  capas reais (enriquecimento de metadados limitado, nunca inventado),
  progresso e botão Remover em cada card (favorito sai da nuvem;
  continuar é marcado como concluído na nuvem).
- **Organizar**: Filmes/Séries Padrão (A–Z)/Z–A/Recentes; Ao vivo
  Xtream Padrão/A–Z/Z–A (A–Z/Z–A dentro da categoria selecionada —
  escolhendo de "Todos", o app pede a categoria antes); Ao vivo M3U só
  Padrão (ordem da lista). Valores verificados no servidor:
  `catalog/vod-browse` aceita `az/za/recent` (não há ordem "provider"
  ali, por isso Padrão = A–Z, rotulado assim); `xtream/page` aceita
  `provider/az/za` e rejeita `recent` no Ao vivo; `catalog/page` (M3U)
  não tem parâmetro de ordem. A ordem entra na chave de cache em
  memória e a página em disco só guarda a ordem padrão.
- **EPG**: programação agrupada por dia (Hoje, Amanhã e próximos dias
  com data real), pedindo `days=7` + fuso do aparelho. Limite do
  backend: `days` é limitado a 1..7 dias corridos (hoje + até 6) e
  `days[]` só traz dias com programas reais — a UI mostra só esses,
  sem inventar dias vazios. EPG continua 100% da lista.
- **Detalhes**: Relacionados reais de `related_category`/
  `related_year` do payload de metadados (dedup entre as duas
  prateleiras e contra o próprio título; sem payload, sem seção).
  Trailer só aparece se um campo real de trailer https existir no
  payload — hoje o backend não envia esse campo, então não há botão.

Limites do backend nesta frente (cliente apenas, sem tocar servidor):
sem ordem "provider" em Filmes/Séries, sem `recent` no Ao vivo, sem
ordenação no Ao vivo M3U, EPG máximo de 7 dias corridos, sem campo de
trailer e favoritos/continuar sem capa no registro (capa vem de
metadados reais, limitada a 24 buscas por abertura da Minha lista).


## Assinatura exclusiva da prévia 5 (2.0.19)

O pacote `online.whovision.tv.nativepreview5` é independente da prévia 4.
Seu certificado público SHA-256 está fixado no verificador
`ci/verify_preview_release.py`. A chave PKCS#12 é cifrada e guardada
no ambiente GitHub `whovision-preview5-signing`, limitado à branch
`feat/native-preview5-isolated-219` com revisão manual do proprietário.
Os segredos são `WV_PREVIEW5_KEYSTORE_B64`, `WV_PREVIEW5_STORE_PASSWORD`
e `WV_PREVIEW5_KEY_PASSWORD`; nunca registrar valores em Git ou logs.
Há cópia cifrada independente sob custódia do proprietário. A senha fica
separada no ambiente protegido. O CI comum continua usando assinatura
local descartável e não usa esses segredos. Não publicar artefatos
permanentemente assinados em Actions públicos; verificar o conteúdo contra
o APK exato testado, os esquemas v1/v2/v3 e a identidade do pacote antes de
qualquer entrega autorizada. Não alterar a assinatura nem o canal OTA da
prévia 4. A nova chave pode gerar um MAC diferente em aparelhos modernos;
novo vínculo deve usar o fluxo autorizado de recuperação/login.
