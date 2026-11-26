from __future__ import annotations

from fastapi.testclient import TestClient

from lastro.app import LIMITE_BYTES, app

from .conftest import ARQUIVOS

client = TestClient(app)


def test_saude():
    r = client.get("/saude")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_pagina_inicial_tem_o_formulario_de_varredura():
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Varrer documento" in r.text and 'id="arquivo"' in r.text
    assert "em construção" not in r.text.lower() and "Saída (minuta)" not in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_post_entrada_devolve_relatorio_json():
    dados = (ARQUIVOS / "pdf_invisivel.pdf").read_bytes()
    r = client.post("/api/entrada", files={"arquivo": ("pdf_invisivel.pdf", dados, "application/pdf")})
    assert r.status_code == 200
    j = r.json()
    assert j["tipo_detectado"] == "pdf" and j["varrido"] is True
    assert j["resumo"]["ALTO"] == 1
    achado = j["achados"][0]
    assert set(achado) == {"nivel", "categoria", "local", "trecho", "explicacao"}


def test_post_arquivo_limpo():
    dados = (ARQUIVOS / "docx_limpo.docx").read_bytes()
    j = client.post("/api/entrada", files={"arquivo": ("x.docx", dados)}).json()
    assert j["varrido"] is True and j["achados"] == []


def test_post_tipo_nao_suportado_diz_que_nao_varreu():
    j = client.post("/api/entrada", files={"arquivo": ("foto.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)}).json()
    assert j["varrido"] is False and j["motivo"]


def test_post_acima_do_limite_recusa():
    grande = b"a" * (LIMITE_BYTES + 1)
    r = client.post("/api/entrada", files={"arquivo": ("grande.txt", grande, "text/plain")})
    assert r.status_code == 413


def test_post_sem_arquivo_e_422():
    assert client.post("/api/entrada").status_code == 422


# ------------------------------------------------------------------ exemplos da página


import pytest  # noqa: E402

from lastro.app import ESTATICO, EXEMPLOS  # noqa: E402


@pytest.mark.parametrize(
    ("nome", "altos"),
    [
        ("peticao_texto_branco.pdf", 1),
        ("contrato_texto_oculto.docx", 1),
        ("pagina_com_trecho_escondido.html", 3),
        ("peticao_limpa.pdf", 0),
    ],
)
def test_exemplo_e_servido_e_da_o_resultado_anunciado(nome, altos):
    r = client.get(f"/exemplos/{nome}")
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    rel = client.post("/api/entrada", files={"arquivo": (nome, r.content)}).json()
    assert rel["varrido"] is True
    assert rel["resumo"]["ALTO"] == altos


def test_lista_de_exemplos_bate_com_a_pasta_e_com_a_pagina():
    na_pasta = {p.name for p in (ESTATICO / "exemplos").iterdir()}
    assert na_pasta == set(EXEMPLOS)
    pagina = client.get("/").text
    for nome in EXEMPLOS:
        assert f'data-exemplo="{nome}"' in pagina


@pytest.mark.parametrize("nome", ["nao_existe.pdf", "index.html", "..%2Findex.html", "..%2F..%2Fapp.py"])
def test_exemplo_fora_da_lista_da_404(nome):
    assert client.get(f"/exemplos/{nome}").status_code == 404
