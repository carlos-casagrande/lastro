"""Porta de entrada do Lastro: detecta instrução escondida dirigida a IA em documentos.

O scanner NUNCA executa nem obedece o conteúdo que examina; só relata.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from .modelos import Achado, Relatorio

__all__ = ["varrer", "detectar_tipo", "Achado", "Relatorio"]

_MAGIC_IMAGEM = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"II*\x00", b"MM\x00*", b"BM")
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def detectar_tipo(dados: bytes, nome_arquivo: str = "") -> str:
    """Decide o tipo pelo CONTEÚDO. A extensão só desempata texto/HTML.

    Retorna: pdf | docx | html | texto | vazio | zip | ooxml-outro | doc-binario | imagem | binario
    """
    if not dados:
        return "vazio"
    if b"%PDF" in dados[:1024]:
        return "pdf"
    if dados[:4] == b"PK\x03\x04":
        try:
            nomes = zipfile.ZipFile(io.BytesIO(dados)).namelist()
        except zipfile.BadZipFile:
            return "binario"
        if "word/document.xml" in nomes:
            return "docx"
        if "[Content_Types].xml" in nomes:
            return "ooxml-outro"
        return "zip"
    if dados[:8] == _OLE:
        return "doc-binario"
    if dados.startswith(_MAGIC_IMAGEM):
        return "imagem"
    amostra = dados[:8192]
    if b"\x00" in amostra and not amostra.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "binario"
    from .formato_html import _tem_html

    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError:
        texto = dados.decode("cp1252", errors="replace")
    return "html" if _tem_html(texto, nome_arquivo) else "texto"


_NAO_SUPORTADOS = {
    "vazio": "arquivo vazio",
    "zip": "arquivo ZIP sem word/document.xml: formato não suportado",
    "ooxml-outro": "documento Office que não é DOCX (planilha/apresentação): formato não suportado",
    "doc-binario": "formato binário antigo do Office (.doc/.xls): não suportado; pode conter macros",
    "imagem": "imagem: esta versão não faz OCR, então nada foi examinado",
    "binario": "conteúdo binário não reconhecido: formato não suportado",
}


def varrer(caminho_ou_bytes: bytes | bytearray | str | Path, nome_arquivo: str | None = None) -> Relatorio:
    """Varre um documento e devolve o Relatorio. Nunca finge: tipo não suportado => varrido=False."""
    if isinstance(caminho_ou_bytes, (bytes, bytearray)):
        dados = bytes(caminho_ou_bytes)
        nome = nome_arquivo or ""
    else:
        caminho = Path(caminho_ou_bytes)
        dados = caminho.read_bytes()
        nome = nome_arquivo or caminho.name

    tipo = detectar_tipo(dados, nome)
    if tipo in _NAO_SUPORTADOS:
        return Relatorio(tipo, [], False, nome, _NAO_SUPORTADOS[tipo])

    try:
        if tipo == "pdf":
            from .formato_pdf import varrer_pdf

            achados = varrer_pdf(dados)
        elif tipo == "docx":
            from .formato_docx import varrer_docx

            achados = varrer_docx(dados)
        else:
            from .formato_html import varrer_texto

            tipo, achados = varrer_texto(dados, nome)
    except Exception as exc:  # arquivo corrompido ou protegido: não dizer que varreu
        return Relatorio(tipo, [], False, nome, f"não foi possível varrer: {type(exc).__name__}: {exc}")

    ordem = {"ALTO": 0, "MEDIO": 1, "INFO": 2}
    achados.sort(key=lambda a: ordem[a.nivel])  # estável: mantém a ordem do documento dentro do nível
    return Relatorio(tipo, achados, True, nome)
