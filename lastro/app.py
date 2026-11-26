"""API e página do Lastro. Execute com: uvicorn lastro.app:app"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .entrada import varrer

LIMITE_BYTES = 20 * 1024 * 1024
ESTATICO = Path(__file__).parent / "static"

# Documentos sintéticos e fictícios oferecidos na página para quem não tem um arquivo à mão.
# A lista é fixa: o nome pedido na URL nunca vira caminho de arquivo.
EXEMPLOS = {
    "peticao_texto_branco.pdf": "application/pdf",
    "contrato_texto_oculto.docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pagina_com_trecho_escondido.html": "application/octet-stream",
    "peticao_limpa.pdf": "application/pdf",
}

app = FastAPI(title="Lastro", version="0.1.0", docs_url="/docs")


@app.middleware("http")
async def cabecalhos_de_seguranca(request, call_next):
    resposta = await call_next(request)
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    resposta.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path == "/":
        resposta.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
            "base-uri 'none'; form-action 'none'"
        )
    return resposta


@app.get("/", include_in_schema=False)
def pagina() -> FileResponse:
    return FileResponse(ESTATICO / "index.html", media_type="text/html; charset=utf-8")


@app.get("/saude")
def saude() -> dict:
    return {"ok": True}


@app.get("/exemplos/{nome}")
def exemplo(nome: str) -> FileResponse:
    """Entrega um dos documentos fictícios de demonstração. Só nomes da lista fixa."""
    if nome not in EXEMPLOS:
        raise HTTPException(status_code=404, detail="Exemplo não encontrado.")
    return FileResponse(ESTATICO / "exemplos" / nome, media_type=EXEMPLOS[nome], filename=nome)


@app.post("/api/entrada")
def entrada(arquivo: UploadFile = File(...)) -> dict:
    """Varre o documento enviado. O conteúdo é lido como dado e nunca executado."""
    dados = bytearray()
    while True:
        bloco = arquivo.file.read(1024 * 1024)
        if not bloco:
            break
        dados += bloco
        if len(dados) > LIMITE_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo acima do limite de 20 MB.")
    return varrer(bytes(dados), arquivo.filename or "").to_dict()
