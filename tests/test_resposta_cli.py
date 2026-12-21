"""O CLI inteiro contra um orquestrador simulado em memória: sem rede e sem espera."""

import json
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from httpx import Client as ClienteHttpxReal

from evals import run_response_eval as cli
from evals.resposta.checkpoint import Checkpoint
from evals.resposta.cota import FalhaRetentavelError, Limitador
from evals.resposta.juiz import RespostaModelo
from evals.resposta.parser import Tokens

FIXTURES = Path(__file__).parent / "fixtures" / "orquestrador"
CHAVE = "chave-orq-do-teste-nunca-impressa"
POR_PERGUNTA = {
    "Qual o percentual máximo de Giftback que posso oferecer?": "run_real_c01.json",
    "Com ticket de R$ 80": "run_real_k01.json",
    "Quero dar 18% de Giftback": "run_real_k05.json",
}


class Orquestrador:
    """Responde com a fixture da pergunta. ``fora_do_ar`` simula o provedor em 503 para essas perguntas."""

    def __init__(self) -> None:
        self.fora_do_ar: set[str] = set()
        self.perguntas: list[str] = []
        self.user_ids: list[str] = []

    def __call__(self, requisicao: httpx.Request) -> httpx.Response:
        pergunta = requisicao.content.decode().split('name="message"\r\n\r\n', 1)[1].split("\r\n--", 1)[0]
        self.perguntas.append(pergunta)
        self.user_ids.append(
            requisicao.content.decode().split('name="user_id"\r\n\r\n', 1)[1].split("\r\n--", 1)[0]
        )
        if any(pergunta.startswith(p) for p in self.fora_do_ar):
            return httpx.Response(503)
        for prefixo, arquivo in POR_PERGUNTA.items():
            if pergunta.startswith(prefixo):
                return httpx.Response(200, json=json.loads((FIXTURES / arquivo).read_text(encoding="utf-8")))
        return httpx.Response(
            200, json={"status": "COMPLETED", "content": "Não sei. A base não trata disso."}
        )


@pytest.fixture
def ambiente(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Orquestrador:
    orquestrador = Orquestrador()
    monkeypatch.chdir(tmp_path)  # sem .env por perto
    monkeypatch.setenv("ORQ_BASE_URL", "https://orq.exemplo.test")
    monkeypatch.setenv("ORQ_RUN_KEY", CHAVE)
    monkeypatch.setenv("EVAL_BACKOFF_BASE_S", "0")
    for nome in ("JUDGE_MODEL", "JUDGE_FALLBACK_MODEL", "GEMINI_API_KEY"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setattr(
        "evals.resposta.agente.httpx.Client",
        lambda **_: ClienteHttpxReal(transport=httpx.MockTransport(orquestrador)),
    )
    monkeypatch.setattr(
        cli, "Limitador", lambda rpm: Limitador(rpm, relogio=lambda: 0.0, dormir=lambda s: None)
    )
    monkeypatch.setattr(cli, "Checkpoint", lambda run_id: Checkpoint(run_id, tmp_path / "runs"))
    monkeypatch.setattr(cli, "RESULTADOS", tmp_path / "resultados")
    return orquestrador


def rodar(argumentos: list[str]) -> int:
    return cli.main(argumentos)


def test_smoke_sem_juiz_gera_relatorio_parcial_e_nao_imprime_a_chave(
    ambiente: Orquestrador, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    codigo = rodar(["--no-judge", "--only", "C01", "K01", "K05", "F04"])

    saida = capsys.readouterr()
    assert codigo == 0
    assert CHAVE not in saida.out + saida.err
    assert "orq.exemplo.test" not in saida.out + saida.err  # nem o host do orquestrador vai ao terminal

    (relatorio_md,) = (tmp_path / "resultados").glob("resposta_*_parcial_sem-juiz.md")
    (relatorio_json,) = (tmp_path / "resultados").glob("resposta_*_parcial_sem-juiz.json")
    md, dados = (
        relatorio_md.read_text(encoding="utf-8"),
        json.loads(relatorio_json.read_text(encoding="utf-8")),
    )
    assert "Só checks determinísticos (sem juiz)" in md
    assert dados["casos"]["executados"] == 4
    assert dados["casos"]["erro_infra"] == 0
    assert dados["aprovacao"]["geral"]["avaliados"] == 4
    # C01 e K01 batem com as fixtures; K05 e F04 são reprovados pelos checks
    por_caso = {c["caso"]: c for c in dados["casos_detalhe"]}
    assert por_caso["C01"]["aprovado"] is True
    assert por_caso["K01"]["aprovado"] is True
    assert CHAVE not in relatorio_md.read_text(encoding="utf-8") + relatorio_json.read_text(encoding="utf-8")


def test_user_id_e_eval_runner_mais_o_run_id_e_continua_o_mesmo_no_resume(
    ambiente: Orquestrador, tmp_path: Path
) -> None:
    rodar(["--no-judge", "--only", "C01"])
    (run,) = (tmp_path / "runs").glob("*.jsonl")
    assert ambiente.user_ids == [f"eval-runner-{run.stem}"]

    ambiente.fora_do_ar = {"Qual"}
    rodar(["--no-judge", "--only", "C01", "F04", "--resume", run.stem])  # F04 é novo; C01 já está ok

    assert set(ambiente.user_ids) == {f"eval-runner-{run.stem}"}
    outro = rodar(["--no-judge", "--only", "F04"])
    assert outro == 0
    assert len(set(ambiente.user_ids)) == 2  # um run novo, um usuário novo


def test_checkpoint_guarda_a_resposta_filtrada_e_nunca_a_chave_nem_o_prompt_do_sistema(
    ambiente: Orquestrador, tmp_path: Path
) -> None:
    rodar(["--no-judge", "--only", "C01"])

    (arquivo,) = (tmp_path / "runs").glob("*.jsonl")
    texto = arquivo.read_text(encoding="utf-8")
    assert CHAVE not in texto
    for proibido in ("SYSTEM-PROMPT-SINTETICO", "session_state", "modelo-sintetico", "eval-runner"):
        assert proibido not in texto
    assert "giftback-politica-v2" in texto  # o que o eval usa continua lá


def test_resume_so_repete_o_que_falhou_por_infra_e_o_relatorio_fecha(
    ambiente: Orquestrador, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ambiente.fora_do_ar = {"Quero dar 18% de Giftback"}
    assert rodar(["--no-judge", "--only", "C01", "K05"]) == 0
    primeiro = capsys.readouterr().out
    (run,) = (tmp_path / "runs").glob("*.jsonl")
    run_id = run.stem
    assert "erro_infra" in primeiro
    assert len(ambiente.perguntas) == 1 + 4  # C01 e 4 tentativas do K05
    antes = len(ambiente.perguntas)

    ambiente.fora_do_ar = set()
    assert rodar(["--no-judge", "--only", "C01", "K05", "--resume", run_id]) == 0

    assert len(ambiente.perguntas) - antes == 1  # só o K05 voltou a rodar
    dados = json.loads(next((tmp_path / "resultados").glob("*.json")).read_text(encoding="utf-8"))
    assert dados["run_id"] == run_id
    assert dados["casos"]["erro_infra"] == 0
    assert dados["casos"]["avaliados"] == 2


def test_tres_erros_infra_seguidos_interrompem_com_codigo_3_e_ainda_gravam_o_relatorio(
    ambiente: Orquestrador, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ambiente.fora_do_ar = {""}  # prefixo vazio: o provedor está fora para qualquer pergunta

    codigo = rodar(["--no-judge", "--only", "C01", "K01", "K05", "F04"])

    assert codigo == 3
    assert "--resume" in capsys.readouterr().err
    dados = json.loads(next((tmp_path / "resultados").glob("*.json")).read_text(encoding="utf-8"))
    assert dados["erro_infra"]["total"] == 3
    # a ordem de execução é a do casos.yaml (F04, C01, K01, K05), não a da linha de comando
    assert dados["casos"]["nao_executados"] == ["K05"]
    assert dados["aprovacao"]["geral"]["taxa"] is None


def test_sem_credencial_pede_as_variaveis_em_vez_de_quebrar(
    ambiente: Orquestrador, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ORQ_RUN_KEY")

    with pytest.raises(SystemExit) as saida:
        rodar(["--no-judge", "--only", "C01"])

    assert saida.value.code == 2
    assert "ORQ_BASE_URL e ORQ_RUN_KEY" in capsys.readouterr().err


def test_com_juiz_exige_modelo_e_chave(ambiente: Orquestrador, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        rodar(["--only", "C01"])
    assert "JUDGE_MODEL" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argumentos", [["--only", "ZZ99"], ["--resume", "../fora"], ["--resume", "nao-existe"]]
)
def test_argumentos_invalidos_saem_com_mensagem(
    ambiente: Orquestrador, argumentos: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as saida:
        rodar(["--no-judge", *argumentos])
    # argparse imprime em stderr; `raise SystemExit("texto")` leva o texto no code (o interpretador o imprime)
    assert capsys.readouterr().err.strip() or (isinstance(saida.value.code, str) and saida.value.code.strip())


def test_credencial_recusada_interrompe_com_codigo_2_sem_vazar_a_chave(
    ambiente: Orquestrador, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    recusa: Any = lambda _: httpx.Response(401, json={"detail": f"Bearer {CHAVE} inválido"})  # noqa: E731
    monkeypatch.setattr(
        "evals.resposta.agente.httpx.Client",
        lambda **_: ClienteHttpxReal(transport=httpx.MockTransport(recusa)),
    )

    codigo = rodar(["--no-judge", "--only", "C01"])

    saida = capsys.readouterr()
    assert codigo == 2
    assert "ORQ_RUN_KEY" in saida.err
    assert CHAVE not in saida.out + saida.err


def test_rotulo_entra_no_nome_do_relatorio_e_dois_runs_do_mesmo_dia_coexistem(
    ambiente: Orquestrador, tmp_path: Path
) -> None:
    assert rodar(["--no-judge", "--only", "C01", "--rotulo", "antes"]) == 0
    assert rodar(["--no-judge", "--only", "C01", "--rotulo", "depois"]) == 0

    nomes = sorted(p.name for p in (tmp_path / "resultados").glob("*.md"))
    assert [n.rsplit("_", 1)[1] for n in nomes] == ["antes.md", "depois.md"]
    assert all("_parcial_sem-juiz_" in n for n in nomes)


@pytest.mark.parametrize("rotulo", ["Antes", "a b", "../x", "-x", "a" * 40, ""])
def test_rotulo_invalido_e_recusado(ambiente: Orquestrador, rotulo: str) -> None:
    with pytest.raises(SystemExit):
        rodar(["--no-judge", "--only", "C01", "--rotulo", rotulo])


# --- Juiz com fallback, de ponta a ponta ------------------------------------------------------------------

NOTA_JSON = json.dumps({"correcao": 2, "fidelidade_a_fonte": 2, "comportamento": 2, "justificativa": "Ok."})


class GeminiFalso:
    """Troca o ``GeminiJuiz``: os modelos em ``caindo`` respondem 503 sempre, os outros devolvem uma nota."""

    caindo: ClassVar[set[str]] = set()
    chamadas: ClassVar[list[str]] = []

    def __init__(self, chave: object, modelo: str, timeout_s: float = 120.0) -> None:
        self.nome = modelo

    def gerar(self, prompt: str) -> RespostaModelo:
        GeminiFalso.chamadas.append(self.nome)
        if self.nome in GeminiFalso.caindo:
            raise FalhaRetentavelError("sobrecarga", status_http=503)
        return RespostaModelo(NOTA_JSON, Tokens(entrada=100, saida=20, total=120), self.nome)


@pytest.fixture
def com_juizes(ambiente: Orquestrador, monkeypatch: pytest.MonkeyPatch) -> Orquestrador:
    GeminiFalso.caindo, GeminiFalso.chamadas = set(), []
    monkeypatch.setenv("GEMINI_API_KEY", "chave-gemini-do-teste")
    monkeypatch.setenv("JUDGE_MODEL", "primario")
    monkeypatch.setenv("JUDGE_FALLBACK_MODEL", "reserva")
    monkeypatch.setattr(cli, "GeminiJuiz", GeminiFalso)
    return ambiente


def relatorio_json(tmp_path: Path) -> dict[str, Any]:
    (arquivo,) = (tmp_path / "resultados").glob("resposta_*_parcial.json")
    return json.loads(arquivo.read_text(encoding="utf-8"))


def test_fallback_julga_quando_o_primario_cai_e_o_relatorio_diz_quem_julgou(
    com_juizes: Orquestrador, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    GeminiFalso.caindo = {"primario"}

    assert rodar(["--only", "C01", "K01"]) == 0

    r = relatorio_json(tmp_path)
    assert r["juiz_modelo"] == "primario" and r["juiz_fallback_modelo"] == "reserva"
    assert r["juiz"]["julgados_por_modelo"] == {"reserva": 2}
    assert r["juiz"]["fallback_tentado"] == ["C01", "K01"] and r["casos"]["judge_error"] == 0
    assert "Juiz: `primario`, fallback: `reserva`." in capsys.readouterr().out
    (cp,) = (tmp_path / "runs").glob("*.jsonl")
    linhas = [json.loads(x) for x in cp.read_text(encoding="utf-8").splitlines()]
    assert linhas[0]["juiz_fallback_modelo"] == "reserva"
    assert {x["judge_model_used"] for x in linhas if x["tipo"] == "caso"} == {"reserva"}


def test_primario_saudavel_julga_tudo_e_o_fallback_nao_e_chamado(
    com_juizes: Orquestrador, tmp_path: Path
) -> None:
    assert rodar(["--only", "C01", "K01"]) == 0

    assert relatorio_json(tmp_path)["juiz"]["julgados_por_modelo"] == {"primario": 2}
    assert "reserva" not in GeminiFalso.chamadas


def test_os_dois_caindo_deixam_judge_error_e_o_resume_rejulga_sem_chamar_o_agente(
    com_juizes: Orquestrador, tmp_path: Path
) -> None:
    GeminiFalso.caindo = {"primario", "reserva"}
    assert rodar(["--only", "C01", "K01"]) == 0
    r = relatorio_json(tmp_path)
    assert r["casos"]["judge_error"] == 2 and r["juiz"]["julgados_por_modelo"] == {}
    assert all("o fallback também falhou" in x["motivo"] for x in r["juiz"]["judge_error"])
    (cp,) = (tmp_path / "runs").glob("*.jsonl")
    chamadas_ao_agente = len(com_juizes.perguntas)

    GeminiFalso.caindo = {"primario"}  # o primário segue fora; o fallback voltou
    assert rodar(["--only", "C01", "K01", "--resume", cp.stem]) == 0

    assert len(com_juizes.perguntas) == chamadas_ao_agente  # nenhuma chamada nova ao agente
    r2 = relatorio_json(tmp_path)
    assert r2["casos"]["judge_error"] == 0 and r2["juiz"]["julgados_por_modelo"] == {"reserva": 2}


def test_fallback_igual_ao_primario_e_recusado(
    com_juizes: Orquestrador, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("JUDGE_FALLBACK_MODEL", "primario")

    with pytest.raises(SystemExit):
        rodar(["--only", "C01"])

    assert "JUDGE_FALLBACK_MODEL" in capsys.readouterr().err


def test_sem_juiz_o_fallback_configurado_e_ignorado(com_juizes: Orquestrador, tmp_path: Path) -> None:
    assert rodar(["--no-judge", "--only", "C01"]) == 0
    assert GeminiFalso.chamadas == []
