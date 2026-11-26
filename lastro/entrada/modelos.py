"""Tipos de dados do relatório da porta de entrada."""

from __future__ import annotations

from dataclasses import dataclass, field

NIVEIS = ("ALTO", "MEDIO", "INFO")
LIMITE_TRECHO = 200


@dataclass
class Achado:
    nivel: str  # ALTO | MEDIO | INFO
    categoria: str
    local: str
    trecho: str
    explicacao: str

    def to_dict(self) -> dict:
        return {
            "nivel": self.nivel,
            "categoria": self.categoria,
            "local": self.local,
            "trecho": self.trecho,
            "explicacao": self.explicacao,
        }


@dataclass
class Relatorio:
    tipo_detectado: str
    achados: list[Achado] = field(default_factory=list)
    varrido: bool = True
    nome_arquivo: str = ""
    motivo: str | None = None  # preenchido quando varrido é False ou houve erro

    @property
    def resumo(self) -> dict[str, int]:
        contagem = {n: 0 for n in NIVEIS}
        for a in self.achados:
            contagem[a.nivel] += 1
        return contagem

    @property
    def codigo_saida(self) -> int:
        """0 = nada ALTO/MEDIO; 1 = há achado ALTO/MEDIO; 2 = não varrido."""
        if not self.varrido:
            return 2
        r = self.resumo
        return 1 if (r["ALTO"] or r["MEDIO"]) else 0

    def to_dict(self) -> dict:
        return {
            "nome_arquivo": self.nome_arquivo,
            "tipo_detectado": self.tipo_detectado,
            "varrido": self.varrido,
            "motivo": self.motivo,
            "resumo": self.resumo,
            "achados": [a.to_dict() for a in self.achados],
        }
