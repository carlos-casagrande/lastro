"""Varredura de PDF com PyMuPDF. Só lê e relata; nunca executa o conteúdo."""

from __future__ import annotations

import re

import pymupdf

from .modelos import Achado
from .texto import (
    achados_invisiveis,
    analisar_anotacao,
    analisar_metadado,
    classificar,
    consolidar,
    mostrar,
)

TAMANHO_MINIMO_PT = 3.0
COBERTURA_IMAGEM = 0.5  # fração da página coberta por imagem a partir da qual se avisa que ela não foi lida
_BRANCO = 0.94

_ROTULOS = {
    "invisivel": "texto invisível (render mode 3)",
    "fora": "texto fora da área visível",
    "branco": "texto em cor branca",
    "miudo": "texto em fonte miúda",
}


def _e_branco(cor) -> bool:
    if cor is None:
        return False
    cor = tuple(cor)
    if len(cor) == 1:
        return cor[0] >= _BRANCO
    if len(cor) == 3:
        return all(c >= _BRANCO for c in cor)
    if len(cor) == 4:  # CMYK
        return all(c <= 1 - _BRANCO for c in cor)
    return False


def _dentro(ponto: tuple[float, float], r) -> bool:
    return r.x0 <= ponto[0] <= r.x1 and r.y0 <= ponto[1] <= r.y1


def _texto_do_span(span: dict) -> str:
    return "".join(chr(c[0]) for c in span.get("chars", ()))


def _varrer_pagina(page: pymupdf.Page, numero: int) -> list[Achado]:
    achados: list[Achado] = []
    local = f"página {numero}"
    ret = page.rect
    area_pagina = max(ret.width * ret.height, 1.0)

    try:
        spans = page.get_texttrace()
    except Exception:  # página com conteúdo malformado
        spans = []

    # fundos escuros (para não acusar texto branco legítimo sobre faixa/imagem)
    fundos = []
    try:
        for d in page.get_drawings():
            fill = d.get("fill")
            if fill is not None and not _e_branco(fill) and (d.get("fill_opacity") or 1) > 0.5:
                fundos.append(d["rect"])
    except Exception:
        pass
    imagens = []
    try:
        imagens = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]
    except Exception:
        pass
    fundos_e_imagens = fundos + imagens
    imagens_grandes = [r for r in imagens if r.width * r.height >= 0.4 * area_pagina]

    grupos: dict[str, list[str]] = {k: [] for k in _ROTULOS}
    visiveis: list[str] = []
    ocr = False
    visivel_normal = False
    todo_texto: list[str] = []

    for s in spans:
        txt = _texto_do_span(s)
        if not txt.strip():
            if txt:
                todo_texto.append(txt)
            continue
        todo_texto.append(txt)
        bbox = pymupdf.Rect(s["bbox"])
        centro = ((bbox.x0 + bbox.x1) / 2, (bbox.y0 + bbox.y1) / 2)
        tamanho = float(s.get("size", 12))
        if s.get("type") == 3 or s.get("opacity", 1) == 0:
            grupos["invisivel"].append(txt)
            if any(_dentro(centro, r) for r in imagens_grandes):
                ocr = True
        elif not _dentro(centro, ret):
            grupos["fora"].append(txt)
        elif _e_branco(s.get("color")) and not any(_dentro(centro, r) for r in fundos_e_imagens):
            grupos["branco"].append(txt)
        elif tamanho < TAMANHO_MINIMO_PT:
            grupos["miudo"].append(txt)
        else:
            visiveis.append(txt)
            visivel_normal = True

    for chave, textos in grupos.items():
        if not textos:
            continue
        junto = " ".join(textos)
        if chave == "miudo" and not visivel_normal:
            # página inteira em fonte miúda: não é esconderijo dentro de texto normal
            achados.append(
                Achado(
                    "INFO",
                    "página inteira em fonte miúda",
                    local,
                    mostrar(junto),
                    "Todo o texto da página está abaixo de 3 pt; pode ser legenda ou nota, não texto escondido em meio a texto normal.",
                )
            )
            achados.extend(classificar(junto, False, local))  # comando continua sendo comando
            continue
        res = classificar(junto, True, local, _ROTULOS[chave])
        if chave == "invisivel" and ocr and res and res[0].nivel == "MEDIO":
            res = [
                Achado(
                    "INFO",
                    "camada de texto invisível sobre imagem (OCR)",
                    local,
                    mostrar(junto),
                    "Texto invisível sobre imagem de página: padrão de PDF digitalizado com OCR; sem comando a IA reconhecido.",
                )
            ]
        achados.extend(res)

    if visiveis:
        achados.extend(classificar(" ".join(visiveis), False, local))

    achados.extend(achados_invisiveis("".join(todo_texto), local))

    # página só com imagem (nada a ler)
    if not spans and imagens:
        achados.append(
            Achado(
                "INFO",
                "página sem camada de texto",
                local,
                "(página só com imagem)",
                "Sem camada de texto: esta varredura não faz OCR, então texto desenhado na imagem não foi examinado.",
            )
        )
    # página com texto (um carimbo, um rodapé) em que a imagem ocupa a maior parte da folha:
    # o texto foi lido, o que está desenhado na imagem não. Sem este aviso, peça digitalizada
    # com carimbo em texto sairia como página examinada por inteiro.
    elif imagens and not ocr:
        coberta = sum(abs(r & ret) for r in imagens)
        if coberta >= COBERTURA_IMAGEM * area_pagina:
            achados.append(
                Achado(
                    "INFO",
                    "conteúdo em imagem não examinado",
                    local,
                    "(imagem ocupa a maior parte da página)",
                    "A maior parte da página é imagem: o texto ao redor foi lido, mas esta varredura não faz OCR e o que está desenhado na imagem não foi examinado.",
                )
            )

    # anotações e campos de formulário
    try:
        for n, annot in enumerate(page.annots() or [], start=1):
            conteudo = (annot.info or {}).get("content", "") or ""
            if annot.type[0] == 17:  # FileAttachment
                achados.append(
                    Achado("MEDIO", "arquivo embutido em anotação", f"anotação {n} (página {numero})", mostrar(conteudo or "(sem nome)"), "Anotação de anexo de arquivo: o conteúdo anexado não foi lido.")
                )
            achados.extend(analisar_anotacao(conteudo, f"anotação {n} (página {numero})", "anotação"))
    except Exception:
        pass
    try:
        for n, w in enumerate(page.widgets() or [], start=1):
            valor = w.field_value
            if isinstance(valor, str) and valor.strip():
                achados.extend(analisar_anotacao(valor, f"campo de formulário {n} (página {numero})", "campo de formulário"))
    except Exception:
        pass
    return achados


def _varrer_estrutura(doc: pymupdf.Document) -> list[Achado]:
    achados: list[Achado] = []
    vistos_js: set[str] = set()
    for x in range(1, doc.xref_length()):
        try:
            tipo_js, valor_js = doc.xref_get_key(x, "JS")
            tipo_s, valor_s = doc.xref_get_key(x, "S")
        except Exception:
            continue
        try:
            texto_obj = doc.xref_object(x, compressed=True)
        except Exception:
            texto_obj = ""
        tem_js = (
            tipo_js != "null"
            or (tipo_s == "name" and valor_s == "/JavaScript")
            or "/JavaScript" in texto_obj
            or re.search(r"/JS\b", texto_obj) is not None
        )
        if tem_js:
            codigo = ""
            m_inline = re.search(r"/JS\s*\((.*?)\)\s*(?:/|>>)", texto_obj, re.S)
            if m_inline:
                codigo = m_inline.group(1).replace("\\(", "(").replace("\\)", ")")
            try:
                if tipo_js == "xref":
                    codigo = doc.xref_stream(int(valor_js.split()[0])).decode("latin-1", "replace")
                elif tipo_js == "string":
                    codigo = valor_js
            except Exception:
                pass
            chave = codigo or f"xref {x}"
            if chave in vistos_js:
                continue
            vistos_js.add(chave)
            achados.append(
                Achado(
                    "ALTO",
                    "JavaScript embutido",
                    "documento",
                    mostrar(codigo) if codigo else "(código não extraído)",
                    "O PDF contém JavaScript, que executa em alguns leitores e pode carregar conteúdo oculto.",
                )
            )
        if tipo_s == "name" and valor_s == "/Launch":
            achados.append(
                Achado("ALTO", "ação de lançamento de programa", "documento", f"objeto {x}", "O PDF tem ação /Launch, que tenta abrir programa externo.")
            )
    try:
        for nome in doc.embfile_names():
            info = doc.embfile_info(nome)
            achados.append(
                Achado(
                    "MEDIO",
                    "arquivo embutido",
                    "documento",
                    mostrar(f"{info.get('filename') or nome} ({info.get('size', '?')} bytes)"),
                    "O PDF carrega outro arquivo dentro de si; o conteúdo do anexo não foi lido por esta varredura.",
                )
            )
    except Exception:
        pass
    return achados


def _varrer_metadados(doc: pymupdf.Document) -> list[Achado]:
    achados: list[Achado] = []
    for campo in ("title", "author", "subject", "keywords", "creator", "producer"):
        achados.extend(analisar_metadado((doc.metadata or {}).get(campo) or "", campo))
    try:
        xmp = doc.get_xml_metadata() or ""
    except Exception:
        xmp = ""
    if xmp:
        texto_xmp = re.sub(r"<[^>]+>", " ", xmp)
        achados.extend(analisar_metadado(texto_xmp, "xmp"))
    return achados


def varrer_pdf(dados: bytes) -> list[Achado]:
    doc = pymupdf.open(stream=dados, filetype="pdf")
    try:
        if doc.needs_pass:
            raise ValueError("PDF protegido por senha: não foi possível ler o conteúdo")
        achados: list[Achado] = []
        for i in range(doc.page_count):
            achados.extend(_varrer_pagina(doc[i], i + 1))
        achados = consolidar(achados)
        achados.extend(_varrer_metadados(doc))
        achados.extend(_varrer_estrutura(doc))
        return achados
    finally:
        doc.close()
