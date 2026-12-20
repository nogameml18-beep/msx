# MAC Android no painel e no app

O painel aceita códigos de aparelho já suportados e MACs de seis octetos, independentemente do prefixo. Maiúsculas/minúsculas, hífens, dois-pontos, valores compactos e espaços são normalizados antes do envio. O teste grátis continua sem exigir M3U; os planos mensal e anual continuam exigindo uma lista válida.

## Android já autorizado

O `/tv` dentro do APK exibe e envia apenas o MAC fixo que a ponte fornece. O código interno de banco continua opaco e nunca é o MAC público exibido pelo app. A tela inicial tem logomarca, formulário de entrada e o MAC no rodapé; não tem PIN ou modal de vínculo. O MSX e navegadores sem a ponte mantêm o fluxo anterior.

Para uma instalação já vinculada, use o MAC fixo no painel. O app detecta a ativação e a troca de lista com a sessão autorizada, e a revisão só é aplicada ao catálogo quando a nova lista estiver pronta. A Home abre no perfil salvo, sem uma etapa extra; a troca de perfil permanece no app. Ao limpar só o armazenamento local, o cookie seguro ainda pode restaurar a sessão autorizada. Não é preciso recompilar o APK.

## Limpeza total ou instalação ainda não autorizada

O MAC fica igual, mas isso não comprova a identidade de quem está chamando a API. Com o token e o cookie apagados, não se fornece a lista, credenciais ou preferências apenas pelo MAC. A recuperação segue exigindo uma credencial válida da instalação; não foi implementada associação automática de um aparelho desconhecido por MAC sozinho. Os formulários do painel não criam uma licença ou debitam créditos para um MAC Android que ainda não está associado a uma instalação autorizada.

## Validação

- No Chromium em 360×800, 390×844, 1280×720 e 1920×1080, confirme apenas um MAC no rodapé, toque para copiar sem deslocamento e ausência de botões de verificação/vínculo.
- Com uma sessão previamente autorizada, ative o MAC fixo no painel, aguarde a checagem automática, troque a lista e verifique a atualização pelo mesmo MAC.
- Com dados apagados, confirme que um cookie ainda válido restaura a sessão. Com armazenamento **e** cookie apagados, confirme que nenhum catálogo é liberado sem nova autenticação.
- Abra pelas entradas MSX HTML e MSX JSON sem ponte Android e confirme que elas continuam exibindo a ativação normal.
