# Nuvem do dispositivo Android

A tela inicial simplificada exige `WhoVisionNative.getDeviceMac()`. O MSX HTML/JSON e os navegadores sem a ponte preservam seus fluxos.

- Ative no painel pelo MAC fixo e informe a M3U obrigatória no plano mensal. A ativação associa o MAC ao código interno do aparelho. Depois, o `/tv` pede uma sessão nova pelo MAC quando necessário e abre a Home/perfis assim que a licença estiver ativa e desbloqueada.
- A tela inicial mantém a marca, o formulário manual opcional e o MAC no rodapé. Com sessão ativa e catálogo M3U, não é necessário preencher Provedor, Usuário ou Senha. O formulário continua disponível para os aparelhos autorizados a conectar uma lista Xtream.
- MAC sem cadastro, licença pendente/vencida e aparelho bloqueado não recebem sessão. Não existe pedido de instalação, identificação visual ou aprovação manual.
- Uma atualização da lista é publicada antes de substituir o catálogo em uso. Se a importação falhar, a lista anterior continua disponível. A troca não interrompe a reprodução atual; aplica-se ao voltar ao catálogo.
- Um cookie privado HTTPS pode restaurar a sessão quando o armazenamento local não está disponível. Se os dados do app forem limpos, o MAC fixo pode pedir uma nova sessão ao servidor.

## Verificação em homologação

1. Ative `06:D5:D4:BB:50:70` pelo painel com uma M3U de teste. Abra o app sem Provedor, Usuário ou Senha e confirme a Home/perfis.
2. Limpe localStorage, sessionStorage e cookies do WebView; reabra e confirme que o mesmo MAC obtém uma nova sessão.
3. Teste MAC sem cadastro, licença pendente, vencida e aparelho bloqueado. Nenhum deles deve abrir o catálogo.
4. Autorize um provedor Xtream para um aparelho ativo e confirme que o formulário manual permanece funcional.
