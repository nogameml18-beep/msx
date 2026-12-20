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

O APK é assinado apenas com a chave de depuração do ambiente de compilação. O
workflow não publica em lojas, não faz deploy e não usa credenciais de produção.
Se o teste seguinte tiver assinatura diferente, será necessário desinstalar
o APK anterior, o que pode apagar os dados locais desse app.

**Somente para testes iniciais.** Por solicitação, o APK debug permite HTTP e
conteúdo misto e habilita as ferramentas de depuração do WebView. Não distribua
essa configuração como release público. Para distribuição final, desative essas
permissões e a depuração, e defina a estratégia de assinatura de produção.

Homologação física: instalar em Android TV e em TV Box, conferir a abertura
em paisagem, setas/OK/Voltar, login/ativação, reprodução e retorno ao launcher.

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
