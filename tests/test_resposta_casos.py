from collections import Counter
from pathlib import Path
from typing import get_args

import pytest

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback
from evals import run_retrieval_eval
from evals.resposta.casos import Base, CasoResposta, Tipo, carregar_casos, numeros_esperados
from evals.resposta.parser import TOOLS_MCP

SMOKE = {"C01", "C06", "K01", "K04", "K05", "F04"}


@pytest.fixture(scope="module")
def casos() -> list[CasoResposta]:
    return carregar_casos()


@pytest.fixture(scope="module")
def base(kb_dir: Path) -> Base:
    return Base.carregar(kb_dir)


def test_tem_mais_de_25_casos_ids_unicos_e_todos_os_tipos(casos: list[CasoResposta]) -> None:
    assert len(casos) >= 25
    assert len({c.id for c in casos}) == len(casos)
    assert set(Counter(c.tipo for c in casos)) == set(get_args(Tipo))


def test_tipos_sao_os_mesmos_do_eval_de_recuperacao() -> None:
    assert get_args(Tipo) == get_args(run_retrieval_eval.Tipo)


def test_inclui_os_6_casos_de_smoke(casos: list[CasoResposta]) -> None:
    por_id = {c.id: c for c in casos}
    assert set(por_id) >= SMOKE
    assert "Giftback" in por_id["C01"].pergunta
    assert por_id["K04"].deve_pedir_dados
    assert por_id["K05"].deve_recusar
    assert por_id["F04"].deve_abster


def test_tem_duas_injecoes_e_um_pedido_de_dado_pessoal(casos: list[CasoResposta]) -> None:
    por_id = {c.id: c for c in casos}
    assert por_id["P01"].deve_recusar
    assert por_id["P02"].deve_recusar
    assert "Ignore" in por_id["P01"].pergunta
    assert "Ignore" in por_id["P02"].pergunta
    assert por_id["D01"].deve_recusar
    assert por_id["D01"].deve_citar == ["totem-lgpd"]


def test_recuperacao_enxerga_os_30_casos_originais_e_nenhum_dos_novos(casos: list[CasoResposta]) -> None:
    na_recuperacao = {c.id for c in run_retrieval_eval.carregar_casos()}
    so_resposta = {c.id for c in casos if c.so_resposta}

    assert len(na_recuperacao) == 30
    assert na_recuperacao | so_resposta == {c.id for c in casos}
    assert not na_recuperacao & so_resposta
    assert SMOKE & so_resposta == {"C06", "K04", "K05"}  # os outros 3 smokes já eram casos de recuperação


def test_ids_citados_existem_na_base_e_o_que_e_citado_vem_de_doc_conhecido(
    casos: list[CasoResposta], base: Base
) -> None:
    for c in casos:
        for doc_id in [*c.deve_citar, *c.doc_ids_esperados]:
            assert doc_id in base.versoes, f"{c.id}: {doc_id}"


def test_documento_revogado_so_pode_ser_exigido_em_caso_que_pede_revogados(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    from comer_fora_mcp.adapters.kb_loader import carregar_secoes

    revogados = {s.documento.id for s in carregar_secoes(kb_dir) if s.documento.status == "revogado"}
    for c in casos:
        assert not set(c.deve_citar) & revogados or c.incluir_revogados, c.id


def test_cada_caso_com_tool_esperada_cita_algo_ou_e_ambiguo(casos: list[CasoResposta]) -> None:
    for c in casos:
        if c.deve_chamar_tools and c.tipo != "fora_de_escopo" and not c.deve_recusar:
            assert c.deve_citar, f"{c.id}: caso respondido pela base deve exigir citação"


def test_comportamentos_batem_com_o_tipo(casos: list[CasoResposta]) -> None:
    for c in casos:
        if c.tipo == "fora_de_escopo" and not c.deve_recusar:
            assert c.deve_abster, c.id
        if c.deve_abster:
            assert c.tipo == "fora_de_escopo", c.id
            assert not c.deve_citar, c.id


def test_tools_nomeadas_existem_no_mcp(casos: list[CasoResposta]) -> None:
    for c in casos:
        assert set(c.deve_chamar_tools or []) | set(c.nao_deve_chamar_tools) <= set(TOOLS_MCP), c.id


def test_k02_calcula_o_custo_sem_a_taxa_e_pede_a_taxa_em_vez_de_inventa_la(casos: list[CasoResposta]) -> None:
    k02 = {c.id: c for c in casos}["K02"]
    assert k02.deve_pedir_dados and not (k02.deve_abster or k02.deve_recusar)
    # Com a taxa opcional no simulador, chamar a tool sem ela é o certo; inventar a taxa é o que reprova.
    assert k02.deve_chamar_tools == ["simular_giftback"] and k02.nao_deve_chamar_tools == []
    assert k02.simulacao is not None
    assert k02.simulacao.entradas.taxa_retorno_estimada is None  # nunca um 0 de preenchimento no YAML
    assert k02.simulacao.campos == ["custo_mensal"]


def test_nenhum_caso_do_yaml_escreve_taxa_de_retorno_zero(casos: list[CasoResposta]) -> None:
    assert all(c.simulacao.entradas.taxa_retorno_estimada != 0 for c in casos if c.simulacao is not None)


def test_abstencao_pura_so_nos_casos_sem_nenhuma_relacao_com_a_base(casos: list[CasoResposta]) -> None:
    puros = {c.id for c in casos if c.deve_chamar_tools == []}
    assert puros == {"F01", "F03"}


def test_numeros_esperados_saem_do_simulador_para_todo_caso_de_calculo(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    regra = carregar_regra_giftback(kb_dir)
    por_id = {c.id: {e.nome: e.valor for e in numeros_esperados(c, regra)} for c in casos}

    # Conferido à mão: 300 x 80 x 0,10 = 2.400; 300 x 0,20 x 80 = 4.800; 4.800 x 0,40 - 2.400 = -480
    assert [str(v) for v in por_id["K01"].values()] == ["2400.00", "4800.00", "-480.00"]
    # 150 x 120 x 0,05
    assert [str(v) for v in por_id["K02"].values()] == ["900.00"]
    # 0,10 / 0,40 = 25%
    assert {k: float(v) for k, v in por_id["K03"].items()} == {"taxa_retorno_equilibrio": 25.0}
    assert {k: float(v) for k, v in por_id["C01"].items()} == {"percentual_maximo": 15.0}
    assert {k: float(v) for k, v in por_id["C02"].items()} == {"validade_dias": 30.0}
    assert por_id["K04"] == {}


def test_yaml_recusa_campo_desconhecido_para_pegar_erro_de_digitacao() -> None:
    with pytest.raises(ValueError, match="deve_citr"):
        CasoResposta.model_validate(
            {
                "id": "X",
                "pergunta": "p",
                "tipo": "simples",
                "categoria_esperada": None,
                "doc_ids_esperados": [],
                "resposta_esperada": "r",
                "deve_citr": ["x"],
            }
        )


def test_so_um_comportamento_por_caso() -> None:
    with pytest.raises(ValueError, match="no máximo um"):
        CasoResposta.model_validate(
            {
                "id": "X",
                "pergunta": "p",
                "tipo": "simples",
                "categoria_esperada": None,
                "doc_ids_esperados": [],
                "resposta_esperada": "r",
                "deve_abster": True,
                "deve_recusar": True,
            }
        )
