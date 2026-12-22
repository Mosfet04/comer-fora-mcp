import gzip
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from comer_fora_mcp.adapters import metricas
from comer_fora_mcp.application.indices import IndiceLexical
from comer_fora_mcp.application.retrieval import Buscador
from comer_fora_mcp.domain.conhecimento import Secao
from tests.apoio import IndiceFixo
from tests.test_server import BUSCA, CENARIO, SEM_TAXA, SIMULACAO, TOKEN, abrir_cliente, chamar


@pytest.fixture
def leitor(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemoryMetricReader]:
    leitor = InMemoryMetricReader()
    provedor = MeterProvider([leitor])
    medidor = provedor.get_meter("teste")
    monkeypatch.setattr(metricas, "_consultas", medidor.create_counter("consultas"))
    monkeypatch.setattr(metricas, "_simulacoes", medidor.create_counter("simulacoes"))
    yield leitor
    provedor.shutdown()


def exportado(leitor: InMemoryMetricReader) -> list[dict[str, object]]:
    dados = leitor.get_metrics_data()
    if dados is None:
        return []
    metricas_ = json.loads(dados.to_json())["resource_metrics"][0]["scope_metrics"][0]["metrics"]
    return [{**p["attributes"], "valor": p["value"]} for m in metricas_ for p in m["data"]["data_points"]]


@pytest.mark.parametrize(("limiar", "cobertura"), [(0.5, "ok"), (0.95, "baixa")])
def test_consulta_conta_cobertura_e_regra_mais_relevante(
    leitor: InMemoryMetricReader, secoes: list[Secao], kb_dir: Path, limiar: float, cobertura: str
) -> None:
    buscador = Buscador(secoes, [IndiceFixo(secoes, ["totem-lgpd", "faq-parceiro"])], limiar)
    with abrir_cliente(buscador, kb_dir) as cliente:
        chamar(cliente, BUSCA, {"pergunta": "marca-da-pergunta"})

    # Igualdade exata: qualquer atributo a mais, como o texto da pergunta, reprova.
    assert exportado(leitor) == [{"cobertura": cobertura, "regra": "totem-lgpd", "valor": 1}]


def test_consulta_sem_trecho_conta_como_nenhuma_regra(
    leitor: InMemoryMetricReader, secoes: list[Secao], kb_dir: Path
) -> None:
    with abrir_cliente(Buscador(secoes, [IndiceFixo(secoes, [])], 0.5), kb_dir) as cliente:
        chamar(cliente, BUSCA, {"pergunta": "nada a ver"})

    assert exportado(leitor) == [{"cobertura": "baixa", "regra": "nenhuma", "valor": 1}]


def test_simulacao_conta_a_situacao_e_ignora_a_recusada(
    leitor: InMemoryMetricReader, secoes: list[Secao], kb_dir: Path
) -> None:
    with abrir_cliente(Buscador(secoes, [IndiceLexical(secoes)], 0.09), kb_dir) as cliente:
        chamar(cliente, SIMULACAO, CENARIO)
        chamar(cliente, SIMULACAO, SEM_TAXA)
        assert chamar(cliente, SIMULACAO, CENARIO | {"percentual_giftback": 0.18})["isError"]

    pontos = sorted(exportado(leitor), key=lambda p: str(p["situacao"]))
    assert pontos == [{"situacao": "completa", "valor": 1}, {"situacao": "faltando_dados", "valor": 1}]


@pytest.mark.parametrize("endpoint", [None, "", "http://127.0.0.1:9/otlp"])
def test_so_exporta_com_destino_configurado(monkeypatch: pytest.MonkeyPatch, endpoint: str | None) -> None:
    if endpoint is None:
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    else:
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", endpoint)
    provedores: list[MeterProvider] = []
    monkeypatch.setattr(metricas, "PeriodicExportingMetricReader", lambda *_, **__: InMemoryMetricReader())
    monkeypatch.setattr(metricas.metrics, "set_meter_provider", provedores.append)

    assert metricas.configurar_metricas() is bool(endpoint)
    assert len(provedores) == bool(endpoint)
    for provedor in provedores:
        provedor.shutdown()


@pytest.fixture
def receptor() -> Iterator[tuple[str, list[bytes]]]:
    """Coletor OTLP mínimo: guarda o corpo de cada envio."""
    recebidos: list[bytes] = []

    class Coletor(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            corpo = self.rfile.read(int(self.headers["Content-Length"]))
            recebidos.append(gzip.decompress(corpo) if self.headers["Content-Encoding"] == "gzip" else corpo)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None: ...

    with HTTPServer(("127.0.0.1", 0), Coletor) as servidor:
        Thread(target=servidor.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{servidor.server_port}", recebidos
        servidor.shutdown()


def porta_livre() -> int:
    with socket.socket() as sonda:
        sonda.bind(("127.0.0.1", 0))
        porta: int = sonda.getsockname()[1]
        return porta


def esperar_no_ar(cliente: httpx.Client) -> None:
    prazo = time.monotonic() + 20
    while time.monotonic() < prazo:
        try:
            cliente.get("/healthz")
            return
        except httpx.TransportError:
            time.sleep(0.05)
    pytest.fail("o servidor não subiu")


def test_sigterm_envia_as_ultimas_metricas_sem_o_texto_da_pergunta(
    receptor: tuple[str, list[bytes]],
) -> None:
    endpoint, recebidos = receptor
    porta = porta_livre()
    ambiente = os.environ | {
        "MCP_BEARER_TOKEN": TOKEN,
        "RETRIEVAL_MODE": "bm25",
        "HOST": "127.0.0.1",
        "PORT": str(porta),
        "OTEL_EXPORTER_OTLP_ENDPOINT": endpoint,
    }
    processo = subprocess.Popen([sys.executable, "-m", "comer_fora_mcp.main"], env=ambiente)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{porta}", trust_env=False) as cliente:
            esperar_no_ar(cliente)
            chamar(cliente, BUSCA, {"pergunta": "marcadapergunta máximo do giftback"})
        processo.terminate()
        assert processo.wait(timeout=20) == 0
    finally:
        processo.kill()

    enviado = b"".join(recebidos)
    assert b"comer_fora_consultas_total" in enviado
    assert b"marcadapergunta" not in enviado
