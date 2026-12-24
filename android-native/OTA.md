# OTA do cliente Android nativo — contrato e limites

O cliente nativo verifica, baixa e pede a instalação da atualização
dentro do próprio aplicativo. Nenhum download externo é necessário
depois que uma versão com este cliente estiver instalada.

## Estado auditado (2026-12-24)

- Fonte nativa mais nova nos clones locais: `feat/cache-abertura-instantanea`
  (v20, pacote debug `online.whovision.tv.nativepreview2`). Não tinha
  OTA: sem `REQUEST_INSTALL_PACKAGES`, sem FileProvider, sem
  PackageInstaller, sem chamada a `/api/android/version`.
- APK `WhoVision-Nativo-Paridade-Web-2.0.6_11_bsy6.apk` (metadados do
  manifest, sem decompilar): pacote
  `online.whovision.tv.nativepreview3`, versionCode 19, versionName
  `2.0.6-web-parity-preview-debug`, minSdk 22/target 36, debuggable,
  permissões só `INTERNET` e `ACCESS_NETWORK_STATE`, certificado
  Android Debug gerado em 2026-12-24 (SHA-256 do certificado
  `cbb4f7f0ae01913896a3f64588d952f64c35b66403d9d3778d54e96f8a1d4cde`),
  SHA-256 do arquivo
  `75e8a734b62d8bdb6520dd00bdf589b71733c552d764125d9767ff3ffb8c9673`.
- Consequência: esse APK instalado **não** se atualiza sozinho e não
  pode ser atualizado por cima por outro pacote/assinatura. A próxima
  instalação manual precisa ser (a) mesmo pacote
  `online.whovision.tv.nativepreview3`, mesma chave de assinatura e
  versionCode > 19, já com o cliente OTA — daí em diante o OTA assume;
  ou (b) migração consciente para o pacote estável
  `online.whovision.tv` com chave estável, que instala ao lado (não
  por cima) e exige novo vínculo se o MAC derivado mudar com a chave.
  Debug/preview3 não deve virar canal de produção.

## Comportamento do cliente

- Verifica ao abrir/retomar (throttle de 15 min), em segundo plano a
  cada 6 h enquanto o app está aberto, e manualmente em
  Configurações → Atualização do aplicativo. Com o app fechado não há
  verificação (sem WorkManager/serviço/permissão nova nesta frente).
- Canal padrão segue o pacote: `*.nativepreview*` → `preview`, demais
  → `stable`. Configurações permite trocar o canal, mas oferta de
  outro pacote é recusada antes do download.
- Em rede não tarifada baixa em segundo plano; em rede tarifada pede
  antes. Download interno (`files/ota/*.apk.part`, retomável por
  `Range`), com progresso e cancelamento; nada vai para Downloads.
- Antes de instalar confere: SHA-256 do arquivo igual ao anunciado,
  pacote igual ao instalado, versionCode igual ao anunciado e maior
  que o instalado, e certificado(s) do APK iguais aos do app atual
  (e ao `signatureSha256` anunciado, quando presente).
- Instalação pelo `PackageInstaller` com confirmação do Android
  (`STATUS_PENDING_USER_ACTION`); FileProvider restrito a `files/ota/`
  é só reserva para firmwares que recusam a sessão. Android 8+ pede a
  permissão "instalar apps desta fonte" e retoma ao voltar.
- Falha, cancelamento, pacote inválido ou falta de espaço mantêm o
  aplicativo atual, sem desinstalar, sem downgrade e sem apagar
  dados/MAC/lista. Arquivo inválido é descartado; arquivo verificado
  fica para nova tentativa. Prompt automático tem snooze de 24 h por
  versão, exceto `mandatory`.

## Contrato esperado do servidor (Frente A)

`GET /api/android/version?versionCode=<instalado>&channel=stable|preview&packageName=<pacote>`

```json
{
  "available": true,
  "updateAvailable": true,
  "latestVersionCode": 22,
  "latestVersionName": "2.0.9",
  "apkUrl": "https://…/WhoVision.apk",
  "sha256": "<64 hex, obrigatório>",
  "notes": "…",
  "mandatory": false,
  "channel": "preview",
  "packageName": "online.whovision.tv.nativepreview2",
  "sizeBytes": 1234567,
  "signatureSha256": "<64 hex do certificado de assinatura>"
}
```

Compatibilidade: a resposta legada atual (sem `channel`/`packageName`)
só é aceita para canal estável no pacote estável. Prévia sem esses
campos não recebe oferta — publicar o canal prévia no servidor é
pré-requisito para a prévia se atualizar sozinha. Sem `sha256` válido
o cliente não baixa, mesmo que o servidor ofereça.

Publicação de cada release continua exigindo: mesmo pacote do canal,
mesma chave de assinatura do canal, versionCode crescente e manifesto
atualizado só depois do APK estar acessível por HTTPS.
