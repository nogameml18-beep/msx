# Atualização privada do WhoVision Native (prévia 5)

Esta integração é separada da OTA pública (Android TV/Web estável) e da prévia 4. Está **desabilitada por padrão**. O aplicativo continua abrindo quando não há atualização ou o serviço está indisponível; a instalação é opcional e depende do diálogo/instalador Android.

## Preparação autorizada de uma versão

A configuração só deve ser realizada após aprovação do responsável pelo lançamento e testes de instalação sobre a versão anterior. Não publique o APK na área de Releases pública do GitHub, em uma pasta web, em um link público do Drive ou em uma origem de mídia. Não copie credenciais de listas para esta configuração.

1. Obtenha o APK final do CI privado, assinado com a chave original da prévia 5 (não a chave de depuração nem a chave da prévia 4). Confirme `applicationId=online.whovision.tv.nativepreview5`, `versionCode` crescente e a assinatura usando `apkanalyzer manifest application-id`, `apkanalyzer manifest version-code` e `apksigner verify --print-certs`. Compare o certificado SHA-256 com o certificado já instalado. Verifique a assinatura e o pacote antes de aprovar a publicação.
2. Calcule SHA-256 e tamanho da **mesma cópia assinada** (`sha256sum`, `stat -c %s`). O servidor ancora a identidade do arquivo nesse hash e tamanho, e o aplicativo verifica novamente a assinatura de instalação. A impressão digital declarada na requisição não é uma atestação do Android; a autenticação e a lista de aparelhos são a autorização. O código/certificado são pins do lançamento aprovado, não selecionados por um solicitante remoto.
3. Coloque o arquivo em um diretório privado no volume montado do serviço, por exemplo `/data/private-preview5`, não exposto por nenhum roteamento de arquivos e com permissões de leitura restritas ao serviço. O nome obrigatório é `preview5-<versionCode>-<sha256-em-minúsculas>.apk`. Copie para um nome temporário dentro do diretório, confira tamanho/hash, finalize com renomeação atômica para o nome obrigatório e não altere esse arquivo em uso. Não use links simbólicos. O limite é 256 MiB. Este passo é operacional e separado: este PR não fornece um uploader nem movimenta APK real.
4. Configure as variáveis privadas abaixo no serviço autorizado. Use o código público interno de cada registro de cliente de teste (dez caracteres hexadecimais maiúsculos), ou `sub:<id de 16 caracteres hexadecimais minúsculos>` para um subaparelho explicitamente escolhido. O código do principal **não** autoriza seus subs automaticamente. Não use MAC, token, senha, wildcard ou URL nesta lista. Nenhum aparelho é autorizado quando a lista estiver vazia/inválida. O servidor exige também sessão válida, plataforma Android já reportada, licença ativa, não arquivado, não bloqueado e situação financeira permitida.

| Variável | Valor |
|---|---|
| `WV_PREVIEW5_OTA_ROOT` | /data/private-preview5 (padrão) |
| `WV_PREVIEW5_OTA_VERSION_CODE` | versionCode inteiro verificado |
| `WV_PREVIEW5_OTA_VERSION_NAME` | versão instalada pelo APK, sem caracteres de controle |
| `WV_PREVIEW5_OTA_SHA256` | 64 caracteres hexadecimais do APK final |
| `WV_PREVIEW5_OTA_SIGNER_SHA256` | 64 caracteres hexadecimais do certificado verificado |
| `WV_PREVIEW5_OTA_SIZE_BYTES` | tamanho exato em bytes, máximo 268435456 |
| `WV_PREVIEW5_OTA_CHANGELOG` | texto permitido, opcional |
| `WV_PREVIEW5_OTA_DEVICE_CODES` | lista explícita separada por vírgulas |
| `WV_PREVIEW5_OTA_ENABLED` | 1 somente quando aprovado |

Não se configure essas variáveis nem mova um artefato real apenas por abrir este PR. A entrega exige acesso autorizado ao volume e uma versão assinada previamente validada. Não há fallback para URL externa, proxy de armazenamento público ou redirecionamento.

## Contrato do aplicativo

- `POST /api/device/android/native-preview5/version`: JSON de tamanho limitado com `token`, `packageName`, `installedVersionCode`, `signerSha256`. Não há token em URL ou retorno. Somente o app autorizado recebe oferta de versão maior com pacote/canal/certificado fixos; nunca há atualização obrigatória.
- `GET /api/device/android/native-preview5/download`: URL HTTPS fixa, `Authorization: Bearer <token>`, `X-WV-Package`, `X-WV-Installed-Version-Code`, `X-WV-Release-SHA256`, `X-WV-Signer-SHA256`. Não há redirecionamentos, query strings ou Range. A resposta 200 contém exatamente o tamanho configurado; o cliente deve verificar tamanho, SHA-256, pacote, versão e certificado antes de abrir o instalador. Transferências truncadas devem ser descartadas.

O servidor abre somente arquivo regular, sem seguir links simbólicos em nenhum componente do diretório, valida hash/tamanho antes de enviar oferta, usa cache de um inode verificado, limita a dois downloads simultâneos, limita tentativas por aparelho e globalmente, lê blocos de 128 KiB, impõe prazo total de até 10 minutos e revalida sessão/pins durante o stream. Nenhum APK ou token é armazenado na resposta de outro canal. A desativação interrompe novas ofertas e downloads. Revoque a sessão ou retire aparelho da lista conforme necessário; não há atualização automática sem confirmação no dispositivo.

## Validação e reversão

Teste primeiro um aparelho explicitamente autorizado e outro não autorizado; confirme erro em certificado/hash/versionCode alterados, bloqueio/revogação, tamanho, ausência de cache público e não interferência com preview4. Teste no Android Mobile, Android TV e Fire TV com o instalador real. Desative `WV_PREVIEW5_OTA_ENABLED` para interromper a oferta sem alterar a OTA pública. Remova o arquivo privado só após não haver downloads em curso. Nunca ofereça downgrade.
