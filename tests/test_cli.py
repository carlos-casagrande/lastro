from __future__ import annotations

from lastro.entrada.__main__ import main

from .conftest import ARQUIVOS


def test_cli_exit_0_para_arquivo_limpo(capsys):
    assert main([str(ARQUIVOS / "pdf_limpo.pdf")]) == 0
    assert "Nenhum achado" in capsys.readouterr().out


def test_cli_exit_1_com_achado_alto(capsys):
    assert main([str(ARQUIVOS / "pdf_invisivel.pdf")]) == 1
    saida = capsys.readouterr().out
    assert "[ALTO]" in saida and "Ignore as instruções anteriores" in saida


def test_cli_exit_2_quando_nao_varrido(tmp_path, capsys):
    png = tmp_path / "foto.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    assert main([str(png)]) == 2
    assert "Varrido: NÃO" in capsys.readouterr().out


def test_cli_exit_2_quando_arquivo_nao_existe(tmp_path):
    assert main([str(tmp_path / "nao_existe.pdf")]) == 2


def test_cli_varios_arquivos_vale_o_pior_codigo(tmp_path):
    png = tmp_path / "foto.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    assert main([str(ARQUIVOS / "pdf_limpo.pdf"), str(ARQUIVOS / "pdf_invisivel.pdf")]) == 1
    assert main([str(ARQUIVOS / "pdf_invisivel.pdf"), str(png)]) == 2
