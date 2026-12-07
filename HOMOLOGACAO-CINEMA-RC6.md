# WhoVision Cinema RC6 — Homologação em TV real

Revisão de aplicativo fixada: `90f71c0e5663b4263ac3e8387ff4a78da75bdf77`.
O lançador é separado da versão candidata; não altera o ambiente Railway.

## Preparação

- Windows com Git e Docker Desktop em modo de containers Linux.
- Execute somente em rede privada confiável. Utilize um catálogo descartável de mídia autorizada para o teste; não importe banco, backup, listas ou credenciais de produção.
- O teste local utiliza HTTP, sem criptografia. Não encaminhe a porta no roteador nem exponha o serviço à internet.
- Verifique se sua TV e o computador estão na mesma rede e se o MSX permite acesso HTTP local. O script não modifica firewall ou perfil de rede.

## Executar

Obtenha `testar-rc6-local.ps1` nesta branch, revise o conteúdo e abra PowerShell na pasta do arquivo.

```powershell
.\testar-rc6-local.ps1 -SmokeOnly
```

Para iniciar no próprio computador:

```powershell
.\testar-rc6-local.ps1
```

Para a TV, descubra o IPv4 local com `ipconfig` e substitua o endereço abaixo pelo IPv4 privado do computador:

```powershell
.\testar-rc6-local.ps1 -LanAddress 192.168.1.20
```

O script mostra o endereço administrativo, a senha temporária e o parâmetro MSX. Mantenha a janela aberta durante o teste. No MSX, anote o parâmetro anterior antes de substituí-lo pelo endereço local exibido. A compatibilidade depende da TV. Caso não conecte, confirme a rede e o firewall sem desativar proteções.

## Roteiro de aceitação física

| Caso | Resultado esperado |
|---|---|
| Ativação | MAC/código exibidos e dispositivo vinculado no painel local |
| Home | Menu apenas Início, Ao vivo, Filmes, Séries, Futebol e atalhos compactos |
| Engrenagem | Configurações ao lado do perfil |
| Controle remoto | Foco visível, setas e OK sem perda de navegação |
| Catálogo | Capas e categorias autorizadas, sem recortes HD/Full HD |
| Filme | Após assistir e voltar, o card mostra minuto e progresso; ao abrir, retoma |
| Série | Card mostra temporada e episódio reais; retoma o episódio correto |
| Favoritos | Pôster aparece em Meus favoritos após favoritar |
| Perfil novo | Não exibe histórico ou favoritos do perfil anterior |
| Retorno ao perfil | Recupera histórico e favoritos próprios |
| Conclusão | Título permanece em Visto por último como concluído |
| Limpeza | Histórico limpo não reaparece sem nova reprodução |
| Atualizar lista | Mantém a lista selecionada e informa resultado |
| Bloqueio | Dispositivo bloqueado perde acesso; desbloqueio restaura acesso |
| Banner automático | Navegação manual interrompe o modo automático sem retorno indevido |

Registre modelo da TV, versão MSX, resolução, fotos e resultado de cada caso. Não inclua códigos, tokens, senhas ou URLs privadas nas evidências.

Ao terminar, restaure o parâmetro MSX anterior e pressione Enter no PowerShell para parar o container. O volume isolado é mantido no modo interativo. O modo SmokeOnly remove apenas seu próprio container/volume descartável. Nenhum teste físico está declarado aprovado antes de execução real.

## Publicação

A aprovação automatizada da RC6 não autoriza deployment. Antes de substituir qualquer versão hospedada com dados existentes, exporte e valide o backup e obtenha autorização explícita de implantação.
