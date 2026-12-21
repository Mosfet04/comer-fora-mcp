import json
import os
from pathlib import Path

import pytest

from evals.resposta.agente import ErroInfra, SaidaAgente
from evals.resposta.casos import CasoResposta
from evals.resposta.checkpoint import (
    Cabecalho,
    Checkpoint,
    RegistroCaso,
    agora,
    hash_pergunta,
    novo_run_id,
    ultimo_run_id,
    validar_run_id,
)
from evals.resposta.cota import Backoff, FalhaRetentavelError, Limitador
from evals.resposta.juiz import Juiz, RespostaModelo
from evals.resposta.parser import RespostaAgente, Tokens
from evals.resposta.runner import executar


def caso(id_: str, pergunta: str | None = None) -> CasoResposta:
    return CasoResposta.model_validate(
        {
            "id": id_,
            "pergunta": pergunta or f"pergunta {id_}",
            "tipo": "simples",
            "categoria_esperada": None,
            "doc_ids_esperados": [],
            "resposta_esperada": "x",
        }
    )


def resposta(texto: str = "ok") -> RespostaAgente:
    return RespostaAgente(
        run_id="r",
        texto=texto,
        tools=[],
        tokens=Tokens(entrada=10, saida=5, total=15),
        duracao_servidor_s=1.0,
    )


OK = SaidaAgente(resposta(), None, 1, 3.14159)
INFRA = SaidaAgente(None, ErroInfra(causa="sobrecarga", status_http=503, tentativas=4), 4, None)


class AgenteFalso:
    """Devolve as saídas na ordem e guarda as perguntas recebidas."""

    def __init__(self, *saidas: SaidaAgente) -> None:
        self.saidas = list(saidas)
        self.perguntas: list[str] = []

    def executar(self, pergunta: str) -> SaidaAgente:
        self.perguntas.append(pergunta)
        return self.saidas.pop(0)


class ModeloFalso:
    def __init__(self, *textos: str | Exception, nome: str = "juiz-falso") -> None:
        self.nome = nome
        self.textos = list(textos)
        self.prompts: list[str] = []

    def gerar(self, prompt: str) -> RespostaModelo:
        self.prompts.append(prompt)
        item = self.textos.pop(0)
        if isinstance(item, Exception):
            raise item
        return RespostaModelo(item, Tokens(entrada=100, saida=20, total=120))


NOTA = json.dumps({"correcao": 2, "fidelidade_a_fonte": 2, "comportamento": 2, "justificativa": "Ok."})


def juiz_com_fallback(primario: ModeloFalso, fallback: ModeloFalso) -> Juiz:
    return Juiz(
        primario,
        Limitador(600, relogio=lambda: 0.0, dormir=lambda s: None),
        Backoff(0, 0),
        lambda s: None,
        fallback=fallback,
    )


def fora_do_ar() -> list[Exception]:
    return [FalhaRetentavelError("sobrecarga", status_http=503) for _ in range(4)]


def juiz(*textos: str | Exception) -> tuple[Juiz, ModeloFalso]:
    modelo = ModeloFalso(*textos)
    return Juiz(
        modelo, Limitador(600, relogio=lambda: 0.0, dormir=lambda s: None), Backoff(0, 0), lambda s: None
    ), modelo


@pytest.fixture
def checkpoint(tmp_path: Path) -> Checkpoint:
    return Checkpoint("run-teste", tmp_path)


def rodar(
    casos: list[CasoResposta], cp: Checkpoint, agente: AgenteFalso, j: Juiz | None = None, **kw: int
) -> tuple[object, list[str]]:
    avisos: list[str] = []
    return executar(casos, cp, agente, j, avisos.append, **kw), avisos


class TestCheckpoint:
    def test_cada_caso_vira_uma_linha_e_a_ultima_linha_do_caso_vale(self, checkpoint: Checkpoint) -> None:
        r1 = RegistroCaso(
            caso_id="A", pergunta_hash="h", desfecho="erro_infra", tentativas=4, registrado_em=agora()
        )
        r2 = r1.model_copy(update={"desfecho": "ok", "resposta": resposta(), "erro_infra": None})
        checkpoint.anexar(r1)
        checkpoint.anexar(r2)

        _, casos = checkpoint.ler()

        assert len(checkpoint.caminho.read_text().splitlines()) == 2
        assert casos["A"].desfecho == "ok"

    def test_linha_truncada_por_queda_e_ignorada_e_o_resto_sobrevive(self, checkpoint: Checkpoint) -> None:
        checkpoint.anexar(
            RegistroCaso(
                caso_id="A",
                pergunta_hash="h",
                desfecho="ok",
                tentativas=1,
                resposta=resposta(),
                registrado_em=agora(),
            )
        )
        with checkpoint.caminho.open("a", encoding="utf-8") as f:
            f.write('{"tipo": "caso", "caso_id": "B", "perg')

        _, casos = checkpoint.ler()

        assert set(casos) == {"A"}

    def test_cabecalhos_ficam_separados_dos_casos(self, checkpoint: Checkpoint) -> None:
        checkpoint.anexar(
            Cabecalho(
                run_id="run-teste", iniciado_em=agora(), retomado=False, juiz_modelo=None, eval_rpm=5, casos=3
            )
        )
        cabecalhos, casos = checkpoint.ler()
        assert len(cabecalhos) == 1
        assert casos == {}

    def test_registro_nao_tem_onde_guardar_corpo_cru_nem_texto_de_erro(self) -> None:
        campos = (
            set(RegistroCaso.model_fields) | set(ErroInfra.model_fields) | set(RespostaAgente.model_fields)
        )
        assert not campos & {"messages", "input", "session_state", "metadata", "content", "corpo"}

    @pytest.mark.parametrize("run_id", ["../fora", "a/b", "", ".oculto", "x" * 70, "com espaço"])
    def test_run_id_com_cara_de_caminho_e_recusado(self, run_id: str) -> None:
        with pytest.raises(ValueError, match="run_id"):
            validar_run_id(run_id)

    def test_run_id_novo_e_valido_e_o_ultimo_run_e_o_mais_recente(self, tmp_path: Path) -> None:
        assert validar_run_id(novo_run_id())
        assert ultimo_run_id(tmp_path) is None
        Checkpoint("antigo", tmp_path).anexar(
            RegistroCaso(caso_id="A", pergunta_hash="h", desfecho="ok", tentativas=1, registrado_em=agora())
        )
        novo = Checkpoint("novo", tmp_path)
        novo.anexar(
            RegistroCaso(caso_id="A", pergunta_hash="h", desfecho="ok", tentativas=1, registrado_em=agora())
        )
        os.utime(novo.caminho, (9_999_999_999, 9_999_999_999))
        assert ultimo_run_id(tmp_path) == "novo"


class TestRunner:
    def test_roda_todos_os_casos_e_grava_cada_um_na_hora(self, checkpoint: Checkpoint) -> None:
        agente = AgenteFalso(OK, OK)
        resultado, _ = rodar([caso("A"), caso("B")], checkpoint, agente)

        assert resultado.executados == 2  # type: ignore[attr-defined]
        _, casos = checkpoint.ler()
        assert set(casos) == {"A", "B"}
        assert casos["A"].latencia_s == 3.14
        assert casos["A"].juiz_estado == "nao_executado"

    def test_resume_pula_o_que_ja_foi_feito_e_nao_chama_o_agente_de_novo(
        self, checkpoint: Checkpoint
    ) -> None:
        rodar([caso("A"), caso("B")], checkpoint, AgenteFalso(OK, OK))

        agente = AgenteFalso(OK)
        resultado, avisos = rodar([caso("A"), caso("B"), caso("C")], checkpoint, agente)

        assert agente.perguntas == ["pergunta C"]
        assert (resultado.executados, resultado.pulados) == (1, 2)  # type: ignore[attr-defined]
        assert avisos[0].endswith("já feito")

    def test_resume_tenta_de_novo_o_erro_infra_mas_nunca_o_ok(self, checkpoint: Checkpoint) -> None:
        rodar([caso("A"), caso("B")], checkpoint, AgenteFalso(INFRA, OK))
        assert checkpoint.ler()[1]["A"].desfecho == "erro_infra"

        agente = AgenteFalso(OK)
        rodar([caso("A"), caso("B")], checkpoint, agente)

        assert agente.perguntas == ["pergunta A"]
        assert checkpoint.ler()[1]["A"].desfecho == "ok"

    def test_pergunta_que_mudou_no_yaml_roda_de_novo(self, checkpoint: Checkpoint) -> None:
        rodar([caso("A", "pergunta antiga")], checkpoint, AgenteFalso(OK))

        agente = AgenteFalso(OK)
        rodar([caso("A", "pergunta nova")], checkpoint, agente)

        assert agente.perguntas == ["pergunta nova"]
        assert checkpoint.ler()[1]["A"].pergunta_hash == hash_pergunta("pergunta nova")

    def test_erro_infra_grava_so_a_causa_e_segue_para_o_proximo_caso(self, checkpoint: Checkpoint) -> None:
        resultado, _ = rodar([caso("A"), caso("B")], checkpoint, AgenteFalso(INFRA, OK))

        casos = checkpoint.ler()[1]
        assert casos["A"].erro_infra == ErroInfra(causa="sobrecarga", status_http=503, tentativas=4)
        assert casos["A"].resposta is None
        assert casos["B"].desfecho == "ok"
        assert (resultado.erro_infra, resultado.parou_por) == (1, None)  # type: ignore[attr-defined]

    def test_tres_erros_infra_seguidos_param_o_run_para_nao_gastar_cota(self, checkpoint: Checkpoint) -> None:
        agente = AgenteFalso(INFRA, INFRA, INFRA, OK)

        resultado, _ = rodar([caso(c) for c in "ABCD"], checkpoint, agente)

        assert resultado.parou_por == "infra_em_sequencia"  # type: ignore[attr-defined]
        assert len(agente.perguntas) == 3
        assert "D" not in checkpoint.ler()[1]

    def test_um_ok_no_meio_zera_a_contagem_de_erros_seguidos(self, checkpoint: Checkpoint) -> None:
        agente = AgenteFalso(INFRA, INFRA, OK, INFRA, INFRA)
        resultado, _ = rodar([caso(c) for c in "ABCDE"], checkpoint, agente)
        assert resultado.parou_por is None  # type: ignore[attr-defined]
        assert len(agente.perguntas) == 5

    def test_com_juiz_grava_nota_modelo_e_tokens(self, checkpoint: Checkpoint) -> None:
        j, modelo = juiz(NOTA)

        rodar([caso("A")], checkpoint, AgenteFalso(OK), j)

        registro = checkpoint.ler()[1]["A"]
        assert registro.juiz_estado == "ok"
        assert registro.juiz is not None
        assert registro.juiz.nota.correcao == 2
        assert registro.juiz.modelo == "juiz-falso"
        assert registro.juiz_tokens == Tokens(entrada=100, saida=20, total=120)
        assert "pergunta A" in modelo.prompts[0]

    def test_juiz_que_falha_marca_judge_error_sem_perder_a_resposta_do_agente(
        self, checkpoint: Checkpoint
    ) -> None:
        j, _ = juiz("não é json", "continua não sendo")

        rodar([caso("A")], checkpoint, AgenteFalso(OK), j)

        registro = checkpoint.ler()[1]["A"]
        assert (registro.desfecho, registro.juiz_estado, registro.juiz_erro) == (
            "ok",
            "judge_error",
            "json_invalido",
        )
        assert registro.resposta is not None

    def test_resume_refaz_so_o_juiz_sem_nova_chamada_ao_agente(self, checkpoint: Checkpoint) -> None:
        j1, _ = juiz("lixo", "lixo")
        rodar([caso("A")], checkpoint, AgenteFalso(OK), j1)

        agente = AgenteFalso()  # qualquer chamada ao agente estoura IndexError
        j2, _ = juiz(NOTA)
        rodar([caso("A")], checkpoint, agente, j2)

        assert agente.perguntas == []
        assert checkpoint.ler()[1]["A"].juiz_estado == "ok"

    def test_fallback_julga_e_o_checkpoint_diz_quem_julgou_e_quanto_cada_um_gastou(
        self, checkpoint: Checkpoint
    ) -> None:
        primario = ModeloFalso(*fora_do_ar())
        fallback = ModeloFalso(NOTA, nome="fallback-falso")

        rodar([caso("A")], checkpoint, AgenteFalso(OK), juiz_com_fallback(primario, fallback))

        r = checkpoint.ler()[1]["A"]
        assert (r.juiz_estado, r.judge_model_used) == ("ok", "fallback-falso")
        assert r.judge_models_tried == ["juiz-falso", "fallback-falso"]
        assert r.juiz is not None and r.juiz.modelo == "fallback-falso"
        assert r.juiz_tokens is None  # o primário caiu sem gastar token
        assert r.juiz_tokens_fallback == Tokens(entrada=100, saida=20, total=120)

    def test_os_dois_juizes_fora_do_ar_deixam_judge_error_sem_modelo_e_com_os_dois_tentados(
        self, checkpoint: Checkpoint
    ) -> None:
        j = juiz_com_fallback(ModeloFalso(*fora_do_ar()), ModeloFalso(*fora_do_ar(), nome="fallback-falso"))

        rodar([caso("A")], checkpoint, AgenteFalso(OK), j)

        r = checkpoint.ler()[1]["A"]
        assert (r.desfecho, r.juiz_estado, r.judge_model_used) == ("ok", "judge_error", None)
        assert r.judge_models_tried == ["juiz-falso", "fallback-falso"]
        assert r.juiz_erro is not None and "fallback-falso" in r.juiz_erro
        assert r.resposta is not None  # a resposta do agente não se perde

    def test_resume_rejulga_so_o_judge_error_e_nao_toca_nos_casos_ja_julgados(
        self, checkpoint: Checkpoint
    ) -> None:
        j1 = juiz_com_fallback(
            ModeloFalso(NOTA, *fora_do_ar(), nome="juiz-falso"), ModeloFalso(*fora_do_ar(), nome="fb")
        )
        rodar([caso("A"), caso("B")], checkpoint, AgenteFalso(OK, OK), j1)
        antes = checkpoint.ler()[1]
        assert (antes["A"].juiz_estado, antes["B"].juiz_estado) == ("ok", "judge_error")

        agente = AgenteFalso()  # o agente não pode ser chamado
        j2 = juiz_com_fallback(ModeloFalso(*fora_do_ar()), ModeloFalso(NOTA, nome="fb"))
        _, avisos = rodar([caso("A"), caso("B")], checkpoint, agente, j2)

        depois = checkpoint.ler()[1]
        assert agente.perguntas == []
        assert avisos == ["[1/2] A já feito", "[2/2] B só o juiz, de novo"] or any(
            "só o juiz" in a for a in avisos
        )
        assert depois["A"] == antes["A"]  # nota do primário intacta
        assert (depois["B"].juiz_estado, depois["B"].judge_model_used) == ("ok", "fb")

    def test_linha_de_checkpoint_antiga_sem_os_campos_do_fallback_ainda_le(
        self, checkpoint: Checkpoint
    ) -> None:
        j, _ = juiz(NOTA)
        rodar([caso("A")], checkpoint, AgenteFalso(OK), j)
        antigo = [json.loads(linha) for linha in checkpoint.caminho.read_text(encoding="utf-8").splitlines()]
        for linha in antigo:
            for campo in (
                "judge_model_used",
                "judge_models_tried",
                "juiz_tokens_fallback",
                "juiz_fallback_modelo",
            ):
                linha.pop(campo, None)
        checkpoint.caminho.write_text("\n".join(json.dumps(x) for x in antigo) + "\n", encoding="utf-8")

        registro = checkpoint.ler()[1]["A"]

        assert registro.juiz_estado == "ok"
        assert (registro.judge_model_used, registro.judge_models_tried) == (None, [])

    def test_resume_sem_juiz_nao_chama_juiz(self, checkpoint: Checkpoint) -> None:
        j1, _ = juiz("lixo", "lixo")
        rodar([caso("A")], checkpoint, AgenteFalso(OK), j1)

        resultado, _ = rodar([caso("A")], checkpoint, AgenteFalso(), None)

        assert resultado.pulados == 1  # type: ignore[attr-defined]
        assert checkpoint.ler()[1]["A"].juiz_estado == "judge_error"


def test_interrupcao_no_meio_deixa_os_casos_anteriores_no_arquivo(checkpoint: Checkpoint) -> None:
    class Cai:
        def __init__(self) -> None:
            self.n = 0

        def executar(self, pergunta: str) -> SaidaAgente:
            self.n += 1
            if self.n == 2:
                raise KeyboardInterrupt
            return OK

    with pytest.raises(KeyboardInterrupt):
        executar([caso("A"), caso("B"), caso("C")], checkpoint, Cai(), None, lambda _: None)

    assert set(checkpoint.ler()[1]) == {"A"}
