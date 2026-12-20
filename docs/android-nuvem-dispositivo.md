# Nuvem do dispositivo Android

A tela inicial simplificada exige a ponte `WhoVisionNative.getDeviceMac()`. O MSX
(HTML ou JSON) e navegadores sem a ponte mantêm as respectivas telas anteriores.

- No painel, abra **Clientes** e busque pelo MAC Android depois de vincular o
  aparelho. Na edição da lista use **Atualizar lista no aparelho**. A importação
  ocorre primeiro: se falhar, o catálogo anterior continua disponível. A
  seleção só é aplicada depois que a nova lista é publicada.
- **Entrar** aceita o código de provedor existente ou o endereço/DNS exato de
  um servidor Xtream autorizado para o aparelho. Não autoriza um dispositivo
  pendente nem utiliza endereços de outros provedores como fallback.
- Enquanto aguarda uma lista, o APK verifica o vínculo em primeiro plano de
  cinco em cinco segundos. Na Home a checagem autenticada ocorre na abertura,
  na retomada e aproximadamente a cada 90 segundos. Uma troca não interrompe
  a reprodução em andamento: aplica-se ao voltar para o catálogo.
- O MAC nativo é um identificador pesquisável, não uma credencial. O primeiro
  vínculo por painel usa o fluxo V3 autenticado; não vincule uma lista privada
  só com o identificador impresso. A tela V3 para vínculo/recuperação assistida
  continua disponível em **Opções de vínculo** quando o provedor recusa o
  acesso e na entrada Android `/tv?link=1`.
- Se faltar `localStorage`, uma sessão Android autenticada pode ser retomada
  por cookie privado HTTPS válido, desde que esse cookie tenha sido preservado.
  **Limpar todos os dados do APK ou desinstalá-lo pode apagar a sessão, mesmo
  quando o MAC permanece o mesmo.** Nesse caso use o código de recuperação
  guardado em Configurações, ou refaça a verificação pelo fluxo V3. Não há
  recuperação automática baseada somente no MAC. Bloqueio, expiração e
  logout remoto impedem usar a prova anterior.

## Verificação em homologação

1. Abra o APK em um Android com sessão autorizada; confirme o MAC na seção
   Clientes do painel. Troque a M3U para uma lista de teste e aguarde o aviso.
2. Abra a tela inicial em outro aparelho pendente. Use o vínculo V3 no painel:
   a lista publicada deve abrir sem pressionar o botão de verificação.
3. Limpe somente `localStorage` no WebView de teste e reabra o APK mantendo o
   cookie privado. O catálogo autorizado deve voltar. Repita apagando também
   o cookie; o app não deve abrir o catálogo só por conhecer o mesmo MAC.
4. No ambiente de teste, autorize um provedor Xtream e faça login com DNS,
   usuário e senha. Teste a troca de lista na Home e após sair de uma reprodução.
