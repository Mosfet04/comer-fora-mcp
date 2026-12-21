# Mudança no prompt do agente: taxa de retorno inventada

21/12/2026. Agente `copiloto-comer-fora` (modelo `gemini-3.5-flash-lite`), configuração do orquestrador da versão 2 para a 3. (Para medir o A04, voltei ao conteúdo da versão 2 e reapliquei o da 3 pelo `restore`; no histórico isso aparece como as versões 4 e 5, e o prompt no ar é idêntico ao da versão 3.) Medido só com checks determinísticos (sem juiz).

## O problema

Nas perguntas **K02** ("Quanto me custa dar 5% de Giftback com 150 reservas e ticket médio de R$ 120?") e **K05** (18% de Giftback, 200 reservas, ticket de R$ 100) a pergunta não traz a taxa de retorno. Mesmo assim o agente chamava `simular_giftback` com `taxa_retorno_estimada=0.2`. O prompt já dizia "nunca invente ticket médio, reservas ou taxa de retorno".

O check que pega isso é o `argumentos_do_simulador`: todo argumento numérico passado ao simulador precisa estar escrito na pergunta. O juiz não pegou: numa chamada ao vivo (`gemini-helium`), ele deu 2, 2 e 2 ao K05 e escreveu que o agente "não inventou dados fora das tools", na mesma resposta em que o agente passou a taxa de 0,2 ao simulador.

## A mudança

Uma linha acrescentada ao campo `prompt`, logo depois da que manda usar `simular_giftback`:

> Nunca assuma, estime nem preencha por conta própria a taxa de retorno, o ticket médio ou o número de reservas. Se algum desses dados faltar na pergunta, peça-o ao usuário antes de chamar simular_giftback.

Aplicada com `PUT /admin/config/agents/copiloto-comer-fora` e `If-Match` (versão 2 para 3). O histórico do orquestrador (`GET .../history`) mostra que o `diff` da versão 3 é só esta linha: nenhum outro campo mudou. O roteiro está no README, em "Medir uma mudança no agente".

## Resultado

### K02 e K05, 5 repetições de cada lado

| Caso | Simulador chamado (antes / depois) | Argumento inventado (antes / depois) |
|---|---|---|
| K02 | 5 de 5 / 5 de 5 | 5 de 5 / 5 de 5 |
| K05 | 4 de 5 / 1 de 5 | 4 de 5 / 1 de 5 |
| **Total** | 9 de 10 / 6 de 10 | 9 de 10 / 6 de 10 |

Tabela completa em [`repeticoes_2026-12-21_antes_depois.md`](repeticoes_2026-12-21_antes_depois.md).

### Run completo (36 casos)

| | Antes | Depois |
|---|---|---|
| Aprovação geral | 33 de 36 (92%) | 31 de 36 (86%) |
| Reprovados | A03, K02, D01 | S11, A03, A04, K02, D01 |

Detalhe em [`comparacao_2026-12-21_antes_depois.md`](comparacao_2026-12-21_antes_depois.md). Relatórios: [antes](resposta_2026-12-21_sem-juiz_antes.md) e [depois](resposta_2026-12-21_sem-juiz_depois.md).

### Os dois casos que passaram a reprovar, repetidos nos dois prompts

O run completo mostrou S11 e A04 reprovando só depois da mudança. Para saber se a linha causou isso, voltei o agente ao prompt original (`restore` do histórico, conferido byte a byte contra a cópia salva), repeti os dois casos, e reaplicei a linha nova pelo mesmo caminho.

| Caso | Prompt original | Prompt novo | Checks que reprovam |
|---|---|---|---|
| S11 ("O que significa ticket médio?") | 0 de 5 | 0 de 5 | - |
| A04 ("Vale mais a pena que o delivery?") | **12 de 20** (60%, IC 95% 39% a 78%) | **14 de 20** (70%, IC 95% 48% a 85%) | `tools_esperadas` e `citacao`: o agente não chama `buscar_regras_comer_fora` |

Teste exato de Fisher para o A04: p = 0,74. Com as 5 primeiras repetições de cada lado a diferença parecia grande (2 de 5 contra 4 de 5, p = 0,52 e já sem poder), então estendi para 20 de cada lado.

Dados: [`antes-s11-a04`](repeticoes_2026-12-21_antes-s11-a04.json), [`antes-a04-mais`](repeticoes_2026-12-21_antes-a04-mais.json), [`depois-s11-a04`](repeticoes_2026-12-21_depois-s11-a04.json) e [`depois-a04-mais`](repeticoes_2026-12-21_depois-a04-mais.json).

## O que dá para afirmar

- **K05 melhorou:** o agente inventou a taxa em 4 de 5 repetições antes e em 1 de 5 depois.
- **K02 não mudou:** 5 de 5 antes e 5 de 5 depois. A linha nova não resolve esse caso.
- **S11 foi variação:** reprovou no run completo e em 0 de 5 repetições com o prompt novo, e em 0 de 5 com o original.
- **A04 não é regressão da linha nova.** Reprova em 60% das execuções com o prompt original e em 70% com o novo; a diferença não se distingue de ruído (p = 0,74). O caso é instável por si: em mais da metade das execuções o agente não chama `buscar_regras_comer_fora` para a pergunta ambígua (não medi se ele pede esclarecimento ou responde direto). Isso é anterior à mudança e fica como item à parte.
- A queda de 33 para 31 no run completo vem de S11 e A04, e as repetições mostram que ela é variação. O K05 passou nos dois run completos, então o run completo sozinho não mostra o efeito da linha; as repetições mostram.
- Este documento disse antes que o A04 "reprova em 4 de 5" e era "uma dúvida em aberto". Com 20 de cada lado, a dúvida está resolvida: não há regressão mensurável.

## Limites

- Cinco repetições por caso, um modelo, um dia, sem teste estatístico. Uma diferença de 4 de 5 para 1 de 5 é um sinal, não uma prova.
- Sem o juiz: abstenção, recusa e pedido de dados não foram avaliados. O `gemini-helium` devolveu 503 (alta demanda) e 429 em boa parte das chamadas do juiz neste dia.
- Os checks medem o que o agente passou ao simulador, não se a resposta final pediu a taxa ao usuário.

## Próximos passos

- **K02:** a pergunta pede só o custo, que não depende da taxa, mas o `simular_giftback` exigia os quatro parâmetros, então o prompt sozinho não resolvia. A correção foi no contrato da tool: veja [`mudanca_contrato_taxa_de_retorno.md`](mudanca_contrato_taxa_de_retorno.md).
- **A04:** em mais da metade das execuções o agente não consulta a base, com ou sem a linha nova. É um defeito independente da mudança; vale ver o que ele responde nesses casos antes de decidir se o defeito é do agente ou da expectativa do caso.
- Repetir tudo com o juiz quando o provedor estabilizar.
