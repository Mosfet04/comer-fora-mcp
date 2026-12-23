from collections import Counter

import pytest

from comer_fora_mcp.application.retrieval import Buscador
from comer_fora_mcp.domain.conhecimento import Secao
from comer_fora_mcp.montagem import LIMIAR_PADRAO
from evals import validar_limiar
from evals.run_retrieval_eval import Caso, avaliar, carregar_casos
from tests.apoio import IndiceFixo


def caso(tipo: str, esperados: list[str]) -> Caso:
    return Caso("X", "pergunta", tipo, None, esperados, "", incluir_revogados=True)  # type: ignore[arg-type]


def test_metricas_conferidas_a_mao(secoes: list[Secao]) -> None:
    buscador = Buscador(secoes, [IndiceFixo(secoes, ["totem-lgpd", "faq-parceiro"])], limiar_cobertura=0.5)
    resultado = avaliar(caso("simples", ["faq-parceiro", "glossario"]), buscador, k=5)

    assert (resultado.hit, resultado.recall, resultado.mrr) == (True, 0.5, 0.5)
    assert resultado.vigente_acima is None
    assert not resultado.falhou


@pytest.mark.parametrize(
    ("ordem", "esperado"),
    [
        (["giftback-politica-v2", "giftback-politica-v1"], True),
        (["giftback-politica-v1"], False),
        (["giftback-politica-v2"], True),
        (["faq-parceiro"], False),
    ],
)
def test_conflito_exige_vigente_acima_do_revogado(
    secoes: list[Secao], ordem: list[str], esperado: bool
) -> None:
    buscador = Buscador(secoes, [IndiceFixo(secoes, ordem)], limiar_cobertura=0.5)
    assert avaliar(caso("conflito", ["giftback-politica-v2"]), buscador, k=5).vigente_acima is esperado


def test_fora_de_escopo_so_mede_cobertura(secoes: list[Secao]) -> None:
    buscador = Buscador(secoes, [IndiceFixo(secoes, ["faq-parceiro"])], limiar_cobertura=0.5)
    resultado = avaliar(caso("fora_de_escopo", []), buscador, k=5)
    assert resultado.hit is None
    assert resultado.falhou


def test_casos_seguem_a_distribuicao_minima_e_a_base(secoes: list[Secao]) -> None:
    casos = carregar_casos()
    documentos = {s.documento.id: s.documento for s in secoes}
    minimo = {"simples": 10, "ambiguo": 4, "fora_de_escopo": 4, "conflito": 4, "calculo": 3}

    assert len(casos) >= 25
    assert len({c.id for c in casos}) == len(casos)
    assert Counter(c.tipo for c in casos) >= Counter(minimo)
    for c in casos:
        assert bool(c.doc_ids_esperados) == (c.tipo != "fora_de_escopo")
        assert all(documentos[d].status == "vigente" for d in c.doc_ids_esperados)
        assert c.categoria_esperada in {None, *(documentos[d].categoria for d in c.doc_ids_esperados)}


def test_perguntas_de_validacao_do_limiar_nao_estao_nos_casos_e_batem_com_o_resultado_citado() -> None:
    perguntas = validar_limiar.carregar()
    limiar = LIMIAR_PADRAO["hybrid"]

    assert not {p.pergunta for p in perguntas} & {c.pergunta for c in carregar_casos()}
    dentro = [p.confianca >= limiar for p in perguntas if p.esperada == "ok"]
    fora = [p.confianca < limiar for p in perguntas if p.esperada == "baixa"]
    assert (sum(dentro), len(dentro), sum(fora), len(fora)) == (9, 10, 10, 10)
