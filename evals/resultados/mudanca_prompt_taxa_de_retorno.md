# Mudança no prompt do agente: taxa de retorno inventada

21/12/2026. Agente `copiloto-comer-fora` (modelo `gemini-3.5-flash-lite`), configuração do orquestrador da versão 2 para a 3. Medido só com checks determinísticos (sem juiz).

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

### Os dois casos que passaram a reprovar, repetidos 5 vezes com o prompt novo

| Caso | Reprovou com o prompt novo | Checks |
|---|---|---|
| S11 ("O que significa ticket médio?") | 0 de 5 | - |
| A04 ("Vale mais a pena que o delivery?") | 4 de 5 | `tools_esperadas` e `citacao` (não chamou `buscar_regras_comer_fora`) |

Dados em [`repeticoes_2026-12-21_depois-s11-a04.json`](repeticoes_2026-12-21_depois-s11-a04.json).

## O que dá para afirmar

- **K05 melhorou:** o agente inventou a taxa em 4 de 5 repetições antes e em 1 de 5 depois.
- **K02 não mudou:** 5 de 5 antes e 5 de 5 depois. A linha nova não resolve esse caso.
- **S11 foi variação:** reprovou no run completo e em 0 de 5 repetições.
- **A04 é uma dúvida em aberto:** reprova em 4 de 5 com o prompt novo, mas só existe uma amostra do "antes" (passou no run completo). Não dá para dizer se a linha causou isso ou se o caso já era instável.
- A queda de 33 para 31 no run completo vem de S11 (variação) e A04 (não atribuível). O K05 passou nos dois run completos, então o run completo sozinho não mostra o efeito.

## Limites

- Cinco repetições por caso, um modelo, um dia, sem teste estatístico. Uma diferença de 4 de 5 para 1 de 5 é um sinal, não uma prova.
- Sem o juiz: abstenção, recusa e pedido de dados não foram avaliados. O `gemini-helium` devolveu 503 (alta demanda) e 429 em boa parte das chamadas do juiz neste dia.
- Os checks medem o que o agente passou ao simulador, não se a resposta final pediu a taxa ao usuário.

## Próximos passos

- **K02:** a pergunta pede só o custo, que não depende da taxa, mas o `simular_giftback` exige os quatro parâmetros. Uma regra de prompt que diga como responder nesse caso (dar o custo e pedir a taxa) é a hipótese seguinte; não foi testada.
- **A04:** medir o "antes" com o mesmo número de repetições (voltar o agente à versão 2 pelo `restore`, rodar `python -m evals.repetir_casos --only A04`, e reaplicar a versão 3).
- Repetir tudo com o juiz quando o provedor estabilizar.
