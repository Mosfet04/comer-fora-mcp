"""Exporta 10 casos de um run para um CSV, para você rotular à mão (sem as notas do juiz, para não ancorar).

Uso:
    python -m evals.export_calibracao [--run RUN_ID] [--total 10] [--saida caminho.csv]

Sem --run, usa o run mais recente que tem notas do juiz. Depois de rotular, rode:
    python -m evals.calibrar caminho.csv
"""

import argparse
from pathlib import Path

from evals.resposta.calibracao import RUBRICA, TOTAL_PADRAO, escrever_csv, selecionar
from evals.resposta.casos import carregar_casos
from evals.resposta.checkpoint import PASTA_RUNS, Checkpoint, validar_run_id

PASTA_RESULTADOS = Path(__file__).parent / "resultados"


def run_mais_recente_com_juiz() -> str | None:
    for arquivo in (
        sorted(PASTA_RUNS.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        if PASTA_RUNS.is_dir()
        else []
    ):
        if any(r.juiz_estado == "ok" for r in Checkpoint(arquivo.stem).ler()[1].values()):
            return arquivo.stem
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", metavar="RUN_ID")
    ap.add_argument("--total", type=int, default=TOTAL_PADRAO)
    ap.add_argument("--saida", type=Path)
    args = ap.parse_args(argv)

    run_id = validar_run_id(args.run) if args.run else run_mais_recente_com_juiz()
    if run_id is None:
        ap.error(
            "nenhum run com notas do juiz em evals/resultados/runs/. "
            "Rode o eval completo (sem --no-judge) antes"
        )
    checkpoint = Checkpoint(run_id)
    if not checkpoint.existe():
        ap.error(f"não existe checkpoint para o run {run_id}")
    casos = {c.id: c for c in carregar_casos()}
    candidatos = [
        (casos[r.caso_id], r)
        for r in checkpoint.ler()[1].values()
        if r.desfecho == "ok" and r.juiz_estado == "ok" and r.caso_id in casos
    ]
    if not candidatos:
        ap.error(f"o run {run_id} não tem casos com nota do juiz")
    escolhidos = selecionar(candidatos, args.total)
    destino = args.saida or PASTA_RESULTADOS / f"calibracao_{run_id}.csv"
    escrever_csv(run_id, escolhidos, destino)

    print(f"{len(escolhidos)} casos exportados para {destino}")
    if len(escolhidos) < args.total:
        print(f"Atenção: o run só tem {len(escolhidos)} casos com nota do juiz.")
    print("Casos:", ", ".join(c.id for c, _ in escolhidos))
    print("\n" + RUBRICA)
    print(f"\nPreencha as 3 colunas humano_* de cada linha e rode: python -m evals.calibrar {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
