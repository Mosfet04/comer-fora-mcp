# Repetições: com que frequência o agente inventa a taxa de retorno

O agente não é determinístico, então cada caso roda várias vezes de cada lado. "Argumento inventado" é `argumentos_do_simulador` reprovado: o agente chamou `simular_giftback` com um número que não está na pergunta (aqui, a taxa de retorno). `erro_infra` fica fora das contas.

| Caso | Simulador chamado (contrato-antes / contrato-depois) | Argumento inventado (contrato-antes / contrato-depois) | Reprovou (contrato-antes / contrato-depois) |
|---|---|---|---|
| K02 | 5 de 5 / 5 de 5 | 5 de 5 / 0 de 5 | 5 de 5 / 0 de 5 |
| K05 | 1 de 5 / 5 de 5 | 1 de 5 / 0 de 5 | 1 de 5 / 0 de 5 |
| **Total** | 6 de 10 / 10 de 10 | 6 de 10 / 0 de 10 | 6 de 10 / 0 de 10 |

Checks reprovados (contrato-antes): `argumentos_do_simulador` 6.
