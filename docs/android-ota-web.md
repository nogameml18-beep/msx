# Atualizações Android no /tv

O endpoint público `GET /api/android/version?versionCode=<instalado>` compara o código inteiro do APK. A interface de Configurações só mostra o instalador se a ponte de um APK direto habilitar `selfUpdateEnabled` e delegar a interface ao servidor (`serverUpdateUi`). Navegadores, MSX HTML/JSON e builds Google Play permanecem sem esse botão do servidor.

## Prioridade e operação

1. Quando os três campos obrigatórios abaixo estiverem válidos, use o override da Railway para seleção manual/rollback. Se algum override for informado incorretamente, a atualização fica indisponível em vez de instalar outra versão.
   - `ANDROID_LATEST_VERSION_CODE`, `ANDROID_LATEST_VERSION_NAME`, `ANDROID_LATEST_APK_URL`.
   - `ANDROID_LATEST_SHA256` é opcional para o override; prefira preencher com o SHA-256 de 64 caracteres.
   - O texto continua configurável por `ANDROID_LATEST_CHANGELOG` e o indicador de atualização obrigatória legado por `ANDROID_UPDATE_MANDATORY`.
2. Sem override, use o [manifesto público de Releases](https://github.com/nogameml18-beep/msx/releases/latest/download/latest-android.json). `ANDROID_OTA_MANIFEST_URL` permite fixar o caminho desse manifesto em uma tag de release do mesmo repositório, não consultar uma origem arbitrária. O manifesto precisa apontar para o APK imutável da sua própria tag e trazer o checksum.
3. Cache de cinco minutos por processo após sucesso. Uma falha transitória (timeout, indisponibilidade ou manifesto inválido) é guardada por 30 segundos e vira aviso com opção de nova tentativa. Não há retomada de uma versão potencialmente retirada com base em cache vencido.

## Primeira atualização de 1.1.0

O instalador embutido no APK 1.1.0 exige uma resposta HTTPS direta **200**, sem redirecionamento. GitHub Releases usa redirecionamentos. A primeira passagem para 1.1.1 pode ser feita manualmente, instalando **por cima**, sem desinstalar, com o mesmo pacote e certificado permanente. Alternativamente, uma URL HTTPS manual que já entregue o APK com HTTP 200 continua funcionando para o instalador legado. A consulta antiga sem `versionCode` mantém seus cinco campos e usa somente o override manual para não oferecer um download automático que o instalador antigo não consegue seguir. A partir da ponte nova, a consulta com a versão usa o manifesto e o instalador segue os redirecionamentos autorizados e valida o APK.

## Homologação

No Android Mobile, Android TV ou Fire Stick com build direto e ponte nova: Configurações → Atualização do aplicativo → Buscar atualizações. Com versão nova, confirme versão e notas, escolha Baixar e instalar atualização, autorize a fonte no Android se necessário e volte. Confirme o instalador do sistema; não desinstale o app. Confira a versão instalada e o mesmo MAC após reabrir. Repita a chave D-Pad, a negação de permissão, o cancelamento e o estado sem versão mais nova. Sem deploy ou publicação como parte dos testes web.
