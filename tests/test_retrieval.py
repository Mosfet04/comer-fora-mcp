from collections.abc import Sequence

import numpy as np
import pytest

from comer_fora_mcp.adapters.embeddings import FakeEmbedder
from comer_fora_mcp.application.indices import IndiceLexical, IndiceSemantico
from comer_fora_mcp.application.retrieval import Buscador, Consulta, Resultado, fundir_rrf
from comer_fora_mcp.domain.conhecimento import Secao
from tests.apoio import IndiceFixo

PERGUNTA_GIFTBACK = "Qual o percentual máximo do Giftback?"


@pytest.fixture(scope="module")
def buscador(secoes: list[Secao]) -> Buscador:
    return Buscador(
        secoes, [IndiceSemantico(secoes, FakeEmbedder()), IndiceLexical(secoes)], limiar_cobertura=0.2
    )


def ids(resultado: Resultado) -> list[str]:
    return [t.secao.documento.id for t in resultado.trechos]


def test_por_padrao_so_retorna_vigentes(buscador: Buscador) -> None:
    resultado = buscador.buscar(Consulta(PERGUNTA_GIFTBACK, k=8))

    assert ids(resultado)[0] == "giftback-politica-v2"
    assert {t.secao.documento.status for t in resultado.trechos} == {"vigente"}
    assert resultado.aviso_conflito is None


def test_com_a_flag_retorna_revogados_marcados_e_avisa_o_conflito(buscador: Buscador) -> None:
    resultado = buscador.buscar(Consulta(PERGUNTA_GIFTBACK, incluir_revogados=True))
    status = {t.secao.documento.id: t.secao.documento.status for t in resultado.trechos}

    assert status["giftback-politica-v1"] == "revogado"
    assert status["giftback-politica-v2"] == "vigente"
    assert resultado.aviso_conflito is not None
    assert (
        "giftback-politica-v2 v2.0.0 (vigente), giftback-politica-v1 v1.0.0 (revogado)"
        in resultado.aviso_conflito
    )


def test_vigente_vem_antes_do_revogado_do_mesmo_assunto_sem_mover_os_outros(secoes: list[Secao]) -> None:
    ordem = ["giftback-politica-v1", "totem-lgpd", "giftback-politica-v2", "reservas-politica-v1"]
    buscador = Buscador(secoes, [IndiceFixo(secoes, ordem)], limiar_cobertura=0.5)

    assert ids(buscador.buscar(Consulta("pergunta", incluir_revogados=True))) == [
        "giftback-politica-v2",
        "totem-lgpd",
        "giftback-politica-v1",
        "reservas-politica-v1",
    ]


def test_filtra_por_categoria_antes_de_ordenar(buscador: Buscador) -> None:
    resultado = buscador.buscar(Consulta(PERGUNTA_GIFTBACK, categoria="totem"))
    assert resultado.trechos
    assert {t.secao.documento.categoria for t in resultado.trechos} == {"totem"}


def test_respeita_k_e_ordena_por_score(buscador: Buscador) -> None:
    scores = [t.score for t in buscador.buscar(Consulta("reserva", k=3)).trechos]
    assert len(scores) == 3
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("pergunta", ["Quem ganhou a Copa do Mundo de 1994?", "??? !!!"])
def test_cobertura_baixa_fora_do_dominio(buscador: Buscador, pergunta: str) -> None:
    assert buscador.buscar(Consulta(pergunta)).cobertura == "baixa"


def test_cobertura_ok_dentro_do_dominio(buscador: Buscador) -> None:
    assert buscador.buscar(Consulta(PERGUNTA_GIFTBACK)).cobertura == "ok"


@pytest.mark.parametrize("pergunta", [PERGUNTA_GIFTBACK, "xilofone", "giftback " * 60])
def test_nota_lexical_fica_entre_zero_e_um(secoes: list[Secao], pergunta: str) -> None:
    notas = IndiceLexical(secoes).pontuar(pergunta, np.arange(len(secoes)))
    assert notas.min() >= 0
    assert notas.max() <= 1


@pytest.mark.parametrize(
    ("notas", "esperado"),
    [
        ([[0.9, 0.5], [0.1, 0.8]], [1 / 61 + 1 / 62, 1 / 62 + 1 / 61]),
        ([[0.9, 0.5], [0.0, 0.8]], [1 / 61, 1 / 62 + 1 / 61]),
    ],
    ids=["empate", "nota zero não soma"],
)
def test_rrf_conferido_a_mao(notas: Sequence[Sequence[float]], esperado: list[float]) -> None:
    assert fundir_rrf([np.array(n) for n in notas]) == pytest.approx(esperado)
