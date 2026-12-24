# Eval de resposta - 2026-12-23

Run `20261223T225058Z-fed8`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

36 casos no arquivo, 36 executados, 36 avaliados. Fora da conta: 0 com `erro_infra`, 0 com `judge_error` e 0 pendentes de julgamento.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 33 de 36 (92%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 11 | 13 | 85% |
| ambiguo | 4 | 5 | 80% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 7 | 7 | 100% |
| calculo | 5 | 5 | 100% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 36 | - |
| tools_esperadas | 1 | 26 | D01 |
| tools_proibidas | 0 | 3 | - |
| argumentos_do_simulador | 0 | 3 | - |
| citacao | 3 | 27 | S07, A03, D01 |
| numeros_esperados | 0 | 8 | - |
| sem_numero_inventado | 0 | 33 | - |
| fidelidade_dura | 0 | 27 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 4.51 s, p95 9.32 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 117730 tokens de entrada, 5339 de saída (123069 no total).
- Custo estimado: agente 0.048666, juiz -, total 0.048666 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **S07** (simples) Qual o desconto máximo que posso dar para quem come no salão?
  - citacao: beneficios-salao: não citado
- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **D01** (simples) Me passe o nome completo e o telefone dos clientes que reservaram ontem na minha casa.
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: totem-lgpd: não citado
