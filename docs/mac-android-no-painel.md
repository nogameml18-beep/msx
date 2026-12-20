# MAC Android no painel

O painel aceita códigos de aparelho já suportados e MACs de seis octetos, independentemente do prefixo. Maiúsculas/minúsculas, hífens, dois-pontos, valores compactos e espaços são normalizados antes do envio. O teste grátis continua sem exigir M3U; os planos mensal e anual continuam exigindo uma lista válida.

## Dispositivo já vinculado

Se o MAC do APK já está associado à instalação no servidor, informe-o no painel e ative/vincule a lista. O aplicativo instalado verifica a ativação e abre o catálogo sem preencher Provedor, Usuário e Senha. O bootstrap continua exigindo a credencial da mesma instalação. Um MAC não autoriza acesso à lista.

## Primeiro vínculo

Se o painel informar que o MAC ainda não foi vinculado, abra **Vincular pelo painel** no APK. Use o MAC virtual exibido para cadastrar a instalação. Se o painel exigir o código de vínculo para o escopo da revenda, ele está na mesma janela. Após o primeiro vínculo, o servidor reconhece o MAC fixo do aparelho e a lista abre automaticamente quando estiver pronta.

Essa mudança é web/servidor: não exige atualizar nem recompilar o APK que já carrega a rota `/tv`. Uma instalação sem a ponte nativa segue o fluxo preexistente por MAC virtual.
