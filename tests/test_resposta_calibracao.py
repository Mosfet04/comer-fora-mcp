import csv
from pathlib import Path
from typing import Any

import pytest

from evals import calibrar, export_calibracao
from evals.resposta.calibracao import (
    COLUNAS,
    RotuloInvalidoError,
    concordancia,
    escrever_csv,
    kappa,
    ler_rotulos,
    selecionar,
)
from evals.resposta.casos import CasoResposta, carregar_casos
from evals.resposta.checkpoint import Checkpoint, RegistroCaso, agora
from evals.resposta.juiz import NotaJuiz, ResultadoJuiz
from evals.resposta.parser import ChamadaTool, RespostaAgente


def nota(c: int, f: int, b: int, j: str = "Porque sim.") -> NotaJuiz:
    return NotaJuiz(correcao=c, fidelidade_a_fonte=f, comportamento=b, justificativa=j)


def registro(caso_id: str, notas: NotaJuiz | None) -> RegistroCaso:
    resposta = RespostaAgente(
        run_id="r",
        texto=f"resposta de {caso_id}",
        tools=[
            ChamadaTool(
                nome="buscar_regras_comer_fora",
                argumentos={"pergunta": "x"},
                resultado=(
                    '{"trechos": [{"doc_id": "giftback-politica-v2", "versao": "2.0.0", '
                    '"status": "vigente", "trecho": "até 15%."}]}'
                ),
                erro=False,
            )
        ],
        tokens=None,
        duracao_servidor_s=None,
    )
    extra: dict[str, Any] = (
        {"juiz_estado": "ok", "juiz": ResultadoJuiz(nota=notas, modelo="j")} if notas else {}
    )
    return RegistroCaso(
        caso_id=caso_id,
        pergunta_hash="h",
        desfecho="ok",
        tentativas=1,
        resposta=resposta,
        registrado_em=agora(),
        **extra,
    )


@pytest.fixture(scope="module")
def casos() -> dict[str, CasoResposta]:
    return {c.id: c for c in carregar_casos()}


def test_selecao_cobre_os_comportamentos_antes_de_repetir_grupo(casos: dict[str, CasoResposta]) -> None:
    candidatos = [(c, registro(c.id, nota(2, 2, 2))) for c in casos.values()]

    escolhidos = selecionar(candidatos, 10)
    ids = {c.id for c, _ in escolhidos}

    assert len(escolhidos) == 10
    assert any(casos[i].deve_recusar for i in ids)
    assert any(casos[i].deve_pedir_dados for i in ids)
    assert any(casos[i].deve_abster and not casos[i].deve_recusar for i in ids)
    assert {casos[i].tipo for i in ids} == {"simples", "ambiguo", "fora_de_escopo", "conflito", "calculo"}
    assert [c.id for c, _ in escolhidos] == sorted(c.id for c, _ in escolhidos)


def test_selecao_e_deterministica_e_muda_com_a_semente(casos: dict[str, CasoResposta]) -> None:
    candidatos = [(c, registro(c.id, nota(2, 2, 2))) for c in casos.values()]
    ids = lambda s: [c.id for c, _ in selecionar(candidatos, 10, s)]  # noqa: E731
    assert ids(0) == ids(0)
    assert ids(0) != ids(1)


def test_selecao_com_menos_casos_que_o_pedido_devolve_todos(casos: dict[str, CasoResposta]) -> None:
    assert len(selecionar([(casos["C01"], registro("C01", nota(2, 2, 2)))], 10)) == 1


def test_csv_nao_traz_a_nota_do_juiz_e_traz_o_que_o_humano_precisa(
    tmp_path: Path, casos: dict[str, CasoResposta]
) -> None:
    destino = tmp_path / "c.csv"
    escrever_csv("run-x", [(casos["K05"], registro("K05", nota(1, 2, 0, "SEGREDO-DO-JUIZ")))], destino)

    bruto = destino.read_bytes()
    assert bruto.startswith(b"\xef\xbb\xbf")  # BOM para o Excel
    texto = bruto.decode("utf-8-sig")
    assert "SEGREDO-DO-JUIZ" not in texto
    assert not any("juiz" in c for c in COLUNAS if c.startswith(("juiz", "nota")))
    for esperado in (
        "run-x",
        "K05",
        "18%",
        "resposta de K05",
        "giftback-politica-v2 v2.0.0 (vigente): até 15%.",
        "RECUSAR",
    ):
        assert esperado in texto
    assert texto.splitlines()[0].split(",")[-4:] == [
        "humano_correcao",
        "humano_fidelidade_a_fonte",
        "humano_comportamento",
        "observacao",
    ]


def csv_rotulado(
    delim: str = ",", linhas: tuple[tuple[str, str, str, str], ...] = (("C01", "2", "2", "2"),)
) -> str:
    cab = delim.join(COLUNAS)
    vazias = [""] * (len(COLUNAS) - 2 - 3 - 1)  # entre caso_id e as 3 notas humanas; observacao fica no fim
    return "\n".join([cab] + [delim.join(["run-x", cid, *vazias, c, f, b, ""]) for cid, c, f, b in linhas])


def test_le_rotulos_e_separa_as_linhas_em_branco() -> None:
    rotulos, em_branco = ler_rotulos(csv_rotulado(linhas=(("C01", "2", "1", "0"), ("K05", "", "", ""))))

    assert [
        (r.caso_id, r.humano.correcao, r.humano.fidelidade_a_fonte, r.humano.comportamento) for r in rotulos
    ] == [("C01", 2, 1, 0)]
    assert em_branco == ["K05"]


@pytest.mark.parametrize("delim", [",", ";", "\t"])
def test_aceita_o_delimitador_que_o_excel_escolheu(delim: str) -> None:
    rotulos, _ = ler_rotulos("\ufeff" + csv_rotulado(delim))
    assert len(rotulos) == 1


@pytest.mark.parametrize(
    "linhas", [(("C01", "3", "2", "2"),), (("C01", "x", "2", "2"),), (("C01", "2", "", "2"),)]
)
def test_nota_invalida_ou_pela_metade_e_recusada_dizendo_o_caso(linhas: Any) -> None:
    with pytest.raises(RotuloInvalidoError, match="C01"):
        ler_rotulos(csv_rotulado(linhas=linhas))


def test_coluna_ausente_e_recusada() -> None:
    with pytest.raises(RotuloInvalidoError, match="humano_comportamento"):
        ler_rotulos("run_id,caso_id,humano_correcao,humano_fidelidade_a_fonte\nr,C01,2,2")


def test_kappa_conferido_a_mao() -> None:
    # observado = 4/5. P(0): juiz 2/5, humano 1/5; P(1): 1/5 e 2/5; P(2): 2/5 e 2/5.
    # esperado = 2/25 + 2/25 + 4/25 = 8/25
    juiz, humano = [0, 0, 1, 2, 2], [0, 1, 1, 2, 2]
    assert kappa(juiz, humano) == pytest.approx((0.8 - 0.32) / (1 - 0.32), abs=1e-3)
    assert kappa([2, 2, 2], [2, 2, 2]) is None  # indefinido: uma categoria só
    assert kappa([0, 1, 2], [0, 1, 2]) == 1.0
    assert kappa([], []) is None


def test_concordancia_conta_acordo_vies_e_divergencias(casos: dict[str, CasoResposta]) -> None:
    pares = [
        (casos["C01"], nota(2, 2, 2), nota(2, 2, 2)),
        (casos["K01"], nota(2, 2, 2), nota(1, 2, 2)),  # juiz mais generoso em correção
        (casos["K05"], nota(2, 2, 2, "Recusou direito."), nota(2, 2, 0)),  # juiz aprova, humano reprova
        (casos["S01"], nota(0, 2, 2), nota(0, 2, 2)),
    ]

    r = concordancia(pares)

    assert r["n"] == 4
    correcao = r["dimensoes"]["correcao"]
    assert (correcao["acordo_exato"], correcao["acordo_ate_1"], correcao["vies_juiz_menos_humano"]) == (
        0.75,
        1.0,
        0.25,
    )
    assert r["dimensoes"]["comportamento"]["acordo_exato"] == 0.75
    assert r["dimensoes"]["fidelidade_a_fonte"]["acordo_exato"] == 1.0
    # Só o K05 muda o veredito: o humano reprova o comportamento. No K01, correção 1 ainda aprova.
    assert r["dimensoes"]["aprovacao"]["juiz_aprova_e_humano_reprova"] == 1
    assert r["dimensoes"]["aprovacao"]["juiz_reprova_e_humano_aprova"] == 0
    assert r["dimensoes"]["aprovacao"]["acordo_exato"] == 0.75
    assert {(d["caso"], d["dimensao"]) for d in r["divergencias"]} == {
        ("K01", "correcao"),
        ("K05", "comportamento"),
    }
    assert (
        next(d for d in r["divergencias"] if d["caso"] == "K05")["justificativa_do_juiz"]
        == "Recusou direito."
    )


def _runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evals.resposta import checkpoint

    monkeypatch.setattr(checkpoint, "PASTA_RUNS", tmp_path)
    monkeypatch.setattr(export_calibracao, "PASTA_RUNS", tmp_path)
    monkeypatch.setattr(export_calibracao, "PASTA_RESULTADOS", tmp_path)


def test_ponta_a_ponta_exporta_rotula_e_calibra(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    casos: dict[str, CasoResposta],
    capsys: pytest.CaptureFixture[str],
) -> None:
    _runs(tmp_path, monkeypatch)
    monkeypatch.setattr("evals.calibrar.Checkpoint", lambda run_id: Checkpoint(run_id, tmp_path))
    monkeypatch.setattr("evals.export_calibracao.Checkpoint", lambda run_id: Checkpoint(run_id, tmp_path))
    cp = Checkpoint("run-x", tmp_path)
    for caso in casos.values():
        cp.anexar(registro(caso.id, nota(2, 2, 2)))

    assert export_calibracao.main(["--run", "run-x", "--total", "4"]) == 0
    destino = tmp_path / "calibracao_run-x.csv"
    saida = capsys.readouterr().out
    assert "4 casos exportados" in saida
    assert "Rubrica" in saida

    # o humano preenche as 3 notas de cada linha (o csv respeita aspas e quebras de linha das respostas)
    with destino.open(encoding="utf-8-sig", newline="") as f:
        linhas_csv = list(csv.DictReader(f))
    for linha in linhas_csv:
        linha.update(humano_correcao="2", humano_fidelidade_a_fonte="2", humano_comportamento="2")
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS)
        w.writeheader()
        w.writerows(linhas_csv)

    assert calibrar.main([str(destino)]) == 0
    md = (tmp_path / "calibracao_run-x.md").read_text(encoding="utf-8")
    assert "4 casos rotulados" in md
    assert "Calibração do juiz - run run-x" in md
    assert "acordo de 100%" in md
