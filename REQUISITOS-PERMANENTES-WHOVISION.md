# WhoVision — requisitos permanentes e critérios de entrega

Este documento registra as definições do projeto para evitar regressões nas próximas revisões. Requisito não equivale a funcionalidade homologada. A revisão 2196015d141e62007c806f0dbaad441150d8a5ce passou nos seis grupos de testes do GitHub Actions (execuções 47973857687 e 47973857799).

## Ambiente e método
- Desenvolvimento, testes, administração e publicação pela nuvem: GitHub, GitHub Actions, Railway e, quando aplicável, Cloudflare. Windows, Docker Desktop local e BIOS não são requisitos.
- Administração pelo celular. Validação física em TV pelo Media Station X, com catálogos autorizados.
- Preservar produção, dados, licenças, domínios e credenciais. Não criar recursos pagos nem promover versões sem autorização. Backup verificado e estratégia de recuperação antes de substituir implantação com dados existentes.
- Não declarar aprovação física ou compatibilidade universal com base apenas em CI.

## Aplicativo de streaming
- Identidade cinematográfica premium própria do WhoVision, inspirada nas referências aprovadas Max/Netflix/Disney+: fundo escuro, gradientes, imagens de fundo, pôsteres proporcionais, títulos legíveis e navegação horizontal.
- Menu superior: Início, Ao vivo, Filmes, Séries, Futebol, pesquisa, engrenagem pequena ao lado do perfil. Não recolocar Favoritos e Visto por último na barra superior.
- Home: banner com título, sinopse, assistir, favoritar e detalhes; rotação suave com controles manuais e proteção contra eventos atrasados; Visto por último, Meus favoritos, Top 10 filmes, Top 10 séries e trilhos complementares.
- Favoritos e Visto por último exibidos como pôsteres por perfil, com capa recuperada do catálogo autorizado quando disponível. Filmes mostram minuto salvo; séries mostram temporada, episódio e minuto. Barra de progresso, concluídos, retomada e limpeza independente do histórico. Não misturar perfis ou listas.
- Não inventar Top 10, datas de lançamento, notas, sinopses ou capas quando o provedor não oferecer dados.
- Controle remoto: foco visível, setas direcionais, retorno previsível, rolagem do item focalizado, pausa do carrossel quando necessário, nenhuma reprodução inesperada. Adaptar HD, Full HD, TV e celular.
- Reprodução TV ao vivo e VOD: player estável, recuperação de falhas, retomada por perfil e próximo episódio quando suportado; testar em dispositivos reais. Evitar declarar suporte a formatos não testados.
- M3U e Xtream: paginação limitada, busca e ordenação, listas autorizadas por dispositivo; Atualizar lista preserva seleção e último catálogo válido em falhas; Minhas listas permite alternar apenas listas liberadas.
- Ativação por identificação/código, MAC virtual quando aplicável, validação de licença, bloqueio e recuperação de sessão sem contornar autorização.

## Painel administrativo
- Login por e-mail e senha; sessão segura, permissões verificadas no servidor e interface responsiva para celular.
- Dashboard, clientes, dispositivos, licenças, listas, revendas, créditos, financeiro, relatórios, branding, DNS e configurações. Preservar funcionalidades existentes.
- Cadastro e administração de clientes, ativação, renovação, bloqueio e listas autorizadas, com rastreabilidade.
- Hierarquia de administrador, revendas e sub-revendas em múltiplos níveis. Cada revenda enxerga somente a árvore autorizada. Cada sub-revenda tem seu código de ativação/provedor individual.
- Modalidades mensal e anual concedidas pelo administrador ou superior autorizado. Revenda só concede modalidade que tem permissão para oferecer. Teste gratuito de sete dias.
- Pix de cada revenda para receber de suas sub-revendas diretas; pagamento destinado ao credor imediatamente superior, não centralizado no administrador. Gerar Pix e permitir envio de mensagem para confirmação manual. Não exigir integração de conciliação financeira automática.
- Verificar permissões de acesso e operações em todos os níveis; interface nunca substitui autorização no servidor.

## Aceite de cada revisão
1. Testes de servidor, navegador, protocolo MSX, migrações e escala.
2. Testes de regressão específicos da alteração.
3. Evidências visuais reais em resoluções relevantes; distinguir conteúdo sintético de catálogo real e web de MSX nativo.
4. Validar TV física, controle remoto, estabilidade de reprodução e painel móvel.
5. Registrar revisão, resultados, limitações e pendências; somente promover depois de satisfazer os requisitos de publicação.

## Ponto de continuidade
Priorizar acabamento cinematográfico, estabilidade de reprodução e navegação; em paralelo, aprimorar o painel móvel e validar hierarquia e Pix. Não reintroduzir dependência de Windows nem abandonar requisitos aprovados a cada nova etapa.

## Processo de engenharia obrigatório (07/12/2026)
- Em cada ciclo: inspecionar o estado real do Git e CI; identificar riscos e necessidades; comparar alternativas; implementar com escopo controlado; revisar; executar testes; corrigir regressões; validar; documentar; priorizar a próxima tarefa. Registrar o SHA efetivamente testado.
- Ao receber "Continue", retomar o último estado documentado, verificar resultados pendentes e executar trabalho concreto, sem repetir etapas concluídas.
- Decisões técnicas reversíveis podem ser executadas autonomamente. Alterações críticas em produção, operações destrutivas, gastos adicionais e ações irreversíveis exigem autorização.
- Preservar as referências visuais e regras de negócio aprovadas. Não substituir funcionalidades reais por mockups ou dados fictícios. Dados sintéticos são permitidos exclusivamente em testes isolados.
- Priorizar segurança, desempenho, UX, manutenção e modularidade; não reescrever a aplicação sem necessidade. Revisar autenticação, autorização, isolamento, XSS, CSRF, injeções, segredos, dependências, limites de recursos, falhas e recuperação.
- Relatar cada ciclo com funcionalidades, correções, arquivos, testes e resultados comprovados, limitações e próxima prioridade. Distinguir implementação, aprovação automatizada, homologação física e implantação.
- Consultar o relatório técnico mais recente antes de avançar. Não afirmar conformidade, segurança absoluta ou desempenho universal sem evidências.

## Integração obrigatória entre Chat 1 e Chat 2 (09/12/2026)
- Fonte única de integração: branch `homologacao-ativacao-premium`. Chat 1 prioriza player, TV ao vivo, estabilidade e desempenho; Chat 2 prioriza interface, Home, navegação e UX. Os escopos são orientativos, não exclusividade sobre arquivos.
- Antes de editar, ler este documento, consultar o HEAD atual da integração, o SHA efetivamente implantado em homologação (não confundir configuração staged com deployment ativo), os PRs e as mudanças concorrentes. Criar branch de trabalho a partir da integração atual.
- Não usar force-push, reset destrutivo ou substituir arquivos inteiros por versões antigas. Revisar diffs a partir do ancestral comum e integrar alterações concorrentes por trechos ou commits, preservando o comportamento de ambas as frentes.
- Usar PRs pequenos e rastreáveis. Antes de merge, confirmar HEAD e base, resolver divergências, executar regressões de ambos os escopos no candidato exato. Não incorporar PRs experimentais sem revisão.
- Antes de preparar deploy, conferir novamente o commit efetivamente implantado, os PRs/branches recentes dos dois chats, os arquivos modificados e alterações staged. Se outro chat tiver publicado mudanças, integrar e revalidar; se houver trabalho não enviado ao GitHub, ele não pode ser verificado automaticamente. Não aplicar staged de outro chat.
- Homologação: publicar somente a versão consolidada, após autorização expressa do usuário para o SHA exato e verificação de alterações staged não destrutivas. Uma publicação por vez; nenhuma publicação concorrente. Preservar produção, dados, volumes, licenças e custos. Manter SHA anterior para rollback autorizado.
- Registrar em cada PR: base, HEAD, escopo, alterações preservadas da outra frente, testes/resultados, riscos/pendências e SHA candidato. A aprovação física continua necessária.
- Marco de referência: `f0e6a89f3a22fdf0a89d7c728b099f0cbf311d35` contém as correções Live Premium do Chat 1 e as correções de navegação do Chat 2 até `e9d3adcd5ec4f9cfb6a5b47a37c69ca4edc77369`. CI 48230078554 aprovado; conteúdo do merge idêntico ao HEAD testado. Na data deste registro, f0e6a89 está preparado, mas não publicado.
