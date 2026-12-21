"""Checkpoint retomável: um arquivo JSONL por run, com uma linha por caso concluído.

``evals/resultados/runs/<run_id>.jsonl`` é só de acréscimo: a última linha de cada caso vale. Guarda a
resposta já filtrada pela lista de permissão (``RespostaAgente``), nunca o corpo cru do orquestrador, e
nunca texto de erro de terceiros. Os checks determinísticos não ficam aqui: o relatório os recalcula, e
mudar um check não custa um run.
"""

import hashlib
import json
import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evals.resposta.agente import ErroInfra
from evals.resposta.juiz import ResultadoJuiz
from evals.resposta.parser import RespostaAgente, Tokens

PASTA_RUNS = Path(__file__).parents[1] / "resultados" / "runs"
_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")

EstadoJuiz = Literal["nao_executado", "ok", "judge_error"]


class Cabecalho(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tipo: Literal["cabecalho"] = "cabecalho"
    run_id: str
    iniciado_em: str
    retomado: bool
    juiz_modelo: str | None
    eval_rpm: float
    casos: int
    juiz_fallback_modelo: str | None = None


class RegistroCaso(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tipo: Literal["caso"] = "caso"
    caso_id: str
    pergunta_hash: str
    desfecho: Literal["ok", "erro_infra"]
    tentativas: int
    latencia_s: float | None = None
    resposta: RespostaAgente | None = None
    erro_infra: ErroInfra | None = None
    juiz_estado: EstadoJuiz = "nao_executado"
    juiz: ResultadoJuiz | None = None
    juiz_erro: str | None = None
    juiz_tokens: Tokens | None = None  # gasto no modelo primário, inclusive de tentativas sem nota válida
    juiz_tokens_fallback: Tokens | None = None  # gasto no fallback, separado: o preço é de outro modelo
    # Qual modelo deu a nota (o pedido: JUDGE_MODEL ou JUDGE_FALLBACK_MODEL). Nulo sem nota.
    judge_model_used: str | None = None
    # Todos os modelos chamados neste caso, em ordem. Mais de um: o fallback entrou, tenha dado nota ou não.
    judge_models_tried: list[str] = Field(default_factory=list)
    registrado_em: str


def hash_pergunta(pergunta: str) -> str:
    return hashlib.sha256(pergunta.encode()).hexdigest()[:12]


def agora() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def novo_run_id() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(2)}"


def validar_run_id(run_id: str) -> str:
    """Barra ``../`` e afins: o run_id vira nome de arquivo."""
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError("run_id deve ter só letras, números, ponto, hífen e sublinhado")
    return run_id


class Checkpoint:
    def __init__(self, run_id: str, pasta: Path = PASTA_RUNS) -> None:
        self.run_id = validar_run_id(run_id)
        self.caminho = pasta / f"{run_id}.jsonl"

    def existe(self) -> bool:
        return self.caminho.is_file()

    def anexar(self, linha: Cabecalho | RegistroCaso) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self.caminho.open("a", encoding="utf-8") as arquivo:
            arquivo.write(linha.model_dump_json() + "\n")
            arquivo.flush()
            os.fsync(arquivo.fileno())  # Ctrl-C ou queda de energia não podem perder o caso concluído

    def ler(self) -> tuple[list[Cabecalho], dict[str, RegistroCaso]]:
        """Cabeçalhos (um por início ou retomada) e o último registro de cada caso."""
        cabecalhos: list[Cabecalho] = []
        casos: dict[str, RegistroCaso] = {}
        if not self.existe():
            return cabecalhos, casos
        for linha in self.caminho.read_text(encoding="utf-8").splitlines():
            if not linha.strip():
                continue
            try:
                bruto = json.loads(linha)
                if bruto.get("tipo") == "cabecalho":
                    cabecalhos.append(Cabecalho.model_validate(bruto))
                else:
                    registro = RegistroCaso.model_validate(bruto)
                    casos[registro.caso_id] = registro
            except (ValueError, ValidationError):
                continue  # linha truncada por uma queda no meio da escrita: o caso volta a rodar
        return cabecalhos, casos


def ultimo_run_id(pasta: Path = PASTA_RUNS) -> str | None:
    arquivos = sorted(pasta.glob("*.jsonl"), key=lambda p: p.stat().st_mtime) if pasta.is_dir() else []
    return arquivos[-1].stem if arquivos else None
