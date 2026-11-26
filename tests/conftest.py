from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import gerar  # noqa: E402

from lastro.entrada import varrer  # noqa: E402

ARQUIVOS = gerar.DESTINO


@pytest.fixture(scope="session", autouse=True)
def fixtures_gerados():
    gerar.gerar_todos()
    return ARQUIVOS


@pytest.fixture
def rel():
    def _rel(nome: str):
        return varrer(ARQUIVOS / nome)

    return _rel


def niveis(relatorio) -> list[str]:
    return [a.nivel for a in relatorio.achados]
