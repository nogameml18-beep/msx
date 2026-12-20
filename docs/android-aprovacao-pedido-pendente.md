# Android: quando o pedido pendente não aparece

## O que foi identificado

- A entrada aguardava a restauração por cookie antes de enviar a solicitação. Quando a primeira chamada falhava, inclusive por limite de consultas, a solicitação não saía. Agora cada fluxo tem seu próprio prazo e retentativa.
- A tela lia a ponte nativa uma única vez. Em uma WebView já identificada como Android pelo Capacitor ou pela ponte nativa, ela aguarda brevemente o MAC antes de recorrer ao fluxo padrão. MAC exibido ou cache local nunca é usado como prova de instalação.
- Um token de registro com estado **pendente** e campos preenchidos no formulário opcional também podiam suprimir novos pedidos. A confirmação de que a licença está pendente permite pedir aprovação; isso não substitui uma sessão ativa nem reverte uma saída deliberada. Se há digitação ou envio do formulário, a restauração não interrompe o que o usuário está fazendo.
- Os pedidos já tinham validade de 15 minutos, mas a listagem escondia os que estavam sem contato havia 100 segundos. O painel agora mostra o pedido durante toda a validade. Somente **Identificar aparelho**, que faz o logo brilhar, depende de o aparelho estar online.

## Aprovar pelo mesmo celular ou à distância

1. Abra o APK WhoVision e espere o texto discreto **Pedido #… enviado**. Anote o código curto para comparar, não para fazer login.
2. No painel, busque pelo MAC. Compare a plataforma, o horário e o código curto, e selecione o pedido exato.
3. Use **Identificar aparelho** se puder observar a tela. Se não puder, confirme o código com o cliente e marque a confirmação remota antes de aprovar. Não aprove um pedido que não conseguir identificar.
4. A Senha do MAC, a autorização do operador, as regras da licença/lista e a chave secreta da instalação continuam sendo verificadas. Outro aparelho que só conhece o MAC não recebe acesso.
5. Volte para o APK. Ao retornar ao primeiro plano, o aplicativo consulta e aplica o pedido aprovado. Se o pedido expirou, o aplicativo solicita outro; confirme o novo código.

## APK e rede

O fonte do Android (android-tv/capacitor.config.json) abre o /tv HTTPS. O www/index.html empacotado é apenas a tela de falha de conexão. O site público foi observado entregando /tv via 200, sem redirecionamento, incluindo o fluxo de aprovação e com Cache-Control: no-store. O POST usa a mesma origem e a verificação HTTPS/origem foi preservada.

Para o APK que já usa esse endereço e fornece WhoVisionNative.getDeviceMac(), não é necessário recompilar: a alteração está na interface web e no backend. Não foi possível inspecionar o binário instalado no aparelho físico. Um APK diferente, sem a ponte, pode precisar de atualização. Valide primeiro reabrindo o APK depois de publicar o servidor; não apague os dados nem reinstale antes desse teste.
