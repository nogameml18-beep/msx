# WhoVision Cinema — ciclo 21: robustez das sessões administrativas

## Base confirmada
Ciclo 20, revisão 05ae1b475b95cfa5689fee1765e18acf6912196c: seis grupos aprovados nos runs 48081633467 e 48081633286. Base documental ed2b27206c29d350c31b8e1eadddaf112d7cd6dc.

## Implementação e revisão
- server.py (1ae9131): centraliza extração do cookie wv_session, rejeita múltiplos cabeçalhos, duplicidade do cookie, formato incompatível com token_urlsafe(32) e cabeçalhos excessivos (>8192 caracteres). Logout usa o mesmo parser e remove sessão sob lock antes de registrar evento delegado. Cookies válidos e política HttpOnly/SameSite/Secure existente preservados.
- Revogação imediata das sessões comuns de revenda de geração anterior após commit de reset de senha, alteração de conta, suspensão ou reativação. Limpeza atrasada não remove sessões de geração mais nova. Acesso delegado permanece revogado pela geração no banco, mas sua credencial de retorno administrativo continua válida até expiração original, conforme regra aprovada. Identidade de revendedor confere grupo, geração, habilitação e presença no registro de sessões após consulta; remove sessões comuns inválidas detectadas. Não é garantia de cancelamento de requisições que já passaram pela autorização.
- test_catalog_api.py (a7cce58): integração HTTP para cookies duplicados e logout, múltiplas sessões revogadas, capacidade recuperada, manutenção de retorno administrativo, e proteção de login de geração nova contra limpeza antiga.

## Evidências
Revisão funcional a7cce584616c65e19644fcbc3e915ddec409d9e9, workflows 48084130326 e 48084129650. Consulta: [{"name":"Media Station X native protocol","status":"completed","conclusion":"success"},{"name":"server","status":"in_progress","conclusion":null},{"name":"browser","status":"in_progress","conclusion":null},{"name":"scale","status":"in_progress","conclusion":null},{"name":"migration (production)","status":"completed","conclusion":"success"},{"name":"migration (homologation)","status":"completed","conclusion":"success"}].

## Limites e continuidade
Sem alteração de esquema, política de duração das sessões, infraestrutura, identidade visual ou regras comerciais. Nenhum custo adicional, deploy ou teste físico. Não é auditoria integral de segurança; próxima etapa: confirmar gates, examinar dependências e execução de auditoria automatizada de vulnerabilidades, validar cobertura de corrida de login/revogação e reforçar homologação com backup privado verificado. Sessões continuam em memória do processo, não distribuídas.
