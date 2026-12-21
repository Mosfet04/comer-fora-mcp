"""Compara dois relatórios do eval de resposta (antes e depois de uma mudança, como no prompt do agente).

Uso: python -m evals.comparar evals/resultados/<antes>.json evals/resultados/<depois>.json

Lê só os JSON que o eval já grava: não chama o agente nem o juiz. Escreve ao lado deles
``comparacao_<data>_<antes>_<depois>.md`` e imprime o mesmo texto.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

Relatorio = dict[str, Any]


def _taxa(x: dict[str, Any]) -> str:
    if not x["avaliados"]:
        return "sem casos"
    return f"{x['aprovados']} de {x['avaliados']} ({x['aprovados'] / x['avaliados']:.0%})"


def _variacao(antes: dict[str, Any], depois: dict[str, Any]) -> str:
    if not antes["avaliados"] or not depois["avaliados"]:
        return "-"
    delta = (depois["aprovados"] / depois["avaliados"] - antes["aprovados"] / antes["avaliados"]) * 100
    return f"{delta:+.1f} p.p."


def _aprovados(r: Relatorio) -> dict[str, bool]:
    """Caso -> aprovado. Fora ficam os sem veredito (erro_infra, judge_error): não dá para comparar."""
    return {c["caso"]: c["aprovado"] for c in r["casos_detalhe"] if c["aprovado"] is not None}


def _motivos(r: Relatorio) -> dict[str, list[str]]:
    return {f["caso"]: f["motivos"] for f in r["falhas"]}


def _juiz(r: Relatorio) -> str:
    if r["so_checks_deterministicos"]:
        return "só checks determinísticos"
    por_modelo = r.get("juiz", {}).get("julgados_por_modelo") or {}
    if len(por_modelo) > 1:
        return "juízes " + ", ".join(f"{m} ({n})" for m, n in sorted(por_modelo.items()))
    return f"juiz {r['juiz_modelo']}"


def _check(r: Relatorio, nome: str) -> str:
    x = r["falhas_por_check"].get(nome)
    return "-" if x is None or not x["aplicaveis"] else f"{x['falhas']} de {x['aplicaveis']}"


def comparar(antes: Relatorio, depois: Relatorio) -> Relatorio:
    a, d = _aprovados(antes), _aprovados(depois)
    comuns = sorted(set(a) & set(d))
    return {
        "corrigidos": [c for c in comuns if not a[c] and d[c]],
        "regressoes": [c for c in comuns if a[c] and not d[c]],
        "continuam_reprovados": [c for c in comuns if not a[c] and not d[c]],
        "sem_comparacao": sorted((set(a) | set(d)) - set(comuns)),
    }


def formatar_markdown(
    antes: Relatorio, depois: Relatorio, rotulos: tuple[str, str] = ("Antes", "Depois")
) -> str:
    ra, rd = rotulos
    mudancas = comparar(antes, depois)
    tipo_de = {c["caso"]: c["tipo"] for r in (antes, depois) for c in r["casos_detalhe"]}
    ma, md = _motivos(antes), _motivos(depois)
    linhas = [
        "# Eval de resposta: comparação",
        "",
        f"- **{ra}**: run `{antes['run_id']}` ({antes['data']}, {_juiz(antes)}).",
        f"- **{rd}**: run `{depois['run_id']}` ({depois['data']}, {_juiz(depois)}).",
        "",
        f"## Aprovação ({ra.lower()} e {rd.lower()})",
        "",
        f"| | {ra} | {rd} | Variação |",
        "|---|---|---|---|",
        f"| **Geral** | {_taxa(antes['aprovacao']['geral'])} | {_taxa(depois['aprovacao']['geral'])} "
        f"| {_variacao(antes['aprovacao']['geral'], depois['aprovacao']['geral'])} |",
    ]
    for tipo, x in depois["aprovacao"]["por_tipo"].items():
        y = antes["aprovacao"]["por_tipo"].get(tipo, {"aprovados": 0, "avaliados": 0})
        if x["avaliados"] or y["avaliados"]:
            linhas.append(f"| {tipo} | {_taxa(y)} | {_taxa(x)} | {_variacao(y, x)} |")

    nomes = list(dict.fromkeys([*antes["falhas_por_check"], *depois["falhas_por_check"]]))
    linhas += ["", "## Falhas por check", "", f"| Check | {ra} | {rd} |", "|---|---|---|"]
    linhas += [f"| `{n}` | {_check(antes, n)} | {_check(depois, n)} |" for n in nomes]

    linhas += ["", "## O que mudou, caso a caso", ""]
    if mudancas["corrigidos"]:
        linhas += ["### Corrigidos (reprovavam, passam)", ""]
        linhas += [
            f"- **{c}** ({tipo_de[c]}). {ra}: {'; '.join(ma.get(c, ['?']))}" for c in mudancas["corrigidos"]
        ]
        linhas.append("")
    if mudancas["regressoes"]:
        linhas += ["### Pioraram (passavam, reprovam)", ""]
        linhas += [
            f"- **{c}** ({tipo_de[c]}). {rd}: {'; '.join(md.get(c, ['?']))}" for c in mudancas["regressoes"]
        ]
        linhas.append("")
    if mudancas["continuam_reprovados"]:
        linhas += ["### Continuam reprovados", ""]
        for c in mudancas["continuam_reprovados"]:
            linhas += [f"- **{c}** ({tipo_de[c]})", f"  - {ra}: {'; '.join(ma.get(c, ['?']))}"]
            linhas.append(f"  - {rd}: {'; '.join(md.get(c, ['?']))}")
        linhas.append("")
    if not (mudancas["corrigidos"] or mudancas["regressoes"] or mudancas["continuam_reprovados"]):
        linhas += ["Nenhum caso mudou de veredito nem reprova nos dois lados.", ""]
    if mudancas["sem_comparacao"]:
        linhas += [
            "### Sem comparação",
            "",
            "Sem veredito em um dos lados (`erro_infra` ou `judge_error`): "
            f"{', '.join(mudancas['sem_comparacao'])}.",
            "",
        ]
    linhas += [
        "## Como ler",
        "",
        "Cada lado é um único run, e o agente não é determinístico: um caso que muda de veredito pode ser "
        "variação, não efeito da mudança. A mudança é confiável quando atinge o caso e o check esperados e "
        "não derruba os outros. `erro_infra` e `judge_error` ficam fora das duas contas.",
        "",
    ]
    return "\n".join(linhas)


def _rotulo(caminho: Path, padrao: str) -> str:
    """O rótulo que ``--rotulo`` pôs no fim do nome (``..._antes.json``); sem ele, o ``padrao``."""
    ultimo = caminho.stem.rsplit("_", 1)[-1]
    return (
        padrao
        if ultimo in ("parcial", "sem-juiz") or not re.fullmatch(r"[a-z][a-z0-9-]*", ultimo)
        else ultimo
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("antes", type=Path, help="JSON do relatório de referência")
    ap.add_argument("depois", type=Path, help="JSON do relatório depois da mudança")
    args = ap.parse_args(argv)
    for caminho in (args.antes, args.depois):
        if not caminho.is_file():
            ap.error(f"não existe: {caminho}")
    antes, depois = (json.loads(c.read_text(encoding="utf-8")) for c in (args.antes, args.depois))
    ra, rd = _rotulo(args.antes, "antes"), _rotulo(args.depois, "depois")
    markdown = formatar_markdown(antes, depois, (ra.capitalize(), rd.capitalize()))
    saida = args.depois.parent / f"comparacao_{depois['data']}_{ra}_{rd}.md"
    saida.write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"comparação: {saida}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
