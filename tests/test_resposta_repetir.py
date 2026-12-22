import json
from pathlib import Path
from typing import Any

import pytest

from evals import repetir_casos as rep
from evals.repetir_casos import formatar, resumir
from evals.resposta.cota import Limitador
from evals.resposta.juiz import NotaJuiz, ResultadoJuiz, SaidaJuiz
from tests.test_resposta_cli import Orquestrador, ambiente  # noqa: F401  (fixture reaproveitada)


def item(
    caso: str, *, simulador: bool, args_ok: bool | None, reprovados: list[str] | None = None
) -> dict[str, Any]:
    return {
        "rep": 1,
        "caso": caso,
        "erro_infra": False,
        "chamou_simulador": simulador,
        "argumentos_do_simulador": args_ok,
        "reprovados": reprovados or [],
    }


ANTES = [
    item("K02", simulador=True, args_ok=False, reprovados=["tools_proibidas", "argumentos_do_simulador"]),
    item("K02", simulador=True, args_ok=False, reprovados=["tools_proibidas", "argumentos_do_simulador"]),
    item("K05", simulador=True, args_ok=False, reprovados=["argumentos_do_simulador"]),
    item("K05", simulador=False, args_ok=None),
    {"rep": 3, "caso": "K05", "erro_infra": True},
]
DEPOIS = [
    item("K02", simulador=False, args_ok=None),
    item("K02", simulador=False, args_ok=None),
    item("K05", simulador=False, args_ok=None),
    item("K05", simulador=True, args_ok=True),
]


def test_resumir_conta_so_tentativas_validas_e_separa_erro_infra() -> None:
    r = resumir(ANTES)

    assert (r["K02"]["tentativas"], r["K02"]["chamou_simulador"], r["K02"]["argumento_inventado"]) == (
        2,
        2,
        2,
    )
    assert (r["K05"]["tentativas"], r["K05"]["erro_infra"]) == (2, 1)
    assert (r["K05"]["chamou_simulador"], r["K05"]["argumento_inventado"], r["K05"]["reprovou"]) == (1, 1, 1)
    assert r["K02"]["checks"] == {"tools_proibidas": 2, "argumentos_do_simulador": 2}


def test_argumento_aprovado_ou_nao_aplicavel_nao_conta_como_inventado() -> None:
    r = resumir(DEPOIS)
    assert r["K02"]["argumento_inventado"] == 0 and r["K05"]["argumento_inventado"] == 0
    assert r["K05"]["chamou_simulador"] == 1  # chamou, e com argumentos que estavam na pergunta


def test_tabela_mostra_antes_e_depois_por_caso_e_no_total() -> None:
    md = formatar(ANTES, DEPOIS)

    assert "| K02 | 2 de 2 / 0 de 2 | 2 de 2 / 0 de 2 | 2 de 2 / 0 de 2 |" in md
    assert "| K05 | 1 de 2 / 1 de 2 | 1 de 2 / 0 de 2 | 1 de 2 / 0 de 2 |" in md
    assert "| **Total** | 3 de 4 / 1 de 4 | 3 de 4 / 0 de 4 | 3 de 4 / 0 de 4 |" in md
    assert "Checks reprovados (antes): `argumentos_do_simulador` 3, `tools_proibidas` 2." in md
    assert "Checks reprovados (depois)" not in md  # nada reprovou depois
    assert "1 tentativa(s) com `erro_infra` ficaram fora da conta." in md


def test_tabela_com_lado_vazio_nao_quebra() -> None:
    assert "| K02 | 2 de 2 / - |" in formatar(ANTES, [])


def test_executa_n_vezes_cada_caso_com_o_orquestrador_simulado_e_grava_so_o_veredito(
    ambiente: Orquestrador,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        rep, "Limitador", lambda rpm: Limitador(rpm, relogio=lambda: 0.0, dormir=lambda s: None)
    )
    monkeypatch.setattr(rep, "RESULTADOS", tmp_path / "res")
    monkeypatch.setattr(rep, "PASTA_RUNS", tmp_path / "runs")

    assert rep.main(["--rotulo", "antes", "--vezes", "2"]) == 0

    itens = json.loads(next((tmp_path / "res").glob("repeticoes_*_antes.json")).read_text(encoding="utf-8"))
    assert [(i["rep"], i["caso"]) for i in itens] == [(1, "K02"), (1, "K05"), (2, "K02"), (2, "K05")]
    k05 = [i for i in itens if i["caso"] == "K05"]
    # a resposta gravada do K05 chama o simulador com a taxa de retorno que a pergunta não traz
    assert all(i["chamou_simulador"] and i["reprovados"] == ["argumentos_do_simulador"] for i in k05)
    k02 = [i for i in itens if i["caso"] == "K02"]  # o simulado responde "não sei", sem chamar tool
    assert all(not i["chamou_simulador"] for i in k02)
    assert all(not {"tools_proibidas", "argumentos_do_simulador"} & set(i["reprovados"]) for i in k02)
    assert "texto" not in json.dumps(itens) and "Não sei" not in json.dumps(itens)  # só vereditos
    assert set(ambiente.user_ids) == {"eval-runner-rep-antes"}


def test_com_juiz_a_tabela_traz_aprovacao_atual_e_estrita_so_das_julgadas() -> None:
    notas = {"correcao": 2, "fidelidade_a_fonte": 2, "comportamento": 2}
    base = item("A02", simulador=False, args_ok=None)
    antes = [
        base | {"aprovado": True, "notas": notas},
        base | {"aprovado": True, "notas": notas | {"correcao": 1}},
        base | {"aprovado": None, "notas": None},  # o juiz não deu nota
    ]
    depois = [base | {"aprovado": False, "notas": notas | {"comportamento": 0}}]

    md = formatar(antes, depois)

    assert "| A02 | 2 de 2 / 0 de 1 | 1 de 2 / 0 de 1 |" in md
    assert "Com o juiz" not in formatar(ANTES, DEPOIS)


def test_com_juiz_grava_as_notas_e_o_texto_so_na_pasta_fora_do_git(
    ambiente: Orquestrador,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class JuizFalso:
        def avaliar(self, *_: Any) -> SaidaJuiz:
            nota = NotaJuiz(correcao=2, fidelidade_a_fonte=2, comportamento=0, justificativa="não pediu")
            return SaidaJuiz(ResultadoJuiz(nota=nota, modelo="j"), None, None, None, ("j",))

    monkeypatch.setattr(
        rep, "Limitador", lambda rpm: Limitador(rpm, relogio=lambda: 0.0, dormir=lambda s: None)
    )
    monkeypatch.setattr(rep, "_criar_juiz", lambda *_: JuizFalso())
    monkeypatch.setattr(rep, "RESULTADOS", tmp_path / "res")
    monkeypatch.setattr(rep, "PASTA_RUNS", tmp_path / "runs")

    assert rep.main(["--rotulo", "x", "--vezes", "1", "--only", "A02", "--juiz"]) == 0

    texto = next((tmp_path / "res").glob("*.json")).read_text(encoding="utf-8")
    (gravado,) = json.loads(texto)
    assert gravado["reprovados"] == [] and gravado["aprovado"] is False  # só o juiz viu a falha
    assert gravado["notas"]["comportamento"] == 0 and gravado["juiz_modelo"] == "j"
    assert "Não sei" not in texto
    assert "Não sei" in next((tmp_path / "runs" / "repeticoes").glob("*.jsonl")).read_text(encoding="utf-8")


def test_repetir_com_o_mesmo_rotulo_julga_o_que_ja_rodou_sem_chamar_o_agente_de_novo(
    ambiente: Orquestrador,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class JuizFalso:
        def avaliar(self, *_: Any) -> SaidaJuiz:
            nota = NotaJuiz(correcao=2, fidelidade_a_fonte=2, comportamento=2, justificativa="ok")
            return SaidaJuiz(ResultadoJuiz(nota=nota, modelo="j"), None, None, None, ("j",))

    monkeypatch.setattr(
        rep, "Limitador", lambda rpm: Limitador(rpm, relogio=lambda: 0.0, dormir=lambda s: None)
    )
    monkeypatch.setattr(rep, "_criar_juiz", lambda *_: JuizFalso())
    monkeypatch.setattr(rep, "RESULTADOS", tmp_path / "res")
    monkeypatch.setattr(rep, "PASTA_RUNS", tmp_path / "runs")
    argumentos = ["--rotulo", "x", "--vezes", "2", "--only", "A02"]

    assert rep.main(argumentos) == 0
    chamadas = len(ambiente.user_ids)
    assert rep.main([*argumentos, "--juiz"]) == 0

    assert len(ambiente.user_ids) == chamadas == 2
    itens = json.loads(next((tmp_path / "res").glob("*.json")).read_text(encoding="utf-8"))
    assert [i["aprovado"] for i in itens] == [True, True]


def test_comparar_le_os_dois_lados_e_escreve_o_markdown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rep, "RESULTADOS", tmp_path)
    for rotulo, itens in (("antes", ANTES), ("depois", DEPOIS)):
        rep.arquivo(rotulo, tmp_path).write_text(json.dumps(itens), encoding="utf-8")

    assert rep.main(["--comparar", "antes", "depois"]) == 0

    escrito = next(tmp_path.glob("repeticoes_*_antes_depois.md"))
    assert "| **Total** | 3 de 4 / 1 de 4" in escrito.read_text(encoding="utf-8")
    assert "Repetições" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argumentos",
    [
        ["--comparar", "antes", "depois"],
        ["--vezes", "0", "--rotulo", "x"],
        ["--vezes", "2"],
        ["--rotulo", "A b"],
    ],
)
def test_argumentos_invalidos_ou_arquivos_ausentes_saem_com_mensagem(
    argumentos: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(rep, "RESULTADOS", tmp_path)
    with pytest.raises(SystemExit):
        rep.main(argumentos)
