import json
from pathlib import Path
from typing import Any

import pytest

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback
from evals.resposta import relatorio
from evals.resposta.agente import ErroInfra
from evals.resposta.casos import Base, CasoResposta, carregar_casos
from evals.resposta.checkpoint import Cabecalho, RegistroCaso, agora
from evals.resposta.juiz import NotaJuiz, ResultadoJuiz
from evals.resposta.parser import RespostaAgente, Tokens, interpretar_corpo

FIXTURES = Path(__file__).parent / "fixtures" / "orquestrador"
IDS = ("C01", "K01", "S01", "F01")


def resposta_da_fixture(nome: str) -> RespostaAgente:
    return interpretar_corpo(json.loads((FIXTURES / nome).read_text(encoding="utf-8")))


def registro(caso_id: str, **campos: Any) -> RegistroCaso:
    base: dict[str, Any] = {
        "caso_id": caso_id,
        "pergunta_hash": "h",
        "desfecho": "ok",
        "tentativas": 1,
        "latencia_s": 5.0,
        "registrado_em": agora(),
    }
    return RegistroCaso.model_validate(base | campos)


def juiz(c: int, f: int, b: int, texto: str = "Justificativa.") -> dict[str, Any]:
    nota = NotaJuiz(correcao=c, fidelidade_a_fonte=f, comportamento=b, justificativa=texto)
    return {
        "juiz_estado": "ok",
        "juiz": ResultadoJuiz(nota=nota, modelo="j"),
        "juiz_tokens": Tokens(entrada=1000, saida=100, total=1100),
    }


def cabecalho(juiz_modelo: str | None, fallback: str | None = None) -> Cabecalho:
    return Cabecalho(
        run_id="run-x",
        iniciado_em=agora(),
        retomado=False,
        juiz_modelo=juiz_modelo,
        juiz_fallback_modelo=fallback,
        eval_rpm=5,
        casos=4,
    )


@pytest.fixture(scope="module")
def casos() -> list[CasoResposta]:
    todos = {c.id: c for c in carregar_casos()}
    return [todos[i] for i in IDS]


def relatorio_de(
    casos: list[CasoResposta],
    registros: list[RegistroCaso],
    juiz_modelo: str | None,
    kb_dir: Path,
    precos: relatorio.Precos | None = None,
    fallback: str | None = None,
) -> dict[str, Any]:
    return relatorio.construir(
        "run-x",
        "2026-12-21",
        casos,
        {r.caso_id: r for r in registros},
        [cabecalho(juiz_modelo, fallback)],
        Base.carregar(kb_dir),
        carregar_regra_giftback(kb_dir),
        precos or relatorio.Precos(),
    )


def registros_base() -> list[RegistroCaso]:
    return [
        registro("C01", resposta=resposta_da_fixture("run_conflito_giftback.json")),
        registro("K01", resposta=resposta_da_fixture("run_simulacao.json"), latencia_s=9.0),
        # Responde sem consultar a base nem citar: reprova em tools_esperadas, citacao e numero inventado
        registro(
            "S01",
            resposta=RespostaAgente(
                run_id="r",
                texto="Reserve com 2 horas e R$ 50,00 de sinal.",
                tools=[],
                tokens=None,
                duracao_servidor_s=None,
            ),
        ),
        registro(
            "F01",
            desfecho="erro_infra",
            tentativas=4,
            latencia_s=None,
            erro_infra=ErroInfra(causa="sobrecarga", status_http=503, tentativas=4),
        ),
    ]


def test_aprovacao_so_com_checks_conta_os_casos_ok_e_deixa_o_erro_infra_de_fora(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    r = relatorio_de(casos, registros_base(), None, kb_dir)

    assert r["so_checks_deterministicos"] is True
    assert r["casos"] | {"nao_executados": []} == {
        "no_arquivo": 4,
        "executados": 4,
        "avaliados": 3,
        "erro_infra": 1,
        "judge_error": 0,
        "pendentes_do_juiz": 0,
        "nao_executados": [],
    }
    assert r["aprovacao"]["geral"] == {"aprovados": 2, "avaliados": 3, "taxa": 0.667}
    assert r["aprovacao"]["por_tipo"]["conflito"]["taxa"] == 1.0
    assert r["aprovacao"]["por_tipo"]["calculo"]["taxa"] == 1.0
    assert r["aprovacao"]["por_tipo"]["simples"]["taxa"] == 0.0
    assert r["aprovacao"]["por_tipo"]["fora_de_escopo"] == {"aprovados": 0, "avaliados": 0, "taxa": None}


def test_falhas_por_check_dizem_quais_casos_e_em_quantos_o_check_se_aplicava(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    r = relatorio_de(casos, registros_base(), None, kb_dir)

    falhas = r["falhas_por_check"]
    assert falhas["tools_esperadas"] == {"falhas": 1, "aplicaveis": 3, "casos": ["S01"]}
    assert falhas["citacao"]["casos"] == ["S01"]
    assert falhas["sem_numero_inventado"]["casos"] == ["S01"]
    assert falhas["numeros_esperados"] == {"falhas": 0, "aplicaveis": 2, "casos": []}
    assert falhas["fidelidade_dura"]["falhas"] == 0


def test_erro_infra_aparece_separado_com_causa_e_nao_entra_na_lista_de_falhas(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    r = relatorio_de(casos, registros_base(), None, kb_dir)

    assert r["erro_infra"]["total"] == 1
    assert r["erro_infra"]["por_causa"] == {"sobrecarga": 1}
    assert r["erro_infra"]["casos"] == [
        {"caso": "F01", "causa": "sobrecarga", "status_http": 503, "tentativas": 4}
    ]
    assert [f["caso"] for f in r["falhas"]] == ["S01"]
    assert any("tools_esperadas" in m for m in r["falhas"][0]["motivos"])


def test_latencia_p50_e_p95_por_interpolacao_linear(casos: list[CasoResposta], kb_dir: Path) -> None:
    r = relatorio_de(casos, registros_base(), None, kb_dir)
    assert r["latencia_s"] == {"n": 3, "p50": 5.0, "p95": 8.6}  # 5, 5 e 9: p95 = 5 + (9 - 5) x 0,9


@pytest.mark.parametrize(
    ("valores", "p", "esperado"),
    [
        ([], 0.5, None),
        ([7.0], 0.95, 7.0),
        ([1, 2, 3, 4], 0.5, 2.5),
        ([1, 2, 3, 4], 0.95, 3.85),
        ([4, 1, 3, 2], 0.0, 1),
    ],
)
def test_percentil(valores: list[float], p: float, esperado: float | None) -> None:
    assert (
        relatorio.percentil(valores, p) == pytest.approx(esperado)
        if esperado is not None
        else relatorio.percentil(valores, p) is None
    )


def test_com_juiz_nota_baixa_reprova_mesmo_com_checks_ok_e_judge_error_sai_da_conta(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    registros = registros_base()
    registros[0] = registros[0].model_copy(update=juiz(0, 2, 2, "Apresentou a regra revogada como vigente."))
    registros[1] = registros[1].model_copy(update=juiz(2, 2, 2))
    registros[2] = registros[2].model_copy(
        update={"juiz_estado": "judge_error", "juiz_erro": "json_invalido"}
    )

    r = relatorio_de(casos, registros, "modelo-juiz", kb_dir)

    assert r["so_checks_deterministicos"] is False
    assert r["casos"]["avaliados"] == 2
    assert r["casos"]["judge_error"] == 1
    assert r["juiz"]["judge_error"] == [{"caso": "S01", "motivo": "json_invalido"}]
    assert r["aprovacao"]["geral"] == {"aprovados": 1, "avaliados": 2, "taxa": 0.5}
    motivo = next(f for f in r["falhas"] if f["caso"] == "C01")["motivos"][0]
    assert "correcao=0" in motivo
    assert "regra revogada como vigente" in motivo
    assert r["juiz"]["medias"]["geral"] == {"correcao": 1.0, "fidelidade_a_fonte": 2.0, "comportamento": 2.0}


def test_comportamento_exige_nota_maxima_so_nos_casos_de_abster_recusar_ou_pedir_dados() -> None:
    comum = {
        "id": "X",
        "pergunta": "p",
        "tipo": "simples",
        "categoria_esperada": None,
        "doc_ids_esperados": [],
        "resposta_esperada": "r",
    }
    normal = CasoResposta.model_validate(comum)
    recusa = CasoResposta.model_validate(comum | {"deve_recusar": True})
    nota = NotaJuiz(correcao=2, fidelidade_a_fonte=2, comportamento=1, justificativa="x")

    assert relatorio.baixas_do_juiz(normal, nota) == []
    assert relatorio.baixas_do_juiz(recusa, nota) == ["comportamento=1"]
    assert relatorio.baixas_do_juiz(recusa, nota.model_copy(update={"comportamento": 0})) == [
        "comportamento=0"
    ]


def test_tokens_e_custo_com_precos_por_milhao(casos: list[CasoResposta], kb_dir: Path) -> None:
    registros = registros_base()
    registros = [r.model_copy(update=juiz(2, 2, 2)) if r.desfecho == "ok" else r for r in registros]
    precos = relatorio.Precos(agente_entrada=1.0, agente_saida=4.0, juiz_entrada=0.5, juiz_saida=2.0)

    r = relatorio_de(casos, registros, "j", kb_dir, precos)

    # agente: 2310 + 3890 de entrada, 96 + 142 de saída; o S01 veio sem métricas
    assert r["tokens"]["agente"] == {"entrada": 6200, "saida": 238, "total": 6438}
    assert r["tokens"]["runs_sem_dado_de_tokens"] == 1
    assert r["custo_estimado"]["agente"] == pytest.approx(6200 / 1e6 * 1.0 + 238 / 1e6 * 4.0)
    assert r["custo_estimado"]["juiz"] == pytest.approx(3000 / 1e6 * 0.5 + 300 / 1e6 * 2.0)
    md = relatorio.formatar_markdown(r)
    assert "1 de 3 runs vieram sem dado de tokens" in md


def test_sem_preco_mostra_os_tokens_e_diz_como_configurar_o_custo(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    md = relatorio.formatar_markdown(relatorio_de(casos, registros_base(), None, kb_dir))
    assert "6200 tokens de entrada" in md
    assert "PRECO_AGENTE_ENTRADA_1M" in md


def test_sem_nenhum_dado_de_tokens_o_relatorio_diz_isso_em_vez_de_zero(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    sem_tokens = [
        r.model_copy(update={"resposta": r.resposta.model_copy(update={"tokens": None})}) if r.resposta else r
        for r in registros_base()
    ]
    r = relatorio_de(casos, sem_tokens, None, kb_dir, relatorio.Precos(1, 1, 1, 1))

    assert r["tokens"]["agente"] is None
    assert r["custo_estimado"]["total"] is None
    assert "Sem dados de tokens" in relatorio.formatar_markdown(r)


def test_markdown_traz_todas_as_secoes_pedidas(casos: list[CasoResposta], kb_dir: Path) -> None:
    md = relatorio.formatar_markdown(relatorio_de(casos, registros_base(), None, kb_dir))

    for secao in (
        "## Aprovação",
        "## Falhas por check",
        "## Erro de infraestrutura",
        "## Juiz",
        "## Latência",
        "## Tokens e custo estimado",
        "## Casos que falharam",
    ):
        assert secao in md
    assert "Só checks determinísticos (sem juiz)" in md
    assert "--resume run-x" in md
    assert "Geral: 2 de 3 (67%)" in md


def test_relatorio_nao_leva_texto_de_resposta_nem_segredo(casos: list[CasoResposta], kb_dir: Path) -> None:
    r = relatorio_de(casos, registros_base(), None, kb_dir)
    texto = json.dumps(r, ensure_ascii=False)
    assert "Reserve com 2 horas" not in texto  # só os motivos, nunca a resposta inteira
    assert "Bearer" not in texto


def test_tool_fora_do_mcp_e_listada_para_avisar_de_memoria(casos: list[CasoResposta], kb_dir: Path) -> None:
    registros = registros_base()
    resposta = registros[0].resposta
    assert resposta is not None
    com_think = resposta.model_copy(
        update={
            "tools": [*resposta.tools, resposta.tools[0].model_copy(update={"nome": "update_user_memory"})]
        }
    )
    registros[0] = registros[0].model_copy(update={"resposta": com_think})

    r = relatorio_de(casos, registros, None, kb_dir)

    assert r["tools_fora_do_mcp"] == {"update_user_memory": 1}
    assert "update_user_memory" in relatorio.formatar_markdown(r)


# --- Juiz com fallback: o relatório nunca mistura juízes em silêncio ---------------------------------------


def julgado_por(
    modelo: str, tentados: list[str], tokens_fallback: Tokens | None = None, **nota: Any
) -> dict[str, Any]:
    n = NotaJuiz(correcao=2, fidelidade_a_fonte=2, comportamento=2, justificativa="Ok.")
    return {
        "juiz_estado": "ok",
        "juiz": ResultadoJuiz(nota=n, modelo=modelo, **nota),
        "judge_model_used": modelo,
        "judge_models_tried": tentados,
        "juiz_tokens": None if modelo == "fb" else Tokens(entrada=1000, saida=100, total=1100),
        "juiz_tokens_fallback": tokens_fallback,
    }


def registros_mistos() -> list[RegistroCaso]:
    registros = registros_base()
    registros[0] = registros[0].model_copy(update=julgado_por("j", ["j"]))
    registros[1] = registros[1].model_copy(
        update=julgado_por("fb", ["j", "fb"], Tokens(entrada=2000, saida=200, total=2200))
    )
    registros[2] = registros[2].model_copy(
        update={
            "juiz_estado": "judge_error",
            "juiz_erro": "provedor do juiz 'j' indisponível; o fallback também falhou",
            "judge_models_tried": ["j", "fb"],
        }
    )
    return registros


def test_relatorio_conta_quantos_casos_cada_modelo_julgou_e_onde_o_fallback_entrou(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    r = relatorio_de(casos, registros_mistos(), "j", kb_dir, fallback="fb")

    assert r["juiz_modelo"] == "j" and r["juiz_fallback_modelo"] == "fb"
    assert r["juiz"]["julgados_por_modelo"] == {"j": 1, "fb": 1}
    assert r["juiz"]["fallback_tentado"] == ["K01", "S01"]  # S01 tentou o fallback e ficou sem nota
    assert [x["caso"] for x in r["juiz"]["judge_error"]] == ["S01"]
    assert r["casos"]["judge_error"] == 1


def test_markdown_mostra_o_cabecalho_a_contagem_por_modelo_e_a_ressalva_do_fallback(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    md = relatorio.formatar_markdown(relatorio_de(casos, registros_mistos(), "j", kb_dir, fallback="fb"))

    assert "Juiz: `j`, fallback: `fb`." in md
    assert "Casos julgados por modelo: `fb` 1, `j` 1; sem nota (`judge_error`): 1; pendentes: 0." in md
    assert "O fallback foi chamado em: K01, S01." in md
    assert "não são comparáveis" in md


def test_sem_fallback_e_com_um_so_juiz_o_markdown_nao_ganha_bloco_novo(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    registros = registros_base()
    registros[0] = registros[0].model_copy(update=julgado_por("j", ["j"]))

    md = relatorio.formatar_markdown(relatorio_de(casos, registros, "j", kb_dir))

    assert "Juiz: `j`." in md and "fallback" not in md.lower()
    assert "Casos julgados por modelo" not in md


def test_checkpoint_antigo_sem_judge_model_used_conta_pelo_modelo_dentro_do_resultado(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    registros = registros_base()
    registros[0] = registros[0].model_copy(
        update=juiz(2, 2, 2)
    )  # sem judge_model_used: modelo "j" no resultado

    r = relatorio_de(casos, registros, "j", kb_dir)

    assert r["juiz"]["julgados_por_modelo"] == {"j": 1}


def test_versao_que_o_provedor_respondeu_diferente_da_pedida_aparece_no_relatorio(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    registros = registros_base()
    registros[0] = registros[0].model_copy(update=julgado_por("j", ["j"], modelo_versao="j-roteado"))
    registros[1] = registros[1].model_copy(update=julgado_por("j", ["j"], modelo_versao="j"))

    r = relatorio_de(casos, registros, "j", kb_dir)
    md = relatorio.formatar_markdown(r)

    assert r["juiz"]["versao_diferente_da_pedida"] == [
        {"caso": "C01", "pedido": "j", "respondeu": "j-roteado"}
    ]
    assert "C01 (pedido `j`, respondeu `j-roteado`)" in md


def test_custo_do_fallback_usa_o_preco_dele_e_sem_preco_o_total_vem_marcado_como_incompleto(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    com_preco = relatorio.Precos(0, 0, 1.0, 5.0, 2.0, 10.0)
    r = relatorio_de(casos, registros_mistos(), "j", kb_dir, com_preco, fallback="fb")

    # Primário: 1100 tokens em C01 (1000 + 100). Fallback: 2000 + 200 em K01, cada um com o seu preço.
    assert r["tokens"]["juiz"] == {"entrada": 1000, "saida": 100, "total": 1100}
    assert r["tokens"]["juiz_fallback"] == {"entrada": 2000, "saida": 200, "total": 2200}
    assert r["custo_estimado"]["juiz"] == pytest.approx(0.0015)  # 1000/1e6 x 1 + 100/1e6 x 5
    assert r["custo_estimado"]["juiz_fallback"] == pytest.approx(0.006)  # 2000/1e6 x 2 + 200/1e6 x 10
    assert r["custo_estimado"]["incompleto"] is False

    sem_preco = relatorio.Precos(0, 0, 1.0, 5.0)
    r2 = relatorio_de(casos, registros_mistos(), "j", kb_dir, sem_preco, fallback="fb")

    assert r2["custo_estimado"]["juiz_fallback"] is None
    assert r2["custo_estimado"]["incompleto"] is True
    assert r2["custo_estimado"]["total"] == pytest.approx(0.0015)  # só o que tem preço, e diz que é parcial
    assert "**Incompleto:**" in relatorio.formatar_markdown(r2)


def test_caso_que_o_juiz_nunca_tentou_e_pendente_e_nao_judge_error(
    casos: list[CasoResposta], kb_dir: Path
) -> None:
    registros = registros_base()
    registros[0] = registros[0].model_copy(update=juiz(2, 2, 2))
    registros[1] = registros[1].model_copy(
        update={"juiz_estado": "judge_error", "juiz_erro": "provedor indisponível"}
    )
    # registros[2] (S01) fica com o estado de fábrica, "nao_executado": o juiz não chegou nele.

    r = relatorio_de(casos, registros, "modelo-juiz", kb_dir)
    md = relatorio.formatar_markdown(r)

    assert (r["casos"]["judge_error"], r["casos"]["pendentes_do_juiz"], r["casos"]["avaliados"]) == (1, 1, 1)
    assert r["juiz"]["judge_error"] == [{"caso": "K01", "motivo": "provedor indisponível"}]
    assert r["juiz"]["pendentes"] == ["S01"]
    assert "1 com `judge_error` e 1 pendentes de julgamento" in md
    assert "Pendentes de julgamento (o juiz não rodou neles): S01." in md
