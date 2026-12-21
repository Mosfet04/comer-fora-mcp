"""Eval de recuperação, determinístico e sem LLM: compara os modos de busca nos casos de casos.yaml.

Uso: python evals/run_retrieval_eval.py [--modos bm25 embedding hybrid] [--k 5]
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from statistics import fmean
from typing import Literal, get_args

import yaml
from pydantic import TypeAdapter

from comer_fora_mcp.adapters.kb_loader import carregar_secoes
from comer_fora_mcp.application.retrieval import Buscador, Cobertura, Consulta
from comer_fora_mcp.config import Config, ModoDeBusca
from comer_fora_mcp.domain.conhecimento import Categoria
from comer_fora_mcp.montagem import ConfiguracaoError, montar_buscador

PASTA = Path(__file__).parent
Tipo = Literal["simples", "ambiguo", "fora_de_escopo", "conflito", "calculo"]


@dataclass(frozen=True)
class Caso:
    id: str
    pergunta: str
    tipo: Tipo
    categoria_esperada: Categoria | None
    doc_ids_esperados: list[str]
    resposta_esperada: str
    incluir_revogados: bool = False


@dataclass(frozen=True)
class Avaliacao:
    """Métricas de um caso. ``None`` quando a métrica não se aplica ao tipo do caso."""

    caso: str
    tipo: Tipo
    docs_retornados: list[str]
    confianca: float
    cobertura: Cobertura
    cobertura_correta: bool
    hit: bool | None = None
    recall: float | None = None
    mrr: float | None = None
    vigente_acima: bool | None = None

    @property
    def falhou(self) -> bool:
        return not self.cobertura_correta or self.hit is False or self.vigente_acima is False


METRICAS = ("hit", "recall", "mrr", "cobertura_correta", "vigente_acima")


def carregar_casos(caminho: Path = PASTA / "casos.yaml") -> list[Caso]:
    brutos = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    # Os campos do eval de resposta são ignorados aqui; os casos só dele (so_resposta) nem entram.
    return TypeAdapter(list[Caso]).validate_python([c for c in brutos if not c.get("so_resposta")])


def avaliar(caso: Caso, buscador: Buscador, k: int) -> Avaliacao:
    resultado = buscador.buscar(Consulta(caso.pergunta, incluir_revogados=caso.incluir_revogados, k=k))
    documentos = list(dict.fromkeys(t.secao.documento for t in resultado.trechos))
    ids = [d.id for d in documentos]
    esperada: Cobertura = "baixa" if caso.tipo == "fora_de_escopo" else "ok"
    comum = Avaliacao(
        caso=caso.id,
        tipo=caso.tipo,
        docs_retornados=ids,
        confianca=round(resultado.confianca, 4),
        cobertura=resultado.cobertura,
        cobertura_correta=resultado.cobertura == esperada,
    )
    if caso.tipo == "fora_de_escopo":
        return comum

    posicoes = [ids.index(esperado) + 1 for esperado in caso.doc_ids_esperados if esperado in ids]
    revogados = [i for i, d in enumerate(documentos, 1) if d.status == "revogado"]
    metricas = {
        "hit": bool(posicoes),
        "recall": len(posicoes) / len(caso.doc_ids_esperados),
        "mrr": 1 / min(posicoes) if posicoes else 0.0,
        "vigente_acima": (
            bool(posicoes) and min(posicoes) < min(revogados, default=k + 1)
            if caso.tipo == "conflito"
            else None
        ),
    }
    return Avaliacao(**(asdict(comum) | metricas))


def resumir(avaliacoes: Sequence[Avaliacao]) -> dict[str, float | None]:
    valores = {m: [v for a in avaliacoes if (v := getattr(a, m)) is not None] for m in METRICAS}
    return {metrica: round(fmean(v), 3) if v else None for metrica, v in valores.items()}


def resumir_por_tipo(avaliacoes: Sequence[Avaliacao]) -> dict[str, dict[str, float | None]]:
    por_tipo = {tipo: resumir([a for a in avaliacoes if a.tipo == tipo]) for tipo in get_args(Tipo)}
    return {"todos": resumir(avaliacoes)} | por_tipo


def formatar_markdown(resultados: dict[str, list[Avaliacao]], casos: Sequence[Caso], k: int) -> str:
    perguntas = {c.id: c.pergunta for c in casos}
    linhas = [
        f"# Eval de recuperação - {date.today()}",
        "",
        f"{len(casos)} casos, k={k}. Modos executados: {', '.join(resultados)}.",
        "",
        f"| Modo | Tipo | Hit@{k} | Recall@{k} | MRR | Cobertura correta | Vigente acima do revogado |",
        "|---|---|---|---|---|---|---|",
    ]
    for modo, avaliacoes in resultados.items():
        for tipo, resumo in resumir_por_tipo(avaliacoes).items():
            celulas = ("-" if resumo[m] is None else f"{resumo[m]:.2f}" for m in METRICAS)
            linhas.append(f"| {modo} | {tipo} | {' | '.join(celulas)} |")
    linhas += ["", "## Confiança dentro e fora do escopo", ""]
    for modo, avaliacoes in resultados.items():
        dentro = min(a.confianca for a in avaliacoes if a.tipo != "fora_de_escopo")
        fora = max(a.confianca for a in avaliacoes if a.tipo == "fora_de_escopo")
        linhas.append(
            f"- {modo}: menor confiança dentro do escopo {dentro:.3f}; maior fora do escopo {fora:.3f}"
        )
    linhas += ["", "## Casos que falharam", ""]
    for modo, avaliacoes in resultados.items():
        for a in filter(lambda a: a.falhou, avaliacoes):
            linhas.append(
                f"- **{modo} / {a.caso}** ({a.tipo}) {perguntas[a.caso]} "
                f"Cobertura `{a.cobertura}` ({a.confianca:.3f}). "
                f"Retornou: {', '.join(a.docs_retornados) or 'nada'}"
            )
    return "\n".join(linhas) + "\n"


def main() -> None:
    modos_validos = get_args(ModoDeBusca)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modos", nargs="+", choices=modos_validos, default=modos_validos)
    parser.add_argument("--k", type=int, choices=range(1, 9), default=5)
    args = parser.parse_args()

    config = Config()
    secoes = carregar_secoes(config.kb_dir)
    casos = carregar_casos()
    try:
        buscadores = {m: montar_buscador(config, secoes, m, cachear_perguntas=True) for m in args.modos}
    except ConfiguracaoError as erro:
        parser.error(str(erro))
    resultados = {modo: [avaliar(caso, b, args.k) for caso in casos] for modo, b in buscadores.items()}

    markdown = formatar_markdown(resultados, casos, args.k)
    dados = {
        "data": str(date.today()),
        "k": args.k,
        "embedding_model": config.embedding_model,
        "modos": {
            modo: {"resumo": resumir_por_tipo(avaliacoes), "casos": [asdict(a) for a in avaliacoes]}
            for modo, avaliacoes in resultados.items()
        },
    }
    saida = PASTA / "resultados" / f"retrieval_{date.today()}"
    saida.with_suffix(".json").write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", "utf-8")
    saida.with_suffix(".md").write_text(markdown, "utf-8")
    print(markdown)


if __name__ == "__main__":
    main()
