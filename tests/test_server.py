import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from comer_fora_mcp.adapters.embeddings import FakeEmbedder
from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback
from comer_fora_mcp.adapters.logs import FormatadorJson
from comer_fora_mcp.adapters.server import criar_app, criar_servidor
from comer_fora_mcp.application.indices import IndiceLexical, IndiceSemantico, Notas, Posicoes
from comer_fora_mcp.application.retrieval import Buscador
from comer_fora_mcp.domain.conhecimento import Secao
from scripts.schema_hash import SNAPSHOT, descrever_tools, hash_canonico

TOKEN = "token-de-teste-1234"
BUSCA, SIMULACAO = "buscar_regras_comer_fora", "simular_giftback"
CENARIO = {
    "ticket_medio": 100,
    "reservas_mes": 200,
    "percentual_giftback": 0.10,
    "taxa_retorno_estimada": 0.30,
}


class IndiceQuebrado:
    def pontuar(self, pergunta: str, candidatas: Posicoes) -> Notas:
        raise RuntimeError(f"segredo-interno ao buscar {pergunta}")


def abrir_cliente(buscador: Buscador, kb_dir: Path) -> TestClient:
    app = criar_app(criar_servidor(buscador, carregar_regra_giftback(kb_dir)), TOKEN)
    # Host público de propósito: atrás do Azure o servidor não é chamado por localhost.
    return TestClient(app, base_url="https://comer-fora.example.com")


@pytest.fixture(scope="module")
def cliente(secoes: list[Secao], kb_dir: Path) -> Iterator[TestClient]:
    buscador = Buscador(secoes, [IndiceSemantico(secoes, FakeEmbedder()), IndiceLexical(secoes)], 0.2)
    with abrir_cliente(buscador, kb_dir) as aberto:
        yield aberto


def requisitar(
    cliente: TestClient, metodo: str, parametros: dict[str, Any], autorizacao: str = f"Bearer {TOKEN}"
) -> Any:
    return cliente.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": parametros},
        headers={"Authorization": autorizacao, "Accept": "application/json, text/event-stream"},
    )


def chamar(cliente: TestClient, tool: str, argumentos: dict[str, Any]) -> dict[str, Any]:
    resposta = requisitar(cliente, "tools/call", {"name": tool, "arguments": argumentos})
    assert resposta.status_code == 200
    resultado: dict[str, Any] = resposta.json()["result"]
    return resultado


@pytest.mark.parametrize(
    "autorizacao", ["", "Bearer", "Bearer errado", TOKEN, f"Basic {TOKEN}", "Bearer ação"]
)
def test_mcp_recusa_sem_o_token_certo(cliente: TestClient, autorizacao: str) -> None:
    resposta = cliente.post("/mcp", json={}, headers={"Authorization": autorizacao.encode()})
    assert resposta.status_code == 401


def test_saude_e_publica(cliente: TestClient) -> None:
    assert cliente.get("/healthz").json() == {"status": "ok"}


def test_busca_devolve_o_contrato(cliente: TestClient) -> None:
    resultado = chamar(
        cliente, BUSCA, {"pergunta": "Qual o percentual máximo do Giftback?", "incluir_revogados": True}
    )
    saida = resultado["structuredContent"]

    assert json.loads(resultado["content"][0]["text"]) == saida
    assert saida["cobertura"] == "ok"
    assert "revogado" in saida["aviso_conflito"]
    # 5 trechos do k e o que falta das duas versões da política: 6 seções da v2 e 5 da v1 ao todo.
    politica = [(t["doc_id"], t["secao"]) for t in saida["trechos"] if "politica" in t["doc_id"]]
    assert len(politica) == len(set(politica)) == 11
    assert set(saida["trechos"][0]) == {
        "doc_id", "titulo", "secao", "versao", "status", "vigente_desde", "score", "trecho",
    }  # fmt: skip


def test_simulacao_devolve_o_contrato(cliente: TestClient) -> None:
    saida = chamar(cliente, SIMULACAO, CENARIO)["structuredContent"]

    assert saida["custo_mensal"] == 2000
    assert saida["receita_incremental"] == 6000
    assert saida["resultado_liquido"] == 400
    assert saida["regra"] == {"doc_id": "giftback-politica-v2", "versao": "2.0.0"}
    assert saida["premissas"]
    assert saida["formula"]


SEM_TAXA = {k: v for k, v in CENARIO.items() if k != "taxa_retorno_estimada"}


def test_simulacao_sem_a_taxa_devolve_so_o_custo_e_diz_o_que_falta(cliente: TestClient) -> None:
    resultado = chamar(cliente, SIMULACAO, SEM_TAXA)
    saida = resultado["structuredContent"]

    assert not resultado["isError"]
    assert saida["custo_mensal"] == 2000
    assert saida["taxa_retorno_equilibrio"] == 0.25
    assert saida["receita_incremental"] is None
    assert saida["resultado_liquido"] is None
    assert saida["faltando"] == ["taxa_retorno_estimada"]


def test_simulacao_aceita_a_taxa_nula_como_omitida(cliente: TestClient) -> None:
    saida = chamar(cliente, SIMULACAO, SEM_TAXA | {"taxa_retorno_estimada": None})["structuredContent"]
    assert saida["receita_incremental"] is None and saida["faltando"] == ["taxa_retorno_estimada"]


def test_simulacao_com_a_taxa_nada_falta(cliente: TestClient) -> None:
    assert chamar(cliente, SIMULACAO, CENARIO)["structuredContent"]["faltando"] == []
    assert (
        chamar(cliente, SIMULACAO, CENARIO | {"taxa_retorno_estimada": 0})["structuredContent"]["faltando"]
        == []
    )


def test_so_a_taxa_de_retorno_e_opcional_no_schema(cliente: TestClient) -> None:
    tools = requisitar(cliente, "tools/list", {}).json()["result"]["tools"]
    schema = {t["name"]: t["inputSchema"] for t in tools}[SIMULACAO]
    assert sorted(schema["required"]) == ["percentual_giftback", "reservas_mes", "ticket_medio"]
    assert "taxa_retorno_estimada" in schema["properties"]


def test_simulacao_explica_percentual_acima_do_maximo(cliente: TestClient) -> None:
    resultado = chamar(cliente, SIMULACAO, CENARIO | {"percentual_giftback": 0.18})
    assert resultado["isError"]
    assert "máximo de 15%" in resultado["content"][0]["text"]


@pytest.mark.parametrize(
    ("tool", "argumentos"),
    [
        (BUSCA, {"pergunta": "ab"}),
        (BUSCA, {"pergunta": "   a   "}),
        (BUSCA, {"pergunta": "canario " * 80}),
        (BUSCA, {"pergunta": "canario", "k": 9}),
        (BUSCA, {"pergunta": "canario", "categoria": "canario"}),
        (SIMULACAO, CENARIO | {"ticket_medio": 2000.01}),
        (SIMULACAO, CENARIO | {"reservas_mes": 0}),
        (SIMULACAO, CENARIO | {"percentual_giftback": 10}),
        (SIMULACAO, CENARIO | {"taxa_retorno_estimada": 1.1}),
    ],
)
def test_entrada_fora_do_limite_e_recusada_sem_repetir_o_valor(
    cliente: TestClient, tool: str, argumentos: dict[str, Any]
) -> None:
    resultado = chamar(cliente, tool, argumentos)
    texto = resultado["content"][0]["text"]
    assert resultado["isError"]
    assert texto.startswith("Entrada inválida. ")
    assert "canario" not in texto


def test_falha_interna_nao_vaza_para_o_cliente_nem_para_o_log(
    secoes: list[Secao], kb_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with abrir_cliente(Buscador(secoes, [IndiceQuebrado()], 0), kb_dir) as cliente:
        resultado = chamar(cliente, BUSCA, {"pergunta": "canario secreto"})
    logs = "\n".join(map(FormatadorJson().format, caplog.records))

    assert resultado["isError"]
    assert resultado["content"][0]["text"].startswith("Não foi possível concluir")
    assert f'"tool": "{BUSCA}"' in logs
    assert '"erro": "RuntimeError"' in logs
    assert "canario" not in logs
    assert "segredo-interno" not in logs


@pytest.mark.parametrize("corpo", ['{"canario": ', '{"jsonrpc": "2.0", "id": 1, "canario": "canario"}'])
def test_requisicao_malformada_recebe_erro_generico(cliente: TestClient, corpo: str) -> None:
    cabecalhos = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    resposta = cliente.post("/mcp", content=corpo, headers=cabecalhos)

    assert resposta.status_code == 400
    assert resposta.json()["error"]["message"] == "Requisição recusada."


def test_log_traz_metricas_sem_o_texto_da_pergunta(
    cliente: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="comer_fora_mcp")
    chamar(cliente, BUSCA, {"pergunta": "canario giftback"})
    linhas = [json.loads(FormatadorJson().format(r)) for r in caplog.records]
    evento = next(linha for linha in linhas if linha["evento"] == "tool_ok")

    assert "canario" not in json.dumps(linhas)
    assert evento["pergunta_tamanho"] == len("canario giftback")
    assert {"tool", "latencia_ms", "pergunta_hash", "trechos", "cobertura", "regras"} <= evento.keys()


def test_schema_das_tools_nao_mudou() -> None:
    """Falhou? O hash fixado no orquestrador também muda. De propósito: scripts/schema_hash.py --gravar."""
    assert descrever_tools() == json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def test_servidor_lista_as_mesmas_tools_do_snapshot(cliente: TestClient) -> None:
    tools = requisitar(cliente, "tools/list", {}).json()["result"]["tools"]
    listadas = [{c: t[c] for c in ("name", "description", "inputSchema")} for t in tools]
    assert [t["name"] for t in listadas] == [BUSCA, SIMULACAO]
    assert [hash_canonico(t) for t in listadas] == [hash_canonico(t) for t in descrever_tools()]
