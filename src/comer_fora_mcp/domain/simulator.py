"""Simulação mensal do Giftback: aritmética decimal, sem LLM e sem acesso externo."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from comer_fora_mcp.domain.conhecimento import Status

CENTAVO = Decimal("0.01")
FORMULA = (
    "custo = reservas_mes x ticket_medio x percentual_giftback; "
    "receita_incremental = reservas_mes x taxa_retorno_estimada x ticket_medio; "
    "resultado_liquido = receita_incremental x margem_contribuicao - custo; "
    "taxa_retorno_equilibrio = percentual_giftback / margem_contribuicao"
)


class PercentualAcimaDoMaximoError(ValueError):
    """Percentual pedido maior que o permitido. A mensagem pode ser mostrada ao cliente."""


@dataclass(frozen=True, slots=True)
class RegraGiftback:
    """Parâmetros de uma versão da política. Percentuais em fração: 0.15 = 15%."""

    doc_id: str
    versao: str
    status: Status
    percentual_maximo: Decimal
    validade_dias: int
    margem_contribuicao: Decimal

    def __post_init__(self) -> None:
        if not (
            0 < self.percentual_maximo <= 1 and 0 < self.margem_contribuicao <= 1 and self.validade_dias > 0
        ):
            raise ValueError("percentuais devem estar entre 0 e 1 e a validade deve ser positiva")


@dataclass(frozen=True, slots=True)
class Cenario:
    ticket_medio: Decimal
    reservas_mes: int
    percentual_giftback: Decimal
    # Nulo é "não informada": o simulador nunca preenche um valor no lugar. Zero é uma taxa de verdade.
    taxa_retorno_estimada: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Simulacao:
    custo_mensal: Decimal
    # Nulos quando falta a taxa de retorno: só o custo e o equilíbrio não dependem dela.
    receita_incremental: Decimal | None
    resultado_liquido: Decimal | None
    taxa_retorno_equilibrio: Decimal
    premissas: list[str]
    faltando: list[str]


def simular(cenario: Cenario, regra: RegraGiftback) -> Simulacao:
    if cenario.percentual_giftback > regra.percentual_maximo:
        raise PercentualAcimaDoMaximoError(
            f"percentual_giftback acima do máximo de {_porcento(regra.percentual_maximo)} "
            f"da regra vigente ({regra.doc_id} v{regra.versao}). Use fração: 0.10 significa 10%."
        )
    faturamento = cenario.reservas_mes * cenario.ticket_medio
    custo = faturamento * cenario.percentual_giftback
    taxa = cenario.taxa_retorno_estimada
    receita = None if taxa is None else faturamento * taxa
    return Simulacao(
        custo_mensal=_em_centavos(custo),
        receita_incremental=None if receita is None else _em_centavos(receita),
        resultado_liquido=None
        if receita is None
        else _em_centavos(receita * regra.margem_contribuicao - custo),
        taxa_retorno_equilibrio=(cenario.percentual_giftback / regra.margem_contribuicao).quantize(
            Decimal("0.0001"), ROUND_HALF_UP
        ),
        faltando=[] if taxa is not None else ["taxa_retorno_estimada"],
        premissas=[
            "O Giftback é cobrado na emissão, em toda reserva concluída, mesmo que o crédito não seja usado.",
            f"Margem de contribuição fictícia de {_porcento(regra.margem_contribuicao)} sobre a receita.",
            "Cada cliente que retorna faz uma visita adicional no mês, com o mesmo ticket médio.",
            f"O crédito vale por {regra.validade_dias} dias.",
            "Não inclui taxas do Comer Fora, totem nem clientes que voltariam sem o Giftback.",
        ],
    )


def _em_centavos(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, ROUND_HALF_UP)


def _porcento(fracao: Decimal) -> str:
    return f"{(fracao * 100).normalize():f}%".replace(".", ",")
