# RC1 — roteiro de recuperação e publicação em homologação

Candidato fixado: 98124d7862e45b8f3b78b83466981ef9ea3b40b0 (homologacao-cinema-98124d7). Não mudar produção.

## Evidências verificadas em 08/12/2026
- 93 testes Python do job 147750830858 passaram, incluindo download autenticado, senha errada, adulteração, restauração da licença, catálogo, dados financeiros e rejeição de chave de origem incorreta. Build e smoke test isolado aprovados no mesmo job.
- Backup lógico existente: /admin/backup, autenticação administrativa + CSRF, frase exclusiva, arquivo WVBACKUP1 autenticado por AES-GCM; exporta os dois SQLite. Verificador existente secure_backup.py, modo --verify-only, faz integrity_check e valida estrutura mínima dos dois bancos; não mantém cópia restaurada.
- Railway homologação: deploy d978432b-57ed-4ec7-bd47-e5e0ce76f50b SUCCESS, commit 26ef3f7, rollback disponível; patch antigo STAGED de WV_ADMIN_PASSWORD não aplicado; nenhum backup de volume listado. Consulta HTTP externa de /health e /msx/start.json não disponível via ferramenta desta sessão: estado Railway não equivale a teste externo ponta a ponta.

## Verificação privada no Windows
1. Entrar em https://app.whovision.online/admin e abrir /admin/backup. Se não houver acesso, resolver a alteração administrativa separadamente. Não repetir tentativas de senha indiscriminadamente.
2. Gerar arquivo .wvbackup, com frase secreta exclusiva de 16–256 caracteres. Guardar separadamente. Não subir backup, senha ou chave ao GitHub/chat.
3. Em cópia local confiável do repositório no candidato fixado, com Python e dependências já instaladas, executar:
   `python secure_backup.py "C:\\caminho\\whovision-backup.wvbackup" --verify-only`
   A frase será pedida de modo interativo. Registrar apenas aprovação, data e tamanho do arquivo, sem segredos. Se precisar de um ambiente Python isolado, usar venv; não instalar serviços de nuvem.
4. Preservar a chave WV_SOURCE_KEY original no ambiente Railway/armazenamento seguro, separadamente do backup. Não rotacionar nem divulgar. A verificação de integridade SQLite não prova que as fontes Xtream criptografadas são legíveis sem essa chave.
5. Para testar restauração offline, usar uma pasta nova e ambiente isolado: `python secure_backup.py "C:\\caminho\\whovision-backup.wvbackup" "C:\\caminho\\restauracao-teste-nova"`. Não apontar o servidor de produção ou de homologação para a pasta de teste. Teste de leitura de fontes protegidas exige a chave original em ambiente privado; não consultar provedores reais automaticamente.

## Decisão administrativa
Escolher explicitamente entre manter e aplicar a alteração de senha pendente separadamente, ou descartar apenas a alteração pendente, mantendo o valor ativo. Não incluir patch de credencial em publicação de código. Em seguida, verificar backup real ou obter exceção explícita restrita a esta RC1 de homologação. Rollback de código não substitui backup de dados.

## Publicação autorizada
Conferir novamente SHA, branch, volume, patch e ambiente; aplicar somente mudança de fonte da homologação. Verificar deploy, commit, DNS, HTTPS, /health, /msx/start.json e login legítimo; testar TV nativa, modo Cinema, dispositivo existente, lista autorizada, favoritos, retomada, EPG. Usar fixture/teste autorizado; não alterar clientes reais. Se regressão, parar e solicitar rollback de código quando necessário, sem restaurar bancos sobre dados ativos. Produção permanece separada.