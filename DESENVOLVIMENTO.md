# Como editar e compilar a tradução

## Ambiente

A compilação foi testada no Windows 11 de 64 bits com Python 3.13. Use o .NET Framework 4.8 com o compilador `csc.exe` em `%WINDIR%\Microsoft.NET\Framework\v4.0.30319` e as fontes Arial Negrito e Palatino Linotype. O gerador de rótulos roda em 64 bits para reproduzir a rasterização da referência. O instalador e o iniciador são de 32 bits para manter a compatibilidade com o jogo e o decodificador Bink.

Use uma cópia própria da edição GOG em inglês. Extraia o projeto em um diretório separado da instalação em inglês. A partir da raiz do repositório, execute no PowerShell os comandos abaixo, ajustando `$jogo` à sua pasta.

```powershell
$jogo = 'C:\GOG Games\Crusaders of Might and Magic'
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -B ferramentas\compilar.py $jogo
```

O comando produz `dist\CMM-PTBR-0.6.1-Setup.exe` e `dist\SHA256SUMS.txt`. Para recompilar sem substituir a saída anterior, passe um novo diretório com `--saida`. Os executáveis gerados pelo compilador clássico podem diferir entre compilações. A soma publicada vale para o arquivo distribuído naquela release.

### Auditoria opcional

```powershell
& .\.venv\Scripts\python.exe -B ferramentas\compilar.py $jogo --saida build\instalador --relatorio build\relatorio
```

Essa opção também valida 181 recursos do diário por meio de `LoadStringA` e `LoadStringW`. A verificação ANSI pressupõe a página de códigos Windows-1252. Os relatórios locais incluem os textos originais extraídos para comparação. Mantenha-os fora da distribuição.

## Onde editar

Os arquivos em [ptbr](ptbr) usam UTF-8. Nos arquivos TXT, preserve o identificador antes do primeiro espaço. Mantenha os marcadores de formato, como `%s` e `%d`, na mesma ordem. Uma quebra de linha nos recursos do Windows pode ser representada por `\n`. Os campos de tamanho fixo e os caracteres disponíveis são verificados durante a compilação.

| Arquivo | Função |
| --- | --- |
| `falas.txt` e `falas_*.txt` | Legendas de diálogo por identificador. A entrada 1508 concatena 807 e 808, e 1509 repete 808. |
| `mensagens.txt` | Dicas e mensagens no cenário |
| `diario.txt` e `interface.txt` | Narrativas, objetivos, menus e outros textos do executável |
| `config.txt` e `janelas.txt` | Recursos e caixas de diálogo do configurador |
| `diretos.txt` | Mensagens com espaço limitado no executável |
| `nomes.tsv` e `itens.txt` | Chave interna e nome visível separados por tabulação. Para os cinco campos de nome já existentes, prevalece a tradução de `itens.txt`. |
| `abertura.tsv` | Início e fim em segundos, seguidos do texto. Use tabulações entre os campos e a barra vertical para dividir duas linhas. |

Os rótulos desenhados em mapas, botões e abas ficam em [arte/Rotulos.cs](arte/Rotulos.cs), nos métodos `World` e `Render`. Os fundos de apoio são `materiais.png` e `pergaminho.png`. As texturas originais são lidas da instalação local.

## Como funciona

1. [recursos.py](ferramentas/recursos.py) confere os 1.853 arquivos de [gog.sha256](ferramentas/gog.sha256). A lista contém somente caminhos relativos e hashes. Arquivos avulsos e configurações locais ficam fora do patch.
2. [traduzir.py](ferramentas/traduzir.py) cruza 1.336 entradas em português com o catálogo extraído do jogo. [cmm.py](ferramentas/cmm.py) gera os recursos em uma área temporária. A reconstrução preserva as chaves dos itens, as referências de áudio e a ordem das texturas.
3. A compilação executa os testes de [test_toolkit.py](ferramentas/test_toolkit.py) e a auditoria de [auditar.py](ferramentas/auditar.py). O empacotador calcula as diferenças XOR de sete arquivos e 37 entradas do ZIP de texturas, incluindo as duas fontes. As diferenças e as máscaras das legendas são comprimidas com DEFLATE.
4. [Instalador06.cs](instalador/Instalador06.cs) valida a base, monta uma cópia temporária e confere os resultados antes de publicar a pasta final. [Filme06.cs](instalador/Filme06.cs) gera localmente a abertura BIKf de 2.100 quadros, mantendo os pacotes de áudio originais. A geração pode ser desativada.

## Testes do instalador

```powershell
$exe = (Resolve-Path .\dist\CMM-PTBR-0.6.1-Setup.exe).Path
& .\.venv\Scripts\python.exe -B testes\test_instalador.py --instalador $exe --jogo $jogo --video
```

O teste cria e remove suas próprias cópias temporárias. Use um diretório temporário local curto e com espaço livre. A opção `--video` acrescenta uma segunda instalação com a abertura legendada. Para comparar uma reconstrução com uma referência da mesma tradução, adicione `--referencia 'C:\Jogos\CMM-PTBR'`. A comparação considera o conteúdo descompactado de cada uma das 2.045 entradas do ZIP.

No jogo, confira o sincronismo da abertura, as variantes dos botões ao passar o mouse, os itens no inventário com **I** e as páginas do diário com **F2**. Os testes automatizados não avaliam a campanha em todas as resoluções.

### Linha de comando

O executável abre a interface gráfica quando iniciado sem argumentos. Para aguardar a conclusão de um executável gráfico no PowerShell, redirecione sua saída para `Out-Host`.

```powershell
& $exe --verificar $jogo | Out-Host
if ($LASTEXITCODE -ne 0) { throw 'Base incompatível.' }
& $exe --instalar $jogo 'C:\Jogos\CMM-PTBR-0.6.1' --sem-video | Out-Host
```

Use `--perfil 'C:\Jogos\CMM-Anterior'` para importar outro perfil durante a instalação. Omita `--sem-video` para gerar a abertura legendada. Os códigos de saída são 0 para sucesso, 1 para falha e 64 para argumentos inválidos.
