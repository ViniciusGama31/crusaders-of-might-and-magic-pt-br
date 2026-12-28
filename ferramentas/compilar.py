"""Recompila a tradução editável e produz um instalador offline para Windows."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from auditar import audit
from cmm import build, outside_source
from cmm_textures import export_ui
from recursos import hash_arquivo, inventario, legendas, patch
from traduzir import merge


RAIZ = Path(__file__).resolve().parents[1]
NOME = "CMM-PTBR-0.6.1-Setup.exe"


def compilar(jogo, saida, relatorio):
    jogo = jogo.resolve(strict=True)
    saida = outside_source(jogo, saida)
    if saida.exists():
        raise ValueError("Escolha uma pasta de saída nova com --saida.")
    if not (jogo / "crusaders.exe").is_file():
        raise ValueError("Informe a pasta do jogo em inglês, onde está crusaders.exe.")
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
    if not csc.is_file():
        raise FileNotFoundError(f"Compilador do .NET Framework ausente: {csc}")

    def csharp(destino, fontes, recursos=(), renderizador=False):
        # A arte original usa o arredondamento de 64 bits. O Bink da GOG é de 32 bits.
        plataforma = "x64" if renderizador else "x86"
        opcoes = ["/nologo", f"/platform:{plataforma}", "/codepage:65001", "/optimize+",
                  "/target:exe" if renderizador else "/target:winexe", f"/out:{destino}",
                  "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll",
                  "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll"]
        opcoes.extend(f"/resource:{caminho},{nome}" for caminho, nome in recursos)
        subprocess.run([csc, *opcoes, *(RAIZ / fonte for fonte in fontes)], cwd=RAIZ, check=True)

    print("Verificando os arquivos da GOG…", flush=True)
    arquivos = inventario(jogo)
    saida.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".cmm-", dir=saida.parent) as temporario:
        tmp = Path(temporario)
        catalogo = tmp / "catalogo.jsonl"
        arte = tmp / "arte"
        jogo_pt = tmp / "traducao"
        merge(jogo, catalogo)
        export_ui(jogo, tmp / "originais")
        csharp(tmp / "Rotulos.exe", ["arte/Rotulos.cs"], renderizador=True)
        subprocess.run([tmp / "Rotulos.exe", tmp / "originais", RAIZ / "arte/materiais.png", arte],
                       check=True)
        build(jogo, catalogo, jogo_pt, fonts=True, textures=arte, item_labels=True)
        subprocess.run([sys.executable, "-B", RAIZ / "ferramentas/test_toolkit.py",
                        "--source", jogo, "--build", jogo_pt, "--probe", catalogo], check=True)
        audit(jogo, catalogo, jogo_pt, arte, tmp / "auditoria")
        if relatorio:
            from questbook import check
            check(jogo, catalogo, jogo_pt, tmp / "auditoria/diario.csv")

        print("Gerando o instalador…", flush=True)
        (tmp / "legendas.bin").write_bytes(legendas())
        (tmp / "patch.bin").write_bytes(patch(jogo, jogo_pt, arquivos))
        iniciador = tmp / "Jogar_PTBR.exe"
        csharp(iniciador, ["instalador/Iniciar06.cs", "instalador/Versao.cs"])
        pacote = tmp / "pacote"
        pacote.mkdir()
        instalador = pacote / NOME
        csharp(instalador, ["instalador/Instalador06.cs", "instalador/Filme06.cs",
                           "instalador/Janela06.cs", "instalador/Versao.cs"],
               [(tmp / "legendas.bin", "Legendas"), (tmp / "patch.bin", "Patch"),
                (iniciador, "Iniciar")])
        (pacote / "SHA256SUMS.txt").write_text(
            f"{hash_arquivo(instalador)}  {NOME}\n", encoding="ascii", newline="\n")
        if relatorio:
            # Os CSV contêm também os textos em inglês. Não fazem parte do pacote.
            relatorio = outside_source(jogo, relatorio)
            if relatorio.exists() or saida in relatorio.parents or relatorio in saida.parents or relatorio == saida:
                raise ValueError("Use uma pasta nova e separada para o relatório.")
            relatorio.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(tmp / "auditoria", relatorio)
        pacote.rename(saida)
    print(f"Instalador pronto em {saida / NOME}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("jogo", type=Path, help="Pasta da edição GOG em inglês")
    p.add_argument("--saida", type=Path, default=RAIZ / "dist", help="Nova pasta de distribuição")
    p.add_argument("--relatorio", type=Path, help="Verificar o diário nas APIs do Windows e exportar os CSV")
    args = p.parse_args()
    try:
        compilar(args.jogo, args.saida, args.relatorio)
    except (ValueError, OSError, subprocess.CalledProcessError) as erro:
        p.exit(1, f"Falha na compilação: {erro}\n")
