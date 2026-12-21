"""Extração e comparação de números no formato brasileiro: ``R$ 1.234,56``, ``25%``, ``30 dias``."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

Unidade = Literal["brl", "percent", "dias"]

TOLERANCIA = Decimal("0.01")

# Milhar com ponto e decimal com vírgula ("1.234,56"), ou número simples ("80", "6,5", "0.25").
_NUMERO = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
_PADROES: dict[Unidade, re.Pattern[str]] = {
    "brl": re.compile(rf"R\$\s*[-−–]?\s*{_NUMERO}|{_NUMERO}\s*reais\b", re.IGNORECASE),
    "percent": re.compile(rf"{_NUMERO}\s*(?:%|por\s+cento\b)", re.IGNORECASE),
    "dias": re.compile(rf"{_NUMERO}\s*dias?\b", re.IGNORECASE),
}
_MILHAR = re.compile(r"\d{1,3}(?:\.\d{3})+")
# Qualquer número, em qualquer unidade. Não começa no meio de uma palavra nem de outro número ("v2.0.0").
_QUALQUER_NUMERO = re.compile(rf"(?<![\w.,]){_NUMERO}")


@dataclass(frozen=True, slots=True)
class Numero:
    unidade: Unidade
    valor: Decimal  # sempre positivo: o sinal vem das palavras ("prejuízo"), e o juiz confere
    casas: int  # casas decimais escritas no texto, para aceitar arredondamento ("33,3%" para 33,33)
    texto: str


def normalizar(token: str) -> Decimal:
    """``1.234,56`` vira 1234.56; ``2.400`` vira 2400; ``6,5`` vira 6.5; ``0.25`` vira 0.25."""
    if "," in token:
        return Decimal(token.replace(".", "").replace(",", "."))
    if _MILHAR.fullmatch(token):
        return Decimal(token.replace(".", ""))
    return Decimal(token)


def extrair(texto: str, unidades: Iterable[Unidade] = ("brl", "percent", "dias")) -> list[Numero]:
    encontrados: list[Numero] = []
    for unidade in unidades:
        for achado in _PADROES[unidade].finditer(texto):
            token = next(g for g in achado.groups() if g)
            valor = normalizar(token)
            casas = len(token.rsplit(",", 1)[1]) if "," in token else 0
            if "," not in token and "." in token and not _MILHAR.fullmatch(token):
                casas = len(token.rsplit(".", 1)[1])
            encontrados.append(Numero(unidade, valor, casas, achado.group(0).strip()))
    return encontrados


def valores(texto: str) -> list[Decimal]:
    """Todo número escrito no texto, sem a unidade: ``R$ 80``, ``300 reservas``, ``10%`` e ``0,10``."""
    return [normalizar(m.group(1)) for m in _QUALQUER_NUMERO.finditer(texto)]


def fracao_para_percentual(fracao: Decimal) -> Decimal:
    return fracao * 100


def confere(esperado: Decimal, encontrado: Numero, tolerancia: Decimal = TOLERANCIA) -> bool:
    """Dentro da tolerância, ou igual ao esperado arredondado nas casas que o texto mostra."""
    if abs(abs(esperado) - encontrado.valor) <= tolerancia:
        return True
    passo = Decimal(1).scaleb(-encontrado.casas)
    return abs(esperado).quantize(passo, ROUND_HALF_UP) == encontrado.valor


def procurar(esperado: Decimal, unidade: Unidade, encontrados: Iterable[Numero]) -> Numero | None:
    return next((n for n in encontrados if n.unidade == unidade and confere(esperado, n)), None)


def nao_rastreados(resposta: Iterable[Numero], fontes: Iterable[Numero]) -> list[Numero]:
    """Números da resposta (R$ e %) que não aparecem em nenhuma fonte, nem com arredondamento."""
    fontes = list(fontes)
    return [
        n
        for n in resposta
        if n.unidade in ("brl", "percent")
        and not any(f.unidade == n.unidade and confere(f.valor, n) for f in fontes)
    ]
