# WhoVision Native - Amazon Fire TV com Vega OS

**Estado (23/12/2026): preparação técnica, não compilado.** Esta pasta
contém somente o procedimento de provisionamento e homologação. Não há
projeto gerado pelo SDK, VPKG, player falsificado, teste de reprodução ou
publicação. O candidato Android/Fire OS está em `android-native`;
não o reempacote como Vega. Nenhuma alteração no portal/MSX ou no servidor
de produção foi realizada por esta preparação.

## Identificar o dispositivo

| Exemplo de dispositivo | Identificador | Sistema | Pacote |
|---|---|---|---|
| Fire TV Stick 4K Select (2025) | AFTCA002 | Vega OS | VPKG |
| Fire TV Stick HD (2026) | AFTCL001 | Vega OS | VPKG |
| Fire TV Stick 4K 3ª geração (2026) | AFTCR001 | Vega OS | VPKG |
| Fire TV Stick 4K Plus (2025) | AFTMA08C15 | Fire OS 8 | APK |
| Fire TV Stick 4K (2018) | AFTMM | Fire OS 6 | APK |
| Fire TV Stick 1ª geração (2014) | AFTM | Fire OS 5 / API 22 | APK |

O AFTM antigo suporta até 1080p30 segundo a especificação de hardware;
não é dispositivo Vega nem alvo 4K. A tabela é exemplificativa, não uma
declaração de homologação. Conferir o modelo e a versão de OS na
[matriz Amazon](https://developer.amazon.com/docs/device-specs/identify-fire-tv-devices)
e na [ficha do 4K Select](https://developer.amazon.com/docs/device-specs/device-specifications-fire-tv-streaming-media-player?v=ftvstick4kselect)
antes de escolher a arquitetura e a versão mínima.

## Provisionamento reproduzível

O ambiente desta prévia não tem o VDT oficial nem um host de compilação
Vega homologado. O instalador não foi executado e não há VPKG verificado.
As instruções oficiais de instalação estão em
[Instalar VDT](https://developer.amazon.com/docs/vega/2.0/install-vega-sdk).

Preparar um Ubuntu 22.04 ou 24.04 x86_64 suportado, com Node >=22.14,
npm e utilitários de compilação exigidos pelo VDT. Reservar espaço
suficiente para SDK, npm e cópias de trabalho (recomendação: 40 GB livres,
não uma exigência adicional da Amazon). O VDT completo exige pelo menos
20 GB. Usar a instalação oficial e respeitar a política de download,
licenciamento e telemetria.

### CI sem simulador

A [documentação de CI Vega 2.0](https://developer.amazon.com/docs/vega/2.0/continuous-integration)
confirma que máquinas virtuais e contêineres Ubuntu x86_64 são suportados
como hosts de build. Permite instalação automatizada e sem VVD. O exemplo
oficial não exige credenciais de uma conta Amazon para instalar o SDK;
não é prova de que acesso/download de todas as dependências funcione na
nossa rede. Não adivinhar token de registry privado, não gravar credenciais
em npmrc, não fazer login ou publicar pelo CI. Uma falha de acesso requer
provisionamento autorizado.

Um runner padrão do GitHub só promete 14 GB de SSD
([GitHub Actions](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)).
A opção sem VVD reduz o consumo, mas a capacidade real nesse runner ainda
não foi verificada. Usar um runner Ubuntu x86_64 isolado com espaço medido
suficiente, ou um runner maior previamente autorizado. Não habilitar
serviços pagos automaticamente. Não associar o runner a segredos de
produção; executar somente código revisado, com permissões mínimas.

Em uma máquina autorizada, verificar:

```sh
cat /etc/os-release
uname -m
df -h "$HOME" "$PWD"
node --version
npm --version
export NONINTERACTIVE=true
export SKIP_VVD_INSTALL=true
# Exemplo de versão fixada na documentação oficial de CI, não versão
# instalada neste ambiente. Confirmar sua disponibilidade e requisitos.
export VEGA_SDK_VERSION=2.0.10945
```

Executar a etapa de instalação indicada na seção "Basic installation"
da documentação oficial de CI, após validar procedência e autorizar o
download. Usar o instalador oficial, não uma cópia de terceiros. Em seguida:

```sh
source "$HOME/vega/env"
vega --version
vega sdk ls
vega project list-templates
```

Exigir instalação bem-sucedida e SDK ativo exatamente igual à versão
fixada. O processo CI pode precisar exportar o PATH e carregar o ambiente
novamente a cada etapa. Arquivar os logs sanitizados, não o SDK inteiro.
Caso o host tenha simulador, não definir SKIP_VVD_INSTALL=true para
a instalação do VVD; não usar simulador como prova de suporte físico.

### Gerar e compilar o projeto genuíno

O SDK Vega 2.0 inclui o template RN 0.83 `helloWorld`.
Em uma árvore de trabalho separada que contenha este README:

```sh
cd vega-native
vega project generate --template helloWorld --name WhoVisionVegaPreview \
  --packageId online.whovision.vega.preview --outputDir app
cd app
vega project update-manifest --os-min 2.0 --os-version 2.0
vega project install --fix
npm install
vega project doctor
npm run build:app
find build -type f -name '*.vpkg' -print
```

O identificador preview é uma proposta independente do pacote Android.
O template deve ser criado pelo VDT, não reproduzido manualmente como se
estivesse compilado. Confirmar os dispositivos que a versão 2.0 cobre;
não alterar a versão mínima arbitrariamente para forçar a instalação.
Fixar o SDK e o lockfile gerado após validar o template; nas compilações
seguintes, usar instalação de dependências reproduzível.

O pacote ARMv7 encontra-se em `build/armv7-release/` na estrutura descrita
pela Amazon. O artefato x86_64 é para o VVD, não para o Fire TV ARMv7.
Conferir o manifest e a arquitetura real. Um Hello World compilado
comprovaria apenas o toolchain, **não** a implementação WhoVision.
Nenhum pacote produzido deve ser enviado à loja automaticamente.

Referência: [Gerar template e build](https://developer.amazon.com/docs/vega/2.0/build-an-app),
[CLI Vega](https://developer.amazon.com/docs/vega/2.0/cli-tools).

## Desenvolvimento nativo depois do primeiro build aprovado

1. Usar a interface React Native Vega (não WebView). Implementar foco
   D-pad com estado visível, rolagem virtualizada, restauração de foco e
   navegação Voltar. Home com hero, Top 10 numerado, capas 2:3 e grades de
   filmes/séries. Usar lista de categorias, paginação e pesquisa reais.
   Não descarregar todo o catálogo ou imagens de uma vez no dispositivo.
2. Antes de expor dados, validar identidade própria do aparelho, vínculo
   e autorização no backend de homologação. Não copiar o MAC de um
   Android ou hardcode de um aparelho. A rota de sessão atualmente usada
   por Android é `POST /api/android/device/session`; é específico do
   Android e não há prova de contrato de inscrição Vega suportado.
   Projetar/validar a inscrição Vega separadamente, sem fingir que o
   aparelho é Android, preservar sessões, revisão e isolamento entre
   clientes. Usar identificador local derivado estável e criptografia
   nativa com armazenamento privado da plataforma; não usar AsyncStorage
   para tokens ou senhas em texto claro.
3. Reutilizar os contratos autorizados descritos em
   `android-native/app/src/main/java/online/whovision/tv/nativeapp/NativeApi.java`
   após confirmar paridade do backend atual em homologação: status e
   revisão; catalog/home; catalog/vod-browse; catalog/page ou xtream/page;
   catalog/episodes ou xtream/episodes (resolver item token); catalog/epg
   ou xtream/epg; profile-cloud e presença; grants catalog/play ou
   xtream/play. Testar M3U e Xtream, categorias opacas, mudanças de
   revisão, filtros parentais e revogação. Não salvar links de mídia,
   senhas, bearer tokens ou tickets em logs.
4. Usar player W3C Media do SDK, que executa sobre mídia nativa Vega.
   Usar URL HTTPS autorizada pelo backend, reproduzir diretamente quando
   suportado, HLS/DASH pelo caminho adaptativo documentado, e MP4 pelo
   modo progressivo. Não enviar token WhoVision ao CDN ou origem da mídia.
   Para mídia TS ou formatos que não decodificam, validar suporte real
   antes de habilitar; não devolver sucesso quando reprodução falha.
   Não inventar rota de relay ou transcodificação no servidor.
5. Medir busca, cache de capas por escopo, memória e navegação. A prévia
   deve excluir conteúdo restrito até o controle parental estar
   implementado e testado. Manter todos os ambientes de teste sem
   credenciais ou conteúdo privado de clientes.

Referências primárias:
- [Foco TV](https://developer.amazon.com/docs/vega/2.0/focus-management)
- [Media Player](https://developer.amazon.com/docs/vega/2.0/media-player)
- [Requisitos de mídia](https://developer.amazon.com/docs/vega/latest/media-player-requirements)
- [Keystore](https://developer.amazon.com/docs/vega-native-api/2.0/interfaces.IKeystoreModule.com_amazon_kepler_keystore)
- [Vega Crypto](https://developer.amazon.com/docs/vega-api/2.0/README.amazon-devices_keplercrypto)
- Exemplos oficiais Amazon: [vídeo](https://github.com/AmazonAppDev/vega-video-sample),
  [interfaces TV](https://github.com/AmazonAppDev/vega-tv-interfaces-sample),
  [EPG](https://github.com/AmazonAppDev/vega-epg-sample),
  [rolagem](https://github.com/AmazonAppDev/vega-scrolling-sample).
  Conferir versões/licenças de cada projeto; não reutilizar dados, marcas
  ou mídia de exemplo como catálogo WhoVision.

## Critérios para candidato instalável e submissão

- [ ] SDK instalado e template reproduzível, versão fixa, diagnóstico
  `vega project doctor` aprovado.
- [ ] Código WhoVision real, tests de contrato com fixtures autorizados;
  build de release ARMv7 sem erros, VPKG verificável e hash.
- [ ] VVD executando as telas e navegação, sem afirmar homologação
  de hardware ou segurança por teste apenas emulador.
- [ ] Fire TV Vega físico com Developer Mode habilitado por conta de
  desenvolvedor autorizada. Verificar caminho de instalação/execução
  nas instruções [Developer Mode](https://developer.amazon.com/docs/vega/2.0/developer-mode)
  e [Run your app](https://developer.amazon.com/docs/vega/latest/run-apps).
  O modo de desenvolvimento é distinto da submissão à Appstore.
- [ ] Testes físicos de ativação, identidade, token/key store (Vega
  Crypto tem limitações no VVD), perda de rede, retorno da suspensão,
  login, D-pad, HLS, MP4, EPG, retomada, perfis, áudio e codecs realmente
  suportados. Testar memória, cold/warm startup e 720p/1080p/4K somente
  nos modelos que suportarem a resolução.
- [ ] Confirmar direitos de conteúdo, política de privacidade,
  certificação multimídia e condições da loja. Submissão somente
  após autorização do proprietário: [App submission](https://developer.amazon.com/docs/vega/2.0/app-submission).

**Próxima evidência exigida:** primeira execução bem-sucedida do VDT em
host autorizado e geração do projeto real. Até lá, não existe build
Vega WhoVision homologado, e o APK Fire OS não substitui o VPKG.
