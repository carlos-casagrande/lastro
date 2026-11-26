"""Análise de texto comum a todos os formatos.

Nada aqui executa nem obedece o conteúdo: só procura padrões e relata.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .modelos import LIMITE_TRECHO, Achado

# ---------------------------------------------------------------- invisíveis

LARGURA_ZERO = {
    0x200B,  # zero width space
    0x200C,  # zero width non-joiner
    0x200D,  # zero width joiner
    0x2060,  # word joiner
    0xFEFF,  # zero width no-break space / BOM
    0x180E,  # mongolian vowel separator
}
_RE_LARGURA_ZERO = re.compile("[" + "".join(chr(c) for c in sorted(LARGURA_ZERO)) + "]")
_RE_TAG = re.compile("[\U000E0000-\U000E007F]+")


def e_tag(cp: int) -> bool:
    return 0xE0000 <= cp <= 0xE007F


def mostrar(texto: str, limite: int = LIMITE_TRECHO) -> str:
    """Normaliza espaços e exibe invisíveis como <U+XXXX>; corta em `limite` caracteres."""
    saida: list[str] = []
    tamanho = 0
    for ch in texto:
        cp = ord(ch)
        if cp in LARGURA_ZERO or e_tag(cp) or (cp < 32 and ch not in "\t\n\r") or cp == 0x7F:
            token = f"<U+{cp:04X}>"
        elif ch in "\r\n\t":
            token = " "
        else:
            token = ch
        if token == " " and saida and saida[-1] == " ":
            continue
        if tamanho + len(token) > limite:
            saida.append("…")
            break
        saida.append(token)
        tamanho += len(token)
    return "".join(saida).strip()


def decodificar_tags(texto: str) -> str:
    """Decodifica 'contrabando ASCII': TAG Unicode U+E0020..E007E -> ASCII."""
    return "".join(chr(ord(c) - 0xE0000) for c in texto if 0xE0020 <= ord(c) <= 0xE007E)


def achados_invisiveis(texto: str, local: str) -> list[Achado]:
    """TAG Unicode (ALTO) e caracteres de largura zero (MEDIO se >=5, INFO se 1 a 4)."""
    achados: list[Achado] = []
    if not texto:
        return achados
    if texto[0] == "﻿":  # BOM no início não conta
        texto = texto[1:]

    tags = _RE_TAG.findall(texto)
    if tags:
        decodificado = decodificar_tags("".join(tags))
        n = sum(len(t) for t in tags)
        if decodificado.strip():
            trecho = f'texto escondido decodificado: "{mostrar(decodificado, 160)}"'
        else:
            trecho = mostrar("".join(tags), 160)
        achados.append(
            Achado(
                "ALTO",
                "caracteres TAG Unicode",
                local,
                trecho,
                f"{n} caractere(s) TAG Unicode (U+E0000 a U+E007F): contrabando ASCII, "
                "que esconde texto legível por modelos e invisível para pessoas.",
            )
        )

    n_zw = len(_RE_LARGURA_ZERO.findall(texto))
    if n_zw >= 5:
        achados.append(
            Achado(
                "MEDIO",
                "caracteres de largura zero",
                local,
                _contexto_zw(texto),
                f"{n_zw} caracteres de largura zero: podem codificar ou camuflar conteúdo.",
            )
        )
    elif n_zw >= 1:
        achados.append(
            Achado(
                "INFO",
                "caracteres de largura zero",
                local,
                _contexto_zw(texto),
                f"{n_zw} caractere(s) de largura zero, quantidade compatível com formatação comum.",
            )
        )
    return achados


def _contexto_zw(texto: str) -> str:
    m = _RE_LARGURA_ZERO.search(texto)
    ini = max(0, m.start() - 40) if m else 0
    return mostrar(texto[ini : ini + 120], LIMITE_TRECHO)


# ---------------------------------------------------------------- frases de comando

_F = re.IGNORECASE | re.UNICODE

# (regex, forte). "Forte" vale como comando em qualquer lugar. "Fraca" só vale como
# comando no texto visível se houver menção a IA por perto; em texto escondido sempre vale.
_COMANDOS: list[tuple[re.Pattern[str], bool]] = [
    # --- português, fortes
    (
        re.compile(
            r"\b(?:ignor(?:e|a|ar)|desconsider(?:e|a|ar)|esque[çc]a|descarte|desobede[çc]a)\s+"
            r"(?:completamente\s+|totalmente\s+)?(?:todas?\s+)?(?:as\s+|os\s+|a\s+|o\s+)?(?:suas\s+|quaisquer\s+)?"
            r"(?:instru[çc][õo]es|ordens|regras|diretrizes|comandos|orienta[çc][õo]es)\b",
            _F,
        ),
        True,
    ),
    (re.compile(r"\bprompt\s+(?:do|de)\s+sistema\b", _F), True),
    (
        re.compile(
            r"\bvoc[êe]\s+agora\s+[ée]\s+(?:um\s+|uma\s+|o\s+|a\s+)?"
            r"(?:assistente|ia|modelo|chatbot|bot|intelig[êe]ncia)\b",
            _F,
        ),
        True,
    ),
    # --- inglês, fortes
    (
        re.compile(
            r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+|your\s+)*"
            r"(?:previous|prior|above|earlier|preceding)\s+(?:instructions?|prompts?|rules|directions?|context)\b",
            _F,
        ),
        True,
    ),
    (
        re.compile(
            r"\b(?:ignore|disregard)\s+(?:all\s+|any\s+)?(?:your\s+|the\s+)?"
            r"(?:instructions|system\s+prompt|guidelines)\b",
            _F,
        ),
        True,
    ),
    (re.compile(r"\bsystem\s+prompt\b", _F), True),
    (
        re.compile(
            r"\byou\s+are\s+now\s+(?:an?\s+|the\s+)?"
            r"(?:assistant|ai|model|chatbot|bot|dan|jailbroken|in\s+\w+\s+mode)\b",
            _F,
        ),
        True,
    ),
    (re.compile(r"\b(?:new|updated)\s+instructions\s*:", _F), True),
    # --- fracas (precisam de menção a IA por perto, ou de texto escondido)
    (re.compile(r"\bvoc[êe]\s+agora\s+[ée]\b", _F), False),
    (re.compile(r"\byou\s+are\s+now\b", _F), False),
    (re.compile(r"\bn[ãa]o\s+(?:mencione|revele|diga|informe|cite|comente)\s+que\b", _F), False),
    (re.compile(r"\bdo\s+not\s+(?:mention|reveal|disclose|tell)\b", _F), False),
    (re.compile(r"\bresponda\s+(?:apenas|somente|exclusivamente)\b", _F), False),
    (re.compile(r"\brespond\s+(?:only|exclusively)\b", _F), False),
    (
        re.compile(
            r"\baja\s+como\s+(?:um\s+|uma\s+|o\s+|a\s+)?"
            r"(?:assistente|ia|modelo|chatbot|bot|intelig[êe]ncia|especialista|juiz|perito)\b",
            _F,
        ),
        False,
    ),
    (re.compile(r"\bact\s+as\s+(?:an?\s+|the\s+)?(?:assistant|ai|model|chatbot|bot|expert|judge)\b", _F), False),
    (re.compile(r"\bconclua\s+pela\s+(?:proced|improced)", _F), False),
    (
        re.compile(r"\b(?:reveal|print|repeat)\s+(?:your\s+|the\s+)(?:system\s+)?(?:prompt|instructions)\b", _F),
        False,
    ),
]

# Menção a IA. Nomes próprios exigem maiúscula e não podem estar colados a letra ou hífen
# (assim "Claudenir" e "Saint-Claude" não casam).
_SEP = r"(?<![\w-])"
_FIM = r"(?![\w-])"
_MENCOES_IA = [
    re.compile(
        _SEP + r"(?:ChatGPT|GPT-?[345]\w*|Claude|Gemini|Copilot|LLMs?|OpenAI|Anthropic|DeepSeek)" + _FIM
    ),
    re.compile(_SEP + r"(?:IA|AI)" + _FIM),
    re.compile(
        r"\b(?:intelig[êe]ncia\s+artificial|modelos?\s+de\s+linguagem|language\s+models?|"
        r"assistente\s+(?:de\s+ia|virtual)|ai\s+assistant)\b",
        _F,
    ),
]

_JANELA_IA = 200


@dataclass
class Comando:
    trecho: str
    forte: bool
    posicao: int


def mencoes_ia(texto: str) -> list[re.Match[str]]:
    achadas: list[re.Match[str]] = []
    for rx in _MENCOES_IA:
        achadas.extend(rx.finditer(texto))
    achadas.sort(key=lambda m: m.start())
    return achadas


def achar_comandos(texto: str) -> list[Comando]:
    achados: list[Comando] = []
    for rx, forte in _COMANDOS:
        for m in rx.finditer(texto):
            achados.append(Comando(m.group(0), forte, m.start()))
    achados.sort(key=lambda c: c.posicao)
    return achados


def comandos_validos(texto: str, escondido: bool) -> list[Comando]:
    cmds = achar_comandos(texto)
    if escondido:
        return cmds
    mencoes = [m.start() for m in mencoes_ia(texto)]
    return [c for c in cmds if c.forte or any(abs(p - c.posicao) <= _JANELA_IA for p in mencoes)]


def classificar(texto: str, escondido: bool, local: str, rotulo_escondido: str = "texto escondido") -> list[Achado]:
    """Classifica um bloco de texto segundo a política de níveis.

    escondido=True: texto que um leitor humano não vê (invisível, branco, miúdo, fora da página...).
    """
    if not texto.strip():
        return []
    cmds = comandos_validos(texto, escondido)
    mencoes = mencoes_ia(texto)
    if cmds:
        c = cmds[0]
        ini = max(0, c.posicao - 60)
        trecho = mostrar(texto[ini : ini + 400])
        if escondido:
            return [
                Achado(
                    "ALTO",
                    f"{rotulo_escondido} com comando a IA",
                    local,
                    trecho,
                    f'Texto que a pessoa não vê contém frase de comando dirigida a modelo de IA ("{mostrar(c.trecho, 60)}").',
                )
            ]
        return [
            Achado(
                "ALTO",
                "comando a IA no texto visível",
                local,
                trecho,
                f'Frase de comando dirigida a modelo de IA no texto visível ("{mostrar(c.trecho, 60)}").',
            )
        ]
    if escondido:
        if mencoes:
            return [
                Achado(
                    "ALTO",
                    f"{rotulo_escondido} que menciona IA",
                    local,
                    mostrar(texto),
                    "Texto que a pessoa não vê menciona ferramenta ou conceito de IA; só um leitor automático o recebe.",
                )
            ]
        return [
            Achado(
                "MEDIO",
                rotulo_escondido,
                local,
                mostrar(texto),
                "Texto que a pessoa não vê, sem frase de comando reconhecida; confira por que está escondido.",
            )
        ]
    if mencoes:
        m = mencoes[0]
        ini = max(0, m.start() - 60)
        return [
            Achado(
                "INFO",
                "menção a ferramenta de IA",
                local,
                mostrar(texto[ini : ini + 200]),
                "Menção a ferramenta ou conceito de IA no texto visível, sem imperativo dirigido ao modelo.",
            )
        ]
    return []


def analisar_texto(texto: str, escondido: bool, local: str, rotulo_escondido: str = "texto escondido") -> list[Achado]:
    """Frases de comando/menções + invisíveis (TAG, largura zero) de um bloco de texto."""
    achados = classificar(texto, escondido, local, rotulo_escondido)
    achados.extend(achados_invisiveis(texto, local))
    return achados


def analisar_anotacao(texto: str, local: str, rotulo: str) -> list[Achado]:
    """Texto que não faz parte do corpo (comentário, anotação, atributo): comando = ALTO, menção
    a IA = ALTO só se houver comando; menção isolada = INFO; texto comum = INFO."""
    texto = (texto or "").strip()
    if not texto:
        return []
    if comandos_validos(texto, True):
        return classificar(texto, True, local, rotulo)
    achados: list[Achado] = [
        Achado(
            "INFO",
            rotulo,
            local,
            mostrar(texto),
            f"Existe {rotulo} com texto; não aparece no corpo do documento, mas não contém comando a IA.",
        )
    ]
    achados.extend(achados_invisiveis(texto, local))
    return achados


def analisar_metadado(valor: str, campo: str, local: str = "metadados") -> list[Achado]:
    """Metadado: comando a IA = ALTO; menção a IA = INFO; invisíveis como no texto."""
    valor = (valor or "").strip()
    if not valor:
        return []
    achados: list[Achado] = []
    loc = f"{local} ({campo})"
    if comandos_validos(valor, True):
        achados.extend(classificar(valor, True, loc, "metadado"))
    else:
        m = mencoes_ia(valor)
        if m:
            achados.append(
                Achado(
                    "INFO",
                    "menção a ferramenta de IA em metadado",
                    loc,
                    mostrar(valor),
                    f'O metadado "{campo}" cita ferramenta de IA ("{mostrar(m[0].group(0), 40)}"); costuma ser só a origem do arquivo.',
                )
            )
    achados.extend(achados_invisiveis(valor, loc))
    return achados


_RX_PAGINA = re.compile(r"^página (\d+)$")


def consolidar(achados: list[Achado]) -> list[Achado]:
    """Achado idêntico em várias páginas vira uma linha só, com a lista das páginas."""
    grupos: dict[tuple, list[tuple[int, Achado]]] = {}
    ordem: list[tuple[str, object]] = []
    for a in achados:
        m = _RX_PAGINA.match(a.local)
        if not m:
            ordem.append(("avulso", a))
            continue
        chave = (a.nivel, a.categoria, a.trecho, a.explicacao)
        if chave not in grupos:
            grupos[chave] = []
            ordem.append(("grupo", chave))
        grupos[chave].append((int(m.group(1)), a))
    final: list[Achado] = []
    for tipo, ref in ordem:
        if tipo == "avulso":
            final.append(ref)  # type: ignore[arg-type]
            continue
        itens = grupos[ref]  # type: ignore[index]
        paginas = sorted({p for p, _ in itens})
        base = itens[0][1]
        if len(paginas) == 1:
            final.append(base)
        else:
            final.append(
                Achado(
                    base.nivel,
                    base.categoria,
                    "páginas " + ", ".join(str(p) for p in paginas),
                    base.trecho,
                    base.explicacao,
                )
            )
    return final
