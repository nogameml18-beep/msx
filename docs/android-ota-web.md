# Atualizações Android no /tv

O endpoint público `GET /api/android/version?versionCode=<instalado>` compara o código inteiro do APK. A interface de Configurações só mostra o instalador se a ponte de um APK direto habilitar `selfUpdateEnabled` e delegar a interface ao servidor (`serverUpdateUi`). Navegadores, MSX HTML/JSON e builds Google Play permanecem sem esse botão do servidor.

## Prioridade e operação

1. Quando os três campos obrigatórios abaixo estiverem válidos, use o override da Railway para seleção manual/rollback. Se algum override for informado incorretamente, a atualização fica indisponível em vez de instalar outra versão.
   - `ANDROID_LATEST_VERSION_CODE`, `ANDROID_LATEST_VERSION_NAME`, `ANDROID_LATEST_APK_URL`.
   - `ANDROID_LATEST_SHA256` é opcional para o override; prefira preencher com o SHA-256 de 64 caracteres.
   - O texto continua configurável por `ANDROID_LATEST_CHANGELOG` e o indicador de atualização obrigatória legado por `ANDROID_UPDATE_MANDATORY`.
2. Sem override, vale a publicação do painel (`android_ota_publications`, canais `stable`/`preview`) para o canal/pacote consultado.
3. Sem override nem publicação do painel no alvo estável padrão, use o [manifesto público de Releases](https://github.com/nogameml18-beep/msx/releases/latest/download/latest-android.json). `ANDROID_OTA_MANIFEST_URL` permite fixar o caminho desse manifesto em uma tag de release do mesmo repositório, não consultar uma origem arbitrária. O manifesto precisa apontar para o APK imutável da sua própria tag e trazer o checksum.
4. Cache de cinco minutos por processo após sucesso. Uma falha transitória (timeout, indisponibilidade ou manifesto inválido) é guardada por 30 segundos e vira aviso com opção de nova tentativa. Não há retomada de uma versão potencialmente retirada com base em cache vencido.

## Primeira atualização de 1.1.0

O instalador embutido no APK 1.1.0 exige uma resposta HTTPS direta **200**, sem redirecionamento. GitHub Releases usa redirecionamentos. A primeira passagem para 1.1.1 pode ser feita manualmente, instalando **por cima**, sem desinstalar, com o mesmo pacote e certificado permanente. Alternativamente, uma URL HTTPS manual que já entregue o APK com HTTP 200 continua funcionando para o instalador legado. A consulta antiga sem `versionCode` mantém seus cinco campos e usa o override manual ou a publicação estável elegível do painel (nunca o manifesto) para não oferecer um download automático que o instalador antigo não consegue seguir. A partir da ponte nova, a consulta com a versão usa o manifesto e o instalador segue os redirecionamentos autorizados e valida o APK.

## Homologação

No Android Mobile, Android TV ou Fire Stick com build direto e ponte nova: Configurações → Atualização do aplicativo → Buscar atualizações. Com versão nova, confirme versão e notas, escolha Baixar e instalar atualização, autorize a fonte no Android se necessário e volte. Confirme o instalador do sistema; não desinstale o app. Confira a versão instalada e o mesmo MAC após reabrir. Repita a chave D-Pad, a negação de permissão, o cancelamento e o estado sem versão mais nova. Sem deploy ou publicação como parte dos testes web.

## Publicações pelo painel (backend + aba Atualizações)

A aba **Atualizações** do painel (só administrador, `/admin?view=updates`)
publica/despublica/ajusta rollout/faz rollback por esta API e avisa
quando `envOverride` está vencendo o estável. Fluxo e limites:
`docs/ota-painel-admin.md`.

Tabelas `android_ota_publications` (histórico por canal/pacote) e
`android_ota_events` (publicar/despublicar/rollback/rollout, com ator).
Somente o administrador geral (sem delegação/revenda) acessa:

- `GET /api/admin/android-ota` → `{publications, active, events, envOverride}`.
  `envOverride=true` significa que o override manual do ambiente está
  vencendo a publicação estável: limpe-o para o painel voltar a mandar.
- `POST /api/admin/android-ota` com `action`:
  - `publish`: `channel` (`stable|preview`), `packageName`, `versionCode`
    (estritamente maior que todos os já publicados no canal/pacote),
    `versionName`, `apkUrl` (HTTPS, porta padrão, sem usuário/senha nem
    parâmetro de credencial), `sha256` obrigatório (64 hex),
    `signatureSha256`/`sizeBytes`/`notes`/`mandatory` opcionais,
    `rolloutPercent` (0–100, padrão 100) e `resellerGroupIds` (lista de
    ids de revenda; vazia = todas).
  - `unpublish`: `id` ou `channel`+`packageName` — retira a oferta
    (kill-switch, sem fallback para a anterior).
  - `rollback`: `id` da anterior ou `channel`+`packageName` (volta à
    anterior à ativa). A versão retirada não volta como fallback e o
    código dela não pode ser republicado.
  - `rollout`: `id` ou `channel`+`packageName`, com `rolloutPercent`
    e/ou `resellerGroupIds` — amplia/reduz sem nova publicação.
  - Resposta: `{publication, history}`. Erro de validação é `400` com a
    causa em `error`.

Consulta do aplicativo:
`GET /api/android/version?versionCode=<instalado>&channel=stable|preview&packageName=<pacote>`
(opcionais `deviceId`/`mac` para o rollout percentual determinístico e
`groupId`/`resellerGroupId`; sem identificador, rollout parcial não
oferta a versão nova e quem está fora continua elegível à anterior
substituída). A resposta traz `available`, `updateAvailable`,
`latestVersionCode`, `latestVersionName`, `apkUrl`, `sha256`, `notes`,
`mandatory`, `channel`, `packageName`, `sizeBytes`, `signatureSha256` e
`rolloutPercent`, além dos campos legados. Prévia e pacote não-padrão só
recebem publicação do próprio canal/pacote — nunca o APK estável nem o
manifesto. Canal `preview` exige pacote `online.whovision.tv.nativepreview*`;
`stable` recusa pacote de prévia.
