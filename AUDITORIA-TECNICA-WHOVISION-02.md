# WhoVision — ciclo de engenharia 02: autenticação e concorrência
## Base validada
998da5ad9d56103dffce86bb9faa46e9794925ef — seis grupos aprovados, execuções GitHub Actions 47975620518 e 47975620631. Os problemas de JSON, CSRF e foco mobile do ciclo 01 passaram na revisão integral.

## Inspeção e achados
- Revisados endpoints de Pix, faturamento, crédito, mensalidade, migração de DNS, convites, modalidades, sub-revendas, gestão de contas e autorização de clientes, além das rotinas billing_scope, billing_change e parent_of em credits.py.
- Operações financeiras examinadas conferem escopo do credor e, em diversas rotas, geração da conta dentro de transações. A revisão não constitui prova integral de segurança ou de concorrência em todos os endpoints.
- Login mantinha BEGIN IMMEDIATE durante scrypt e verificação de credenciais. Isso poderia bloquear escritores SQLite durante autenticação de revenda, inclusive tentativa rejeitada. Não foi medido impacto em produção.
- Login e rota administrativa legada de cadastro de revendas convertiam senha de JSON para texto implicitamente. Cadastro inicial do administrador não verificava colisão com e-mail de revenda preexistente.

## Implementação
- server.py, commit cf92f924f98c17e6ac6b9fc5f3e6294e28dab701: exigir credenciais textuais; verificar senha fora do bloqueio de escrita; confirmar identidade da revenda (grupo, e-mail, salt, hash, geração e estado) após verificação; reservar transação imediata para cadastrar a identidade inicial, verificando colisão e concorrência. Sessões continuam sujeitas à verificação da geração em requisições seguintes.
- test_catalog_api.py, commit 275a13f69520c5e034229ed4886a05ad34ea8b2b: regressões de tipo de senha/e-mail, colisão de identidade inicial, concorrência de suspensão durante login. O teste de concorrência usa eventos sincronizados e banco descartável, não dados reais.
- Nenhuma mudança de interface, regra de modalidade, Pix, licença, esquema de banco, domínio ou configuração de produção.

## Estado de validação
Revisão funcional 275a13f69520c5e034229ed4886a05ad34ea8b2b. Execuções 47976833502 e 47976833542. Na consulta antes do registro, protocolo MSX e migração de produção passaram; demais grupos em execução. Não afirmar aprovação da revisão nova até confirmar todas as conclusões.
A correção reduz a duração do bloqueio de escrita por construção; não equivale a benchmark de latência ou capacidade.

## Pendências prioritárias
1. Confirmar CI da revisão funcional e documental; corrigir qualquer regressão.
2. Revisar concorrência das demais operações de escrita, limites de autenticação atrás do proxy e política de mensagens/segredos. Confirmar isolamento financeiro em testes específicos.
3. Preparar recuperação por backup real e verificado sem Windows. Ausência de backup de volume registrada nos dois serviços no ciclo 01, quatro alterações pendentes na homologação e verificação HTTPS ainda são bloqueadores de promoção.
4. Continuar acabamento visual e player, com evidência física de TV/MSX e comparação com referências aprovadas.
