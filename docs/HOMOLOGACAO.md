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
