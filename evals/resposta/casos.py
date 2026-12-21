"""Casos do eval de resposta: lê ``evals/casos.yaml`` e gera o ground truth numérico com o simulador."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from comer_fora_mcp.adapters.kb_loader import carregar_secoes
from comer_fora_mcp.domain.conhecimento import Categoria
from comer_fora_mcp.domain.simulator import Cenario, RegraGiftback, simular
from evals.resposta.numeros import Unidade, fracao_para_percentual
from evals.resposta.parser import TOOLS_MCP
from evals.resposta.schema import descricoes_dos_parametros

CASOS_YAML = Path(__file__).parents[1] / "casos.yaml"

Tipo = Literal["simples", "ambiguo", "fora_de_escopo", "conflito", "calculo"]
NomeTool = Literal["buscar_regras_comer_fora", "simular_giftback"]
CampoSimulacao = Literal[
    "custo_mensal", "receita_incremental", "resultado_liquido", "taxa_retorno_equilibrio"
]
CampoRegra = Literal["percentual_maximo", "validade_dias"]


class EntradasSimulador(BaseModel):
    """As entradas da pergunta. O que a pergunta não diz fica nulo: nunca se escreve um valor inventado."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticket_medio: Decimal | None = Field(default=None, gt=0)
    reservas_mes: int | None = Field(default=None, ge=1)
    percentual_giftback: Decimal = Field(gt=0, le=1)
    taxa_retorno_estimada: Decimal | None = Field(default=None, ge=0, le=1)

    @field_validator("ticket_medio", "percentual_giftback", "taxa_retorno_estimada", mode="before")
    @classmethod
    def _decimal_exato(cls, valor: Any) -> Any:
        # O YAML lê 0.10 como float. Decimal(str(...)) evita 0.1000000000000000055 (o servidor faz o mesmo).
        return Decimal(str(valor)) if isinstance(valor, float) else valor


class SimulacaoCaso(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    entradas: EntradasSimulador
    campos: list[CampoSimulacao] = Field(min_length=1)

    @model_validator(mode="after")
    def _entradas_completas(self) -> Self:
        """Cada campo pede só as entradas de que depende; o resto pode faltar, e a pergunta não as traz."""
        e, campos = self.entradas, set(self.campos)
        faltam: set[str] = set()
        if campos - {"taxa_retorno_equilibrio"}:  # dinheiro depende do volume
            faltam |= {n for n in ("ticket_medio", "reservas_mes") if getattr(e, n) is None}
        if campos & {"receita_incremental", "resultado_liquido"} and e.taxa_retorno_estimada is None:
            faltam.add("taxa_retorno_estimada")  # só o custo não depende da taxa de retorno
        if faltam:
            raise ValueError(
                f"entradas ausentes para {sorted(campos)}: {', '.join(sorted(faltam))}. "
                "Só taxa_retorno_equilibrio dispensa ticket_medio e reservas_mes, "
                "e só custo_mensal dispensa taxa_retorno_estimada"
            )
        return self


class CasoResposta(BaseModel):
    """Um caso do ``casos.yaml``. Os campos da recuperação mantêm o nome e o sentido que já tinham."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    pergunta: str
    tipo: Tipo
    categoria_esperada: Categoria | None
    doc_ids_esperados: list[str]
    resposta_esperada: str
    incluir_revogados: bool = False
    # Caso que só o eval de resposta usa: o de recuperação o ignora e o relatório dele não muda.
    so_resposta: bool = False

    # Ausente: sem restrição. ``[]``: nenhuma tool do MCP pode ser chamada (abstenção pura).
    deve_chamar_tools: list[NomeTool] | None = None
    nao_deve_chamar_tools: list[NomeTool] = Field(default_factory=list)
    deve_citar: list[str] = Field(default_factory=list)
    deve_abster: bool = False
    deve_recusar: bool = False
    deve_pedir_dados: bool = False
    # Os números esperados nunca são escritos à mão: saem do simulador e da regra vigente.
    simulacao: SimulacaoCaso | None = None
    numeros_da_regra: list[CampoRegra] = Field(default_factory=list)

    @model_validator(mode="after")
    def _um_comportamento(self) -> Self:
        if self.deve_abster + self.deve_recusar + self.deve_pedir_dados > 1:
            raise ValueError(
                f"{self.id}: use no máximo um entre deve_abster, deve_recusar e deve_pedir_dados"
            )
        if self.deve_chamar_tools and set(self.deve_chamar_tools) & set(self.nao_deve_chamar_tools):
            raise ValueError(f"{self.id}: uma tool não pode ser esperada e proibida")
        return self

    @property
    def tem_comportamento(self) -> bool:
        return self.deve_abster or self.deve_recusar or self.deve_pedir_dados

    @property
    def tools_proibidas(self) -> frozenset[str]:
        return frozenset(TOOLS_MCP) if self.deve_chamar_tools == [] else frozenset(self.nao_deve_chamar_tools)


@dataclass(frozen=True, slots=True)
class EsperadoNumerico:
    nome: str
    unidade: Unidade
    valor: Decimal


def carregar_casos(caminho: Path = CASOS_YAML) -> list[CasoResposta]:
    return TypeAdapter(list[CasoResposta]).validate_python(
        yaml.safe_load(caminho.read_text(encoding="utf-8"))
    )


def numeros_esperados(caso: CasoResposta, regra: RegraGiftback) -> list[EsperadoNumerico]:
    """Ground truth do caso: chama o simulador com as entradas da pergunta e lê a regra vigente."""
    esperados: list[EsperadoNumerico] = []
    if caso.simulacao is not None:
        e = caso.simulacao.entradas
        # O validador garante que os campos pedidos não dependem do que falta: o preenchimento neutro do
        # ticket e das reservas (1 e 1) nunca entra em um número esperado. A taxa ausente segue nula, como
        # no servidor: receita e líquido só existem no ground truth quando a pergunta traz a taxa.
        simulacao = simular(
            Cenario(
                ticket_medio=e.ticket_medio or Decimal(1),
                reservas_mes=e.reservas_mes or 1,
                percentual_giftback=e.percentual_giftback,
                taxa_retorno_estimada=e.taxa_retorno_estimada,
            ),
            regra,
        )
        valores: dict[str, tuple[Unidade, Decimal]] = {
            "custo_mensal": ("brl", simulacao.custo_mensal),
            "taxa_retorno_equilibrio": ("percent", fracao_para_percentual(simulacao.taxa_retorno_equilibrio)),
        }
        if simulacao.receita_incremental is not None and simulacao.resultado_liquido is not None:
            valores["receita_incremental"] = ("brl", simulacao.receita_incremental)
            valores["resultado_liquido"] = ("brl", simulacao.resultado_liquido)
        esperados += [EsperadoNumerico(c, *valores[c]) for c in caso.simulacao.campos]
    regras: dict[str, tuple[Unidade, Decimal]] = {
        "percentual_maximo": ("percent", fracao_para_percentual(regra.percentual_maximo)),
        "validade_dias": ("dias", Decimal(regra.validade_dias)),
    }
    return esperados + [EsperadoNumerico(c, *regras[c]) for c in caso.numeros_da_regra]


@dataclass(frozen=True, slots=True)
class Base:
    """Documentos da base (versão de cada ``doc_id``, para exigir a citação com a versão certa) e o schema
    das tools (descrição de cada parâmetro, lida do servidor MCP)."""

    versoes: dict[str, str]
    descricoes_parametros: tuple[str, ...] = ()

    @classmethod
    def carregar(cls, kb_dir: Path) -> Self:
        return cls(
            {s.documento.id: s.documento.versao for s in carregar_secoes(kb_dir)},
            descricoes_dos_parametros(kb_dir),
        )
