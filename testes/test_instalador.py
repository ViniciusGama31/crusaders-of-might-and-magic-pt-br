"""Exercita a CLI do instalador em pastas descartáveis, sem iniciar o jogo."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile


ABERTURA = "Media/Movies/CMMIntro.bik"
TEXTURAS = "Textures/textures.zip"
ALTERADOS = (
    "crusaders.exe", "CMMConfig.exe", "script/data.czx", "script/items.ctx",
    "script/messages.ctx", "Media/Fonts/smallfont.txt", "Media/Fonts/largefont.txt",
)


def conferir(condicao, mensagem):
    if not condicao:
        raise AssertionError(mensagem)


def sha256(arquivo):
    with arquivo.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def executar(instalador, *argumentos, esperado=0):
    print(*argumentos, flush=True)
    resultado = subprocess.run([instalador, *argumentos], timeout=1200, capture_output=True)
    conferir(resultado.returncode == esperado,
             f"Código {resultado.returncode}, esperado {esperado} para {argumentos[0]}\n"
             + resultado.stderr.decode(errors="replace"))


def comparar_texturas(copia, referencia):
    # A compressão pode variar entre versões do .NET. Compare o conteúdo de cada entrada.
    with ZipFile(copia / TEXTURAS) as novo, ZipFile(referencia / TEXTURAS) as anterior:
        conferir(novo.namelist() == anterior.namelist(), "Índice de texturas divergente")
        for a, b in zip(novo.infolist(), anterior.infolist()):
            with novo.open(a) as f, anterior.open(b) as g:
                conferir(hashlib.file_digest(f, "sha256").digest() ==
                         hashlib.file_digest(g, "sha256").digest(), f"Textura divergente: {a.filename}")


def instalar(instalador, jogo, referencia, video, pasta):
    perfil = pasta / "perfil"
    destino = pasta / "PT-BR"
    (perfil / "Gamers").mkdir(parents=True)
    dados = {"Gamers/teste.sav": b"campanha", "Gamers/latest.cfg": b"teste", "gfxdll.cfg": b"video"}
    for nome, valor in dados.items():
        (perfil / nome).write_bytes(valor)
    (perfil / "Gamers/ignorar.txt").write_bytes(b"fora do perfil")
    opcoes = [] if video else ["--sem-video"]
    executar(instalador, "--instalar", jogo, destino, "--perfil", perfil, *opcoes)

    for nome, valor in dados.items():
        conferir((destino / nome).read_bytes() == valor, f"Falha na importação de {nome}")
        conferir((perfil / nome).read_bytes() == valor, f"Perfil alterado em {nome}")
    conferir(not (destino / "Gamers/ignorar.txt").exists(), "Arquivo indevido no perfil")
    for nome in ("data.czx", "messages.ctx", "textovy soubor.txt"):
        conferir(not (destino / nome).exists(), "Arquivo de outra tradução copiado na raiz")
    conferir((destino / "Jogar_PTBR.exe").stat().st_size > 0, "Iniciador vazio")
    conferir(sha256(destino / "crusaders.exe") == sha256(destino / "cmm_ptbr06.exe"),
             "Cópia do executável divergente")
    for nome in ALTERADOS:
        conferir(sha256(destino / nome) != sha256(jogo / nome), f"Arquivo sem tradução: {nome}")
    mudou = sha256(destino / ABERTURA) != sha256(jogo / ABERTURA)
    conferir(mudou == video, "Abertura incompatível com a opção escolhida")
    if referencia:
        arquivos = (*ALTERADOS, "cmm_ptbr06.exe")
        if video:
            arquivos += (ABERTURA,)
        for nome in arquivos:
            conferir(sha256(destino / nome) == sha256(referencia / nome), f"Divergência em {nome}")
        comparar_texturas(destino, referencia)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instalador", type=Path, required=True)
    parser.add_argument("--jogo", type=Path, required=True, help="Pasta em inglês da GOG")
    parser.add_argument("--referencia", type=Path, help="Cópia PT-BR para comparação")
    parser.add_argument("--video", action="store_true", help="Também gerar a abertura legendada")
    args = parser.parse_args()
    instalador = args.instalador.resolve(strict=True)
    jogo = args.jogo.resolve(strict=True)
    referencia = args.referencia.resolve(strict=True) if args.referencia else None
    tmp = Path(tempfile.gettempdir()).resolve()
    for base in (jogo, referencia):
        if base and tmp.is_relative_to(base):
            parser.error("Defina TMP fora das instalações do jogo.")
    if len(str(tmp / "cmm-12345678/PT-BR")) > 89:
        parser.error("Defina TEMP e TMP como uma pasta local mais curta para os testes.")

    originais = {nome: sha256(jogo / nome) for nome in (*ALTERADOS, TEXTURAS, ABERTURA)}
    with tempfile.TemporaryDirectory(prefix="cmm-", dir=tmp) as local:
        pasta = Path(local)
        destino = pasta / "PT-BR"
        executar(instalador, "--verificar", jogo)
        conferir(not any(pasta.iterdir()), "A verificação gravou arquivos")
        executar(instalador, "--instalar", jogo, jogo / "CMM-PTBR-teste", "--sem-video", esperado=1)
        if referencia:
            executar(instalador, "--verificar", referencia, destino, esperado=1)
            conferir(not any(pasta.iterdir()), "A base incompatível deixou arquivos")
        destino.mkdir()
        sentinela = destino / "preservar.txt"
        sentinela.write_bytes(b"original")
        executar(instalador, "--instalar", jogo, destino, "--sem-video", esperado=1)
        conferir(list(destino.iterdir()) == [sentinela] and sentinela.read_bytes() == b"original",
                 "O instalador modificou um destino ocupado")

    # Liberar a primeira cópia antes de reservar espaço para o vídeo.
    for video in ([False, True] if args.video else [False]):
        with tempfile.TemporaryDirectory(prefix="cmm-", dir=tmp) as local:
            instalar(instalador, jogo, referencia, video, Path(local))
    for nome, valor in originais.items():
        conferir(sha256(jogo / nome) == valor, f"Original alterado: {nome}")
    print("Testes de integração do instalador concluídos com sucesso.")


if __name__ == "__main__":
    main()
