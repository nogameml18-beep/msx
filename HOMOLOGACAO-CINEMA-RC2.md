# WhoVision Cinema RC2 — roteiro de homologação
Candidato congelado: c06cd42ec4cd9eb3b76320133ec8a7e025dde226 (homologacao-cinema-c06cd42).
CI: https://github.com/nogameml18-beep/msx/actions/runs/47743890168 — servidor, navegador e protocolo nativo aprovados.
A aprovação de CI não substitui testes em aparelhos físicos.

## Preparação segura
- Preferir serviço isolado, banco novo, volume próprio e credenciais exclusivas; não copiar credenciais de produção.
- Usar somente catálogos e mídias autorizados, com contas de teste.
- Confirmar custo e capacidade de provisionamento antes de criar serviço adicional.
- Não aplicar alterações pendentes no ambiente existente antes de verificar backup e revisar o diff.
- Se for reutilizar o ambiente existente, exportar backup criptografado pelo painel administrativo, guardar fora do servidor e verificar localmente com `python secure_backup.py --verify-only arquivo.wvbackup`. Validar restauração apenas em ambiente descartável.
- Confirmar SHA implantado, HTTPS e endpoint /msx/start.json antes de iniciar.
- Nunca registrar senhas, URLs assinadas, tokens ou PINs nos resultados.

## Casos de aceite (todos pendentes de teste físico)
| ID | Cenário | Resultado exigido |
|---|---|---|
| TV01 | Entrada por parâmetro de inicialização MSX | Abre aplicação nativa sem erro |
| TV02 | Dispositivo pendente, ativo, vencido e bloqueado | Liberação correta; estados não autorizados sem acesso ao catálogo |
| TV03 | Home em TV 1080p e, quando disponível, 4K | Layout horizontal legível, sem cortes, navegação por controle remoto |
| TV04 | Carrossel opcional | Alterna destaques aproximadamente a cada 12 s; anterior/próximo e saída funcionam |
| TV05 | Filmes e séries | Capas proporcionais, ordenação, categorias e paginação sem sobreposição |
| TV06 | Ao vivo | Logos proporcionais, abertura e troca de canais autorizados |
| TV07 | Temporadas e episódios | Ordem correta, paginação e retorno à página original |
| TV08 | Dois perfis no mesmo aparelho | Favoritos, progresso e vistos separados |
| TV09 | Atualizar lista com êxito e falha | Mantém provedor; em falha mantém último catálogo válido |
| TV10 | Minhas listas | Apenas listas autorizadas; troca e retorno à Home |
| TV11 | Rede interrompida e restabelecida | Erro compreensível e recuperação sem autorização indevida |
| TV12 | Reprodução contínua de mídia autorizada por 60 min | Registrar travamentos, buffering, CPU e memória quando disponíveis |
| TV13 | Navegação repetida durante 30 min | Registrar latência percebida, falhas de foco e uso de recursos |
| TV14 | Retorno do player, suspensão e reabertura | Sem reprodução inesperada ou carrossel interrompendo o player |
| ADM01 | Login e gestão com contas de teste | Autorização por papel e isolamento hierárquico |
| ADM02 | Ativação, renovação e bloqueio de dispositivo de teste | Estados refletidos no app |
| ADM03 | Pix entre níveis de teste | Credor direto correto; confirmação manual; não executar pagamento real |

## Registro de evidências
Para cada caso registrar PASSOU / FALHOU / NÃO EXECUTADO, SHA, data, modelo de TV, versão MSX, tipo de rede e evidência sem dados pessoais. Medir latências com metodologia consistente; não afirmar compatibilidade universal a partir de uma TV.
Bloqueadores de lançamento: perda de dados, acesso não autorizado, falha de login, travamento recorrente, navegação inacessível, regressão de reprodução, divergência visual crítica ou backup/retorno não verificado.

## Publicação e retorno
Somente publicar em instância existente após aprovação explícita, backup validado, conferência de alterações pendentes e testes físicos. Registrar commit anterior e estratégia de retorno de código e banco; não presumir que rollback de código reverte migrações. Se a versão falhar, interromper promoção, preservar evidências e executar plano de retorno aprovado.
