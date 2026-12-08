# Auditoria técnica WhoVision — ciclo 01 — 07/12/2026 (Bahia)
Escopo: auditoria inicial transversal, não certificação completa nem pentest. Revisão de referência aprovada: 2196015d141e62007c806f0dbaad441150d8a5ce; seis grupos de CI aprovados nas execuções 47973857687 e 47973857799. Revisão funcional ao encerrar as correções deste ciclo: 093f3924585f75ba4e86891f28255f224b9f1331.

## Evidências examinadas
- server.py: roteamento HTTP, sessão, login, isolamento de clientes, origem, corpo HTTP, backup, componentes embutidos e tratamento de exceções.
- catalog_jobs.py: validação de URL, resolução de origem pública e limite de tempo de leitura; xtream_direct.py: cache segregado e resolução de conteúdo autorizado; source_vault.py: AES-GCM; secure_backup.py: verificação autenticada de dois SQLite.
- credits.py e pix_payload.py: inventário das rotinas financeiras e de escopo, confrontado com a cobertura existente em test_catalog_api.py. Não foi feita revisão linha por linha de todas as operações financeiras.
- requirements.txt, Dockerfile, build_media_assets.sh e workflows: dependências de execução, compilação, motores de mídia com versões fixas, testes de servidor/navegador/MSX, escala e migrações. Não foi localizado railway.toml na branch consultada; configuração do Railway consultada diretamente.
- Infraestrutura: leitura de ambos os serviços Railway e das zonas Cloudflare acessíveis; não foram lidos valores de segredos nem alteradas configurações.

## Achados e ações
| Prioridade | Achado | Situação |
|---|---|---|
| P0 lançamento | Railway: nenhum backup de volume registrado nos dois serviços, sem agendamentos; não há evidência de restauração de um backup real externo. | Bloqueia promoção. Obter backup protegido, validar restauração isolada e estratégia para a chave de origem, sem exibir segredos. |
| P0 lançamento | Homologação whovision-teste tem 4 mudanças pendentes (STAGED); produção msx está live sem alterações pendentes. Ambos têm último deployment SUCCESS e volume /data de 500 MB. | Não aplicar patch. Revisar diff e capacidade antes de autorização. SUCCESS não demonstra saúde HTTP. |
| P1 | JSON aceitava chaves repetidas, NaN/Infinity e números com expoente que resulta em infinito; aninhamento excessivo e Unicode malformado podiam causar falhas. | Corrigido no servidor: media type exato, UTF-8, chaves únicas, números finitos, profundidade máxima 64, rejeição de surrogates isolados, mensagem genérica. |
| P1 | Formulário de backup aceitava prefixos de media type e não validava explicitamente unicidade/conjunto de campos. | Corrigido; preserva HTTP 403 para CSRF ausente ou inválido. Testes de duplicidade, media type e CSRF não ASCII adicionados. |
| P1 | Regressão real no foco do menu lateral mobile (execução 47974734840): botão Início não focado ao abrir. | Corrigido: transição apenas de transform, foco após quadro de renderização, retorno ao acionador real (Mais ou menu superior), testes para ambos. |
| P1 | Cloudflare: whovision.online ativa; app.whovision.online CNAME para Railway com proxy desativado. whovision.com.br não localizada nas zonas acessíveis. | Não afirmar que WAF/proxy protege o app. Verificar roteamento, TLS e estratégia de segurança sem alterações automáticas. |
| P1 | Consultas públicas /health e /msx/start.json não acessíveis pela ferramenta de verificação externa nesta sessão. | Estado HTTP/TLS real não confirmado; não equivale a indisponibilidade comprovada. |
| P1 | Homologação física do MSX, reprodução prolongada, comparação com vídeos de referência e validação visual real ainda não encerradas. | Testes automatizados não substituem aceitação física. |
| P2 | server.py concentra roteamento e três interfaces extensas embutidas; arquitetura já possui módulos de catálogo, créditos, Pix, backup e cofre. | Planejar extração incremental de assets/handlers com testes de paridade; não reescrever nem alterar layout neste ciclo. |
| P2 | cryptography usa faixa de versões, qrcode e bibliotecas de mídia usam versões fixadas; imagens-base não fixadas por digest. | Avaliar dependências, SCA, reprodutibilidade e política de atualização. Não afirmar ausência de CVEs. |
| P2 | SQLite persistente, sessões e limites em memória; testes de escala não demonstram capacidade multi-instância ou número de usuários simultâneos em produção. | Medir uso real, contenção e recuperação; não migrar banco ou multiplicar instâncias sem projeto e autorização. |

## Alterações e testes
- server.py: e0e0999, cc3b60d, b610a4e.
- test_catalog_api.py: 79d3041, 3514d30.
- test_secure_backup.py: 60fbda7.
- test_browser_e2e.py: 093f392.
- REQUISITOS-PERMANENTES-WHOVISION.md: processo permanente de engenharia.
- Primeira rodada 47975045439: 83 testes de servidor executados, falharam três asserções (profundidade, efeito na contagem de dispositivos e contrato CSRF); causa revisada e correções incorporadas, não ocultar regressões.
- Revisão funcional 093f392: no momento da consulta, MSX e ambas as migrações aprovados; servidor, navegador e escala ainda em execução (47975432893 e 47975432906). Não promover até confirmação de todos.
- Sem alteração de banco, produção, DNS, custos adicionais ou alteração do layout cinematográfico nesta etapa.

## Continuidade prioritária
1. Consultar CI da revisão funcional e da revisão documental atual; corrigir falhas reais e consolidar candidato apenas quando todos os grupos forem aprovados.
2. Completar revisão de autorização concorrente, operações de revenda/Pix, entrada de URLs e política de segredos/dependências. Criar testes de regressão específicos.
3. Preparar caminho de backup/restauração verificável pela nuvem sem Windows. Nunca restaurar sobre banco existente durante validação; preservar chave de criptografia de origem fora de logs.
4. Validar destino e HTTPS, rever as quatro alterações pendentes e a estratégia de rollback antes de publicação autorizada.
5. Retomar acabamento premium e player em nuvem, comparar referências aprovadas e colher evidência física do MSX em TV; manter administração mobile e trilhos pessoais.

A auditoria continua por ciclos; nenhum selo de segurança absoluta, conclusão integral ou aprovação física é concedido.
