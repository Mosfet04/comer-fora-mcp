"""Busca nas regras: filtra por metadados, ordena e avalia se a base cobre a pergunta."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from comer_fora_mcp.application.indices import Indice, Notas
from comer_fora_mcp.domain.conhecimento import Categoria, Documento, Secao, agrupar_por_assunto

RRF_K = 60  # constante usual do Reciprocal Rank Fusion

Cobertura = Literal["ok", "baixa"]


@dataclass(frozen=True, slots=True)
class Consulta:
    pergunta: str
    categoria: Categoria | None = None
    incluir_revogados: bool = False
    k: int = 5


@dataclass(frozen=True, slots=True)
class Trecho:
    secao: Secao
    score: float


@dataclass(frozen=True, slots=True)
class Resultado:
    trechos: list[Trecho]
    confianca: float
    cobertura: Cobertura
    aviso_conflito: str | None


class Buscador:
    """Com um índice, ordena pela nota dele; com mais de um, pela fusão RRF.

    O primeiro índice define a cobertura. A nota RRF não serve para isso: ela só depende da posição, então o
    primeiro colocado tem quase a mesma nota em qualquer pergunta.
    """

    def __init__(self, secoes: Sequence[Secao], indices: Sequence[Indice], limiar_cobertura: float) -> None:
        self._secoes = secoes
        self._indices = indices
        self._limiar = limiar_cobertura
        self._assuntos = agrupar_por_assunto({s.documento.id: s.documento for s in secoes}.values())
        self._vigentes = np.array([s.documento.status == "vigente" for s in secoes])
        self._categorias = np.array([s.documento.categoria for s in secoes])

    def buscar(self, consulta: Consulta) -> Resultado:
        filtro = self._vigentes | consulta.incluir_revogados
        if consulta.categoria is not None:
            filtro = filtro & (self._categorias == consulta.categoria)
        candidatas = np.flatnonzero(filtro)

        notas = [indice.pontuar(consulta.pergunta, candidatas) for indice in self._indices]
        finais = notas[0] if len(notas) == 1 else fundir_rrf(notas)
        melhores = np.argsort(-finais, kind="stable")[: consulta.k]
        trechos = self._priorizar_vigentes(
            [Trecho(self._secoes[candidatas[i]], float(finais[i])) for i in melhores if finais[i] > 0]
        )

        if consulta.incluir_revogados:
            todos = [Trecho(self._secoes[candidatas[i]], float(nota)) for i, nota in enumerate(finais)]
            trechos += self._completar_versoes(trechos, todos)

        confianca = float(notas[0].max(initial=0))
        return Resultado(
            trechos=trechos,
            confianca=confianca,
            cobertura="ok" if confianca >= self._limiar else "baixa",
            aviso_conflito=self._avisar_conflito(trechos),
        )

    def _priorizar_vigentes(self, trechos: Sequence[Trecho]) -> list[Trecho]:
        """Entre trechos do mesmo assunto, o vigente ocupa a melhor posição; os outros assuntos não se movem.

        Versões do mesmo texto são quase iguais, então a nota não basta para pôr a regra atual na frente.
        """
        assuntos = [self._assuntos[t.secao.documento.id] for t in trechos]
        ordenados = sorted(trechos, key=lambda t: t.secao.documento.status == "revogado")
        filas = {
            a: iter([t for t in ordenados if self._assuntos[t.secao.documento.id] == a]) for a in assuntos
        }
        return [next(filas[assunto]) for assunto in assuntos]

    def _completar_versoes(self, trechos: Sequence[Trecho], candidatos: Sequence[Trecho]) -> list[Trecho]:
        """As seções que faltam dos documentos em conflito, o vigente primeiro. Passam do ``k`` de propósito.

        Para dizer o que mudou é preciso comparar as versões inteiras: uma regra que ficou fora dos ``k``
        primeiros trechos sumiria da comparação sem aviso.
        """
        documentos = {t.secao.documento.id for t in trechos}
        versoes = Counter(self._assuntos[d] for d in documentos)
        em_conflito = {d for d in documentos if versoes[self._assuntos[d]] > 1}
        presentes = {t.secao for t in trechos}
        faltam = [c for c in candidatos if c.secao.documento.id in em_conflito and c.secao not in presentes]
        return sorted(faltam, key=lambda t: t.secao.documento.status == "revogado")

    def _avisar_conflito(self, trechos: Sequence[Trecho]) -> str | None:
        versoes: dict[str, dict[str, Documento]] = {}
        for documento in (t.secao.documento for t in trechos):
            versoes.setdefault(self._assuntos[documento.id], {})[documento.id] = documento
        avisos = [_descrever_conflito(list(docs.values())) for docs in versoes.values() if len(docs) > 1]
        return " ".join(avisos) or None


def fundir_rrf(notas: Sequence[Notas]) -> Notas:
    """Soma 1 / (K + posição) de cada índice. Nota zero não é resultado e não soma."""
    total = np.zeros_like(notas[0])
    for nota in notas:
        posicoes = np.empty(len(nota))
        posicoes[np.argsort(-nota, kind="stable")] = np.arange(1, len(nota) + 1)
        total += np.where(nota > 0, 1 / (RRF_K + posicoes), 0)
    return total


def _descrever_conflito(documentos: list[Documento]) -> str:
    documentos.sort(key=lambda d: d.vigente_desde, reverse=True)
    versoes = ", ".join(f"{d.id} v{d.versao} ({d.status})" for d in documentos)
    return f"Há versões diferentes de '{documentos[0].titulo}': {versoes}. Só a versão vigente vale hoje."
