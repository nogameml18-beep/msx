# OTA no painel — aba Atualizações (contrato integrado)

A aba **Atualizações** do painel (`admin_v2_page.py`, rota
`/admin?view=updates`) é exclusiva do administrador e consome o
backend de publicações (`android_ota_publications.py`). Esconder a aba
da revenda é só experiência de uso — **a segurança é do servidor**:
toda rota abaixo exige sessão válida com papel `admin` sem delegação,
responde `401` sem sessão e `403` para revenda/delegação.

## Rotas

### `GET /api/admin/android-ota`

```json
{
  "publications": [{
    "id": 12, "channel": "stable", "packageName": "online.whovision.tv",
    "versionName": "2.1.0", "versionCode": 42,
    "apkUrl": "https://exemplo.com/WhoVision-2.1.0.apk",
    "sha256": "<64 hex>", "signatureSha256": "<64 hex ou vazio>",
    "sizeBytes": 5242880, "notes": "Notas da versão.",
    "mandatory": false, "rolloutPercent": 10, "resellerGroupIds": [],
    "status": "active", "actor": "admin@whovision.online",
    "createdAt": 1766540000, "updatedAt": 1766540000
  }],
  "active": ["<publicações com status active>"],
  "events": [{"publicationId": 12, "action": "publish",
              "actor": "admin@whovision.online",
              "detail": {"rolloutPercent": 10, "resellerGroupIds": []},
              "createdAt": 1766540000}],
  "envOverride": false
}
```

- `channel`: `stable` (estável) ou `preview` (prévia). No máximo uma
  publicação `active` por canal+pacote.
- `status`: `active` (oferecida agora), `superseded` (substituída por
  publicação mais nova), `unpublished` (despublicada — kill-switch, sem
  fallback) ou `rolled_back` (retirada por rollback).
- `envOverride: true` = override manual `ANDROID_LATEST_*` do ambiente
  vencendo a publicação estável; a aba mostra o aviso e publicar no
  estável só passa a valer depois de limpar o override no servidor.
  A prévia não é afetada.
- `events.action`: `publish`, `unpublish`, `rollout`, `rollback`,
  `rolled_back`, mais recente primeiro.

### `POST /api/admin/android-ota`

Corpo com `action`; resposta `{publication, history}` onde `history`
tem o mesmo formato do GET (inclusive `envOverride`). Erro de
validação: `400` com `{"error": "causa em pt-BR"}`.

- `publish`: `channel`, `packageName`, `versionName`, `versionCode`,
  `apkUrl`, `sha256`, `sizeBytes`, `notes`, `mandatory`,
  `signatureSha256` (opcional), `rolloutPercent`, `resellerGroupIds`.
  Cria já `active` e marca a anterior do canal+pacote `superseded`.
- `unpublish`: `id` (ou `channel`+`packageName`). O canal fica sem
  oferta até nova publicação/rollback; quem já instalou mantém.
- `rollback`: `id` da anterior (ou `channel`+`packageName` para a
  anterior à ativa). Só reativa versão **anterior** à ativa. **Não é
  downgrade**: aparelho com versão mais nova não volta (limite do
  Android); protege quem ainda não atualizou.
- `rollout`: `id` (ou `channel`+`packageName`) com `rolloutPercent`
  e/ou `resellerGroupIds`, sem republicar.

## Liberação (rollout)

O backend combina os dois critérios — **ambos precisam passar**:
`rolloutPercent` (0–100, balde determinístico por aparelho; aumentar
só inclui, nunca exclui) **e** `resellerGroupIds` (vazio = todas as
revendas). Na aba, publicar oferece modos exclusivos (todos /
percentual / revendas) que viram `100+[]`, `percent+[]` ou
`100+[ids]`; o editor "Ajustar liberação" expõe percentual (0 pausa a
oferta) + revendas, preservando combinações criadas pela API.
Quem fica fora da liberação da versão nova continua elegível à
anterior `superseded`; despublicar/rollback não tem fallback.
Sem identificador de aparelho, rollout parcial não oferta.

## Validação (servidor repete tudo; a aba só antecipa)

- `packageName`: pacote exato do APK. `preview` exige
  `online.whovision.tv.nativepreview*`; `stable` recusa pacote de
  prévia. Publicar com pacote errado = nenhum aparelho recebe.
- `versionName`: `^[A-Za-z0-9._-]{1,80}$`.
- `versionCode`: inteiro `1..2100000000`, **estritamente maior que
  todos os já publicados** no canal+pacote (mesmo despublicados ou
  retirados — esses códigos não podem ser republicados). Rollback é
  a única volta.
- `apkUrl`: HTTPS porta padrão, sem usuário/senha, sem credencial em
  parâmetro e sem fragmento.
- `sha256`: obrigatório, 64 hex. `signatureSha256`: opcional, 64 hex.
- `sizeBytes`: a aba exige o tamanho exato (1..512 MB); o backend
  aceita 0 (desconhecido) até 512 MB.
- `notes`: a aba exige 1..4000 caracteres.
- `resellerGroupIds`: ids de revenda existentes.

## Como chega ao aparelho

`GET /api/android/version?versionCode=…&channel=stable|preview&packageName=…`
(opcionais `deviceId`/`mac`, `groupId`/`resellerGroupId`). Precedência
no estável padrão: override do ambiente > publicação do painel >
manifesto automático. Prévia e pacotes não-padrão só recebem
publicação do próprio canal+pacote — nunca o APK estável.
Detalhes em `docs/android-ota-web.md`.

## Limites conhecidos

- Sem upload de APK pela aba: o arquivo precisa já estar hospedado em
  URL HTTPS pública (ex.: release do GitHub) antes de publicar.
- Sem idempotência por `request_id`: repetir a publicação falha pela
  regra do `versionCode` crescente, sem duplicar oferta.
- Rollback não faz downgrade de quem já atualizou.
- A aba não recompila nem assina APK; pacote/assinatura precisam ser
  os mesmos do aplicativo instalado para atualizar por cima.
