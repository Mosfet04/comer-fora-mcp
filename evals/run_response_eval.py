"""Eval de resposta ponta a ponta: o agente copiloto-comer-fora no orquestrador, com as tools deste repo.

Uso:
    python -m evals.run_response_eval --no-judge --only C01 K01 F04   # só checks, sem cota de juiz
    python -m evals.run_response_eval                                 # run completo, com juiz
    python -m evals.run_response_eval --resume <run_id>               # continua um run interrompido

Sequencial e à prova de cota: EVAL_RPM (padrão 5), retry só para 429, 503 e timeout, checkpoint por caso.
Variáveis em .env.example. Nada de segredo vai a log, checkpoint ou relatório.
"""

import argparse
import json
import logging
import re
import sys
from datetime import date
from pathlib import Path

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback
from evals.resposta import relatorio
from evals.resposta.agente import ClienteAgente, InterrupcaoNecessariaError
from evals.resposta.casos import Base, CasoResposta, carregar_casos
from evals.resposta.checkpoint import Cabecalho, Checkpoint, agora, novo_run_id, validar_run_id
from evals.resposta.config import ConfigEval
from evals.resposta.cota import Backoff, Limitador
from evals.resposta.juiz import GeminiJuiz, Juiz, JuizInvalidoError
from evals.resposta.runner import executar

RAIZ = Path(__file__).parents[1]
KB_DIR = RAIZ / "kb"
RESULTADOS = Path(__file__).parent / "resultados"


def selecionar(casos: list[CasoResposta], ids: list[str] | None) -> list[CasoResposta]:
    if not ids:
        return casos
    pedidos = [i for grupo in ids for i in grupo.split(",") if i]
    existentes = {c.id for c in casos}
    if desconhecidos := sorted(set(pedidos) - existentes):
        raise SystemExit(f"ids que não existem em casos.yaml: {', '.join(desconhecidos)}")
    return [c for c in casos if c.id in set(pedidos)]


def caminho_do_relatorio(parcial: bool, sem_juiz: bool, rotulo: str | None = None) -> Path:
    sufixo = (
        ("_parcial" if parcial else "") + ("_sem-juiz" if sem_juiz else "") + (f"_{rotulo}" if rotulo else "")
    )
    return RESULTADOS / f"resposta_{date.today()}{sufixo}"


def _rotulo(valor: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", valor):
        raise argparse.ArgumentTypeError("use só letras minúsculas, números e hífen (até 31 caracteres)")
    return valor


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="+", metavar="ID", help="roda só estes casos (ex.: C01 K01, ou C01,K01)")
    ap.add_argument("--resume", metavar="RUN_ID", help="retoma um run: pula os casos concluídos")
    ap.add_argument("--no-judge", action="store_true", help="só checks determinísticos, sem chamar o juiz")
    ap.add_argument(
        "--rotulo",
        type=_rotulo,
        metavar="NOME",
        help="acrescenta _NOME ao arquivo do relatório (ex.: antes, depois)",
    )
    args = ap.parse_args(argv)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # o log do httpx traz a URL de cada chamada

    config = ConfigEval()
    if config.orq_base_url is None or config.orq_run_key is None:
        ap.error("defina ORQ_BASE_URL e ORQ_RUN_KEY no ambiente ou no .env (veja .env.example)")
    # Rode da raiz do repo: o .env e os caminhos são relativos a ela.
    if not args.no_judge and (config.judge_model is None or config.gemini_api_key is None):
        ap.error("defina JUDGE_MODEL e GEMINI_API_KEY, ou rode com --no-judge")

    casos = selecionar(carregar_casos(), args.only)
    base, regra = Base.carregar(KB_DIR), carregar_regra_giftback(KB_DIR)
    try:
        run_id = validar_run_id(args.resume) if args.resume else novo_run_id()
    except ValueError as erro:
        ap.error(str(erro))
    checkpoint = Checkpoint(run_id)
    if args.resume and not checkpoint.existe():
        ap.error(f"não existe checkpoint para o run {run_id}: {checkpoint.caminho}")

    limitador = Limitador(config.eval_rpm)  # uma cota só: agente e juiz usam a mesma chave do provedor
    backoff = Backoff(base_s=config.eval_backoff_base_s)
    agente = ClienteAgente(
        base_url=config.orq_base_url,
        chave=config.orq_run_key,
        user_id=f"{config.eval_user_id_prefixo}-{run_id}",
        timeout_s=config.eval_timeout_s,
        limitador=limitador,
        backoff=backoff,
        segredos=config.segredos(),
    )
    juiz = None
    fallback_modelo = None if args.no_judge else config.judge_fallback_model
    if fallback_modelo is not None and fallback_modelo == config.judge_model:
        ap.error("JUDGE_FALLBACK_MODEL deve ser outro modelo, diferente de JUDGE_MODEL")
    if not args.no_judge:
        assert config.gemini_api_key is not None and config.judge_model is not None  # garantido acima
        fallback = GeminiJuiz(config.gemini_api_key, fallback_modelo) if fallback_modelo else None
        juiz = Juiz(
            GeminiJuiz(config.gemini_api_key, config.judge_model), limitador, backoff, fallback=fallback
        )

    checkpoint.anexar(
        Cabecalho(
            run_id=run_id,
            iniciado_em=agora(),
            retomado=bool(args.resume),
            juiz_modelo=None if args.no_judge else config.judge_model,
            juiz_fallback_modelo=fallback_modelo,
            eval_rpm=config.eval_rpm,
            casos=len(casos),
        )
    )
    print(
        f"run {run_id}: {len(casos)} casos, {config.eval_rpm:g} req/min, "
        f"juiz: {'não' if args.no_judge else config.judge_model}"
        + (f", fallback: {fallback_modelo}" if fallback_modelo else "")
    )
    print(f"checkpoint: {checkpoint.caminho}")
    try:
        resultado = executar(casos, checkpoint, agente, juiz)
    except InterrupcaoNecessariaError as erro:
        print(f"\nInterrompido: {erro}", file=sys.stderr)
        print(
            f"O que já rodou está em {checkpoint.caminho}. Corrija e rode com --resume {run_id}.",
            file=sys.stderr,
        )
        return 2
    except JuizInvalidoError as erro:
        print(f"\nInterrompido: {erro}", file=sys.stderr)
        print(f"Corrija e rode com --resume {run_id}.", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"\nInterrompido pelo usuário. Continue com --resume {run_id}.", file=sys.stderr)
        resultado = None
    finally:
        agente.fechar()

    cabecalhos, registros = checkpoint.ler()
    precos = relatorio.Precos(
        config.preco_agente_entrada_1m,
        config.preco_agente_saida_1m,
        config.preco_juiz_entrada_1m,
        config.preco_juiz_saida_1m,
        config.preco_juiz_fallback_entrada_1m,
        config.preco_juiz_fallback_saida_1m,
    )
    dados = relatorio.construir(run_id, str(date.today()), casos, registros, cabecalhos, base, regra, precos)
    markdown = relatorio.formatar_markdown(dados)
    saida = caminho_do_relatorio(parcial=bool(args.only), sem_juiz=args.no_judge, rotulo=args.rotulo)
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.with_suffix(".json").write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", "utf-8")
    saida.with_suffix(".md").write_text(markdown, "utf-8")
    print("\n" + markdown)
    print(f"relatório: {saida.with_suffix('.md')}")
    if resultado is not None and resultado.parou_por:
        print(
            f"Parou: {resultado.erro_infra} casos com erro_infra. "
            f"Espere a cota voltar e use --resume {run_id}.",
            file=sys.stderr,
        )
        return 3
    return 0 if resultado is not None else 130


if __name__ == "__main__":
    raise SystemExit(main())
