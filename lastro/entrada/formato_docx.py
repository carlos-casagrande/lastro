"""Varredura de DOCX com zipfile + xml.etree (sem dependência extra). Só lê e relata."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile

from .modelos import Achado
from .texto import (
    achados_invisiveis,
    analisar_anotacao,
    analisar_metadado,
    classificar,
    mostrar,
)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LIMITE_DESCOMPRIMIDO = 300 * 1024 * 1024

_PARTES = [
    (re.compile(r"^word/document\.xml$"), ""),
    (re.compile(r"^word/header\d*\.xml$"), "cabeçalho, "),
    (re.compile(r"^word/footer\d*\.xml$"), "rodapé, "),
    (re.compile(r"^word/footnotes\.xml$"), "nota de rodapé, "),
    (re.compile(r"^word/endnotes\.xml$"), "nota de fim, "),
]

_ROTULOS = {
    "vanish": "texto oculto (w:vanish)",
    "branco": "texto em cor branca",
    "miudo": "texto em fonte miúda",
}


def _val(el: ET.Element | None) -> str | None:
    return None if el is None else el.get(W + "val")


def _ligado(el: ET.Element | None) -> bool:
    if el is None:
        return False
    v = el.get(W + "val")
    return v is None or v.lower() not in ("0", "false", "off")


def _hex_claro(cor: str | None) -> bool:
    if not cor or not re.fullmatch(r"[0-9a-fA-F]{6}", cor):
        return False
    return all(int(cor[i : i + 2], 16) >= 0xF0 for i in (0, 2, 4))


def _props(rpr: ET.Element | None) -> dict:
    if rpr is None:
        return {}
    sz = _val(rpr.find(W + "sz"))
    shd = rpr.find(W + "shd")
    return {
        "vanish": _ligado(rpr.find(W + "vanish")),
        "cor": _val(rpr.find(W + "color")),
        "sz": int(sz) if sz and sz.isdigit() else None,
        "estilo": _val(rpr.find(W + "rStyle")),
        "fundo": shd.get(W + "fill") if shd is not None else None,
    }


def _estilos(z: zipfile.ZipFile) -> dict[str, dict]:
    if "word/styles.xml" not in z.namelist():
        return {}
    try:
        raiz = ET.fromstring(z.read("word/styles.xml"))
    except ET.ParseError:
        return {}
    saida = {}
    for st in raiz.iter(W + "style"):
        sid = st.get(W + "styleId")
        if sid:
            saida[sid] = _props(st.find(W + "rPr"))
    return saida


def _runs(el: ET.Element):
    """Runs do parágrafo sem descer em caixas de texto (os parágrafos delas são visitados à parte)."""
    for filho in el:
        if filho.tag == W + "r":
            yield filho
        elif filho.tag in (W + "txbxContent", W + "p"):
            continue
        else:
            yield from _runs(filho)


def _texto_run(r: ET.Element) -> str:
    partes = []
    for f in r:
        if f.tag == W + "t":
            partes.append(f.text or "")
        elif f.tag in (W + "tab", W + "br"):
            partes.append(" ")
    return "".join(partes)


def _categoria(props: dict, estilos: dict, fundo_paragrafo: str | None) -> str | None:
    estilo = estilos.get(props.get("estilo") or "", {})
    if props.get("vanish") or estilo.get("vanish"):
        return "vanish"
    cor = props.get("cor") or estilo.get("cor")
    fundo = props.get("fundo") or fundo_paragrafo
    fundo_escuro = bool(fundo) and fundo.lower() not in ("auto", "ffffff") and not _hex_claro(fundo)
    if _hex_claro(cor) and not fundo_escuro:
        return "branco"
    sz = props.get("sz") if props.get("sz") is not None else estilo.get("sz")
    if sz is not None and sz < 6:  # meio-pontos: 6 = 3 pt
        return "miudo"
    return None


def _varrer_parte(raiz: ET.Element, estilos: dict, prefixo: str) -> list[Achado]:
    achados: list[Achado] = []
    todo: list[str] = []
    for i, p in enumerate(raiz.iter(W + "p"), start=1):
        local = f"{prefixo}parágrafo {i}"
        ppr = p.find(W + "pPr")
        shd = ppr.find(W + "shd") if ppr is not None else None
        fundo_p = shd.get(W + "fill") if shd is not None else None
        escondido: dict[str, list[str]] = {}
        visivel: list[str] = []
        for r in _runs(p):
            t = _texto_run(r)
            if not t:
                continue
            todo.append(t)
            cat = _categoria(_props(r.find(W + "rPr")), estilos, fundo_p)
            (escondido.setdefault(cat, []) if cat else visivel).append(t)
        for cat, textos in escondido.items():
            achados.extend(classificar("".join(textos), True, local, _ROTULOS[cat]))
        if visivel:
            achados.extend(classificar("".join(visivel), False, local))
        todo.append("\n")
    achados.extend(achados_invisiveis("".join(todo), (prefixo + "documento").strip(", ")))
    return achados


def _parse(z: zipfile.ZipFile, nome: str, achados: list[Achado]) -> ET.Element | None:
    dados = z.read(nome)
    if b"<!ENTITY" in dados or b"<!DOCTYPE" in dados:
        achados.append(
            Achado("MEDIO", "declaração XML suspeita", nome, mostrar(nome), "A parte contém DOCTYPE/ENTITY, que não é interpretado por esta varredura; a parte não foi lida.")
        )
        return None
    try:
        return ET.fromstring(dados)
    except ET.ParseError as e:
        achados.append(Achado("MEDIO", "parte XML ilegível", nome, mostrar(str(e)), "Não foi possível interpretar esta parte do DOCX; ela não foi varrida."))
        return None


def varrer_docx(dados: bytes) -> list[Achado]:
    z = zipfile.ZipFile(io.BytesIO(dados))
    if sum(i.file_size for i in z.infolist()) > LIMITE_DESCOMPRIMIDO:
        raise ValueError("DOCX descomprime além do limite de segurança")
    achados: list[Achado] = []
    nomes = z.namelist()
    estilos = _estilos(z)

    for nome in nomes:
        for rx, prefixo in _PARTES:
            if rx.match(nome):
                raiz = _parse(z, nome, achados)
                if raiz is not None:
                    achados.extend(_varrer_parte(raiz, estilos, prefixo))

    if "word/comments.xml" in nomes:
        raiz = _parse(z, "word/comments.xml", achados)
        if raiz is not None:
            for n, c in enumerate(raiz.iter(W + "comment"), start=1):
                texto = " ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in c.iter(W + "p"))
                achados.extend(analisar_anotacao(texto, f"comentário {n}", "comentário"))

    for nome in nomes:
        if nome.startswith("docProps/") and nome.endswith(".xml"):
            raiz = _parse(z, nome, achados)
            if raiz is None:
                continue
            for el in raiz.iter():
                if el.text and el.text.strip() and len(el) == 0:
                    campo = el.tag.rsplit("}", 1)[-1]
                    achados.extend(analisar_metadado(el.text, campo))

    for nome in nomes:
        baixo = nome.lower()
        if baixo.endswith("vbaproject.bin"):
            achados.append(Achado("ALTO", "macro VBA", "documento", mostrar(nome), "O DOCX contém projeto de macro (vbaProject.bin), que pode executar código ao abrir."))
        elif "/embeddings/" in baixo or baixo.startswith("word/activex/"):
            achados.append(Achado("MEDIO", "objeto embutido", "documento", mostrar(nome), "O DOCX carrega objeto embutido (OLE/ActiveX); o conteúdo não foi lido."))
    return achados
