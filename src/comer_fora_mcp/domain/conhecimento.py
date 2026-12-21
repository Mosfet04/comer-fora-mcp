"""Documentos da base de conhecimento e as regras que os mantêm coerentes."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

Categoria = Literal["reserva", "giftback", "beneficios", "totem", "taxas_e_repasse", "onboarding", "faq"]
Status = Literal["vigente", "revogado"]

SEMVER = re.compile(r"\d+\.\d+\.\d+")


@dataclass(frozen=True, slots=True)
class Documento:
    id: str
    titulo: str
    categoria: Categoria
    versao: str
    status: Status
    vigente_desde: date
    vigente_ate: date | None
    dono: str
    substitui: str | None

    def __post_init__(self) -> None:
        if not SEMVER.fullmatch(self.versao):
            raise ValueError("versao deve ser semver, como 1.0.0")
        if self.status == "revogado" and self.vigente_ate is None:
            raise ValueError("documento revogado exige vigente_ate")
        if self.vigente_ate is not None and self.vigente_ate < self.vigente_desde:
            raise ValueError("vigente_ate anterior a vigente_desde")


@dataclass(frozen=True, slots=True)
class Secao:
    """Unidade de busca: uma seção ``##`` com os metadados do documento."""

    documento: Documento
    titulo: str
    texto: str


def agrupar_por_assunto(documentos: Iterable[Documento]) -> dict[str, str]:
    """Associa cada documento ao mais antigo da sua cadeia de ``substitui``."""
    assuntos: dict[str, str] = {}
    anteriores: dict[str, Documento] = {}
    for documento in sorted(documentos, key=lambda d: d.vigente_desde):
        if documento.id in assuntos:
            raise ValueError(f"id repetido: {documento.id}")
        if documento.substitui is None:
            assuntos[documento.id] = documento.id
        else:
            anterior = anteriores.get(documento.substitui)
            if anterior is None:
                raise ValueError(f"{documento.id} substitui um documento ausente ou mais novo")
            if anterior.status != "revogado":
                raise ValueError(f"{anterior.id} foi substituído e deveria estar revogado")
            assuntos[documento.id] = assuntos[anterior.id]
        anteriores[documento.id] = documento
    return assuntos
