# Respostas curtas no prompt: adotada

25/12/2026. Agente com `gemini-4-hydrogen`, servidor 0.3.1. Configuração v14 (antes), v15 (respostas curtas) e v16 (respostas curtas com todos os custos, no ar).

## O problema

Num teste com uma pessoa leiga, a leitura cansou. "Quais as vantagens de ter esse plano, já que há taxas?" recebeu 310 palavras, com `doc_id` e versão repetidos no meio das frases. O prompt só pedia brevidade em pergunta simples, e pergunta aberta virava um resumo do produto inteiro.

## A mudança

Um bloco no fim do prompt:

```text
Tamanho da resposta (vale para todas, acima das outras orientações de estilo):
- Quem lê está no celular, no meio do trabalho. Escreva como numa conversa: frases curtas, palavras do dia a dia.
- Use até 60 palavras, sem contar a linha de fontes. Em simulação, comparação de versões ou pergunta que pede uma lista completa, até 110.
- Pergunta aberta, como "o que é" ou "quais as vantagens", não pede tudo o que você encontrou. Dê a ideia principal com no máximo 3 pontos de uma linha e pergunte qual a pessoa quer ver melhor.
- O que ficou de fora só entra se perguntarem. Não repita o que já foi dito na conversa.
- Ser curto não dispensa a resposta certa, o custo que muda a decisão nem as fontes.
```

Linhas alteradas (o trecho a partir de "Exceção" entrou na v16):

```text
- Cite o doc_id e a versão de cada regra usada, uma vez só, numa linha no fim: "Fontes: `doc_id` (versão `x.y.z`)". Não ponha doc_id nem versão no meio do texto.
- Diga o custo ou o limite que mais pesa na decisão. Um só, o principal. Exceção: se a pergunta for sobre quanto custa usar o Comer Fora ou o que o restaurante paga, cite todos os tipos de custo, um por linha: taxas, totem, Giftback e benefícios criados pelo restaurante.
```

Também mudaram: as premissas da simulação cabem em uma frase, o fechamento é uma só pergunta curta, e a linha que pedia brevidade só em pergunta simples saiu.

## Resultado

| Medida | v14 | v15 | v16 |
|---|---|---|---|
| Palavras por resposta, mediana, sem a linha de fontes | 103 | 56 | **54** |
| Resposta mais longa | 298 | 101 | 107 |
| Checks em código, 36 casos | 36 | 36 | **36** |
| Checks nas repetições | 44 de 45 | 45 de 45 | **50 de 50** (inclui o A01) |
| Latência p50 / p95 | **8,3 s / 13,3 s** | 11,1 s / 17,7 s | 11,1 s / 18,8 s |
| Custo estimado por pergunta | **US$ 0,0087** | US$ 0,0093 | US$ 0,0091 |

A conversa que cansou foi refeita 3 vezes em cada versão nova. Contando a linha de fontes, a resposta sobre vantagens ficou entre 64 e 80 palavras.

Avaliação às cegas da v15 contra a v14, por um avaliador externo:

| Medida (0 a 2) | v14 | v15 |
|---|---|---|
| Facilidade de leitura | 1,44 | **1,94** |
| Consultivo (24 casos) | 1,92 | 1,88 |
| Correção | 2,00 | 1,97 |
| Fidelidade à fonte | 1,97 | 1,97 |
| Comportamento | 1,97 | 2,00 |
| Três notas 2 | 34 de 36 | 34 de 36 |
| Preferência (6 empates) | 2 | **28** |

## Por que a v16

Na v15, o A01 ("Quanto vou pagar para usar isso?") deixou de dizer que o Giftback e os benefícios são pagos pelo restaurante, por causa da instrução de citar só o custo principal. A v16 abre uma exceção para pergunta sobre custos: o A01 citou os quatro tipos de custo no run e em 5 de 5 repetições.

## Limites

- **A v16 não passou pela avaliação às cegas.** As notas são da v15; na v16 só mudou a exceção dos custos.
- **A resposta demora mais:** a latência p50 subiu 2,8 s, embora o texto seja menor. A causa não foi investigada.
- Na simulação (K02), as premissas ainda saem numa frase densa.
- Um run completo por versão e um só avaliador (um modelo de linguagem de outro provedor), sem calibração contra rótulos humanos. A percepção de cansaço veio de uma só pessoa.
- As notas não são comparáveis às de avaliações anteriores: a rubrica ganhou o critério de leitura.
- Os runs foram feitos em partes paralelas e depois reunidos. O custo não inclui os tokens de raciocínio que o orquestrador não contou.

Dados: [notas por caso](avaliacao_cega_2026-12-25_respostas-curtas.json); [run](resposta_2026-12-25_sem-juiz_hydrogen-curto-custos.md) e [repetições](repeticoes_2026-12-25_hydrogen-curto-custos.json) da v16; [run](resposta_2026-12-25_sem-juiz_hydrogen-curto.md) e [repetições](repeticoes_2026-12-25_hydrogen-curto.json) da v15; [v14](mudanca_prompt_postura_de_vendas.md).
