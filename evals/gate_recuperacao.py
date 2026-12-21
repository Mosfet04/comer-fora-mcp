"""Gate de recuperação da base, para a CI: sem chave, sem rede e sem LLM.

Valida o front matter e a consistência de ``kb/`` e compara Hit@3, MRR e "vigente acima do revogado" com os
pisos de ``evals/limiares.yaml``. Sai com 1 se alguma métrica ficar abaixo do piso e com 2 se a base, a
configuração ou o cache de embeddings estiverem inválidos.

Uso:
    python -m evals.gate_recuperacao                       # valida a base e roda o bm25
    python -m evals.gate_recuperacao --modos bm25 hybrid   # o hybrid lê só de evals/embeddings_cache
    python -m evals.gate_recuperacao --so-base             # só a validação da base
    python -m evals.gate_recuperacao --atualizar-cache     # local, com GEMINI_API_KEY: refaz o cache
"""

import argparse
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from comer_fora_mcp import montagem
from comer_fora_mcp.adapters.embeddings import DIMENSAO, CacheDeVetores, GeminiEmbedder
from comer_fora_mcp.adapters.kb_loader import BaseInvalidaError, carregar_regra_giftback, carregar_secoes
from comer_fora_mcp.application.ports import Embedder, Vetores
from comer_fora_mcp.application.retrieval import Buscador
from comer_fora_mcp.config import Config, ModoDeBusca
from comer_fora_mcp.domain.conhecimento import Secao, agrupar_por_assunto
from evals.run_retrieval_eval import Avaliacao, Caso, avaliar, carregar_casos

PASTA = Path(__file__).parent
LIMIARES = PASTA / "limiares.yaml"
CACHE = PASTA / "embeddings_cache"
KB = PASTA.parent / "kb"

HIT_EM = 3  # mesma definição do RESUMO.md: entre os 3 primeiros documentos distintos retornados
Gated = Literal["bm25", "hybrid"]
METRICAS = {"hit3": "Hit@3", "mrr": "MRR", "vigente_acima": "Vigente acima do revogado"}


class GateError(Exception):
    """A base, a configuração ou o cache não permitem medir; não é uma métrica abaixo do piso."""


class CacheIncompletoError(GateError):
    """O cache de embeddings não tem o vetor de um texto que o eval precisa."""


class Folga(BaseModel):
    """O piso é o último resultado menos a folga, e as duas partes ficam escritas no arquivo."""

    model_config = ConfigDict(extra="forbid")
    ultimo: float = Field(ge=0, le=1)
    folga: float = Field(ge=0, le=1)

    @property
    def piso(self) -> float:
        return round(self.ultimo - self.folga, 4)


class LimiaresDoModo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hit3: Folga
    mrr: Folga
    vigente_acima: Folga


class Limiares(BaseModel):
    model_config = ConfigDict(extra="forbid")
    k: int = Field(ge=HIT_EM, le=8)
    embedding_model: str
    modos: dict[Gated, LimiaresDoModo]


@dataclass(frozen=True)
class Medida:
    valor: float
    piores: list[str]  # casos que ficaram abaixo do máximo nessa métrica


def carregar_limiares(caminho: Path = LIMIARES) -> Limiares:
    try:
        return Limiares.model_validate(yaml.safe_load(caminho.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as erro:
        raise GateError(f"limiares inválidos em {caminho.name}: {erro}") from erro


def validar_base(kb_dir: Path, casos: Sequence[Caso]) -> list[Secao]:
    """Front matter, seções, regra de giftback, cadeia de versões e ids que os casos esperam."""
    try:
        secoes = carregar_secoes(kb_dir)
        carregar_regra_giftback(kb_dir)
        documentos = {s.documento.id: s.documento for s in secoes}
        agrupar_por_assunto(documentos.values())
    except (BaseInvalidaError, ValueError, KeyError, TypeError, AttributeError, OSError) as erro:
        raise GateError(f"base inválida: {erro!s}") from erro
    ausentes = sorted({(c.id, d) for c in casos for d in c.doc_ids_esperados if d not in documentos})
    if ausentes:
        detalhe = "; ".join(f"{caso} espera '{doc}'" for caso, doc in ausentes)
        raise GateError(f"casos.yaml aponta documentos que a base não tem: {detalhe}")
    return secoes


def hit_em(documentos: Sequence[str], esperados: Sequence[str], n: int = HIT_EM) -> bool:
    return any(e in documentos[:n] for e in esperados)


def calcular(avaliacoes: Sequence[Avaliacao], casos: Sequence[Caso]) -> dict[str, Medida]:
    esperados = {c.id: c.doc_ids_esperados for c in casos}
    com_doc = [a for a in avaliacoes if a.tipo != "fora_de_escopo"]
    conflitos = [a for a in avaliacoes if a.tipo == "conflito"]
    if not com_doc or not conflitos:
        raise GateError("o eval não tem casos com documento esperado e casos de conflito para medir")
    hits = {a.caso: hit_em(a.docs_retornados, esperados[a.caso]) for a in com_doc}
    rr = {a.caso: a.mrr or 0.0 for a in com_doc}
    vigentes = {a.caso: bool(a.vigente_acima) for a in conflitos}
    return {
        "hit3": Medida(fmean(hits.values()), [c for c, ok in hits.items() if not ok]),
        "mrr": Medida(fmean(rr.values()), sorted((c for c in rr if rr[c] < 1), key=lambda c: rr[c])),
        "vigente_acima": Medida(fmean(vigentes.values()), [c for c, ok in vigentes.items() if not ok]),
    }


def comparar(medidas: dict[str, Medida], limiares: LimiaresDoModo) -> list[str]:
    """Nomes das métricas abaixo do piso. Igual ao piso passa."""
    return [m for m in METRICAS if round(medidas[m].valor, 4) < getattr(limiares, m).piso]


class _CacheRastreado(CacheDeVetores):
    """Anota o caminho de todo vetor pedido, para saber quais o eval usa."""

    def __init__(self, diretorio: Path, espaco: str, usados: set[Path]) -> None:
        super().__init__(diretorio, espaco)
        self._usados = usados

    def obter(self, textos: Sequence[str], gerar: Callable[[Sequence[str]], Vetores]) -> Vetores:
        self._usados.update(self._caminho(texto) for texto in textos)
        return super().obter(textos, gerar)


class EmbedderDoCache(GeminiEmbedder):
    """O embedder de produção lendo só do cache em disco: vetor ausente é erro, nunca chamada à API.

    Só com ``api_key`` (``--atualizar-cache``) ele gera os vetores que faltam. A chave do cache é a mesma
    do servidor, porque a classe e o cache são os dele.
    """

    def __init__(self, modelo: str, cache_dir: Path, api_key: str | None = None) -> None:
        super().__init__(api_key or "sem-chave", modelo, cache_dir, cachear_perguntas=True)
        self._com_api = api_key is not None
        self.usados: set[Path] = set()
        self._cache = _CacheRastreado(cache_dir, f"{modelo}:{DIMENSAO}", self.usados)
        self._pasta = cache_dir

    def _gerar(self, textos: Sequence[str]) -> Vetores:
        if self._com_api:
            return super()._gerar(textos)
        raise CacheIncompletoError(
            f"o cache de embeddings ({self._pasta}) não cobre a base e os casos atuais: falta o vetor "
            f"{_descrever(textos[0])}. Rode localmente, com GEMINI_API_KEY no .env: "
            "python -m evals.gate_recuperacao --atualizar-cache, e versione evals/embeddings_cache/."
        )


def _descrever(texto: str) -> str:
    if texto.startswith("task: search result | query: "):
        return f"da pergunta {texto.removeprefix('task: search result | query: ')!r}"
    return f"de um trecho da base ({texto[:70]!r})"


@contextmanager
def _embedder_substituido(embedder: Embedder | None) -> Iterator[None]:
    """Troca o ponto onde o servidor cria o embedder, para o gate montar o buscador pelo mesmo caminho."""
    original = montagem._criar_embedder
    if embedder is not None:
        montagem._criar_embedder = lambda config, cachear_perguntas: embedder
    try:
        yield
    finally:
        montagem._criar_embedder = original


def montar_buscador(modo: ModoDeBusca, secoes: Sequence[Secao], embedder: Embedder | None) -> Buscador:
    # Sem .env e sem COVERAGE_THRESHOLD: o gate mede o limiar de cobertura de fábrica.
    config = Config(_env_file=None, coverage_threshold=None)  # type: ignore[call-arg]
    with _embedder_substituido(embedder):
        return montagem.montar_buscador(config, secoes, modo, cachear_perguntas=True)


def _medir(
    modo: Gated, secoes: Sequence[Secao], casos: Sequence[Caso], limiares: Limiares, cache: Path
) -> tuple[dict[str, Medida], list[str], EmbedderDoCache | None]:
    embedder = None if modo == "bm25" else EmbedderDoCache(limiares.embedding_model, cache)
    buscador = montar_buscador(modo, secoes, embedder)
    avaliacoes = [avaliar(caso, buscador, limiares.k) for caso in casos]
    medidas = calcular(avaliacoes, casos)
    return medidas, comparar(medidas, limiares.modos[modo]), embedder


def formatar(modo: str, medidas: dict[str, Medida], limiares: LimiaresDoModo, k: int) -> str:
    linhas = [
        f"Modo {modo} (k={k})",
        f"  {'métrica':<28}{'resultado':>10}{'último':>9}{'folga':>7}{'piso':>8}",
    ]
    abaixo = comparar(medidas, limiares)
    for chave, nome in METRICAS.items():
        ref: Folga = getattr(limiares, chave)
        estado = "ABAIXO DO PISO" if chave in abaixo else "ok"
        linhas.append(
            f"  {nome:<28}{medidas[chave].valor:>10.3f}{ref.ultimo:>9.3f}{ref.folga:>7.3f}{ref.piso:>8.3f}"
            f"  {estado}"
        )
    for chave in abaixo:
        piores = ", ".join(medidas[chave].piores) or "-"
        linhas.append(f"  {METRICAS[chave]}: casos que não atingiram o máximo: {piores}")
    return "\n".join(linhas)


def atualizar_cache(secoes: Sequence[Secao], casos: Sequence[Caso], limiares: Limiares, destino: Path) -> int:
    """Refaz ``destino`` só com os vetores que o eval usa. Aproveita o cache local e chama a API no resto."""
    config = Config()
    if config.gemini_api_key is None:
        raise GateError("defina GEMINI_API_KEY (no ambiente ou no .env) para atualizar o cache")
    if config.embedding_model not in (None, limiares.embedding_model):
        raise GateError(
            f"EMBEDDING_MODEL do .env ({config.embedding_model}) difere do embedding_model de "
            f"limiares.yaml ({limiares.embedding_model}); alinhe os dois e recalibre os limiares"
        )
    with tempfile.TemporaryDirectory() as temporaria:
        trabalho = Path(temporaria)
        for origem in (destino, config.embedding_cache_dir):
            for arquivo in origem.glob("*.npy"):
                shutil.copy2(arquivo, trabalho / arquivo.name)
        embedder = EmbedderDoCache(
            limiares.embedding_model, trabalho, api_key=config.gemini_api_key.get_secret_value()
        )
        buscador = montar_buscador("hybrid", secoes, embedder)
        for caso in casos:
            avaliar(caso, buscador, limiares.k)
        destino.mkdir(parents=True, exist_ok=True)
        for velho in destino.glob("*.npy"):
            velho.unlink()
        for caminho in sorted(embedder.usados):
            shutil.copy2(trabalho / caminho.name, destino / caminho.name)
        return len(embedder.usados)


def _avisar(mensagem: str) -> None:
    sys.stdout.flush()  # o log da CI mistura os dois fluxos: a tabela vem antes do erro
    print(f"ERRO: {mensagem}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::error title=Gate de recuperação::{mensagem}")


def executar(args: argparse.Namespace) -> int:
    casos = carregar_casos()
    limiares = carregar_limiares(args.limiares)
    secoes = validar_base(args.kb, casos)
    docs = {s.documento.id for s in secoes}
    print(f"Base válida: {len(docs)} documentos, {len(secoes)} seções, regra de giftback vigente única.")
    if args.atualizar_cache:
        total = atualizar_cache(secoes, casos, limiares, args.cache)
        print(f"Cache refeito em {args.cache}: {total} vetores (base e perguntas dos casos).")
        args.modos = ["hybrid"]
    if args.so_base:
        return 0

    reprovados = 0
    for modo in args.modos:
        if modo not in limiares.modos:
            raise GateError(f"limiares.yaml não tem o modo {modo!r}")
        medidas, abaixo, _ = _medir(modo, secoes, casos, limiares, args.cache)
        print(formatar(modo, medidas, limiares.modos[modo], limiares.k))
        reprovados += len(abaixo)
    if reprovados:
        _avisar(f"{reprovados} métrica(s) abaixo do piso de {args.limiares.name}")
        return 1
    print("Gate de recuperação: ok.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--modos", nargs="+", choices=["bm25", "hybrid"], default=["bm25"])
    parser.add_argument("--so-base", action="store_true", help="só valida a base")
    parser.add_argument("--atualizar-cache", action="store_true", help="refaz o cache (local, com a chave)")
    parser.add_argument("--limiares", type=Path, default=LIMIARES)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--kb", type=Path, default=KB)
    args = parser.parse_args(argv)
    try:
        return executar(args)
    except GateError as erro:
        _avisar(str(erro))
        return 2


if __name__ == "__main__":
    sys.exit(main())
