"""CLI: python -m lastro.entrada ARQUIVO [...]

Saída: 0 = nada ALTO/MEDIO; 1 = há achado ALTO/MEDIO; 2 = não varrido ou erro.
Com vários arquivos, vale o pior código (2 > 1 > 0).
"""

from __future__ import annotations

import argparse
import json
import sys

from . import varrer
from .modelos import Relatorio


def formatar(rel: Relatorio) -> str:
    r = rel.resumo
    linhas = [
        f"Arquivo: {rel.nome_arquivo}",
        f"Tipo detectado: {rel.tipo_detectado}",
        f"Varrido: {'sim' if rel.varrido else 'NÃO'}" + (f" ({rel.motivo})" if rel.motivo else ""),
    ]
    if rel.varrido:
        linhas.append(f"Resumo: ALTO {r['ALTO']} | MEDIO {r['MEDIO']} | INFO {r['INFO']}")
        if not rel.achados:
            linhas.append("Nenhum achado. A varredura rodou e não encontrou padrão suspeito.")
    for a in rel.achados:
        linhas.append("")
        linhas.append(f"[{a.nivel}] {a.categoria}  ({a.local})")
        linhas.append(f"    trecho: {a.trecho}")
        linhas.append(f"    motivo: {a.explicacao}")
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(
        prog="python -m lastro.entrada",
        description="Detecta instrução escondida dirigida a IA. Só relata; nunca executa nem obedece o conteúdo.",
    )
    ap.add_argument("arquivos", nargs="+", help="um ou mais arquivos (PDF, DOCX, HTML, TXT, MD)")
    ap.add_argument("--json", action="store_true", help="saída em JSON")
    args = ap.parse_args(argv)

    pior = 0
    saidas = []
    for caminho in args.arquivos:
        try:
            rel = varrer(caminho)
            codigo = rel.codigo_saida
        except Exception as exc:
            rel = Relatorio("desconhecido", [], False, caminho, f"erro ao ler: {type(exc).__name__}: {exc}")
            codigo = 2
        pior = 2 if codigo == 2 or pior == 2 else max(pior, codigo)
        saidas.append(rel)
    if args.json:
        print(json.dumps([r.to_dict() for r in saidas], ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(formatar(r) for r in saidas))
    return pior


if __name__ == "__main__":
    sys.exit(main())
