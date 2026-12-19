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
