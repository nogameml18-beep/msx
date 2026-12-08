# WhoVision — ciclo 14: continuidade das listas pessoais
## Base
140237a5bd7483357a799feafb636ff586944c5c (ciclo 13): seis grupos aprovados (48067095934, 48067095964). Mantidos os requisitos permanentes e o fluxo de homologação exclusivamente em nuvem.

## Implementação
- server.py (0d136d1, faecc41): consolida as quatro listas pessoais (Favoritos, Assistir mais tarde, Continuar assistindo, Vistos por último) em uma rotina compartilhada. Mantém paginação de 40 registros e apresentação já existente; exibe indicador de página quando necessário. Limita a página ao intervalo válido, restaura foco por chave do registro, e se o registro tiver sido removido usa o vizinho mais próximo. Na remoção direta em Assistir mais tarde utiliza o índice atual do registro, inclusive se houve reordenação. Lista vazia foca Início. Mensagens de confirmação/erro e estado vazio não são botões. Referências de retorno são temporárias e usam a proteção existente por dispositivo, lista, revisão, modo e perfil. Não altera conteúdo persistente dos registros, regras financeiras ou licenças.
- test_msx_plugin.cjs (1574e7a, de66b49): fixture descartável de 41 registros; testa última entrada de página, falha de escrita, remoção repetida, remoção de favorito durante preparação, retorno a histórico reordenado, retorno a Vistos por último e isolamento de dispositivo. Primeira rodada MSX (147482973699) falhou por seleção de bucket de outro perfil na fixture; corrigida para derivar o escopo exato do perfil ativo e repetida.

## Evidências
de66b49a416ed162b48f271ced80ef5068cd2761: protocolo MSX aprovado (48068196275, job 147483680817). Demais gates devem ser confirmados na mesma revisão (48068196275 e 48068196315). Teste de protocolo usa simulação; não demonstra comportamento físico de foco/paginação em todos os aparelhos. Nenhum benchmark ou comparação visual direta com os vídeos de referência nesta rodada.
Sem deploy, alteração de produção, custo adicional, mudanças de esquema ou dependência de Windows.

## Continuidade
1. Confirmar seis grupos da revisão funcional e documental, corrigir falhas.
2. Revisar navegação dos trilhos pessoais da Home e consistência de metadados/progresso com as listas completas. Preservar histórico concluído e escopo de perfil.
3. Consolidar candidato aprovado para homologação física em nuvem, revisar patch Railway pendente e backup/rollback conforme HOMOLOGACAO-NUVEM-WHOVISION.md. Não aplicar alterações críticas sem autorização.
