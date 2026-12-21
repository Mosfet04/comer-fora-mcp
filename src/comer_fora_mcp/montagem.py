"""Liga os adaptadores à aplicação. Usado pelo servidor e pelos evals."""

from collections.abc import Sequence

from comer_fora_mcp.adapters.embeddings import GeminiEmbedder
from comer_fora_mcp.application.indices import Indice, IndiceLexical, IndiceSemantico
from comer_fora_mcp.application.retrieval import Buscador
from comer_fora_mcp.config import Config, ModoDeBusca
from comer_fora_mcp.domain.conhecimento import Secao

# Cosseno e BM25 têm escalas diferentes, por isso um limiar por modo. Calibrados com evals/casos.yaml e o
# gemini-embedding-2: outro modelo de embedding exige calibrar de novo.
LIMIAR_PADRAO: dict[ModoDeBusca, float] = {"bm25": 0.09, "embedding": 0.71, "hybrid": 0.71}


class ConfiguracaoError(Exception):
    """Falta uma variável de ambiente obrigatória."""


def montar_buscador(
    config: Config, secoes: Sequence[Secao], modo: ModoDeBusca, cachear_perguntas: bool = False
) -> Buscador:
    limiar = LIMIAR_PADRAO[modo] if config.coverage_threshold is None else config.coverage_threshold
    if modo == "bm25":
        return Buscador(secoes, [IndiceLexical(secoes)], limiar)
    semantico = IndiceSemantico(secoes, _criar_embedder(config, cachear_perguntas))
    indices: list[Indice] = [semantico] if modo == "embedding" else [semantico, IndiceLexical(secoes)]
    return Buscador(secoes, indices, limiar)


def _criar_embedder(config: Config, cachear_perguntas: bool) -> GeminiEmbedder:
    if config.gemini_api_key is None or config.embedding_model is None:
        raise ConfiguracaoError("defina GEMINI_API_KEY e EMBEDDING_MODEL, ou use RETRIEVAL_MODE=bm25")
    chave = config.gemini_api_key.get_secret_value()
    return GeminiEmbedder(chave, config.embedding_model, config.embedding_cache_dir, cachear_perguntas)
