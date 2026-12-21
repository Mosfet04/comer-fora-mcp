import json
import re
from pathlib import Path
from typing import Any

import pytest

from evals.resposta.parser import (
    TOOLS_MCP,
    FalhaDeRunError,
    FormatoInesperadoError,
    RespostaAgente,
    classificar_texto_de_erro,
    interpretar_corpo,
    nome_canonico,
    sanitizar_corpo,
)

FIXTURES = Path(__file__).parent / "fixtures" / "orquestrador"
SNAPSHOT_TOOLS = Path(__file__).parent / "snapshots" / "tools.json"


def corpo(nome: str) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads((FIXTURES / nome).read_text(encoding="utf-8"))
    return dados


def test_tools_do_mcp_acompanham_o_snapshot_do_schema() -> None:
    nomes = [t["name"] for t in json.loads(SNAPSHOT_TOOLS.read_text(encoding="utf-8"))]
    assert sorted(TOOLS_MCP) == sorted(nomes)


def test_run_com_busca_devolve_texto_tool_tokens_e_duracao() -> None:
    resposta = interpretar_corpo(corpo("run_conflito_giftback.json"))

    assert "15% do valor da conta" in resposta.texto
    assert [t.nome for t in resposta.tools] == ["buscar_regras_comer_fora"]
    busca = resposta.tools[0]
    assert busca.argumentos["incluir_revogados"] is True
    assert busca.resultado is not None
    assert json.loads(busca.resultado)["trechos"][0]["doc_id"] == "giftback-politica-v2"
    assert not busca.erro
    assert busca.duracao_s == 0.42
    assert resposta.tokens is not None
    assert (resposta.tokens.entrada, resposta.tokens.saida, resposta.tokens.total) == (2310, 96, 2406)
    assert resposta.duracao_servidor_s == 4.8


def test_run_com_simulacao_traz_as_duas_tools_na_ordem() -> None:
    resposta = interpretar_corpo(corpo("run_simulacao.json"))

    assert [t.nome for t in resposta.tools] == ["buscar_regras_comer_fora", "simular_giftback"]
    simulacao = resposta.tools[1]
    assert simulacao.argumentos == {
        "ticket_medio": 80,
        "reservas_mes": 300,
        "percentual_giftback": 0.1,
        "taxa_retorno_estimada": 0.2,
    }
    assert simulacao.resultado is not None
    assert json.loads(simulacao.resultado)["resultado_liquido"] == -480.0


def test_erro_de_tool_real_do_orquestrador_e_lido_do_texto() -> None:
    bruto = corpo("run_real_k05.json")
    erro_bruto = next(t for t in bruto["tools"] if t["tool_name"].endswith("simular_giftback"))
    assert not erro_bruto["tool_call_error"]  # o orquestrador não marca; só o texto diz
    assert erro_bruto["result"].startswith("Erro na tool MCP comer_fora/simular_giftback:")

    resposta = interpretar_corpo(bruto)

    simulador, busca = (resposta.chamadas({n})[0] for n in ("simular_giftback", "buscar_regras_comer_fora"))
    assert simulador.erro and not busca.erro
    assert simulador.resultado is not None and "máximo de 15%" in simulador.resultado
    assert not resposta.tool_indisponivel  # recusa de regra não é o servidor fora do ar


def test_resposta_real_de_simulacao_traz_os_numeros_do_simulador() -> None:
    resposta = interpretar_corpo(corpo("run_real_k01.json"))

    (simulacao,) = resposta.chamadas({"simular_giftback"})
    assert not simulacao.erro and simulacao.resultado is not None
    dados = json.loads(simulacao.resultado)
    assert (dados["custo_mensal"], dados["receita_incremental"], dados["resultado_liquido"]) == (
        2400.0,
        4800.0,
        -480.0,
    )
    assert simulacao.argumentos["percentual_giftback"] == 0.1
    assert resposta.tokens is not None and resposta.tokens.total == 3025


def test_erro_de_tool_mcp_estilo_agno_e_detectado_pelo_prefixo_porque_tool_call_error_vem_nulo() -> None:
    bruto = corpo("run_acima_do_teto.json")
    assert bruto["tools"][0]["tool_call_error"] is None

    tool = interpretar_corpo(bruto).tools[0]

    assert tool.erro
    assert tool.resultado is not None
    assert "giftback-politica-v2" in tool.resultado


def test_run_com_erro_levanta_falha_sem_carregar_o_texto_do_provedor() -> None:
    with pytest.raises(FalhaDeRunError) as erro:
        interpretar_corpo(corpo("run_erro_provedor.json"))

    assert erro.value.causa == "sobrecarga"
    assert "overloaded" not in str(erro.value)


def test_corpo_serializa_e_volta_igual() -> None:
    resposta = interpretar_corpo(corpo("run_simulacao.json"))
    assert RespostaAgente.model_validate_json(resposta.model_dump_json()) == resposta


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("503 UNAVAILABLE: The model is overloaded. Please try again later.", "sobrecarga"),
        ("This model is currently experiencing high demand.", "sobrecarga"),
        ("Error code: 429 - rate limit reached", "sobrecarga"),
        ("529 overloaded_error", "sobrecarga"),
        ("RESOURCE_EXHAUSTED", "sobrecarga"),
        ("504 DEADLINE_EXCEEDED", "timeout"),
        ("Request timed out", "timeout"),
        ("insufficient_quota: You exceeded your current quota (429)", "outro"),
        ("ValueError: argumento inválido", "outro"),
        ("", "outro"),
        (None, "outro"),
        ({"nao": "texto"}, "outro"),
    ],
)
def test_classifica_o_texto_do_run_error(texto: object, esperado: str) -> None:
    assert classificar_texto_de_erro(texto) == esperado


def test_run_error_que_nao_e_sobrecarga_vira_erro_run() -> None:
    with pytest.raises(FalhaDeRunError) as erro:
        interpretar_corpo({"status": "ERROR", "content": "KeyError: campo"})
    assert erro.value.causa == "erro_run"


@pytest.mark.parametrize(
    "bruto",
    [
        [],
        "texto",
        {},
        {"status": 200},
        {"status": "CANCELLED", "content": "x"},
        {"status": "COMPLETED", "content": {"estruturado": True}},
        {"status": "COMPLETED", "content": "ok", "tools": "nao-e-lista"},
        {"status": "COMPLETED", "content": "ok", "tools": [{"result": "sem nome"}]},
        {"status": "COMPLETED", "content": "ok", "tools": [{"tool_name": "x", "result": 123}]},
    ],
)
def test_formato_fora_do_documentado_levanta_em_vez_de_devolver_vazio(bruto: object) -> None:
    with pytest.raises(FormatoInesperadoError):
        interpretar_corpo(bruto)


def test_sem_content_o_run_concluido_vira_resposta_vazia_e_nao_erro_de_formato() -> None:
    assert interpretar_corpo({"status": "COMPLETED"}).texto == ""


@pytest.mark.parametrize(
    "metricas",
    [None, {}, {"duration": 3.0}, {"input_tokens": 0, "output_tokens": 0}],
    ids=["sem_metrics", "vazio", "so_duracao", "zeros"],
)
def test_sem_dado_de_tokens_devolve_none_em_vez_de_zero(metricas: dict[str, Any] | None) -> None:
    bruto: dict[str, Any] = {"status": "COMPLETED", "content": "ok"}
    if metricas is not None:
        bruto["metrics"] = metricas
    assert interpretar_corpo(bruto).tokens is None


def test_o_agno_corta_zeros_entao_so_a_entrada_ja_conta_como_dado() -> None:
    bruto = {"status": "COMPLETED", "content": "ok", "metrics": {"input_tokens": 120}}
    tokens = interpretar_corpo(bruto).tokens
    assert tokens is not None
    assert (tokens.entrada, tokens.saida, tokens.total) == (120, 0, 120)


def test_sanitizar_descarta_prompt_do_sistema_sessao_e_modelo() -> None:
    bruto = corpo("run_simulacao.json")
    assert "SYSTEM-PROMPT-SINTETICO" in json.dumps(
        bruto
    )  # a fixture crua tem o que a lista de permissão corta

    limpo = sanitizar_corpo(bruto, run_id="run-x")

    texto = json.dumps(limpo, ensure_ascii=False)
    for proibido in (
        "SYSTEM-PROMPT",
        "messages",
        "session_state",
        "metadata",
        "modelo-sintetico",
        "eval-runner",
    ):
        assert proibido not in texto
    assert set(limpo) == {"run_id", "status", "content", "content_type", "tools", "metrics"}
    assert interpretar_corpo(limpo).tools == interpretar_corpo(bruto).tools
    assert interpretar_corpo(limpo).tokens == interpretar_corpo(bruto).tokens


def test_fixtures_nao_trazem_segredo() -> None:
    padrao = re.compile(
        r"Bearer\s+\S+|AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{16,}|api[_-]?key", re.IGNORECASE
    )
    for arquivo in FIXTURES.glob("*.json"):
        assert not padrao.search(arquivo.read_text(encoding="utf-8")), arquivo.name


# --- resposta real, gravada do orquestrador (sanitizada com sanitizar_corpo) ---------------------------


def test_resposta_real_gravada_do_orquestrador_e_lida_sem_adaptacao() -> None:
    bruto = corpo("run_real_c01.json")
    # o nome real traz o prefixo com que o orquestrador registra o MCP
    assert bruto["tools"][0]["tool_name"] == "comer_fora__buscar_regras_comer_fora"

    resposta = interpretar_corpo(bruto)

    assert "15%" in resposta.texto and "giftback-politica-v2" in resposta.texto
    assert [t.nome for t in resposta.tools] == ["buscar_regras_comer_fora"]
    busca = resposta.tools[0]
    assert not busca.erro
    assert busca.resultado is not None
    assert {t["doc_id"] for t in json.loads(busca.resultado)["trechos"]} >= {"giftback-politica-v2"}
    assert resposta.tokens is not None
    assert (resposta.tokens.entrada, resposta.tokens.saida, resposta.tokens.total) == (3051, 87, 3138)
    assert resposta.duracao_servidor_s is not None and resposta.duracao_servidor_s > 0
    assert resposta.chamadas()  # os checks enxergam a tool apesar do prefixo


def test_fixture_real_nao_carrega_o_que_a_lista_de_permissao_barra() -> None:
    texto = (FIXTURES / "run_real_c01.json").read_text(encoding="utf-8")
    for proibido in ("messages", "session_state", "session_id", "user_id", "agent_id", "model", "input"):
        assert f'"{proibido}"' not in texto
    assert sanitizar_corpo(corpo("run_real_c01.json")) == corpo("run_real_c01.json")  # já está sanitizada


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [
        ("comer_fora__buscar_regras_comer_fora", "buscar_regras_comer_fora"),
        ("comer_fora__simular_giftback", "simular_giftback"),
        ("outro_prefixo__simular_giftback", "simular_giftback"),
        ("simular_giftback", "simular_giftback"),
        ("think", "think"),  # tool de outro servidor: o nome fica, e o relatório a lista como fora do MCP
        ("comer_fora__outra_tool", "comer_fora__outra_tool"),
        ("xsimular_giftback", "xsimular_giftback"),  # sem o separador não é prefixo
    ],
)
def test_nome_canonico_tira_o_prefixo_do_orquestrador_so_das_tools_do_mcp(bruto: str, esperado: str) -> None:
    assert nome_canonico(bruto) == esperado
