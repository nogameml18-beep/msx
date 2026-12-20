# Entrada Android pelo MAC fixo

O `/tv` no APK usa o valor de `WhoVisionNative.getDeviceMac()` como identidade fixa. A tela inicial mantém a marca, o formulário manual opcional e o MAC no rodapé. Não há pedido de instalação, identificação visual ou aprovação manual.

## Ativação e entrada direta

No painel, cadastre o MAC fixo em **Ativar**, informe uma lista M3U e libere o plano mensal. O servidor associa o MAC a um código interno e só entrega uma sessão quando a licença está ativa, sem bloqueio e com uma lista disponível. Na primeira abertura, após limpar os dados ou reinstalar, o app consulta o servidor pelo MAC e entra na Home/perfis sem pedir Provedor, Usuário ou Senha. O cookie seguro continua disponível como restauração da sessão entre aberturas.

MAC sem cadastro, licença pendente ou vencida e dispositivo bloqueado não recebem sessão. A ativação paga continua exigindo M3U. O teste grátis mantém seu fluxo próprio. O MSX HTML/JSON e navegadores sem a ponte nativa preservam o fluxo anterior.

## Segurança da sessão

O MAC pode ser imitado. Quem conhecer o MAC de um aparelho elegível poderá abrir uma sessão e invalidar o acesso anterior. O servidor exige HTTPS, limita as tentativas e mantém a Senha do MAC para operações administrativas. O catálogo continua exigindo o token da sessão.

## Validação

- No Chromium em 360×800, 390×844, 1280×720 e 1920×1080, confirme logo, formulário opcional e MAC no rodapé, sem painel ou chamada de aprovação.
- Ative `06:D5:D4:BB:50:70` no painel com M3U e confirme a entrada direta na Home/perfis.
- Limpe armazenamento local, sessão e cookies do app; reabra e confirme que o MAC fixo obtém uma nova sessão e a Home.
- Confirme que MAC não cadastrado, licença pendente, vencida ou bloqueada não abre o catálogo.
- Abra as entradas MSX HTML e MSX JSON sem ponte Android e confirme que continuam usando seus fluxos normais.

O APK não precisa ser recompilado: a mudança está no `/tv`, backend e painel. A ponte Android existente e `getDeviceMac()` permanecem como estão.
