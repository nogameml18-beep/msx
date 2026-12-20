# WhoVision para Android TV (build de teste)

Aplicativo Capacitor isolado do Media Station X. ID `online.whovision.tv`,
nome **WhoVision**, Android 7 (API 24) ou superior, com Android System WebView
atualizado. O APK carrega a interface web na rede, não a copia para dentro do app.
O endereço base permanece `https://tv.whovision.online`; o caminho inicial é
`/tv`, porque a raiz do domínio exibe o painel administrativo. Uma página
local oferece nova tentativa se a conexão falhar.

O app tem launchers Leanback e normal. Os menus ficam em paisagem no modo
TV do Android e em retrato nos demais dispositivos. TV Boxes que se identificam
como celulares seguem a orientação de celular. No WebView compatível, a chamada
de tela cheia do /tv abre o ExoPlayer em paisagem. Voltar restaura o menu.
A prévia continua no WebView.

## Obter o APK

1. No GitHub, abra **Actions → Build WhoVision Android TV APK** e escolha a
   execução da branch `android-tv-apk-v1`. O workflow é executado ao enviar
   mudanças desta pasta ou de seu próprio YAML nessa branch.
2. Ao concluir, baixe **WhoVision-AndroidTV-debug** em **Artifacts** e extraia
   `WhoVision-AndroidTV-debug.apk`.
3. Instale só para teste em um aparelho ou emulador autorizado. Com ADB:
   `adb install -r WhoVision-AndroidTV-debug.apk`.

O build usa Node 22, JDK 21 e SDK Android 36. Localmente, a partir desta pasta:

```sh
npm ci
npm test
npm run sync
cd android
./gradlew --no-daemon :app:assembleDebug :app:assembleDebugAndroidTest
```

O APK de teste continua assinado pela chave de depuração do ambiente. Na branch
`android-tv-apk-v1`, pushes e execuções manuais com os quatro Secrets de
assinatura também produzem o artefato **WhoVision-AndroidTV-stable**, contendo
`WhoVision-AndroidTV.apk` (release), o checksum SHA-256 e a impressão digital
do certificado. Pull requests nunca recebem a chave privada. Sem os quatro
Secrets (todos ausentes), só o artefato debug é produzido. Configuração parcial
ou inválida falha em vez de publicar um APK com outra assinatura silenciosamente.
O workflow não publica em lojas nem faz deploy.

**Somente para testes iniciais.** Por solicitação, o APK debug permite HTTP e
conteúdo misto e habilita as ferramentas de depuração do WebView. Não distribua
essa configuração como release público. O Capacitor usa a flag de depuração do
APK, sem forçar depuração do WebView no release assinado. Revise a política de
conteúdo misto antes de publicar em lojas.

Homologação física: instalar em Android TV e em TV Box, conferir a abertura
em paisagem, setas/OK/Voltar, login/ativação, reprodução e retorno ao launcher.

## Configurar a assinatura estável

Se já existir um APK de distribuição instalado, use **a mesma chave privada e
cadeia de assinatura** desse APK. Criar uma nova chave é apropriado somente para
iniciar um canal novo. Em um computador confiável e fora do repositório:

```sh
umask 077
keytool -genkeypair -v -storetype PKCS12 -keystore whovision-release.p12 \
  -alias whovision-release -keyalg RSA -keysize 3072 -sigalg SHA256withRSA -validity 10000
base64 < whovision-release.p12 | tr -d '\r\n' > whovision-release.p12.b64
```

No GitHub, em Settings → Secrets and variables → Actions, configure
`ANDROID_KEYSTORE_BASE64` com o conteúdo do arquivo `.b64`,
`ANDROID_KEYSTORE_PASSWORD` com a senha do arquivo, `ANDROID_KEY_ALIAS` com
`whovision-release` e `ANDROID_KEY_PASSWORD` com a senha da chave (a mesma
senha do arquivo no exemplo PKCS12). Não envie chaves nem senhas por chat.
Guarde cópia offline protegida da chave e remova o arquivo Base64 local quando
terminar. Compare a impressão digital do certificado no primeiro APK estável com
a da chave e nos APKs seguintes. Use o artefato estável para atualizações,
nunca o debug. Para um build local release, configure essas mesmas variáveis
exceto `ANDROID_KEYSTORE_BASE64`, usando `ANDROID_KEYSTORE_PATH` para indicar
o arquivo da chave, e rode `./gradlew :app:assembleRelease` na pasta android.

Desde o Android 8, o `ANDROID_ID` é específico à combinação de chave de
assinatura, usuário e aparelho. O MAC derivado permanece entre limpezas,
atualizações e reinstalações **sob essa mesma combinação** (sujeito às exceções
do sistema, por exemplo quando o app já estava instalado antes de uma migração
para Android 8). Instalações de debug com outra chave não aceitam atualização
direta e podem produzir outro MAC após a troca. Planeje a migração/revínculo
autorizado antes da troca; não há como garantir preservação do MAC entre
assinaturas diferentes. No Google Play, verifique o certificado de assinatura
do app distribuído (não apenas o da chave de upload).

## Atualização no APK

O APK 1.1.0 (código 2) é a primeira base com verificação de versão. Instale a
base uma vez. Para as próximas versões, incremente versionCode e versionName em
android/app/build.gradle. Assine todos os APKs de distribuição com a mesma chave
privada, mantida fora do repositório. Os APKs debug de runners diferentes podem
ter chaves diferentes e não servem como canal estável de distribuição.

1. Hospede o APK assinado em uma URL HTTPS direta, pública, sem redirecionamento
   e com Content-Length para progresso intermediário. Limite de 256 MiB.
2. Configure na Railway ANDROID_LATEST_VERSION_CODE e ANDROID_LATEST_VERSION_NAME
   conforme o APK, ANDROID_LATEST_APK_URL, ANDROID_LATEST_CHANGELOG e
   ANDROID_UPDATE_MANDATORY=false. Confira GET /api/android/version. Remova a
   URL para suspender o anúncio. Só ative obrigatoriedade após homologar.
3. Teste a abertura e Configurações → Atualização do aplicativo em celular e TV.
   Confira o retorno da permissão, cancelamento, instalação e persistência do
   MAC e das listas. Android 8+ pode pedir autorização por aplicativo.
4. Para o pacote da loja use ./gradlew :app:bundleRelease -PENABLE_SELF_UPDATE=false
   na pasta android. Desativa a ponte de instalação e remove a permissão no release.

O WebView precisa de WEB_MESSAGE_LISTENER e DOCUMENT_START_SCRIPT. A interface
é injetada somente no documento principal de /tv do domínio WhoVision. O arquivo
de teste usa Playwright e Chromium, intercepta as requisições e simula a ponte.
Salve o HTML da rota /tv em tv.html e execute na pasta android-tv:

    python test/test_update_ui.py tv.html

CHROMIUM pode indicar o executável. O teste não instala um APK nem usa contas reais.


## Identificador estável e recuperação

A ponte síncrona `WhoVisionNative.getDeviceMac()` entrega ao documento principal
de `https://tv.whovision.online/tv` um identificador pseudônimo, derivado somente
no Android. Não é endereço físico de rede nem senha. O valor bruto de
`ANDROID_ID` não passa para JavaScript. WebViews sem suporte a script de início
do documento mantêm o fluxo web existente; a interface MSX não usa a ponte.

O identificador permanece após limpar dados com a mesma chave de assinatura e o
mesmo usuário Android. Alterar assinatura, usuário ou restaurar os padrões de
fábrica pode alterá-lo. APKs de debug assinados por runners diferentes não
servem para provar persistência entre reinstalações.

No aplicativo vinculado, abra Configurações → Código de recuperação Android e
guarde o código fora do APK antes de limpar os dados. Após a limpeza, abra
Recuperar acesso no mesmo Android e informe o código de uso único. A sessão
existente e a lista são recuperadas pelo servidor autorizado, nunca apenas pelo
identificador. O código não restaura favoritos e preferências que só estavam no
armazenamento local da WebView. Esse fluxo requer o correspondente servidor web.

### Release Android estável e atualização no aplicativo

Em `android-tv-apk-v1`, os quatro secrets `ANDROID_KEYSTORE_BASE64`,
`ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` e `ANDROID_KEY_PASSWORD`
devem corresponder **à mesma chave release dos APKs instalados**. Preserve a
chave: pacotes de assinatura diferente não substituem o app e podem mudar o MAC.
PRs geram artefatos de teste, nunca GitHub Releases. Sem secrets, o job publica
apenas o artefato debug do CI e não promove nenhuma release.

Após merge autorizado ou execução manual naquela branch, o job protegido
confere a assinatura, o pacote e a versão do release. O publicador envia o APK
e o manifesto a um rascunho, só então marca a release como latest. Cada build
novo exige `versionCode` crescente; uma reexecução com bytes diferentes não
pode substituir o APK de uma tag publicada. Uma release que ficou em rascunho
por falha de upload deve ser inspecionada manualmente antes de tentar novamente.

- APK: https://github.com/nogameml18-beep/msx/releases/latest/download/WhoVision-AndroidTV-stable.apk
- Manifesto: https://github.com/nogameml18-beep/msx/releases/latest/download/latest-android.json

No app, abra **Configurações → Atualização do aplicativo → Buscar atualizações**.
Em Android 8+, autorize instalar apps dessa fonte se o sistema solicitar e
confirme a instalação. A atualização valida pacote, versão, certificado e o
SHA-256 quando disponível. Para uma versão Google Play, desative o OTA com
`-PENABLE_SELF_UPDATE=false`.

O APK 1.1.0 não segue redirecionamentos do GitHub Releases. A primeira migração
para 1.1.1 precisa instalar o APK release **por cima**, sem desinstalar (ou
usar temporariamente um espelho aprovado que entregue o APK diretamente com
HTTPS 200). A assinatura deve ser a mesma; verifique também em hardware real.
