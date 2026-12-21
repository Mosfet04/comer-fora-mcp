import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from evals.resposta.agente import ClienteAgente, InterrupcaoNecessariaError
from evals.resposta.cota import Backoff, Limitador

FIXTURES = Path(__file__).parent / "fixtures" / "orquestrador"
CHAVE = "chave-de-teste-nunca-em-log-9f3a"
URL = "https://orq.exemplo.test"


def corpo(nome: str) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads((FIXTURES / nome).read_text(encoding="utf-8"))
    return dados


class Cenario:
    """Servidor falso: responde na ordem da lista e registra o que recebeu. O tempo é falso."""

    def __init__(self, *respostas: httpx.Response | Exception, duracao_s: float = 7.0) -> None:
        self.respostas = list(respostas)
        self.duracao_s = duracao_s
        self.agora = 1000.0
        self.dormidos: list[float] = []
        self.requisicoes: list[httpx.Request] = []

    def handler(self, requisicao: httpx.Request) -> httpx.Response:
        self.requisicoes.append(requisicao)
        self.agora += self.duracao_s
        item = self.respostas.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def dormir(self, s: float) -> None:
        self.dormidos.append(s)
        self.agora += s

    def cliente(self) -> ClienteAgente:
        return ClienteAgente(
            base_url=URL + "/",
            chave=SecretStr(CHAVE),
            user_id="eval-runner",
            timeout_s=60,
            limitador=Limitador(600, relogio=lambda: self.agora, dormir=self.dormir),
            backoff=Backoff(10, 60, lambda: 0.5),
            segredos=[CHAVE],
            http=httpx.Client(transport=httpx.MockTransport(self.handler)),
            dormir=self.dormir,
            relogio=lambda: self.agora,
        )

    def campos(self, i: int) -> dict[str, str]:
        corpo_bruto = self.requisicoes[i].content.decode()
        return dict(re.findall(r'name="(\w+)"\r\n\r\n(.*?)\r\n--', corpo_bruto, re.DOTALL))


def ok(nome: str = "run_conflito_giftback.json") -> httpx.Response:
    return httpx.Response(200, json=corpo(nome))


def test_caso_ok_devolve_resposta_tokens_e_a_latencia_da_chamada() -> None:
    cenario = Cenario(ok())

    saida = cenario.cliente().executar("Qual o máximo de Giftback?")

    assert saida.erro is None
    assert saida.resposta is not None
    assert saida.resposta.tools[0].nome == "buscar_regras_comer_fora"
    assert saida.tentativas == 1
    assert saida.latencia_s == pytest.approx(7.0)


def test_requisicao_vai_para_o_agente_certo_em_multipart_com_stream_falso_e_a_chave_so_no_cabecalho() -> None:
    cenario = Cenario(ok())
    cenario.cliente().executar("Qual o máximo de Giftback?")

    requisicao = cenario.requisicoes[0]
    assert str(requisicao.url) == f"{URL}/agents/copiloto-comer-fora/runs"
    assert requisicao.method == "POST"
    assert requisicao.headers["content-type"].startswith("multipart/form-data")
    assert requisicao.headers["authorization"] == f"Bearer {CHAVE}"
    campos = cenario.campos(0)
    assert campos["message"] == "Qual o máximo de Giftback?"
    assert campos["stream"] == "false"
    assert campos["user_id"] == "eval-runner"
    assert re.fullmatch(r"[0-9a-f-]{36}", campos["session_id"])
    assert CHAVE not in requisicao.content.decode()
    assert CHAVE not in str(requisicao.url)


def test_cada_tentativa_usa_uma_sessao_nova_para_nao_herdar_historico_do_run_que_falhou() -> None:
    cenario = Cenario(httpx.Response(503), httpx.Response(503), ok())
    cenario.cliente().executar("pergunta")
    sessoes = {cenario.campos(i)["session_id"] for i in range(3)}
    assert len(sessoes) == 3


def test_503_e_429_repetem_com_backoff_e_a_latencia_nao_inclui_a_espera() -> None:
    cenario = Cenario(httpx.Response(503), httpx.Response(429), ok())

    saida = cenario.cliente().executar("pergunta")

    assert saida.erro is None
    assert saida.tentativas == 3
    assert saida.latencia_s == pytest.approx(7.0)
    assert [d for d in cenario.dormidos if d >= 10] == [10, 20]  # backoff; o resto é espera do limitador


def test_retry_after_do_servidor_vale_quando_maior_que_o_backoff() -> None:
    cenario = Cenario(httpx.Response(429, headers={"retry-after": "45"}), ok())
    cenario.cliente().executar("pergunta")
    assert 45 in cenario.dormidos


def test_quatro_falhas_seguidas_viram_erro_infra_sem_quinta_tentativa() -> None:
    cenario = Cenario(*[httpx.Response(503) for _ in range(5)])

    saida = cenario.cliente().executar("pergunta")

    assert saida.resposta is None
    assert saida.erro is not None
    assert (saida.erro.causa, saida.erro.status_http, saida.erro.tentativas) == ("sobrecarga", 503, 4)
    assert len(cenario.requisicoes) == 4


def test_503_dentro_de_http_200_tambem_e_sobrecarga_e_repete() -> None:
    cenario = Cenario(ok("run_erro_provedor.json"), ok())

    saida = cenario.cliente().executar("pergunta")

    assert saida.erro is None
    assert saida.tentativas == 2


def test_timeout_do_cliente_repete_e_esgotado_vira_erro_infra_timeout() -> None:
    cenario = Cenario(*[httpx.ReadTimeout("lento") for _ in range(4)])

    saida = cenario.cliente().executar("pergunta")

    assert saida.erro is not None
    assert (saida.erro.causa, saida.erro.tentativas) == ("timeout", 4)


def test_504_conta_como_timeout() -> None:
    saida = Cenario(*[httpx.Response(504) for _ in range(4)]).cliente().executar("pergunta")
    assert saida.erro is not None
    assert saida.erro.causa == "timeout"


def test_erro_5xx_que_nao_e_503_nao_repete() -> None:
    cenario = Cenario(httpx.Response(500), ok())

    saida = cenario.cliente().executar("pergunta")

    assert saida.erro is not None
    assert (saida.erro.causa, saida.erro.status_http, saida.tentativas) == ("http_5xx", 500, 1)
    assert len(cenario.requisicoes) == 1


def test_run_error_que_nao_e_sobrecarga_nao_repete() -> None:
    erro = httpx.Response(200, json={"status": "ERROR", "content": "KeyError: segredo-interno"})

    saida = Cenario(erro).cliente().executar("pergunta")

    assert saida.erro is not None
    assert saida.erro.causa == "erro_run"
    assert "segredo-interno" not in saida.erro.model_dump_json()


def test_falha_de_conexao_e_erro_infra_de_rede_sem_repetir() -> None:
    cenario = Cenario(httpx.ConnectError("sem rota"), ok())
    saida = cenario.cliente().executar("pergunta")
    assert saida.erro is not None
    assert saida.erro.causa == "rede"
    assert len(cenario.requisicoes) == 1


def test_tool_do_mcp_fora_do_ar_e_erro_infra_e_nao_resposta_ruim_do_agente() -> None:
    bruto = corpo("run_conflito_giftback.json")
    bruto["tools"][0]["result"] = "Não foi possível concluir a consulta agora. Tente de novo em instantes."

    saida = Cenario(httpx.Response(200, json=bruto)).cliente().executar("pergunta")

    assert saida.erro is not None
    assert saida.erro.causa == "tool_indisponivel"


@pytest.mark.parametrize("status", [401, 403])
def test_credencial_recusada_interrompe_o_eval_sem_vazar_a_chave(status: int) -> None:
    cliente = Cenario(httpx.Response(status, json={"detail": f"Bearer {CHAVE} inválido"})).cliente()

    with pytest.raises(InterrupcaoNecessariaError) as erro:
        cliente.executar("pergunta")

    assert "ORQ_RUN_KEY" in str(erro.value)
    assert CHAVE not in str(erro.value)


@pytest.mark.parametrize("status", [400, 404, 422])
def test_pedido_recusado_interrompe_o_eval(status: int) -> None:
    with pytest.raises(InterrupcaoNecessariaError):
        Cenario(httpx.Response(status)).cliente().executar("pergunta")


@pytest.mark.parametrize(
    "resposta",
    [
        httpx.Response(200, content=b"<html>proxy</html>"),
        httpx.Response(200, json=[1, 2]),
        httpx.Response(200, json={"status": "COMPLETED", "content": {"x": 1}}),
        httpx.Response(200, json={"sem": "status"}),
    ],
)
def test_formato_inesperado_interrompe_o_eval_em_vez_de_pontuar_lixo(resposta: httpx.Response) -> None:
    with pytest.raises(InterrupcaoNecessariaError, match=r"formato|JSON"):
        Cenario(resposta).cliente().executar("pergunta")


def test_mensagem_de_interrupcao_nao_cita_o_corpo_da_resposta() -> None:
    resposta = httpx.Response(200, json={"status": "COMPLETED", "content": {"x": "SEGREDO-NO-CORPO"}})
    with pytest.raises(InterrupcaoNecessariaError) as erro:
        Cenario(resposta).cliente().executar("pergunta")
    assert "SEGREDO-NO-CORPO" not in str(erro.value)


def test_cliente_sem_http_injetado_cria_o_proprio_e_fecha() -> None:
    cliente = ClienteAgente(URL, SecretStr(CHAVE), "eval-runner", 90, Limitador(5), Backoff(), [CHAVE])
    cliente.fechar()
