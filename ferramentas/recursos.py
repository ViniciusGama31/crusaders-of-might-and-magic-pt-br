"""Gera os dois recursos embutidos no instalador, sem distribuir os originais."""
import hashlib
from pathlib import Path
import re
import struct
from zipfile import ZipFile
import zlib

from PIL import Image, ImageDraw, ImageFont

from cmm import INPUTS, fingerprints, verify_build


BASE = Path(__file__).resolve().parent
TEXTURAS = "Textures/textures.zip"


def hash_arquivo(caminho):
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


def inventario(jogo):
    # Uma lista fechada evita capturar arquivos pessoais ou mods na compilação.
    arquivos = {}
    for linha in (BASE / "gog.sha256").read_text("ascii").splitlines():
        sha, nome = linha.split("  ", 1)
        arquivo = jogo / nome
        if (nome in arquivos or not re.fullmatch("[a-f0-9]{64}", sha)
                or not arquivo.resolve().is_relative_to(jogo) or ".." in Path(nome).parts
                or Path(nome).anchor):
            raise ValueError(f"Entrada inválida no inventário: {nome}")
        if not arquivo.is_file() or hash_arquivo(arquivo) != sha:
            raise ValueError(f"Arquivo ausente ou incompatível na edição GOG: {nome}")
        arquivos[nome] = sha
    if len(arquivos) != 1853 or not set(INPUTS).issubset(arquivos):
        raise ValueError("Inventário incompleto")
    return arquivos


def compactar(dados):
    # DeflateStream do .NET Framework lê DEFLATE sem cabeçalho zlib.
    compressor = zlib.compressobj(level=9, wbits=-15)
    return compressor.compress(dados) + compressor.flush()


def mascara(texto, fonte):
    imagem = Image.new("LA", (640, 96))
    desenho = ImageDraw.Draw(imagem)
    for i, linha in enumerate(reversed(texto.split("|"))):
        pos = (320, 68 - 33 * i)
        estilo = dict(font=fonte, anchor="ms", stroke_width=3)
        a, b, c, d = desenho.textbbox(pos, linha, **estilo)
        if not linha.strip() or not (2 <= a < c <= 638 and 0 <= b < d <= 96):
            raise ValueError(f"Legenda fora da área da abertura: {linha!r}")
        desenho.text(pos, linha, fill=(235, 255), stroke_fill=(16, 255), **estilo)
    luz, alfa = imagem.split()
    cor = alfa.resize((320, 48), Image.Resampling.BOX)
    return luz.tobytes() + alfa.tobytes() + cor.tobytes()


def legendas():
    linhas = (BASE.parent / "ptbr/abertura.tsv").read_text("utf-8-sig").splitlines()
    if len(linhas) != 31:
        raise ValueError("A abertura requer 31 trechos")
    fonte = ImageFont.truetype("arialbd.ttf", 26)
    dados = bytearray()
    anterior = 0
    for linha in linhas:
        inicio, fim, texto = linha.split("\t")
        a, b = ((round(float(t) * 1000) * 15 + 999) // 1000 for t in (inicio, fim))
        if not anterior <= a < b <= 2100:
            raise ValueError(f"Tempos inválidos ou sobrepostos: {linha}")
        dados.extend(struct.pack("<ii", a, b))
        dados.extend(mascara(texto, fonte))
        anterior = b
    return compactar(dados)


def patch(jogo, pasta, arquivos):
    """Serializa inventário e diferenças XOR no formato lido por Instalador06.cs."""
    manifesto = verify_build(pasta)
    originais = {nome: arquivos[nome] for nome in INPUTS}
    if (set(manifesto["outputs"]) != set(INPUTS) or manifesto["source_sha256"] != originais
            or fingerprints(jogo) != originais):
        raise ValueError("A compilação não corresponde à base GOG")
    dados = bytearray()

    def inteiro(numero):
        dados.extend(struct.pack("<i", numero))

    def string(texto):
        valor = texto.encode("utf-8")
        inteiro(len(valor))
        dados.extend(valor)

    def diferenca(antes, depois):
        string(hashlib.sha256(depois).hexdigest())
        inteiro(len(depois))
        # Bytes além do fim do original usam zero como base.
        dados.extend(a ^ b for a, b in zip(antes.ljust(len(depois), b"\0"), depois))

    inteiro(len(arquivos))
    for nome, sha in sorted(arquivos.items()):
        string(nome)
        string(sha)
    alterados = sorted(set(INPUTS) - {TEXTURAS})
    inteiro(len(alterados))
    for nome in alterados:
        string(nome)
        diferenca((jogo / nome).read_bytes(), (pasta / nome).read_bytes())

    with ZipFile(jogo / TEXTURAS) as origem, ZipFile(pasta / TEXTURAS) as destino:
        if origem.namelist() != destino.namelist() or len(origem.namelist()) != 2045:
            raise ValueError("Índice de texturas incompatível")
        nomes = [n for n in origem.namelist() if origem.getinfo(n).CRC != destino.getinfo(n).CRC]
        if len(nomes) != 37 or set(nomes) != set(manifesto["changed_textures"]):
            raise ValueError("Esperadas 35 texturas de interface e duas fontes")
        inteiro(len(nomes))
        for nome in nomes:
            string(nome)
            diferenca(origem.read(nome), destino.read(nome))
    return compactar(dados)
