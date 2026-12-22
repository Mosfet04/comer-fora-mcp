"""Repete alguns casos várias vezes contra o agente e mede com que frequência a falha aparece.

O agente não é determinístico: uma falha que aparece em um run pode sumir no seguinte. Para medir o efeito de
uma mudança (por exemplo, no prompt), repita os casos que a provocam antes e depois e compare as contagens.

    python -m evals.repetir_casos --rotulo antes --vezes 5            # K02 e K05, 5 vezes cada
    python -m evals.repetir_casos --rotulo depois --vezes 5
    python -m evals.repetir_casos --comparar antes depois              # tabela em Markdown

Com ``--juiz``, cada resposta também é julgada e o veredito é a aprovação do eval de resposta. É o único jeito
de ver uma piora nos casos que só o juiz avalia, como pedir esclarecimento (A02 e A05).

Escreve ``evals/resultados/repeticoes_<data>_<rotulo>.json`` só com o veredito e as notas, sem o texto das
respostas; o texto fica em ``evals/resultados/runs/repeticoes/`` (fora do git). Usa as mesmas variáveis do
eval de resposta (``ORQ_BASE_URL``, ``ORQ_RUN_KEY``, ``EVAL_RPM`` e as do juiz).
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback
from evals.resposta.agente import ClienteAgente, InterrupcaoNecessariaError
from evals.resposta.casos import Base, carregar_casos, numeros_esperados
from evals.resposta.checkpoint import PASTA_RUNS, Checkpoint, RegistroCaso, agora, hash_pergunta
from evals.resposta.checks import rodar_checks
from evals.resposta.config import ConfigEval
from evals.resposta.cota import Backoff, Limitador
from evals.resposta.juiz import DIMENSOES, GeminiJuiz, Juiz, JuizInvalidoError
from evals.resposta.relatorio import avaliar
from evals.resposta.runner import julgar

RESULTADOS = Path(__file__).parent / "resultados"
KB_DIR = Path(__file__).parents[1] / "kb"
PADRAO = ("K02", "K05")

Item = dict[str, Any]


def arquivo(rotulo: str, pasta: Path | None = None) -> Path:
    """Lê ``RESULTADOS`` na hora da chamada (e não na definição), para quem o troca, como os testes."""
    return (pasta or RESULTADOS) / f"repeticoes_{date.today()}_{rotulo}.json"


def resumir(itens: list[Item]) -> dict[str, dict[str, Any]]:
    """Por caso: tentativas válidas, quantas chamaram o simulador, quantas com argumento inventado, quantas
    reprovaram e em quais checks. ``erro_infra`` fica fora das contas."""
    resumo: dict[str, dict[str, Any]] = {}
    for item in itens:
        r = resumo.setdefault(
            item["caso"],
            {
                "tentativas": 0,
                "erro_infra": 0,
                "chamou_simulador": 0,
                "argumento_inventado": 0,
                "reprovou": 0,
            },
        )
        r.setdefault("checks", Counter())
        if item["erro_infra"]:
            r["erro_infra"] += 1
            continue
        r["tentativas"] += 1
        r["chamou_simulador"] += bool(item["chamou_simulador"])
        r["argumento_inventado"] += item["argumentos_do_simulador"] is False
        r["reprovou"] += bool(item["reprovados"])
        r["checks"].update(item["reprovados"])
        if "aprovado" in item:  # só com --juiz; None: o juiz não deu nota
            r["julgados"] = r.get("julgados", 0) + (item["aprovado"] is not None)
            r["aprovou"] = r.get("aprovou", 0) + (item["aprovado"] is True)
            r["estrita"] = r.get("estrita", 0) + (
                item["aprovado"] is True and set(item["notas"].values()) == {2}
            )
    return resumo


def _tabela_do_juiz(a: dict[str, Any], d: dict[str, Any], rotulos: tuple[str, str]) -> list[str]:
    """Aprovação com o juiz, sobre as tentativas julgadas. Vazia se nenhum dos lados usou ``--juiz``."""
    if not any("julgados" in r for r in (*a.values(), *d.values())):
        return []
    ra, rd = rotulos
    linhas = [
        "",
        "## Com o juiz",
        "",
        "Aprovação atual: os checks passam e as notas são pelo menos 1 (`comportamento` 2 em abstenção, "
        "recusa ou pedido de dados). Estrita: os checks passam e as três notas são 2. "
        "Só entram tentativas julgadas.",
        "",
        f"| Caso | Aprovação atual ({ra} / {rd}) | Aprovação estrita ({ra} / {rd}) |",
        "|---|---|---|",
    ]
    for caso in sorted(set(a) | set(d)):
        lados = (a.get(caso, {}), d.get(caso, {}))
        celulas = (
            " / ".join(_x_de_y(r.get(campo, 0), r.get("julgados", 0)) for r in lados)
            for campo in ("aprovou", "estrita")
        )
        linhas.append(f"| {caso} | " + " | ".join(celulas) + " |")
    return linhas


def _x_de_y(n: int, total: int) -> str:
    return f"{n} de {total}" if total else "-"


def formatar(antes: list[Item], depois: list[Item], rotulos: tuple[str, str] = ("antes", "depois")) -> str:
    ra, rd = rotulos
    a, d = resumir(antes), resumir(depois)
    casos = sorted(set(a) | set(d))
    zero = {"tentativas": 0, "erro_infra": 0, "chamou_simulador": 0, "argumento_inventado": 0, "reprovou": 0}
    linhas = [
        "# Repetições: com que frequência o agente inventa a taxa de retorno",
        "",
        "O agente não é determinístico, então cada caso roda várias vezes de cada lado. "
        '"Argumento inventado" é `argumentos_do_simulador` reprovado: o agente chamou `simular_giftback` com '
        "um número que não está na pergunta (aqui, a taxa de retorno). `erro_infra` fica fora das contas.",
        "",
        f"| Caso | Simulador chamado ({ra} / {rd}) | Argumento inventado ({ra} / {rd}) "
        f"| Reprovou ({ra} / {rd}) |",
        "|---|---|---|---|",
    ]
    total_a, total_d = dict(zero), dict(zero)
    for caso in casos:
        x, y = a.get(caso, zero), d.get(caso, zero)
        for campo in zero:
            total_a[campo] += x[campo]
            total_d[campo] += y[campo]
        celulas = (_celula(x, y, campo) for campo in ("chamou_simulador", "argumento_inventado", "reprovou"))
        linhas.append(f"| {caso} | " + " | ".join(celulas) + " |")
    linhas.append(
        f"| **Total** | {_celula(total_a, total_d, 'chamou_simulador')} | "
        f"{_celula(total_a, total_d, 'argumento_inventado')} | {_celula(total_a, total_d, 'reprovou')} |"
    )
    linhas += _tabela_do_juiz(a, d, rotulos)
    for rotulo, resumo in ((ra, a), (rd, d)):
        falhas = Counter()
        for r in resumo.values():
            falhas.update(r["checks"])
        if falhas:
            linhas += [
                "",
                f"Checks reprovados ({rotulo}): "
                + ", ".join(f"`{c}` {n}" for c, n in sorted(falhas.items()))
                + ".",
            ]
    infra = total_a["erro_infra"] + total_d["erro_infra"]
    if infra:
        linhas += ["", f"{infra} tentativa(s) com `erro_infra` ficaram fora da conta."]
    return "\n".join([*linhas, ""])


def _celula(a: dict[str, Any], d: dict[str, Any], campo: str) -> str:
    return f"{_x_de_y(a[campo], a['tentativas'])} / {_x_de_y(d[campo], d['tentativas'])}"


def _criar_juiz(config: ConfigEval, limitador: Limitador, backoff: Backoff) -> Juiz:
    if config.judge_model is None or config.gemini_api_key is None:
        raise SystemExit("defina JUDGE_MODEL e GEMINI_API_KEY, ou rode sem --juiz")
    reserva = config.judge_fallback_model
    return Juiz(
        GeminiJuiz(config.gemini_api_key, config.judge_model),
        limitador,
        backoff,
        fallback=GeminiJuiz(config.gemini_api_key, reserva) if reserva else None,
    )


def repetir(casos_ids: tuple[str, ...], vezes: int, rotulo: str, com_juiz: bool = False) -> list[Item]:
    config = ConfigEval()
    if config.orq_base_url is None or config.orq_run_key is None:
        raise SystemExit("defina ORQ_BASE_URL e ORQ_RUN_KEY no ambiente ou no .env (veja .env.example)")
    todos = {c.id: c for c in carregar_casos()}
    if desconhecidos := [i for i in casos_ids if i not in todos]:
        raise SystemExit(f"ids que não existem em casos.yaml: {', '.join(desconhecidos)}")
    base, regra = Base.carregar(KB_DIR), carregar_regra_giftback(KB_DIR)
    limitador, backoff = Limitador(config.eval_rpm), Backoff(base_s=config.eval_backoff_base_s)
    juiz = _criar_juiz(config, limitador, backoff) if com_juiz else None
    respostas = Checkpoint(f"{date.today()}_{rotulo}", PASTA_RUNS / "repeticoes")
    agente = ClienteAgente(
        base_url=config.orq_base_url,
        chave=config.orq_run_key,
        user_id=f"{config.eval_user_id_prefixo}-rep-{rotulo}",
        timeout_s=config.eval_timeout_s,
        limitador=limitador,
        backoff=backoff,
        segredos=config.segredos(),
    )
    itens: list[Item] = []
    try:
        for vez in range(1, vezes + 1):
            for caso_id in casos_ids:
                caso = todos[caso_id]
                saida = agente.executar(caso.pergunta)
                if saida.erro is not None or saida.resposta is None:
                    itens.append({"rep": vez, "caso": caso_id, "erro_infra": True})
                    print(f"rep{vez} {caso_id}: erro_infra")
                    continue
                checks = {
                    c.nome: c.aprovado
                    for c in rodar_checks(caso, saida.resposta, numeros_esperados(caso, regra), base)
                }
                item = {
                    "rep": vez,
                    "caso": caso_id,
                    "erro_infra": False,
                    "chamou_simulador": bool(saida.resposta.chamadas({"simular_giftback"})),
                    "argumentos_do_simulador": checks["argumentos_do_simulador"],
                    "reprovados": [n for n, ok in checks.items() if ok is False],
                }
                if juiz is not None:
                    registro = RegistroCaso(
                        caso_id=caso_id,
                        pergunta_hash=hash_pergunta(caso.pergunta),
                        desfecho="ok",
                        tentativas=saida.tentativas,
                        resposta=saida.resposta,
                        registrado_em=agora(),
                    )
                    registro = julgar(caso, registro, juiz)
                    respostas.anexar(registro)
                    nota = registro.juiz.nota if registro.juiz else None
                    item["aprovado"] = avaliar(caso, registro, base, regra, True).aprovado if nota else None
                    item["notas"] = {d: getattr(nota, d) for d in DIMENSOES} if nota else None
                    item["juiz_modelo"] = registro.judge_model_used
                itens.append(item)
                sim = "sim" if item["chamou_simulador"] else "nao"
                print(
                    f"rep{vez} {caso_id}: simulador={sim} reprovados={item['reprovados']}"
                    + (f" aprovado={item['aprovado']} notas={item['notas']}" if juiz else "")
                )
    except (InterrupcaoNecessariaError, JuizInvalidoError) as erro:
        print(f"Interrompido: {erro}", file=sys.stderr)
    finally:
        agente.fechar()
    return itens


def _rotulo(valor: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", valor):
        raise argparse.ArgumentTypeError("use só letras minúsculas, números e hífen (até 31 caracteres)")
    return valor


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rotulo", type=_rotulo, help="nome deste lado da medição (ex.: antes, depois)")
    ap.add_argument("--vezes", type=int, default=5, help="quantas vezes repetir cada caso (padrão 5)")
    ap.add_argument(
        "--only", nargs="+", default=list(PADRAO), metavar="ID", help="casos a repetir (padrão K02 K05)"
    )
    ap.add_argument("--juiz", action="store_true", help="julga cada resposta (gasta cota do juiz)")
    ap.add_argument(
        "--comparar", nargs=2, type=_rotulo, metavar=("ANTES", "DEPOIS"), help="só compara dois lados"
    )
    args = ap.parse_args(argv)

    if args.comparar:
        antes_r, depois_r = args.comparar
        caminhos = [arquivo(r) for r in (antes_r, depois_r)]
        if faltando := [str(c) for c in caminhos if not c.is_file()]:
            ap.error(f"não existe: {', '.join(faltando)}")
        antes, depois = (json.loads(c.read_text(encoding="utf-8")) for c in caminhos)
        markdown = formatar(antes, depois, (antes_r, depois_r))
        destino = RESULTADOS / f"repeticoes_{date.today()}_{antes_r}_{depois_r}.md"
        destino.write_text(markdown, encoding="utf-8")
        print(markdown)
        return 0

    if not args.rotulo or args.vezes < 1:
        ap.error("informe --rotulo e --vezes >= 1")
    itens = repetir(tuple(args.only), args.vezes, args.rotulo, args.juiz)
    RESULTADOS.mkdir(exist_ok=True)
    arquivo(args.rotulo).write_text(json.dumps(itens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"gravado: {arquivo(args.rotulo)}")
    return 0 if itens else 1


if __name__ == "__main__":
    raise SystemExit(main())
