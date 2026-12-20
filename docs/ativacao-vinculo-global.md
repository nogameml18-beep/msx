# Ativação e abertura da Home

A licença, o vínculo do dispositivo e a preparação do catálogo são estados independentes. Um HTTP 503, uma resposta inválida ou uma lista lenta não revogam uma ativação já confirmada. Um bloqueio, uma expiração, um logout ou uma credencial rejeitada continuam a impedir acesso.

## Comportamento por entrada

- **MSX HTML:** o dispositivo pendente continua mostrando o código de vínculo vigente. Se o código já foi aceito e falta liberar a licença, a tela mostra o estado em vez de um traço. Quando há lista vinculada, a tela de ativação dá lugar ao Carregamento Premium; uma falha de catálogo mostra **Dispositivo ativo** e **Tentar novamente**. Quando o catálogo fica pronto, segue para a seleção de perfil e para a Home. A tela usa transição interna, sem depender da navegação da janela pai.
- **MSX JSON nativo:** consultas e ações de Home não reutilizam respostas em cache. Licença ativa com lista ainda não pronta ou indisponível mantém a instalação reconhecida; o menu de espera oferece nova tentativa. A Home nativa se abre quando o catálogo fica disponível novamente.
- **Android /tv:** o MAC da ponte continua sendo a identidade exibida. Sem recompilar o APK, o app usa a sessão autorizada existente e não muda o MAC ao retomar. Numa instalação nova ainda sem alias autorizado, **Verificar agora → Opções de vínculo** exibe o MAC virtual para o painel e o código de vínculo, sem criar outro registro. Em recuperação, MAC sozinho nunca dá acesso.

## Servidor

- O painel aceita MAC com dois-pontos, hífens, espaços ou sem separadores, inclusive em minúsculas. Todos resolvem o identificador canônico existente; aliases Android previamente autorizados são resolvidos apenas no escopo do operador do painel.
- O catálogo publicado e o estado de ativação são lidos sob um mesmo snapshot de consulta. A atualização de presença e cobrança não toma a trava de escrita do banco de catálogo. Publicação/troca de lista avança a revisão, e os caches do catálogo permanecem isolados pela revisão publicada. Durante a importação, uma lista antiga válida não precisa ser invalidada antes da publicação da nova.
- As rotas de entrada desativam cache HTTP. O cliente envia um timestamp e uma sequência novos em cada consulta. Nenhuma senha ou credencial de dispositivo vai na URL: o MAC que pode aparecer na URL do MSX é só uma referência visual.

## Checklist em homologação

1. No painel, informe o MAC em minúsculas e com hífens. Use os planos mensal/anual com M3U e o teste grátis sem lista. Confira que o código não vira um traço e que um teste sem lista mostra a espera correta.
2. Teste o vínculo por código e a ativação por MAC no MSX HTML, no MSX JSON nativo e no Android. No HTML, confirme o Carregamento Premium, a seleção de perfil quando aplicável e a Home. No Android retrato, a seleção mantém o comportamento anterior.
3. Simule uma falha temporária de status e outra de catálogo. A consulta deve voltar automaticamente depois de uma reconexão. Se a lista não responder, use **Tentar novamente** na tela de dispositivo ativo, sem recadastrar.
4. Use **Sair desta lista** e recarregue: o MAC e a validade do acesso permanecem, o código continua válido e nenhuma lista volta a ser aberta sem escolha explícita.
5. Homologue Voltar e OK no controle, retomada após o aparelho dormir e o primeiro acesso à Home no hardware físico. Chromium com perfil simulado não substitui firmware real.
