# Homologação WhoVision — versão consolidada

Base de migração: 58e868f4978123ef3260d54f6c592ddfe060ca17 (versão publicada anteriormente, confirmar antes da implantação). Todas as verificações automatizadas usam dados sintéticos. Nenhum teste altera a produção.

## Critérios de liberação

- Admin verification: servidor/API, permissões, créditos, catálogo, player, navegador móvel e Docker aprovados no mesmo SHA.
- Consolidated release gate: migração da revisão anterior exata, persistência de contas, créditos, catálogos e licenças; escala de catálogo.
- Conferência manual em TV física, celular e desktop; navegação com controle remoto, reprodução de conteúdo autorizado e recuperação de erro.
- Conferência de configuração Pix e WhatsApp de cada credor; QR e mensagem não registram pagamento; credor direto confirma manualmente, sem API bancária.
- Revisar modalidades das revendas existentes antes de emitir novas licenças. Sem preço ou cobrança automática habilitados por padrão.
- Verificar backup criptografado recente, volume persistente e chave de criptografia; não modificar segredos, não substituir volume. Validar migração em cópia isolada. Rollback deve considerar compatibilidade de esquema e dados gerados após upgrade; não restaurar backup sobre produção sem autorização e procedimento de recuperação.
- Somente publicar após aprovação explícita e todos os gates exigidos. Registrar SHA anterior e candidato, verificar saúde e dados após publicação.

## Cenário integrado adicional

Teste API `test_consolidated_monthly_pix_manual_lifecycle`: cadastro com PIN, conversão de teste em mensalista, licença anual com crédito, fechamento sintético, bloqueio mensal seletivo, Pix/WhatsApp ao credor direto, proibição de baixa pelo devedor ou administrador indireto, pagamento parcial e quitação. Não envia WhatsApp nem movimenta dinheiro real. A validação de pagamento e reprodução em dispositivos físicos permanece manual.

## Matriz de reprodução e compatibilidade

- CI: mídia WebM local com transferência HTTP, HLS selecionado automaticamente, HLS.js forçado somente no navegador de teste, MPEG-TS, resolução e buffer observado, liberação do motor ao retornar, reconexão com nova autorização, troca rápida de canais e cancelamento da prévia. O HLS nativo não expõe a configuração HLS.js; não exigir instância JavaScript quando o motor nativo está ativo.
- Dispositivos físicos: verificar MSX com controle remoto e player nativo, Smart TV com navegador integrado, TV Box/Fire TV compatível e celular/desktop. Registrar aparelho, modelo, versão do firmware, versão MSX/navegador, tipo de mídia autorizada, resultado, tempo observado de abertura e sintomas. Usar conteúdo autorizado, não compartilhar URLs privadas, tokens, senhas ou chaves Pix nos relatórios.
- Teste manual: ativação por código/PIN, navegação direcional, voltar, alternar lista liberada, atualização bem-sucedida e falha com catálogo preservado, TV ao vivo, filme, episódio, áudio, tela cheia, favoritos/retomada, interrupção de rede, troca de canais e bloqueio de licença. No player nativo MSX, documentar quais controles dependem da plataforma; não considerar os testes Chromium equivalentes ao dispositivo físico.

## Matriz de recursos por plataforma (revisão atual)

- Web: verificar isolamento de até cinco perfis, favoritos, vistos por último (inclusive concluídos), continuar assistindo, assistir mais tarde, ordenação e recém-adicionados Xtream, Top 10, Para você e Sessão Surpresa, detalhes do catálogo, Maratona inteligente (desativada por padrão, 10 s, cancelar, transição entre temporadas), Modo Cinema e temporizador. O temporizador encerra a reprodução, não desliga a TV. Confirmar pausa/erro, retorno dos controles, troca de perfil/lista e cancelamento de tarefas pendentes.
- MSX nativo: verificar os recursos de perfis, favoritos, histórico, retomada, ordenação, Top 10, recomendações, Sessão Surpresa e detalhes em aparelhos reais, com foco especial no evento de progresso e nas chaves de retomada. Maratona e Modo Cinema web não representam suporte nativo; exigir validação específica antes de disponibilizá-los no plugin.
- Não considerar “100% funcional” sem execução dos testes exigidos na revisão exata e registro da homologação por plataforma. Bloquear publicação se houver regressão, incompatibilidade de recurso anunciado, falha de persistência/autorização ou backup não confirmado.

- Bloqueio financeiro manual: testar aplicação pelo responsável direto ou administrador, negação ao próprio devedor e acesso delegado, herança na rede mensalista, acesso ao painel preservado, licenças anuais/testes não afetados, quitação sem remoção automática, desbloqueio individual sem remover bloqueios herdados, registro de motivo e autor.

## Recuperação financeira

- A rotina de fechamento respeita a mesma proteção de operações usada pelo backup criptografado. Se a captura estiver em andamento, o ciclo é pulado e a rotina normal reavalia no próximo ciclo. Se o fechamento perder sua janela segura, segue para revisão, sem estimar valores históricos.
- Teste sintético de exportação e restauração: contas, hierarquia, configurações Pix/WhatsApp, faturas quitadas, pagamentos, bloqueio manual e auditoria devem permanecer íntegros após duas inicializações do banco restaurado. Remover o bloqueio na cópia não pode alterar a origem. Não substituir o volume de produção.
- Favoritos, perfis e progresso armazenados localmente no aparelho não integram o backup de servidor; verificar a persistência local separadamente.

## Verificação de backup real antes da liberação (offline)

1. No painel administrativo de produção, exportar um novo `.wvbackup` para um computador confiável. Guardar a frase secreta separadamente; nunca enviar a senha, backup ou dados de clientes ao GitHub/CI ou ao chat.
2. Em uma cópia local do código candidato, com Python e dependências instaladas, executar `python secure_backup.py --verify-only caminho-do-arquivo.wvbackup`. Digitar a frase secreta no prompt. O comando autentica AES-GCM, verifica a integridade e a estrutura mínima dos dois bancos SQLite (compatível com a revisão base de produção); não mantém uma cópia restaurada e não acessa o Railway. Usar armazenamento temporário local protegido e espaço suficiente para a descompactação; a remoção normal de temporários não equivale à eliminação forense.
3. Registrar apenas o resultado, a data de exportação e a revisão candidata no relatório de homologação. A verificação de integridade não substitui o teste de migração com dados sintéticos nem prova que todos os recursos físicos funcionam.
4. A produção deve continuar na revisão base `58e868f4978123ef3260d54f6c592ddfe060ca17` para o gate atual de migração. Se a revisão mudar, revalidar o gate com a base exata antes de publicar. Não acionar implantação sem autorização explícita e backup confirmado.

- A autenticação e o `integrity_check` isoladamente não bastam: rejeitar bancos trocados, vazios ou com colunas essenciais ausentes, mesmo dentro de um arquivo autenticado. A verificação de estrutura mínima não comprova a completude de todos os registros, a disponibilidade da chave de origem ou a compatibilidade funcional após migração. Não exportar conteúdo do backup para relatórios.

## Diagnóstico operacional do administrador

- A tela `/admin/diagnostics` informa disponibilidade de leitura dos bancos, estado do processador de importações, fila e captura de backup, espaço ocupado/livre no sistema de arquivos. Não exibe caminhos, URLs, credenciais ou clientes. Não cria arquivos nem consulta provedores. O endpoint público `/health` permanece apenas um teste de vida; não representa prontidão completa.
- Verificar acesso negado a revendas e usuários anônimos, atualização e retorno no celular, estado indisponível sem apresentar contagens falsas, e ausência de segredos. A leitura disponível não substitui backup validado, teste físico e verificação da integridade.

- Diagnóstico de reprodução Web: validar relatório local sem URLs, identificadores, títulos ou credenciais; classificação WV-NET/WV-TIME/WV-FORMAT/WV-DECODE e demais motivos; atualização e foco ao fechar durante reprodução, reinício do diagnóstico ao alternar perfil ou revisão. Códigos descrevem sintomas observados, não provam a causa raiz. Não enviam telemetria ao servidor. MSX nativo não expõe as mesmas métricas.

- Regressões corrigidas no diagnóstico web: navegação Tab inclui o novo controle, diálogo acima do Modo Cinema, limpeza do conteúdo do diálogo ao encerrar a reprodução, isolamento do último relatório da reprodução principal (prévia ao vivo não sobrescreve), e negociação explícita do modo Xtream nas consultas de licença. Confirmar nova revisão na CI antes de liberar.

- Verificação de licença Web: consultas de status e resumo do catálogo com limite de 8 segundos, recuperação no evento de reconexão e manutenção da identidade em falhas transitórias. Falhar de modo fechado; apenas a resposta explícita de dispositivo não registrado invalida o token local. Não repetir automaticamente uma reprodução interrompida. O cadastro inicial não é abortado por este mecanismo, evitando repetir uma criação cujo resultado seja desconhecido. Testar indisponibilidade temporária, recuperação com mesmo token, bloqueio durante reprodução, liberação e encerramento do relatório.

- MSX nativo: validar formatos básicos das respostas, rejeitar status inválido e resumo de outra revisão; falhas de licença invalidam a autorização em memória, sem apagar o token por uma resposta 401 genérica. Em falha periódica após estado ativo, solicitar retorno à tela inicial; o comportamento do player físico deve ser confirmado. Busca limitada a 600 resultados retidos por consulta, com orientação para refinar palavras-chave; não representa limite do catálogo. Testar recuperação de fila, resposta malformada, token preservado e pesquisa ampla.

- Isolamento de sessões de reprodução MSX: `wv:playback` identifica cada nova ação de reprodução para Xtream e M3U indexado. Ignorar eventos atrasados de sessão substituída e eventos posteriores à conclusão na mesma sessão; preservar `resume:key` estável para retomada nativa. Uma nova ação de reprodução cria nova sessão. Validar em TV física o retorno dos eventos e a propagação das propriedades. A correção protege o histórico local do plugin, não altera o armazenamento de retomada interno do MSX.

- Concorrência painel/aplicativo: após resolver catálogo ou mídia, revalidar licença (inclusive bloqueio financeiro/expiração) e verificar lista selecionada e revisão antes de retornar resposta. Testar troca de lista e bloqueio durante a resolução, ausência de URL/itens na resposta recusada e recuperação após desbloqueio. Essa proteção reduz a janela de corrida; não revoga URLs de provedores já entregues anteriormente nem substitui a homologação do player físico.

- Desempenho do caminho crítico de catálogo: `selected_owner` consulta apenas candidatos vinculados e ativos em uma instrução SQL, sem reconstruir o painel de listas ou ler jobs de importação. Teste de equivalência com `playlist_rows` para principal, adicional, escolha explícita, lista pendente, removida e escolha de outro aparelho. A redução de consultas é verificável por rastreamento SQL; o ganho de latência em produção depende do volume e da concorrência e não foi medido.

- Cache Xtream: compartilhar consultas simultâneas idênticas (lista, revisão, origem, ação e parâmetros), sem compartilhar objetos mutáveis. Limite de seis consultas distintas em andamento no cache, espera de até 20 s para seguidores; erros não são armazenados. Invalidação/atualização descarta resultados pendentes anteriores à troca. Hits não aguardam consultas de outros clientes. O limite não inclui sondagens/atualizações explícitas e não é uma garantia de memória total do processo. Medir carga real antes de alterar os limites.

- Busca Xtream MSX: validar o cursor estruturado real `{kind,category,offset}` (inteiros não negativos, kind 0–2); paginação M3U e categoria Xtream usam deslocamento numérico. O teste de busca ampla usa o mesmo contrato do servidor, evitando falsa aprovação baseada em cursor textual.

- Atualização explícita Xtream: uma atualização por lista e no máximo duas simultâneas por processo. Respostas de uma atualização invalidada por remoção/migração não podem repovoar o cache. Validar todas as categorias e o orçamento incremental antes de publicar; falha preserva o cache anterior não invalidado. Limites são iniciais, não medição de capacidade ou memória total. Testes concorrentes verificam cancelamento lógico, falha de provedor e liberação de vagas.

- Diagnóstico administrativo: métricas agregadas do cache Xtream, somente leitura, contadores desde a inicialização, ocupação de JSON bruto, acertos diretos, consultas novas, compartilhadas, recusadas, expiradas, falhas e latência média de consultas novas. Sem dados individuais, URLs ou credenciais. Sem amostra, percentuais e média indisponíveis. Não representa RAM total, latência de reprodução ou histórico persistente. Testes verificam contadores, isolamento e permissões.

- Controle de espera Xtream: no máximo 12 seguidores por consulta e 24 seguidores no processo, além dos limites de consultas novas e atualizações já definidos. Excesso é recusado imediatamente, sem bloquear hits; vagas são liberadas no sucesso, erro, invalidação ou timeout. Diagnóstico mostra ocupação e recusas de fila. Teste determinístico de 32 solicitações simultâneas ao mesmo item (1 líder, 12 seguidores e 19 recusas), mais teste de limite global e recuperação por timeout entre duas listas. Teste sintético de motor, não equivalência a 32 clientes de streaming ou teste de capacidade HTTP/produção.

- Proteções HTTP: prazo de inatividade de socket de 20 segundos (não é prazo total de uma solicitação), leitura exata de Content-Length único, rejeição de Transfer-Encoding e corpos incompletos, inclusive formulário de backup. Registro de rate limits limitado a 20.000 chaves, limpeza periódica de chaves inativas há pelo menos uma hora e recusa de novas chaves quando cheio, sem liberar limites existentes. Testes de framing e recuperação do registro. Ainda não representa limite global de threads nem teste de capacidade de produção; avaliar proxy Railway e tráfego real.

- Sessões administrativas: limpeza periódica e remoção imediata de sessão definitivamente expirada ao ser consultada; capacidade inicial de 10.000 sessões por processo sem expulsar sessões válidas de outros navegadores. Re-login bem-sucedido substitui a sessão do navegador. Delegação expirada (30 minutos) não autoriza operações, mas conserva o retorno administrativo até o vencimento original; depois disso exige novo login. Testar capacidade, rotação, limpeza e retorno delegado. Limites não representam capacidade de streaming; sessões continuam voláteis em memória.

- Layout TV web: hierarquia horizontal com hero de catálogo, continuar assistindo, recomendações reais e Top 10 da lista antes das seções comuns; utilidades em blocos compactos, sem fabricar ranking. Ajuste de escala 720p/1080p, foco remoto contrastante, navegação horizontal em trilhos, preservação de foco após reconstrução do menu/destaques e exclusão de itens fora da faixa horizontal ao navegar verticalmente. Testes Chromium em viewports de TV; MSX nativo e TVs físicas exigem homologação separada. Não altera dados, permissões ou banco de produção.

- Tela inicial MSX nativa: página horizontal de 16×8, três áreas principais na primeira linha, atalhos Xtream de destaques/rankings, histórico e recomendações, e configurações na última linha. M3U indexado usa a mesma hierarquia sem oferecer rankings ou recomendações não implementados. Não adiciona chamadas ao provedor na abertura; os atalhos continuam executando as rotas autorizadas. Teste de geometria sem sobreposição, 18 ações Xtream e 11 M3U, rotas principais e ausência de credenciais. A aparência/renderização no firmware real ainda deve ser homologada.

- Domínios próprios: `WV_PUBLIC_URLS` opcional, lista de origens HTTPS completas separadas por vírgula, por exemplo `https://app.example.invalid,https://painel.example.invalid`. Quando definida, inclui explicitamente todos os hosts públicos que devem permanecer ativos (inclusive domínio Railway se desejado). O servidor resolve a origem pelo Host autorizado, não por X-Forwarded-Host; POST com Origin diferente é recusado, cookies administrativos continuam host-only e Secure, manifesto MSX usa a origem corrente. Healthcheck interno permanece disponível. Sem a variável, comportamento anterior preservado. Essa configuração suporta aliases do mesmo serviço, não segrega permissões por domínio: a autenticação continua obrigatória. DNS/TLS externos precisam ser configurados e verificados separadamente; não migrar produção ou alterar DNS de provedores de conteúdo como parte dessa configuração.
