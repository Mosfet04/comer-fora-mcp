"""Mede a concordância entre o juiz e os seus rótulos no CSV de ``export_calibracao``.

Uso: python -m evals.calibrar caminho.csv [--saida relatorio.md]
"""

import argparse
from pathlib import Path

from evals.resposta.calibracao import RotuloInvalidoError, concordancia, formatar_markdown, ler_rotulos
from evals.resposta.casos import carregar_casos
from evals.resposta.checkpoint import Checkpoint, validar_run_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--saida", type=Path, help="padrão: o mesmo nome do CSV, com .md")
    args = ap.parse_args(argv)

    try:
        rotulos, em_branco = ler_rotulos(args.csv.read_text(encoding="utf-8"))
    except (RotuloInvalidoError, OSError) as erro:
        ap.error(str(erro))
    if not rotulos:
        ap.error(
            "nenhuma linha rotulada: preencha humano_correcao, humano_fidelidade_a_fonte e "
            "humano_comportamento"
        )
    runs = {r.run_id for r in rotulos}
    if len(runs) != 1:
        ap.error("o CSV mistura runs diferentes")
    run_id = validar_run_id(runs.pop())
    checkpoint = Checkpoint(run_id)
    if not checkpoint.existe():
        ap.error(f"não existe checkpoint para o run {run_id}: {checkpoint.caminho}")

    casos = {c.id: c for c in carregar_casos()}
    registros = checkpoint.ler()[1]
    pares, sem_nota = [], []
    for r in rotulos:
        registro = registros.get(r.caso_id)
        if registro is None or registro.juiz is None or r.caso_id not in casos:
            sem_nota.append(r.caso_id)
            continue
        pares.append((casos[r.caso_id], registro.juiz.nota, r.humano))
    if not pares:
        ap.error("nenhum caso rotulado tem nota do juiz no run")

    markdown = formatar_markdown(run_id, concordancia(pares), em_branco, sem_nota)
    saida = args.saida or args.csv.with_suffix(".md")
    saida.write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"salvo em {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
