# Proteção opcional do MAC no painel

Na ativação, **Senha do MAC (opcional)** só tem efeito se preenchida. No cadastro do cliente, a seção **Proteção do MAC** permite criar, substituir ou remover a senha. A TV continua usando seu vínculo autorizado, sem exibir ou pedir a senha administrativa.

A autorização do painel continua valendo: a senha é uma verificação adicional, não dá acesso a clientes de outra revenda nem a privilégios de administrador. O titular é a conta de painel que configurou a senha; uma sessão delegada não recebe a dispensa do titular. Se uma conta já tiver acesso autorizado ao cliente, o painel pede a senha em campo mascarado antes de confirmar certas alterações. A senha incorreta devolve 403, sem mudar proprietário, lista ou licença. Tentativas repetidas recebem 429; isso não interrompe o acesso já autorizado da TV.

A proteção usa a identidade canônica do registro, seja a entrada por código interno, MAC do MSX ou MAC Android reconhecido. A migração cria uma tabela separada e idempotente, sem alterar registros de clientes, carteira, créditos ou histórico. Só são persistidos o identificador da conta titular, o salt aleatório e o verificador derivado por PBKDF2-HMAC-SHA256; a API de listagem informa apenas se a proteção está ativa. O backup criptografado inclui a tabela SQLite e restaura a proteção junto com o restante. Nunca informe a senha na URL.

## Homologação

1. Ative um cliente autorizado com uma lista M3U e configure uma senha. Faça também um teste grátis sem lista para conferir que a regra não mudou.
2. No cadastro protegido, use outra conta com escopo administrativo para tentar editar. Cancele primeiro; repita com senha incorreta; por último confirme a correta. Confira que só a tentativa autorizada altera o cadastro.
3. Sem compartilhar a senha com o aparelho, confira que a TV autorizada continua abrindo. Troque a senha no painel e valide que a anterior não libera mais mudanças.
4. Remova a proteção pelo cadastro e confirme o comportamento anterior. Em bancada, teste uma restauração de backup criptografado em pasta nova.
