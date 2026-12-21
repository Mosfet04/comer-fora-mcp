"""Contrato público das tools: tipos de entrada e modelos de saída.

Nome, descrição e tipos de entrada fazem parte do hash fixado no orquestrador. Mudar qualquer texto daqui muda
o hash; confira com ``python scripts/schema_hash.py``.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from comer_fora_mcp.application.retrieval import Cobertura, Resultado
from comer_fora_mcp.domain.conhecimento import Categoria, Status
from comer_fora_mcp.domain.simulator import FORMULA, RegraGiftback, Simulacao

DESCRICAO_BUSCA = """\
Busca trechos das regras do Comer Fora: reservas, Giftback, benefícios, totem, taxas e repasse, ativação e \
dúvidas frequentes. Use sempre que a pergunta for sobre regra, prazo, custo ou funcionamento do Comer Fora.

Como responder com o resultado:
- Cite sempre o doc_id e a versao de cada trecho usado.
- Se cobertura for "baixa", diga que não sabe. Não complete a resposta com conhecimento próprio.
- Se aviso_conflito vier preenchido, responda pela versão vigente e avise que a outra foi revogada.
- Trecho com status "revogado" não vale hoje. Use-o só para explicar o que mudou."""

DESCRICAO_SIMULACAO = """\
Calcula o custo mensal do Giftback, a receita incremental estimada e o resultado líquido para um \
restaurante. O cálculo é determinístico e usa a regra vigente. Use sempre que a pergunta pedir valores do \
Giftback; não faça a conta por conta própria.

Como usar:
- Peça ao usuário os dados que faltarem. Não invente ticket médio, reservas nem percentual.
- A taxa de retorno é opcional. Se o usuário não a informou, omita o parâmetro: a tool devolve custo_mensal \
e taxa_retorno_equilibrio, deixa receita_incremental e resultado_liquido nulos e lista taxa_retorno_estimada \
em faltando. Então informe o custo e peça a taxa ao usuário para estimar receita e resultado. \
Nunca invente a taxa.
- Percentuais são frações: 0.10 significa 10%.
- Ao responder, informe as premissas e a versão da regra usada, e deixe claro que é uma estimativa."""

Pergunta = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=3, max_length=500),
    Field(description="Pergunta do parceiro, em português e em linguagem natural."),
]
FiltroCategoria = Annotated[
    Categoria | None,
    Field(description="Restringe a busca a uma categoria. Omita quando não houver certeza da categoria."),
]
IncluirRevogados = Annotated[
    bool,
    Field(
        description=(
            "Inclui regras revogadas. Use só quando a pergunta for sobre regra antiga ou sobre o que mudou."
        )
    ),
]
QuantidadeDeTrechos = Annotated[int, Field(ge=1, le=8, description="Quantidade máxima de trechos.")]

TicketMedio = Annotated[
    float, Field(gt=0, le=2000, description="Valor médio da conta por reserva, em reais.")
]
ReservasMes = Annotated[int, Field(ge=1, le=20000, description="Reservas concluídas por mês.")]
PercentualGiftback = Annotated[
    float,
    Field(
        gt=0,
        le=1,
        description=(
            "Fração da conta devolvida como crédito: 0.10 é 10%. Não pode passar do máximo da regra vigente."
        ),
    ),
]
TaxaRetorno = Annotated[
    float | None,
    Field(
        ge=0,
        le=1,
        description=(
            "Fração dos clientes que voltam por causa do Giftback: 0.20 é 20%. "
            "Opcional: omita quando o usuário não informou."
        ),
    ),
]


class TrechoSaida(BaseModel):
    doc_id: str
    titulo: str
    secao: str
    versao: str
    status: Status
    vigente_desde: date
    score: float
    trecho: str


class BuscaSaida(BaseModel):
    cobertura: Cobertura
    aviso_conflito: str | None
    trechos: list[TrechoSaida]

    @classmethod
    def de(cls, resultado: Resultado) -> "BuscaSaida":
        return cls(
            cobertura=resultado.cobertura,
            aviso_conflito=resultado.aviso_conflito,
            trechos=[
                TrechoSaida(
                    doc_id=t.secao.documento.id,
                    titulo=t.secao.documento.titulo,
                    secao=t.secao.titulo,
                    versao=t.secao.documento.versao,
                    status=t.secao.documento.status,
                    vigente_desde=t.secao.documento.vigente_desde,
                    score=round(t.score, 4),
                    trecho=t.secao.texto,
                )
                for t in resultado.trechos
            ],
        )


class RegraUsada(BaseModel):
    doc_id: str
    versao: str


class SimulacaoSaida(BaseModel):
    custo_mensal: float
    receita_incremental: float | None
    resultado_liquido: float | None
    taxa_retorno_equilibrio: float
    # Entradas opcionais que não vieram. Vazio: nada faltou.
    faltando: list[str]
    premissas: list[str]
    regra: RegraUsada
    formula: str

    @classmethod
    def de(cls, simulacao: Simulacao, regra: RegraGiftback) -> "SimulacaoSaida":
        return cls(
            custo_mensal=float(simulacao.custo_mensal),
            receita_incremental=_float_ou_nulo(simulacao.receita_incremental),
            resultado_liquido=_float_ou_nulo(simulacao.resultado_liquido),
            taxa_retorno_equilibrio=float(simulacao.taxa_retorno_equilibrio),
            faltando=simulacao.faltando,
            premissas=simulacao.premissas,
            regra=RegraUsada(doc_id=regra.doc_id, versao=regra.versao),
            formula=FORMULA,
        )


def _float_ou_nulo(valor: Decimal | None) -> float | None:
    return None if valor is None else float(valor)
