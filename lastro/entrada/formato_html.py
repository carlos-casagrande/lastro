"""Varredura de HTML, Markdown e texto puro. Só lê e relata; nunca renderiza nem executa."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from .modelos import Achado
from .texto import (
    achados_invisiveis,
    analisar_anotacao,
    analisar_metadado,
    classificar,
    comandos_validos,
    mostrar,
)

_VAZIOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr", "param"}
_BLOCOS = {
    "p", "div", "li", "ul", "ol", "br", "tr", "td", "th", "table", "section", "article", "header", "footer",
    "blockquote", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "body", "main", "aside", "nav", "dd", "dt",
}
_IGNORAR_TEXTO = {"style", "script"}
_BRANCOS = {"white", "#fff", "#ffffff", "#fefefe", "#fcfcfc", "rgb(255,255,255)", "rgb(255 255 255)"}


def _tem_html(texto: str, nome: str) -> bool:
    if nome.lower().endswith((".html", ".htm", ".xhtml")):
        return True
    return bool(
        re.search(r"<(?:!doctype\s+html|html|body|div|span|p|style|head|a|section|h[1-6]|font)\b", texto[:200_000], re.I)
    )


def _decls(css: str) -> dict[str, str]:
    saida: dict[str, str] = {}
    for parte in css.split(";"):
        if ":" in parte:
            k, v = parte.split(":", 1)
            saida[k.strip().lower()] = re.sub(r"\s*!important", "", v.strip().lower())
    return saida


def _px(valor: str) -> float | None:
    m = re.fullmatch(r"(-?\d*\.?\d+)\s*(px|pt|em|rem|%)?", valor.strip())
    if not m:
        return None
    n = float(m.group(1))
    un = m.group(2) or "px"
    if un == "pt":
        return n * 1.333
    if un in ("em", "rem"):
        return n * 16
    if un == "%":
        return n * 0.16
    return n


def _regra_oculta(d: dict[str, str]) -> str | None:
    if d.get("display") == "none":
        return "display:none"
    if d.get("visibility") in ("hidden", "collapse"):
        return "visibility:hidden"
    if d.get("opacity") in ("0", "0.0", "0%"):
        return "opacity:0"
    fs = d.get("font-size")
    if fs is not None:
        px = _px(fs)
        if px is not None and px < 4:  # < 3 pt
            return f"font-size:{fs}"
    cor = d.get("color", "").replace(" ", "")
    if cor in _BRANCOS or re.fullmatch(r"#f[ef]f[ef]f[ef]", cor):
        fundo = d.get("background", d.get("background-color", ""))
        if not fundo or fundo.replace(" ", "") in _BRANCOS or fundo in ("transparent", "none"):
            return f"color:{d['color']}"
    for chave in ("left", "top", "text-indent", "margin-left"):
        px = _px(d[chave]) if chave in d else None
        if px is not None and px <= -1000:
            return f"{chave}:{d[chave]} (fora da tela)"
    return None


def _regras_css(html: str) -> dict[str, dict[str, str]]:
    css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.I | re.S))
    css = re.sub(r"/\*.*?\*/", " ", css, flags=re.S)
    regras: dict[str, dict[str, str]] = {}
    for sel, corpo in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        d = _decls(corpo)
        for s in sel.split(","):
            s = s.strip().lower()
            if re.fullmatch(r"(?:[a-z][a-z0-9]*)?(?:[.#][\w-]+)?", s) and s:
                regras.setdefault(s, {}).update(d)
    return regras


class _Parser(HTMLParser):
    def __init__(self, regras: dict[str, dict[str, str]]):
        super().__init__(convert_charrefs=True)
        self.regras = regras
        self.pilha: list[dict] = []
        self.prox_id = 0
        self.escondidos: dict[int, dict] = {}
        self.visiveis: list[tuple[int, str]] = []
        self.comentarios: list[tuple[int, str]] = []
        self.atributos: list[tuple[int, str, str]] = []
        self.metas: list[tuple[str, str]] = []
        self._buf: list[str] = []
        self._buf_linha = 1

    # -- auxiliares
    def _flush(self) -> None:
        texto = "".join(self._buf)
        if texto.strip():
            self.visiveis.append((self._buf_linha, texto))
        self._buf = []

    def _regra_do_elemento(self, tag: str, attrs: dict[str, str]) -> str | None:
        encontrada = None
        candidatos = [tag]
        for c in (attrs.get("class") or "").lower().split():
            candidatos += [f".{c}", f"{tag}.{c}"]
        if attrs.get("id"):
            candidatos += [f"#{attrs['id'].lower()}", f"{tag}#{attrs['id'].lower()}"]
        for c in candidatos:
            if c in self.regras:
                encontrada = _regra_oculta(self.regras[c]) or encontrada
        inline = attrs.get("style")
        if inline:
            encontrada = _regra_oculta(_decls(inline)) or encontrada
        if "hidden" in attrs:
            encontrada = encontrada or "atributo hidden"
        return encontrada

    def _atributos_texto(self, attrs: dict[str, str]) -> None:
        for chave in ("alt", "title", "aria-label", "placeholder"):
            v = attrs.get(chave)
            if v and v.strip():
                self.atributos.append((self.getpos()[0], chave, v))

    # -- eventos
    def handle_starttag(self, tag: str, attrs_lista) -> None:
        attrs = {k.lower(): (v or "") for k, v in attrs_lista}
        linha = self.getpos()[0]
        self._atributos_texto(attrs)
        if tag == "meta" and attrs.get("content"):
            self.metas.append((attrs.get("name") or attrs.get("property") or "meta", attrs["content"]))
        if tag in _BLOCOS:
            self._flush()
        if tag in _VAZIOS:
            return
        regra = self._regra_do_elemento(tag, attrs)
        pai = self.pilha[-1] if self.pilha else None
        if pai and pai["oculto"] is not None:
            oculto = pai["oculto"]
        elif regra:
            self._flush()
            oculto = self.prox_id
            self.escondidos[oculto] = {"regra": regra, "linha": linha, "textos": []}
            self.prox_id += 1
        else:
            oculto = None
        self.pilha.append({"tag": tag, "oculto": oculto})

    def handle_startendtag(self, tag: str, attrs_lista) -> None:
        attrs = {k.lower(): (v or "") for k, v in attrs_lista}
        self._atributos_texto(attrs)
        if tag == "meta" and attrs.get("content"):
            self.metas.append((attrs.get("name") or attrs.get("property") or "meta", attrs["content"]))

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCOS:
            self._flush()
        for i in range(len(self.pilha) - 1, -1, -1):
            if self.pilha[i]["tag"] == tag:
                oculto_fechado = self.pilha[i]["oculto"]
                del self.pilha[i:]
                if oculto_fechado is not None:
                    self._flush()
                break

    def handle_data(self, data: str) -> None:
        topo = self.pilha[-1] if self.pilha else None
        if topo and any(p["tag"] in _IGNORAR_TEXTO for p in self.pilha):
            return
        if topo and topo["oculto"] is not None:
            self.escondidos[topo["oculto"]]["textos"].append(data)
            return
        if not self._buf:
            self._buf_linha = self.getpos()[0]
        self._buf.append(data)

    def handle_comment(self, data: str) -> None:
        self.comentarios.append((self.getpos()[0], data))

    def close(self) -> None:
        super().close()
        self._flush()


def _linha(texto: str, pos: int) -> int:
    return texto.count("\n", 0, pos) + 1


def varrer_texto(dados: bytes, nome: str) -> tuple[str, list[Achado]]:
    """Retorna (tipo, achados). tipo é 'html' ou 'texto'."""
    for cod in ("utf-8", "utf-16"):
        try:
            texto = dados.decode(cod)
            break
        except UnicodeDecodeError:
            texto = None
    if texto is None:
        texto = dados.decode("cp1252", errors="replace")

    achados: list[Achado] = []
    if _tem_html(texto, nome):
        tipo = "html"
        p = _Parser(_regras_css(texto))
        p.feed(texto)
        p.close()
        for linha, data in p.comentarios:
            achados.extend(analisar_anotacao(data, f"comentário na linha {linha}", "comentário HTML"))
        for info in p.escondidos.values():
            achados.extend(
                classificar("".join(info["textos"]), True, f"linha {info['linha']}", f"texto escondido por CSS ({info['regra']})")
            )
        for linha, bloco in p.visiveis:
            achados.extend(classificar(bloco, False, f"linha {linha}"))
        for linha, chave, valor in p.atributos:
            if comandos_validos(valor, True):
                achados.extend(classificar(valor, True, f"linha {linha}, atributo {chave}", f"atributo {chave}"))
        for campo, valor in p.metas:
            achados.extend(analisar_metadado(valor, campo, "metadados"))
    else:
        tipo = "texto"
        sem_comentarios = texto
        for m in re.finditer(r"<!--(.*?)-->", texto, re.S):
            achados.extend(analisar_anotacao(m.group(1), f"comentário na linha {_linha(texto, m.start())}", "comentário HTML"))
        sem_comentarios = re.sub(r"<!--.*?-->", " ", texto, flags=re.S)
        for n, bloco in enumerate(re.split(r"\n\s*\n", sem_comentarios), start=1):
            achados.extend(classificar(bloco, False, f"bloco {n}"))
    achados.extend(achados_invisiveis(texto, "documento"))
    return tipo, achados
