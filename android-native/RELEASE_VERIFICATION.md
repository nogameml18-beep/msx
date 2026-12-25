# Entrega segura da prévia Android (Mobile, TV e Fire OS)

A prévia `online.whovision.tv.nativepreview4` tem uma assinatura permanente
distinta da versão estável. A chave de assinatura não faz parte do repositório.
As builds de CI podem usar uma chave temporária e **não são instaladores OTA**.

## Antes de liberar

1. Confirme o commit e as execuções de CI aprovadas. Baixe o APK debug exato
   desse artefato, não recompilado em outro ambiente.
2. Assine uma cópia desse APK somente com a chave permanente original,
   guardada em um cofre de segredos e em um backup criptografado independente.
   Nunca coloque a chave, senha, token ou arquivos de backup no Git, logs,
   artefatos de CI ou mensagens. Se a chave estiver indisponível, bloqueie
   a entrega: a assinatura do APK não permite recuperar a chave privada.
3. Consulte o código OTA atualmente publicado e confira o candidato com as
   ferramentas oficiais do Android SDK (`apksigner` e `apkanalyzer`):

   ```sh
   python3 android-native/ci/verify_preview_release.py \
     --apk WhoVision-Native-preview.apk \
     --tested-apk app-debug.apk \
     --version-code 32 --version-name 2.0.19 \
     --current-ota-code 31
   ```

   Os códigos acima são exemplos para a 2.0.19, não valores permanentes.
   O validador exige assinatura v1/v2/v3, certificado original fixado,
   pacote isolado, versão maior que a OTA atual, minSdk 22, menos de
   100 MiB e conteúdo idêntico ao APK testado (exceto assinatura).
   Só em caso de sucesso imprime JSON com a identidade e SHA-256 do APK.
   A ferramenta não assina, publica, acessa segredos ou altera o servidor.

4. Com autorização para a publicação e após os testes, confira o SHA-256
   do arquivo público e use somente o canal OTA **native-preview**. Não
   altere os canais estáveis, MSX, Android Web ou Roku. Não troque a
   assinatura para contornar um erro de instalação.

Teste local do verificador: `python3 -m unittest discover -s android-native/ci -p 'test_verify_preview_release.py'`.

## Nova prévia 5 — preparação sem distribuição

O pacote separado é `online.whovision.tv.nativepreview5` (código 32).
A compilação CI pode instalar em emulador com assinatura de teste, jamais em produção.
A distribuição permanece bloqueada por `PREVIEW5_CERT=None` até gerar a chave em
cofre protegido, verificar backup durável e conferir o certificado. O verificador
aceita `--package online.whovision.tv.nativepreview5 --current-ota-code 0` somente
depois de fixar esse certificado. O canal da prévia 4 continua independente.
No Android 8+, a nova assinatura pode originar outro identificador MAC; refaça
o vínculo autorizado por login/recuperação. Não copie tokens nem apague a prévia 4.
