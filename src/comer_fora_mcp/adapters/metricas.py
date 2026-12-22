"""Métricas de negócio em OpenTelemetry. Só valores de lista fechada: nada do que o usuário escreveu."""

import os
from collections.abc import Sequence

from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import SERVICE_NAME, Resource

from comer_fora_mcp.application.retrieval import Resultado

INTERVALO_MS = 30_000

# Sem ``configurar_metricas`` os contadores não fazem nada: testes, evals e uso local não exportam.
_medidor = metrics.get_meter("comer_fora_mcp")
_consultas = _medidor.create_counter(
    "comer_fora_consultas_total", description="Buscas nas regras, por cobertura e regra mais relevante"
)
_simulacoes = _medidor.create_counter(
    "comer_fora_simulacoes_total", description="Simulações de Giftback, completas ou com dado faltando"
)


def configurar_metricas() -> bool:
    """Liga a exportação se ``OTEL_EXPORTER_OTLP_ENDPOINT`` existir. O SDK lê o destino e a credencial."""
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    recurso = Resource.create({SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME") or "comer-fora-mcp"})
    leitor = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=INTERVALO_MS)
    metrics.set_meter_provider(MeterProvider([leitor], recurso))
    return True


def contar_consulta(resultado: Resultado) -> None:
    regra = resultado.trechos[0].secao.documento.id if resultado.trechos else "nenhuma"
    _consultas.add(1, {"cobertura": resultado.cobertura, "regra": regra})


def contar_simulacao(faltando: Sequence[str]) -> None:
    _simulacoes.add(1, {"situacao": "faltando_dados" if faltando else "completa"})
