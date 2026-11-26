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
