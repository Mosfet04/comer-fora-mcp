"""RESUMO.md: tabelas calculadas dos JSON dos relatórios, sem rede e sem git."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from evals import resumo
from evals.resumo import Agente, Base
from evals.run_retrieval_eval import Caso


def caso(id_: str, tipo: str, esperados: list[str]) -> Caso:
    return Caso(id_, f"pergunta {id_}", tipo, None, esperados, "r")  # type: ignore[arg-type]


CASOS = [
    caso("S1", "simples", ["doc-a"]),
    caso("S2", "simples", ["doc-b"]),
    caso("F1", "fora_de_escopo", []),
    caso("F2", "fora_de_escopo", []),
    caso("C1", "conflito", ["doc-v2"]),
]


def av(caso_id: str, tipo: str, docs: list[str], **campos: Any) -> dict[str, Any]:
    base = {
        "caso": caso_id, "tipo": tipo, "docs_retornados": docs, "confianca": 0.5, "cobertura": "ok",
        "cobertura_correta": True, "hit": None, "recall": None, "mrr": None, "vigente_acima": None,
    }  # fmt: skip
    return base | campos


RETRIEVAL = {
    "data": "2026-12-21",
    "k": 5,
    "embedding_model": "modelo-de-embedding",
    "modos": {
        "bm25": {
            "casos": [
                # doc esperado só na 4ª posição: acerta o Hit@5 e erra o Hit@3
                av("S1", "simples", ["x", "y", "z", "doc-a"], hit=True, recall=1.0, mrr=0.25),
                av("S2", "simples", ["doc-b"], hit=True, recall=1.0, mrr=1.0),
                av("F1", "fora_de_escopo", ["x"]),
                av("F2", "fora_de_escopo", ["x"], cobertura="ok", cobertura_correta=False),
                av("C1", "conflito", ["doc-v2", "doc-v1"], hit=True, recall=1.0, mrr=1.0, vigente_acima=True),
            ]
        },
        "hybrid": {
            "casos": [
                av("S1", "simples", ["doc-a"], hit=True, recall=1.0, mrr=1.0),
                av("S2", "simples", ["x"], hit=False, recall=0.0, mrr=0.0),
                av("F1", "fora_de_escopo", ["x"]),
                av("F2", "fora_de_escopo", ["x"]),
                av("C1", "conflito", ["doc-v1", "doc-v2"],
                   hit=True, recall=1.0, mrr=0.5, vigente_acima=False),
            ]
        },
    },
}  # fmt: skip


def test_hit_em_olha_so_os_n_primeiros_documentos() -> None:
    assert resumo.hit_em(["x", "y", "z", "doc-a"], ["doc-a"]) is False
    assert resumo.hit_em(["x", "y", "doc-a"], ["doc-a"]) is True
    assert resumo.hit_em(["doc-a"], ["doc-a", "doc-b"]) is True
    assert resumo.hit_em([], ["doc-a"]) is False


def test_recuperacao_por_modo_calcula_hit3_abstencao_e_vigente_acima() -> None:
    bm25, hybrid = resumo.linhas_recuperacao(RETRIEVAL, CASOS)

    assert bm25["modo"] == "bm25"
    assert bm25["hit3"] == "0.67 (2/3)"  # S1 só aparece na 4ª posição
    assert bm25["abstencao"] == "0.50 (1/2)"  # só os dois casos de fora de escopo
    assert bm25["vigente"] == "1.00 (1/1)"
    assert bm25["recall5"] == "1.00" and bm25["mrr"] == "0.75"
    assert hybrid["hit3"] == "0.67 (2/3)" and hybrid["abstencao"] == "1.00 (2/2)"
    assert hybrid["vigente"] == "0.00 (0/1)"


def test_falhas_da_recuperacao_dizem_o_modo_o_caso_e_o_motivo() -> None:
    falhas = resumo.falhas_recuperacao(RETRIEVAL)

    assert "- `bm25` **F2** (fora_de_escopo): cobertura `ok` onde se esperava `baixa`." in falhas
    assert "- `hybrid` **S2** (simples): não recuperou o documento esperado." in falhas
    assert "- `hybrid` **C1** (conflito): regra revogada acima da vigente." in falhas
    assert len(falhas) == 3


def relatorio(**campos: Any) -> dict[str, Any]:
    def d(
        caso_id: str, tipo: str, checks: dict[str, bool], aprovado: bool, juiz: Any = None
    ) -> dict[str, Any]:
        return {"caso": caso_id, "tipo": tipo, "checks": checks, "aprovado": aprovado, "juiz": juiz}

    base = {
        "data": "2026-12-21",
        "run_id": "run-x",
        "juiz_modelo": None,
        "so_checks_deterministicos": True,
        "casos": {"no_arquivo": 3},
        "aprovacao": {
            "geral": {"aprovados": 2, "avaliados": 3, "taxa": 0.667},
            "por_tipo": {
                "simples": {"aprovados": 1, "avaliados": 2, "taxa": 0.5},
                "calculo": {"aprovados": 1, "avaliados": 1, "taxa": 1.0},
            },
        },
        "juiz": {"medias": {"geral": None, "por_tipo": {}}, "judge_error": [], "julgados_por_modelo": {}},
        "erro_infra": {"total": 0, "por_causa": {}, "casos": []},
        "casos_detalhe": [
            d("S1", "simples", {"citacao": True, "tools_esperadas": True}, True),
            d("S2", "simples", {"citacao": False, "tools_esperadas": True}, False),
            d("K1", "calculo", {"numeros_esperados": True}, True),
        ],
        "falhas": [
            {"caso": "S2", "tipo": "simples", "pergunta": "?", "motivos": ["citacao: doc-a: não citado"]}
        ],
    }  # fmt: skip
    return base | campos


def test_resposta_por_tipo_separa_checks_deterministicos_da_aprovacao_final() -> None:
    linhas = {r["tipo"]: r for r in resumo.linhas_resposta(relatorio())}

    assert linhas["simples"]["deterministico"] == "0.50 (1/2)"
    assert linhas["calculo"]["deterministico"] == "1.00 (1/1)"
    assert linhas["todos"]["final"] == "0.67 (2/3)"
    assert "ambiguo" not in linhas  # sem casos desse tipo, sem linha
    assert linhas["simples"]["correcao"] == "-"  # sem juiz: colunas do juiz ficam em "-"


def test_medias_do_juiz_entram_por_tipo_quando_ha_notas() -> None:
    medias = {"correcao": 1.5, "fidelidade_a_fonte": 2.0, "comportamento": 1.0}
    r = relatorio(
        so_checks_deterministicos=False,
        juiz_modelo="j",
        juiz={
            "medias": {"geral": medias, "por_tipo": {"simples": medias}},
            "judge_error": [],
            "julgados_por_modelo": {"j": 3},
        },
    )  # fmt: skip

    linhas = {x["tipo"]: x for x in resumo.linhas_resposta(r)}

    assert (linhas["simples"]["correcao"], linhas["simples"]["comportamento"]) == ("1.50", "1.00")
    assert linhas["calculo"]["correcao"] == "-"  # tipo sem nota do juiz


def test_falha_da_resposta_tem_um_motivo_curto_e_conta_os_outros() -> None:
    r = relatorio(
        falhas=[{"caso": "S2", "tipo": "simples", "pergunta": "?", "motivos": ["a" * 300, "b", "c"]}]
    )

    (linha,) = resumo.falhas_resposta(r)

    assert linha.startswith("- **S2** (simples): " + "a" * 100)
    assert linha.endswith("… (+2)") and len(linha) < 190


def test_documento_traz_modelos_base_erro_infra_e_falhas_e_diz_quando_o_juiz_nao_rodou() -> None:
    base = Base("99ff2d1", "2026-12-21", "28f1a25", "ec7f201", False)
    r = relatorio(erro_infra={"total": 1, "por_causa": {"sobrecarga": 1}, "casos": [{"caso": "F9"}]})

    md = resumo.formatar(RETRIEVAL, r, CASOS, Agente("gemini-x", 5), base)

    assert "modelo `gemini-x`, configuração v5, lido do orquestrador" in md
    assert "Juiz: **não rodou** neste relatório (só checks determinísticos)." in md
    assert "`kb/`): último commit `99ff2d1` de 2026-12-21" in md
    assert "Alterações não commitadas em `kb/` ou `evals/casos.yaml`: não." in md
    assert "`modelo-de-embedding`" in md
    assert "1 caso(s) (sobrecarga: 1): F9." in md
    assert "- **S2** (simples): citacao: doc-a: não citado" in md
    assert "| bm25 | 0.67 (2/3) |" in md


def test_documento_avisa_agente_nao_consultado_e_alteracao_na_base() -> None:
    base = Base(None, None, None, None, True)

    md = resumo.formatar(RETRIEVAL, relatorio(), CASOS, None, base)

    assert "modelo **não consultado**" in md
    assert "**sim** (os números podem não corresponder ao commit)" in md
    assert "último commit `desconhecido`" in md


def test_com_juiz_e_fallback_o_documento_mostra_a_contagem_por_modelo_e_o_aviso_de_mistura() -> None:
    medias = {"correcao": 2.0, "fidelidade_a_fonte": 2.0, "comportamento": 2.0}
    r = relatorio(
        so_checks_deterministicos=False,
        juiz_modelo="primario",
        juiz_fallback_modelo="reserva",
        juiz={
            "medias": {"geral": medias, "por_tipo": {}},
            "judge_error": [{"caso": "S2", "motivo": "x"}],
            "julgados_por_modelo": {"primario": 1, "reserva": 1},
        },
    )

    md = resumo.formatar(RETRIEVAL, r, CASOS, None, Base(None, None, None, None, False))

    assert "Juiz primário: `primario`; fallback: `reserva`." in md
    assert "Casos julgados por modelo: `primario` 1, `reserva` 1; `judge_error`: 1; pendentes: 0." in md
    assert "as médias misturam juízes" in md


def test_ler_agente_devolve_so_modelo_e_versao_e_manda_a_chave_no_cabecalho() -> None:
    visto: dict[str, Any] = {}

    def cliente(url: str, headers: dict[str, str], timeout: float) -> httpx.Response:
        visto.update(url=url, headers=headers)
        corpo = {"model": "gemini-x", "version": 7, "prompt": "texto interno que nunca sai daqui"}
        return httpx.Response(200, json=corpo, request=httpx.Request("GET", url))

    agente = resumo.ler_agente("https://orq.exemplo.test/", "chave-admin", cliente)

    assert agente == Agente("gemini-x", 7)
    assert visto["url"] == "https://orq.exemplo.test/admin/config/agents/copiloto-comer-fora"
    assert visto["headers"] == {"Authorization": "Bearer chave-admin"}


def test_consultar_agente_sem_chave_ou_com_erro_devolve_none_sem_vazar_a_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resumo, "dotenv_values", lambda *_: {})
    for nome in ("ORQ_BASE_URL", "ORQ_ADMIN_KEY"):
        monkeypatch.delenv(nome, raising=False)
    assert resumo.consultar_agente() is None

    monkeypatch.setenv("ORQ_BASE_URL", "https://orq.exemplo.test")
    monkeypatch.setenv("ORQ_ADMIN_KEY", "chave-admin")

    def quebra(*_: Any, **__: Any) -> httpx.Response:
        raise httpx.ConnectError("https://orq.exemplo.test/admin: falhou com chave-admin")

    monkeypatch.setattr(resumo, "ler_agente", lambda *a, **k: quebra())
    assert resumo.consultar_agente() is None


def test_main_escreve_o_arquivo_com_o_modelo_dado_na_linha_de_comando(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "retrieval.json").write_text(json.dumps(RETRIEVAL), encoding="utf-8")
    (tmp_path / "resposta.json").write_text(json.dumps(relatorio()), encoding="utf-8")
    monkeypatch.setattr(resumo, "carregar_casos", lambda: CASOS)
    monkeypatch.setattr(
        resumo, "ler_base", lambda: Base("abc1234", "2026-12-21", "def5678", "0123456", False)
    )

    codigo = resumo.main(
        [
            "--resposta", str(tmp_path / "resposta.json"),
            "--retrieval", str(tmp_path / "retrieval.json"),
            "--agente-modelo", "gemini-da-linha-de-comando",
            "--saida", str(tmp_path / "RESUMO.md"),
        ]
    )  # fmt: skip

    texto = (tmp_path / "RESUMO.md").read_text(encoding="utf-8")
    assert codigo == 0 and texto.startswith("# Resumo dos evals")
    assert "modelo `gemini-da-linha-de-comando`" in texto


def test_cobertura_do_juiz_conta_julgados_e_deixa_as_medias_so_sobre_eles() -> None:
    notas = {"correcao": 2, "fidelidade_a_fonte": 1, "comportamento": 2}
    medias = {"correcao": 2.0, "fidelidade_a_fonte": 1.0, "comportamento": 2.0}
    r = relatorio(
        so_checks_deterministicos=False,
        juiz_modelo="primario",
        juiz={
            "medias": {"geral": medias, "por_tipo": {"simples": medias, "calculo": medias}},
            "judge_error": [{"caso": "S2", "motivo": "provedor indisponível " + "x" * 200}],
            "julgados_por_modelo": {"primario": 2},
        },
        casos_detalhe=[
            {"caso": "S1", "tipo": "simples", "checks": {"citacao": True}, "aprovado": True, "juiz": notas},
            {"caso": "S2", "tipo": "simples", "checks": {"citacao": True}, "aprovado": True, "juiz": None},
            {"caso": "K1", "tipo": "calculo", "checks": {"numeros_esperados": True}, "aprovado": True,
             "juiz": notas},
        ],
    )  # fmt: skip

    linhas = {x["tipo"]: x for x in resumo.linhas_resposta(r)}
    md = resumo.formatar(RETRIEVAL, r, CASOS, None, Base(None, None, None, None, False))

    assert resumo.cobertura_do_juiz(r) == "**Cobertura do juiz: 2 de 3 julgados** (1 com `judge_error`)."
    assert (linhas["simples"]["julgados"], linhas["calculo"]["julgados"], linhas["todos"]["julgados"]) == (
        "1 de 2",
        "1 de 1",
        "2 de 3",
    )
    assert "**Cobertura do juiz: 2 de 3 julgados**" in md
    assert "só sobre os casos julgados" in md
    assert (
        "| Tipo | Checks determinísticos | Julgados | Aprovação atual | Aprovação estrita | Sem julgamento |"
        in md
    )
    assert (linhas["todos"]["final"], linhas["todos"]["estrita"]) == ("0.67 (2/3)", "0.00 (0/2)")
    assert "**Aprovação atual:**" in md and "**Aprovação estrita:**" in md  # a regra de cada uma, escrita
    # os casos sem nota ficam ao lado da aprovação, por tipo e no total
    assert [linhas[t]["sem_julgamento"] for t in ("simples", "calculo", "todos")] == ["S2", "nenhum", "S2"]
    # o caso sem nota aparece com o motivo em uma linha, truncado
    (linha,) = [x for x in md.splitlines() if x.startswith("- **S2**: provedor indisponível")]
    assert linha.endswith("…") and len(linha) < 160


def test_aprovacao_estrita_exige_checks_e_nota_maxima_nos_tres_criterios() -> None:
    maxima = {"correcao": 2, "fidelidade_a_fonte": 2, "comportamento": 2}

    def d(checks: dict[str, bool], juiz: dict[str, int] | None) -> dict[str, Any]:
        return {"checks": checks, "juiz": juiz}

    assert resumo.aprovado_estrito(d({"citacao": True}, maxima))
    assert not resumo.aprovado_estrito(d({"citacao": False}, maxima))
    assert not resumo.aprovado_estrito(d({"citacao": True}, None))
    for criterio in maxima:
        assert not resumo.aprovado_estrito(d({"citacao": True}, maxima | {criterio: 1}))


def test_sem_juiz_nao_ha_cobertura_e_o_bloco_diz_que_o_juiz_nao_rodou() -> None:
    r = relatorio()

    md = resumo.formatar(RETRIEVAL, r, CASOS, None, Base(None, None, None, None, False))

    assert resumo.cobertura_do_juiz(r) is None
    assert "Cobertura do juiz" not in md
    assert "O juiz não rodou neste relatório." in md
    assert {x["julgados"] for x in resumo.linhas_resposta(r)} == {"-"}
    assert {x["sem_julgamento"] for x in resumo.linhas_resposta(r)} == {"-"}


def test_com_todos_julgados_o_documento_diz_que_nao_ha_caso_sem_nota() -> None:
    r = relatorio(
        so_checks_deterministicos=False,
        juiz_modelo="j",
        juiz={"medias": {"geral": None, "por_tipo": {}}, "judge_error": [], "julgados_por_modelo": {}},
    )

    md = resumo.formatar(RETRIEVAL, r, CASOS, None, Base(None, None, None, None, False))

    assert "Nenhum: todos os casos com resposta foram julgados." in md


def test_pendente_fica_separado_do_judge_error_na_cobertura_e_no_bloco_proprio() -> None:
    notas = {"correcao": 2, "fidelidade_a_fonte": 2, "comportamento": 2}
    medias = {"correcao": 2.0, "fidelidade_a_fonte": 2.0, "comportamento": 2.0}
    r = relatorio(
        so_checks_deterministicos=False,
        juiz_modelo="j",
        casos={"no_arquivo": 4},
        erro_infra={"total": 1, "por_causa": {"sobrecarga": 1}, "casos": [{"caso": "F9"}]},
        juiz={
            "medias": {"geral": medias, "por_tipo": {}},
            "judge_error": [{"caso": "S2", "motivo": "os dois modelos indisponíveis"}],
            "pendentes": ["K1"],
            "julgados_por_modelo": {"j": 1},
        },
        casos_detalhe=[
            {"caso": "S1", "tipo": "simples", "checks": {"citacao": True}, "aprovado": True, "juiz": notas},
            {"caso": "S2", "tipo": "simples", "checks": {"citacao": True}, "aprovado": True, "juiz": None},
            {"caso": "K1", "tipo": "calculo", "checks": {"numeros_esperados": True}, "aprovado": True,
             "juiz": None},
        ],
    )  # fmt: skip

    md = resumo.formatar(RETRIEVAL, r, CASOS, None, Base(None, None, None, None, False))

    assert resumo.cobertura_do_juiz(r) == (
        "**Cobertura do juiz: 1 de 4 julgados** (1 com `judge_error`; 1 pendentes; 1 com `erro_infra`)."
    )
    assert "`judge_error`: 1; pendentes: 1." in md
    assert "- **S2**: os dois modelos indisponíveis" in md
    assert "**Pendentes** (o juiz não chegou a rodar; entram no próximo `--resume`): 1: K1." in md
