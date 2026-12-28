# Crusaders of Might and Magic em português do Brasil

Tradução não oficial para a edição **GOG em inglês de PC (1.0.0.1)**. O instalador cria uma cópia independente em português e mantém as vozes originais em inglês.

**[Baixar o instalador para Windows · v0.6.1](https://github.com/ViniciusGama31/crusaders-of-might-and-magic-pt-br/releases/download/v0.6.1/CMM-PTBR-0.6.1-Setup.exe)** · [Notas da versão e SHA-256](https://github.com/ViniciusGama31/crusaders-of-might-and-magic-pt-br/releases/tag/v0.6.1)

## Como instalar

Você precisa do jogo instalado, do .NET Framework 4.8 no Windows e de **2,3 GB livres** para incluir a abertura legendada. O instalador funciona offline. Python só é necessário para quem deseja recompilar o projeto.

1. Feche o jogo e abra `CMM-PTBR-0.6.1-Setup.exe`.
2. Em **Jogo original em inglês**, selecione a pasta da edição GOG que contém `crusaders.exe`. O instalador verifica se os arquivos são compatíveis.
3. Em **Nova pasta da tradução**, escolha um destino que ainda não exista, fora do jogo original. Um exemplo é `C:\Jogos\CMM-PTBR-0.6.1`, se a pasta `C:\Jogos` já existir. Use um caminho local de até 89 caracteres para que o jogo encontre as vozes.
4. Se quiser continuar uma campanha de outra cópia, marque **Importar salvamentos** e indique a pasta que contém `Gamers`. Por padrão, o instalador copia o perfil da instalação em inglês.
5. Clique em **Instalar tradução**. Gerar a abertura legendada leva cerca de três minutos. Se preferir manter a abertura original, desmarque a opção antes de instalar.
6. Na pasta nova, abra **`Jogar_PTBR.exe`**. Mantenha a janela ativa até o menu para que o jogo reconheça o teclado.

<details>
<summary>Ver a janela do instalador</summary>

![Janela do instalador com exemplos de pastas de origem e destino](arte/instalador.png)

</details>

## O que está traduzido

| Parte do jogo | Conteúdo |
| --- | --- |
| Diálogos e abertura | 860 legendas de falas e 31 trechos opcionais na introdução |
| Diário | Objetivos, abas e 61 narrativas |
| Inventário | 156 nomes de itens, mensagens de coleta e textos de uso |
| Interface | Menus, mapas, botões, mensagens e configurador de vídeo |
| Fontes | Caracteres acentuados nas duas fontes do jogo |

## Salvamentos e retorno ao inglês

Cada cópia mantém seu próprio progresso. A importação copia os arquivos `.sav` e `.cfg` de `Gamers` e a configuração gráfica `gfxdll.cfg` quando disponível. As cópias não se sincronizam.

Para voltar ao inglês, inicie o jogo pela instalação original. Se quiser remover a tradução, guarde primeiro a pasta `Gamers` da cópia em português e depois remova somente a pasta criada pelo instalador.

## Compatibilidade e suporte

- **Arquivo ausente ou versão incompatível** — confirme se escolheu a edição GOG em inglês sem modificações. Uma instalação já traduzida não serve de origem.
- **Falha ao gerar a introdução** — tente novamente com a opção de legendar a abertura desmarcada. As demais legendas continuam em português.
- **Teclado sem resposta** — feche a sessão e abra `Jogar_PTBR.exe` outra vez, mantendo o foco na janela durante a abertura.

Esta é uma versão de teste sem assinatura digital. A campanha completa ainda precisa de revisão em jogo. Para [relatar um problema](https://github.com/ViniciusGama31/crusaders-of-might-and-magic-pt-br/issues), indique a versão, a tela ou missão e os passos para reproduzir o erro. Evite anexar arquivos do jogo ou dados pessoais.

## Código-fonte

Os [catálogos de tradução](ptbr), o [gerador de rótulos](arte/Rotulos.cs), as [ferramentas](ferramentas) e o [instalador](instalador) estão disponíveis neste repositório. O [guia de desenvolvimento](DESENVOLVIMENTO.md) explica como editar, recompilar e testar uma versão.

Projeto de [ViniciusGama31](https://github.com/ViniciusGama31). O pacote contém as diferenças da tradução, o iniciador e os recursos de legendas. O jogo, seus executáveis originais, bibliotecas, áudio e vídeo devem vir da instalação do jogador.
