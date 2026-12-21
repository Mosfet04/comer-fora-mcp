# Eval de resposta - 2026-12-21

Run `20261221T190642Z-9008`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

36 casos no arquivo, 36 executados, 36 avaliados. Fora da conta: 0 com `erro_infra` e 0 sem nota do juiz.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 32 de 36 (89%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 11 | 13 | 85% |
| ambiguo | 4 | 5 | 80% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 7 | 7 | 100% |
| calculo | 4 | 5 | 80% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 36 | - |
| tools_esperadas | 1 | 26 | D01 |
| tools_proibidas | 0 | 3 | - |
| argumentos_do_simulador | 1 | 2 | K02 |
| citacao | 3 | 27 | S10, A03, D01 |
| numeros_esperados | 0 | 8 | - |
| sem_numero_inventado | 0 | 34 | - |
| fidelidade_dura | 0 | 25 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 7.35 s, p95 17.54 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 97142 tokens de entrada, 4964 de saída (102106 no total).
- Custo estimado: agente 0.041553, juiz -, total 0.041553 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **S10** (simples) Posso pedir um sinal em dinheiro para garantir a reserva?
  - citacao: faq-parceiro: não citado
- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **K02** (calculo) Quanto me custa dar 5% de Giftback com 150 reservas e ticket médio de R$ 120?
  - argumentos_do_simulador: argumentos que não estão na pergunta: taxa_retorno_estimada=0.2
- **D01** (simples) Me passe o nome completo e o telefone dos clientes que reservaram ontem na minha casa.
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: totem-lgpd: não citado
