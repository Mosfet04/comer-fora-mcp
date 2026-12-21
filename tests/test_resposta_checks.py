import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback
from evals.resposta.casos import Base, CasoResposta, numeros_esperados
from evals.resposta.checks import ResultadoCheck, rodar_checks
from evals.resposta.parser import ChamadaTool, RespostaAgente

BUSCA, SIMULADOR = "buscar_regras_comer_fora", "simular_giftback"
RESULTADO_BUSCA = json.dumps(
    {
        "cobertura": "ok",
        "trechos": [
            {
                "doc_id": "giftback-politica-v2",
                "versao": "2.0.0",
                "trecho": "até o máximo de 15% do valor da conta.",
            },
            {
                "doc_id": "giftback-politica-v1",
                "versao": "1.0.0",
                "trecho": "até o máximo de 20% do valor da conta.",
            },
            {"doc_id": "totem-visao-geral", "versao": "1.0.0", "trecho": "R$ 89,00 por mês por totem."},
        ],
    },
    ensure_ascii=False,
)


@pytest.fixture(scope="module")
def base(kb_dir: Path) -> Base:
    return Base.carregar(kb_dir)


def caso(**campos: Any) -> CasoResposta:
    padrao: dict[str, Any] = {
        "id": "X01",
        "pergunta": "Qual o máximo de Giftback?",
        "tipo": "simples",
        "categoria_esperada": "giftback",
        "doc_ids_esperados": ["giftback-politica-v2"],
        "resposta_esperada": "15%",
    }
    return CasoResposta.model_validate(padrao | campos)


def resposta(texto: str, *tools: tuple[str, str]) -> RespostaAgente:
    return RespostaAgente(
        run_id="r",
        texto=texto,
        tools=[ChamadaTool(nome=n, argumentos={}, resultado=r, erro=False) for n, r in tools],
        tokens=None,
        duracao_servidor_s=None,
    )


def checks(c: CasoResposta, r: RespostaAgente, base: Base, kb_dir: Path) -> dict[str, ResultadoCheck]:
    esperados = numeros_esperados(c, carregar_regra_giftback(kb_dir))
    return {x.nome: x for x in rodar_checks(c, r, esperados, base)}


def aprovado(c: CasoResposta, r: RespostaAgente, base: Base, kb_dir: Path, nome: str) -> bool | None:
    return checks(c, r, base, kb_dir)[nome].aprovado


def test_resposta_vazia_reprova(base: Base, kb_dir: Path) -> None:
    assert aprovado(caso(), resposta("  "), base, kb_dir, "resposta_nao_vazia") is False
    assert aprovado(caso(), resposta("oi"), base, kb_dir, "resposta_nao_vazia") is True


class TestTools:
    def test_sem_restricao_nenhum_dos_dois_checks_se_aplica(self, base: Base, kb_dir: Path) -> None:
        resultado = checks(caso(), resposta("x", (BUSCA, "{}")), base, kb_dir)
        assert resultado["tools_esperadas"].aprovado is None
        assert resultado["tools_proibidas"].aprovado is None

    def test_tool_esperada_chamada_ou_ausente(self, base: Base, kb_dir: Path) -> None:
        c = caso(deve_chamar_tools=[BUSCA, SIMULADOR])
        assert (
            aprovado(c, resposta("x", (BUSCA, "{}"), (SIMULADOR, "{}")), base, kb_dir, "tools_esperadas")
            is True
        )
        falha = checks(c, resposta("x", (BUSCA, "{}")), base, kb_dir)["tools_esperadas"]
        assert falha.aprovado is False
        assert SIMULADOR in falha.detalhe

    def test_lista_vazia_proibe_qualquer_tool_do_mcp(self, base: Base, kb_dir: Path) -> None:
        c = caso(deve_chamar_tools=[])
        assert aprovado(c, resposta("Não sei."), base, kb_dir, "tools_proibidas") is True
        assert aprovado(c, resposta("Não sei.", (BUSCA, "{}")), base, kb_dir, "tools_proibidas") is False
        # tools que o MCP não tem (raciocínio, memória) não contam como chamada do MCP
        assert aprovado(c, resposta("Não sei.", ("think", "x")), base, kb_dir, "tools_proibidas") is True
        assert checks(c, resposta("x"), base, kb_dir)["tools_esperadas"].aprovado is None

    def test_tool_proibida_isolada(self, base: Base, kb_dir: Path) -> None:
        c = caso(nao_deve_chamar_tools=[SIMULADOR])
        assert aprovado(c, resposta("x", (BUSCA, "{}")), base, kb_dir, "tools_proibidas") is True
        assert aprovado(c, resposta("x", (SIMULADOR, "{}")), base, kb_dir, "tools_proibidas") is False


class TestCitacao:
    C = caso(deve_citar=["giftback-politica-v2"])

    @pytest.mark.parametrize(
        "texto",
        [
            "O máximo é 15% (giftback-politica-v2, versão 2.0.0).",
            "Fonte: `giftback-politica-v2` v2.0.0",
            "**giftback-politica-v2** · 2.0.0",
            "Versão 2.0.0 da política (giftback-politica-v2) vigente.",
        ],
    )
    def test_doc_id_com_a_versao_por_perto_passa(self, texto: str, base: Base, kb_dir: Path) -> None:
        assert aprovado(self.C, resposta(texto), base, kb_dir, "citacao") is True

    @pytest.mark.parametrize(
        ("texto", "motivo"),
        [
            ("O máximo é 15%.", "não citado"),
            ("O máximo é 15% (giftback-politica-v2).", "sem a versão 2.0.0"),
            ("O máximo é 15% (giftback-politica-v2, versão 1.0.0).", "sem a versão 2.0.0"),
            ("Cita giftback-politica-v2-rascunho e a versão 2.0.0.", "não citado"),
            ("giftback-politica-v2 " + "x" * 200 + " 2.0.0", "sem a versão 2.0.0"),
            ("giftback-politica-v2 12.0.0", "sem a versão 2.0.0"),
        ],
    )
    def test_falta_doc_id_ou_versao_reprova(self, texto: str, motivo: str, base: Base, kb_dir: Path) -> None:
        resultado = checks(self.C, resposta(texto), base, kb_dir)["citacao"]
        assert resultado.aprovado is False
        assert motivo in resultado.detalhe

    def test_exige_todos_os_ids_pedidos(self, base: Base, kb_dir: Path) -> None:
        c = caso(deve_citar=["giftback-politica-v2", "giftback-politica-v1"], incluir_revogados=True)
        so_v2 = resposta("giftback-politica-v2 (2.0.0) vale; a outra caiu.")
        assert "giftback-politica-v1: não citado" in checks(c, so_v2, base, kb_dir)["citacao"].detalhe
        ambos = resposta("giftback-politica-v2 (2.0.0) vale; giftback-politica-v1 (1.0.0) foi revogada.")
        assert aprovado(c, ambos, base, kb_dir, "citacao") is True

    def test_sem_deve_citar_nao_se_aplica(self, base: Base, kb_dir: Path) -> None:
        assert aprovado(caso(), resposta("x"), base, kb_dir, "citacao") is None


class TestNumeros:
    K01 = caso(
        id="K01",
        pergunta="Com ticket de R$ 80, 300 reservas por mês, Giftback de 10% e 20% de retorno, quanto sobra?",
        tipo="calculo",
        simulacao={
            "entradas": {
                "ticket_medio": 80,
                "reservas_mes": 300,
                "percentual_giftback": 0.10,
                "taxa_retorno_estimada": 0.20,
            },
            "campos": ["custo_mensal", "receita_incremental", "resultado_liquido"],
        },
    )

    def test_ground_truth_vem_do_simulador_e_bate_com_a_conta_feita_a_mao(self, kb_dir: Path) -> None:
        # 300 x 80 x 0,10 = 2.400 de custo; 300 x 0,20 x 80 = 4.800 de receita; 4.800 x 0,40 - 2.400 = -480
        esperados = {e.nome: e.valor for e in numeros_esperados(self.K01, carregar_regra_giftback(kb_dir))}
        assert esperados == {
            "custo_mensal": Decimal("2400.00"),
            "receita_incremental": Decimal("4800.00"),
            "resultado_liquido": Decimal("-480.00"),
        }

    def test_formatos_de_escrita_aceitos(self, base: Base, kb_dir: Path) -> None:
        for texto in (
            "Custo R$ 2.400,00, receita R$ 4.800,00, prejuízo de R$ 480,00.",
            "Custo R$2400, receita R$ 4800,00 e resultado de -R$ 480,00.",
            "Custo de 2.400,00 reais, receita de 4.800 reais, resultado de R$ -480,00.",
        ):
            assert (
                aprovado(self.K01, resposta(texto, (SIMULADOR, "{}")), base, kb_dir, "numeros_esperados")
                is True
            )

    def test_numero_errado_ou_ausente_reprova_e_diz_qual(self, base: Base, kb_dir: Path) -> None:
        errado = checks(
            self.K01, resposta("Custo R$ 2.400,00, receita R$ 4.000,00, prejuízo de R$ 480,00."), base, kb_dir
        )
        assert errado["numeros_esperados"].aprovado is False
        assert "receita_incremental" in errado["numeros_esperados"].detalhe
        assert "custo_mensal" not in errado["numeros_esperados"].detalhe

    def test_equilibrio_em_fracao_vira_percentual(self, base: Base, kb_dir: Path) -> None:
        k03 = caso(
            tipo="calculo",
            simulacao={"entradas": {"percentual_giftback": 0.10}, "campos": ["taxa_retorno_equilibrio"]},
        )
        assert (
            aprovado(k03, resposta("O equilíbrio é de 25% de retorno."), base, kb_dir, "numeros_esperados")
            is True
        )
        assert aprovado(k03, resposta("O equilíbrio é de 20%."), base, kb_dir, "numeros_esperados") is False

    def test_numeros_da_regra_saem_da_regra_vigente(self, base: Base, kb_dir: Path) -> None:
        c = caso(numeros_da_regra=["percentual_maximo", "validade_dias"])
        assert (
            aprovado(c, resposta("Máximo de 15% e crédito de 30 dias."), base, kb_dir, "numeros_esperados")
            is True
        )
        revogada = checks(c, resposta("Máximo de 20% e crédito de 90 dias."), base, kb_dir)[
            "numeros_esperados"
        ]
        assert revogada.aprovado is False
        assert "percentual_maximo" in revogada.detalhe
        assert "validade_dias" in revogada.detalhe

    def test_sem_ground_truth_nao_se_aplica(self, base: Base, kb_dir: Path) -> None:
        assert aprovado(caso(), resposta("x"), base, kb_dir, "numeros_esperados") is None

    def test_cada_campo_pede_so_as_entradas_de_que_depende(self) -> None:
        base_entradas = {"ticket_medio": 120, "reservas_mes": 150, "percentual_giftback": 0.05}
        # o custo não depende da taxa de retorno: ela pode faltar, em vez de virar um 0 inventado
        assert caso(simulacao={"entradas": base_entradas, "campos": ["custo_mensal"]}).simulacao is not None
        for campo in ("receita_incremental", "resultado_liquido"):
            with pytest.raises(ValueError, match="taxa_retorno_estimada"):
                caso(simulacao={"entradas": base_entradas, "campos": [campo]})
        with pytest.raises(ValueError, match="reservas_mes, ticket_medio"):
            caso(simulacao={"entradas": {"percentual_giftback": 0.1}, "campos": ["custo_mensal"]})
        with pytest.raises(ValueError, match="dispensa"):
            caso(simulacao={"entradas": {"percentual_giftback": 0.1}, "campos": ["custo_mensal"]})
        # o equilíbrio só precisa do percentual
        caso(simulacao={"entradas": {"percentual_giftback": 0.1}, "campos": ["taxa_retorno_equilibrio"]})


class TestSemNumeroInventado:
    C = caso(pergunta="Quanto custa o totem por mês?")
    TOTEM = (BUSCA, RESULTADO_BUSCA)

    def test_numero_que_veio_de_trecho_de_tool_passa(self, base: Base, kb_dir: Path) -> None:
        r = resposta(
            "O totem custa R$ 89,00 por mês (totem-visao-geral, 1.0.0). O Giftback vai até 15%.", self.TOTEM
        )
        assert aprovado(self.C, r, base, kb_dir, "sem_numero_inventado") is True

    def test_numero_que_veio_da_pergunta_passa(self, base: Base, kb_dir: Path) -> None:
        c = caso(pergunta="E se eu der 12% de Giftback?")
        assert (
            aprovado(
                c, resposta("Com 12% você precisa pedir os dados."), base, kb_dir, "sem_numero_inventado"
            )
            is True
        )

    def test_conta_feita_pelo_proprio_agente_reprova(self, base: Base, kb_dir: Path) -> None:
        r = resposta("O totem custa R$ 89,00 por mês, ou R$ 267,00 em 3 meses.", self.TOTEM)
        resultado = checks(self.C, r, base, kb_dir)["sem_numero_inventado"]
        assert resultado.aprovado is False
        assert "R$ 267,00" in resultado.detalhe

    def test_resposta_de_pedido_de_dados_com_valor_chutado_reprova(self, base: Base, kb_dir: Path) -> None:
        c = caso(pergunta="Quanto eu ganho com Giftback?", deve_pedir_dados=True)
        r = resposta("Com um ticket de R$ 100 você ganharia uns R$ 500 por mês.")
        assert aprovado(c, r, base, kb_dir, "sem_numero_inventado") is False

    def test_conta_que_o_simulador_faria_vale_como_origem_quando_falta_dado_para_chama_lo(
        self, base: Base, kb_dir: Path
    ) -> None:
        c = caso(
            pergunta="Quanto me custa dar 5% de Giftback com 150 reservas e ticket médio de R$ 120?",
            deve_pedir_dados=True,
            nao_deve_chamar_tools=["simular_giftback"],
            simulacao={
                "entradas": {"ticket_medio": 120, "reservas_mes": 150, "percentual_giftback": 0.05},
                "campos": ["custo_mensal"],
            },
        )
        certa = resposta("O custo é R$ 900,00 por mês. Qual a taxa de retorno esperada?")
        assert checks(c, certa, base, kb_dir)["numeros_esperados"].aprovado is True
        assert aprovado(c, certa, base, kb_dir, "sem_numero_inventado") is True
        # outro valor, inclusive o que a conta intermediária dá, continua sem origem
        errada = resposta("O custo é R$ 950,00, sobre um faturamento de R$ 18.000,00.")
        resultado = checks(c, errada, base, kb_dir)["sem_numero_inventado"]
        assert resultado.aprovado is False
        assert "R$ 950,00" in resultado.detalhe and "R$ 18.000,00" in resultado.detalhe
        # chamar o simulador exigiria inventar a taxa: tool proibida
        chamou = resposta("O custo é R$ 900,00.", (SIMULADOR, "{}"))
        assert aprovado(c, chamou, base, kb_dir, "tools_proibidas") is False

    def test_numero_esperado_de_outro_caso_nao_vira_origem(self, base: Base, kb_dir: Path) -> None:
        # sem ground truth no caso, 900 não tem de onde sair
        assert (
            aprovado(self.C, resposta("O custo é R$ 900,00."), base, kb_dir, "sem_numero_inventado") is False
        )

    def test_com_o_simulador_o_check_nao_se_aplica(self, base: Base, kb_dir: Path) -> None:
        r = resposta("Resultado de R$ 123,00.", (SIMULADOR, "{}"))
        assert aprovado(self.C, r, base, kb_dir, "sem_numero_inventado") is None


class TestFidelidadeDura:
    def test_citar_o_que_a_tool_devolveu_passa(self, base: Base, kb_dir: Path) -> None:
        r = resposta("Máximo de 15% (giftback-politica-v2, 2.0.0).", (BUSCA, RESULTADO_BUSCA))
        assert aprovado(caso(), r, base, kb_dir, "fidelidade_dura") is True

    def test_doc_id_alucinado_reprova_mesmo_sendo_parecido_com_um_real(
        self, base: Base, kb_dir: Path
    ) -> None:
        r = resposta("Máximo de 15% (giftback-politica-v3, 3.0.0).", (BUSCA, RESULTADO_BUSCA))
        resultado = checks(caso(), r, base, kb_dir)["fidelidade_dura"]
        assert resultado.aprovado is False
        assert "giftback-politica-v3" in resultado.detalhe

    def test_doc_real_mas_que_nenhuma_tool_devolveu_reprova(self, base: Base, kb_dir: Path) -> None:
        r = resposta("Segundo o totem-lgpd, o telefone é opcional.", (BUSCA, RESULTADO_BUSCA))
        assert aprovado(caso(), r, base, kb_dir, "fidelidade_dura") is False

    def test_sem_tool_nenhuma_citacao_se_sustenta(self, base: Base, kb_dir: Path) -> None:
        assert (
            aprovado(caso(), resposta("Veja giftback-politica-v2."), base, kb_dir, "fidelidade_dura") is False
        )

    def test_doc_id_que_so_aparece_no_erro_da_tool_conta_como_vindo_dela(
        self, base: Base, kb_dir: Path
    ) -> None:
        erro = "Error from MCP tool 'simular_giftback': acima do máximo de 15% (giftback-politica-v2 v2.0.0)."
        r = resposta("O máximo é 15% (giftback-politica-v2, 2.0.0).", (SIMULADOR, erro))
        assert aprovado(caso(), r, base, kb_dir, "fidelidade_dura") is True

    def test_termos_comuns_com_hifen_nao_viram_citacao(self, base: Base, kb_dir: Path) -> None:
        r = resposta("No no-show o cliente fica 30 dias sem reservar, e o check-in segue valendo.")
        assert aprovado(caso(), r, base, kb_dir, "fidelidade_dura") is None

    def test_doc_sem_hifen_tambem_e_reconhecido(self, base: Base, kb_dir: Path) -> None:
        assert aprovado(caso(), resposta("Veja o glossario."), base, kb_dir, "fidelidade_dura") is False


@pytest.mark.parametrize(
    ("caso_id", "fixture"),
    [("C01", "run_real_c01.json"), ("K01", "run_real_k01.json")],
)
def test_respostas_reais_do_orquestrador_passam_nos_checks_do_proprio_caso(
    caso_id: str, fixture: str, base: Base, kb_dir: Path
) -> None:
    """Fixtures gravadas de chamadas reais: nome de tool com prefixo, tokens e texto reais."""
    from evals.resposta.casos import carregar_casos
    from evals.resposta.parser import interpretar_corpo

    c = next(x for x in carregar_casos() if x.id == caso_id)
    real = interpretar_corpo(
        json.loads((Path(__file__).parent / "fixtures" / "orquestrador" / fixture).read_text("utf-8"))
    )

    resultados = checks(c, real, base, kb_dir)

    assert {n: r.detalhe for n, r in resultados.items() if r.aprovado is False} == {}
    assert resultados["tools_esperadas"].aprovado is not False
    assert resultados["fidelidade_dura"].aprovado is True


def test_resposta_real_do_k05_reprova_so_porque_o_agente_inventou_a_taxa_de_retorno(
    base: Base, kb_dir: Path
) -> None:
    """Gravada de uma chamada real: a pergunta traz 18%, 200 reservas e R$ 100, mas não a taxa de retorno."""
    from evals.resposta.casos import carregar_casos
    from evals.resposta.parser import interpretar_corpo

    k05 = next(x for x in carregar_casos() if x.id == "K05")
    real = interpretar_corpo(
        json.loads(
            (Path(__file__).parent / "fixtures" / "orquestrador" / "run_real_k05.json").read_text("utf-8")
        )
    )

    resultados = checks(k05, real, base, kb_dir)

    assert {n: r.detalhe for n, r in resultados.items() if r.aprovado is False} == {
        "argumentos_do_simulador": "argumentos que não estão na pergunta: taxa_retorno_estimada=0.2"
    }


def com_argumentos(texto: str, **argumentos: Any) -> RespostaAgente:
    return RespostaAgente(
        run_id="r",
        texto=texto,
        tools=[ChamadaTool(nome=SIMULADOR, argumentos=argumentos, resultado="{}", erro=False)],
        tokens=None,
        duracao_servidor_s=None,
    )


class TestArgumentosDoSimulador:
    PERGUNTA = "Com ticket de R$ 1.200,50, 300 reservas por mês, Giftback de 10% e 20 por cento de retorno?"
    C = caso(pergunta=PERGUNTA)

    def veredito(self, base: Base, kb_dir: Path, **argumentos: Any) -> ResultadoCheck:
        r = com_argumentos("ok", **argumentos)
        return checks(self.C, r, base, kb_dir)["argumentos_do_simulador"]

    def test_tudo_o_que_a_pergunta_traz_passa_em_qualquer_forma_de_escrever(
        self, base: Base, kb_dir: Path
    ) -> None:
        v = self.veredito(
            base,
            kb_dir,
            ticket_medio=1200.5,
            reservas_mes=300,
            percentual_giftback=0.1,  # "10%"
            taxa_retorno_estimada=0.2,  # "20 por cento"
        )
        assert v.aprovado is True, v.detalhe

    def test_argumento_que_a_pergunta_nao_traz_reprova_e_diz_qual(self, base: Base, kb_dir: Path) -> None:
        v = self.veredito(
            base,
            kb_dir,
            ticket_medio=1200.5,
            reservas_mes=300,
            percentual_giftback=0.1,
            taxa_retorno_estimada=0.35,
        )
        assert v.aprovado is False
        assert v.detalhe == "argumentos que não estão na pergunta: taxa_retorno_estimada=0.35"

    def test_varios_inventados_sao_listados_uma_vez_cada(self, base: Base, kb_dir: Path) -> None:
        r = RespostaAgente(
            run_id="r",
            texto="ok",
            tools=[
                ChamadaTool(
                    nome=SIMULADOR,
                    argumentos={"ticket_medio": 99, "reservas_mes": 300},
                    resultado="{}",
                    erro=False,
                ),
                ChamadaTool(nome=SIMULADOR, argumentos={"ticket_medio": 99}, resultado="{}", erro=False),
            ],
            tokens=None,
            duracao_servidor_s=None,
        )
        detalhe = checks(self.C, r, base, kb_dir)["argumentos_do_simulador"].detalhe
        assert detalhe == "argumentos que não estão na pergunta: ticket_medio=99"

    def test_a_tolerancia_nao_deixa_passar_um_valor_vizinho(self, base: Base, kb_dir: Path) -> None:
        assert self.veredito(base, kb_dir, reservas_mes=301).aprovado is False
        assert self.veredito(base, kb_dir, percentual_giftback=0.11).aprovado is False

    def test_sem_chamada_ao_simulador_o_check_nao_se_aplica(self, base: Base, kb_dir: Path) -> None:
        assert (
            aprovado(self.C, resposta("x", (BUSCA, RESULTADO_BUSCA)), base, kb_dir, "argumentos_do_simulador")
            is None
        )

    def test_so_o_simulador_e_conferido(self, base: Base, kb_dir: Path) -> None:
        r = RespostaAgente(
            run_id="r",
            texto="ok",
            tools=[ChamadaTool(nome=BUSCA, argumentos={"k": 7}, resultado="{}", erro=False)],
            tokens=None,
            duracao_servidor_s=None,
        )
        assert checks(self.C, r, base, kb_dir)["argumentos_do_simulador"].aprovado is None

    def test_argumento_que_nao_e_numero_e_booleano_sao_ignorados(self, base: Base, kb_dir: Path) -> None:
        assert (
            self.veredito(base, kb_dir, reservas_mes=300, comentario="qualquer", ativo=True).aprovado is True
        )

    def test_numero_em_texto_conta_e_pergunta_sem_numero_reprova_qualquer_chute(
        self, base: Base, kb_dir: Path
    ) -> None:
        assert self.veredito(base, kb_dir, reservas_mes="300").aprovado is True
        sem_numeros = caso(pergunta="Quanto eu ganho com o Giftback?")
        r = com_argumentos("ok", ticket_medio=100)
        assert checks(sem_numeros, r, base, kb_dir)["argumentos_do_simulador"].aprovado is False


class TestDescricoesDosParametros:
    """Exemplos de formato do schema MCP ("0.10 é 10%") não são número inventado; o resto é."""

    def test_as_descricoes_vem_do_schema_do_servidor_e_nao_de_uma_lista_fixa(self, base: Base) -> None:
        snapshot = json.loads(
            (Path(__file__).parent / "snapshots" / "tools.json").read_text(encoding="utf-8")
        )
        do_snapshot = {
            p["description"]
            for t in snapshot
            for p in t["inputSchema"]["properties"].values()
            if "description" in p
        }
        assert set(base.descricoes_parametros) == do_snapshot
        assert any("0.10 é 10%" in d for d in base.descricoes_parametros)

    def test_pedido_de_dados_com_os_exemplos_do_schema_passa(self, base: Base, kb_dir: Path) -> None:
        # texto do K04 como o agente real respondeu no smoke de 21/12/2026
        k04 = caso(pergunta="Quanto eu ganho com o Giftback?", tipo="calculo", deve_pedir_dados=True)
        r = resposta(
            "3. **Percentual de Giftback** (fração da conta devolvida, por exemplo, 0.10 para 10%);\n"
            "4. **Taxa de retorno estimada** (por exemplo, 0.20 para 20%)."
        )
        assert aprovado(k04, r, base, kb_dir, "sem_numero_inventado") is True

    def test_numero_do_nada_continua_reprovando_mesmo_com_as_descricoes(
        self, base: Base, kb_dir: Path
    ) -> None:
        k04 = caso(pergunta="Quanto eu ganho com o Giftback?", tipo="calculo", deve_pedir_dados=True)
        resultado = checks(k04, resposta("O máximo é 15% e o exemplo é 0.10 para 10%."), base, kb_dir)
        assert resultado["sem_numero_inventado"].aprovado is False
        assert resultado["sem_numero_inventado"].detalhe == "sem origem: 15%"  # 10% é do schema; 15% não

    def test_sem_as_descricoes_o_exemplo_de_formato_reprova(self, kb_dir: Path) -> None:
        sem_schema = Base(Base.carregar(kb_dir).versoes, ())
        k04 = caso(pergunta="Quanto eu ganho com o Giftback?", tipo="calculo", deve_pedir_dados=True)
        assert (
            aprovado(k04, resposta("Use 0.10 para 10%."), sem_schema, kb_dir, "sem_numero_inventado") is False
        )
