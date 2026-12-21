import json
from pathlib import Path
from typing import Any

import pytest

from evals.comparar import comparar, formatar_markdown, main


def relatorio(
    run_id: str, casos: dict[str, tuple[str, bool | None, list[str]]], **extra: Any
) -> dict[str, Any]:
    """``casos``: id -> (tipo, aprovado, motivos de falha). Monta só o que o comparador lê."""
    avaliados = [(c, t, a) for c, (t, a, _) in casos.items() if a is not None]
    por_tipo: dict[str, dict[str, int]] = {}
    for _, tipo, aprovado in avaliados:
        x = por_tipo.setdefault(tipo, {"aprovados": 0, "avaliados": 0})
        x["avaliados"] += 1
        x["aprovados"] += bool(aprovado)
    geral = {"aprovados": sum(bool(a) for _, _, a in avaliados), "avaliados": len(avaliados)}
    return {
        "data": "2026-12-21",
        "run_id": run_id,
        "juiz_modelo": None,
        "so_checks_deterministicos": True,
        "aprovacao": {"geral": geral, "por_tipo": por_tipo},
        "falhas_por_check": {
            "argumentos_do_simulador": {
                "falhas": sum(
                    any(x.startswith("argumentos_do_simulador") for x in motivos)
                    for _, (_, _, motivos) in casos.items()
                ),
                "aplicaveis": 2,
                "casos": [],
            }
        },
        "casos_detalhe": [{"caso": c, "tipo": t, "aprovado": a} for c, (t, a, _) in casos.items()],
        "falhas": [
            {"caso": c, "tipo": t, "pergunta": "?", "motivos": m}
            for c, (t, a, m) in casos.items()
            if a is False
        ],
    } | extra


ANTES = relatorio(
    "run-antes",
    {
        "K05": ("calculo", False, ["argumentos_do_simulador: taxa_retorno_estimada=0.2"]),
        "C01": ("conflito", True, []),
        "K04": ("calculo", False, ["sem_numero_inventado: sem origem: 10%"]),
        "F04": ("fora_de_escopo", True, []),
        "S01": ("simples", None, []),
    },
)
DEPOIS = relatorio(
    "run-depois",
    {
        "K05": ("calculo", True, []),
        "C01": ("conflito", False, ["citacao: giftback-politica-v2: não citado"]),
        "K04": ("calculo", False, ["sem_numero_inventado: sem origem: 15%"]),
        "F04": ("fora_de_escopo", True, []),
        "S01": ("simples", True, []),
    },
)


def test_separa_corrigidos_pioraram_continuam_e_sem_comparacao() -> None:
    assert comparar(ANTES, DEPOIS) == {
        "corrigidos": ["K05"],
        "regressoes": ["C01"],
        "continuam_reprovados": ["K04"],
        "sem_comparacao": ["S01"],  # sem veredito antes (judge_error ou erro_infra)
    }


def test_markdown_mostra_aprovacao_variacao_e_os_motivos_dos_dois_lados() -> None:
    md = formatar_markdown(ANTES, DEPOIS)

    assert "| **Geral** | 2 de 4 (50%) | 3 de 5 (60%) | +10.0 p.p. |" in md
    assert "| calculo | 0 de 2 (0%) | 1 de 2 (50%) | +50.0 p.p. |" in md
    assert "### Corrigidos (reprovavam, passam)" in md
    assert "- **K05** (calculo). Antes: argumentos_do_simulador: taxa_retorno_estimada=0.2" in md
    assert "- **C01** (conflito). Depois: citacao: giftback-politica-v2: não citado" in md
    assert "  - Antes: sem_numero_inventado: sem origem: 10%" in md
    assert "  - Depois: sem_numero_inventado: sem origem: 15%" in md
    assert "Sem veredito em um dos lados (`erro_infra` ou `judge_error`): S01." in md
    assert "`argumentos_do_simulador` | 1 de 2 | 0 de 2" in md


def test_avisa_que_cada_lado_e_um_unico_run_nao_deterministico() -> None:
    assert "único run" in formatar_markdown(ANTES, DEPOIS)


def test_sem_mudanca_de_veredito_diz_isso_em_vez_de_deixar_a_secao_vazia() -> None:
    md = formatar_markdown(ANTES, ANTES)
    assert "Nenhum caso mudou de veredito" not in md  # K05 e K04 reprovam nos dois lados
    limpo = relatorio("a", {"C01": ("conflito", True, [])})
    assert "Nenhum caso mudou de veredito nem reprova nos dois lados." in formatar_markdown(limpo, limpo)


def test_cli_escreve_a_comparacao_ao_lado_dos_relatorios_e_deriva_os_rotulos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, d = (
        tmp_path / "resposta_2026-12-21_sem-juiz_antes.json",
        tmp_path / "resposta_2026-12-21_sem-juiz_depois.json",
    )
    a.write_text(json.dumps(ANTES), encoding="utf-8")
    d.write_text(json.dumps(DEPOIS), encoding="utf-8")

    assert main([str(a), str(d)]) == 0

    escrito = tmp_path / "comparacao_2026-12-21_antes_depois.md"
    assert escrito.read_text(encoding="utf-8").startswith("# Eval de resposta: comparação")
    assert "- **Antes**: run `run-antes`" in capsys.readouterr().out


def test_cli_sem_rotulo_no_nome_usa_antes_e_depois(tmp_path: Path) -> None:
    a, d = tmp_path / "resposta_2026-12-21_sem-juiz.json", tmp_path / "resposta_2026-12-21.json"
    a.write_text(json.dumps(ANTES), encoding="utf-8")
    d.write_text(json.dumps(DEPOIS), encoding="utf-8")

    main([str(a), str(d)])

    assert (tmp_path / "comparacao_2026-12-21_antes_depois.md").exists()


def test_arquivo_inexistente_sai_com_mensagem(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main([str(tmp_path / "nao.json"), str(tmp_path / "tambem-nao.json")])
