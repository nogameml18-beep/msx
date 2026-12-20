# Aprovar ou reconectar uma instalação Android

## Para quem administra o aparelho

1. Abra o WhoVision na TV ou no celular e mantenha a tela de entrada aberta. Veja o único MAC no rodapé. Não preencha o formulário.
2. No formulário de ativação, selecione **Aprovar aparelho Android**. Para um cadastro existente, abra **Acesso Android → Aprovar / Reconectar aparelho**. Informe o MAC que aparece no aparelho se o painel ainda não o tiver preenchido.
3. Escolha o pedido e selecione **Identificar aparelho**. A logomarca do WhoVision deve ganhar um contorno luminoso na tela física. Se não acender no aparelho certo, não confirme. Se houver mais pedidos para o MAC, identifique outro. A seleção e o brilho não concedem acesso. Só um pedido do mesmo MAC pode sinalizar por vez; aguarde o brilho anterior expirar se precisar trocar de pedido.
4. Confirme que viu o brilho e escolha **Aprovar aparelho**. Para um MAC novo, conclua na mesma página a ativação com a M3U ou libere o teste grátis. A validade, os créditos e a exigência da lista continuam usando as rotas anteriores. Um aparelho já ativo volta à Home sozinho após a reconexão. A reconexão autorizada encerra a sessão da instalação anterior.
5. Se houver **Senha do MAC**, outro operador que já tenha acesso ao cadastro precisa informá-la. A senha não muda o escopo de acesso de uma revenda e nunca é pedida na TV.

## Segurança e compatibilidade

- A ponte existente fornece apenas o MAC. Em HTTPS, o /tv usa [Web Crypto](https://www.w3.org/TR/webcrypto-2/#Crypto-method-getRandomValues) para gerar um segredo aleatório de 256 bits para a instalação. Não é uma atestação de hardware; a confirmação pelo operador é o que vincula o pedido escolhido. O segredo não viaja em URL nem aparece na TV ou no painel.
- Só o cliente que possui o segredo do pedido selecionado pode confirmar que recebeu o sinal e recuperar a sessão após o painel aprová-lo. Pedidos com outro segredo e o mesmo MAC não substituem uma instalação aprovada. Uma nova sessão só é liberada se a licença estiver válida e o estado permitir.
- Após apagar os dados ou reinstalar, o novo pedido precisa passar pela aprovação novamente. O MAC sozinho não restaura sessão, lista ou credenciais. Sessões válidas existentes, login manual, saída deliberada e fluxo MSX continuam independentes.
- O APK atual pode usar o fluxo sem recompilação quando abre o /tv por HTTPS e já expõe WhoVisionNative.getDeviceMac(). Em WebViews sem geração segura de aleatoriedade, o app não adota um método fraco; o login manual continua disponível. Mudanças nativas, assinatura, workflows e modo MSX JSON não são necessários para esta entrega.

Para homologar, use dois contextos com o mesmo MAC de teste. Identifique e aprove apenas um. Confira que o segundo não abre catálogo nem encerra a sessão aprovada. Depois repita com armazenamento zerado, uma licença bloqueada, um teste grátis e um cadastro protegido pela Senha do MAC.
