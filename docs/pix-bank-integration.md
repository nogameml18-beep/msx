# Integração bancária individual — contrato interno

A integração permanece desativada. Não há webhook público nem conector de banco neste commit. A chave Pix por si só não permite verificar recebimentos.

O adaptador futuro precisa autenticar a conta do recebedor, verificar a propriedade da chave configurada, confirmar cada transação liquidada via API oficial e mapear o identificador estável de integração, txid, EndToEnd, centavos e data. A credencial precisa ser mantida fora do banco de dados de aplicação e isolada por credor. Nunca confiar em um status enviado pelo navegador ou em um webhook não verificado. O vínculo deve ser criado somente pelo adaptador verificado. O processamento deve usar BEGIN IMMEDIATE e commit atômico.

Somente códigos emitidos após o vínculo podem ser conciliados automaticamente. Alterar/desativar Meu Pix revoga o vínculo e exige novo onboarding. O identificador de integração não pode ser reutilizado por outro credor. Códigos antigos continuam potencialmente pagáveis no banco: encaminhar para revisão. Recebimentos sem correspondência, valores divergentes, duplicidade conflitante ou pagamentos manuais sem EndToEnd são registrados para revisão sem baixa. A confirmação efetiva registra o pagamento e mantém as regras existentes de quitação e desbloqueio.

Antes de produção: escolher instituição, implementar credenciais e adaptador, autenticação do webhook e consulta ativa ao banco, retentativas, fila de revisão e tratamento de estornos/devoluções. Testar em sandbox do PSP e validar com contas próprias dos recebedores. Nenhum adaptador é disponibilizado ao usuário neste estágio.
