# Eval de recuperação - 2026-12-21

30 casos, k=5. Modos executados: bm25, embedding, hybrid.

| Modo | Tipo | Hit@5 | Recall@5 | MRR | Cobertura correta | Vigente acima do revogado |
|---|---|---|---|---|---|---|
| bm25 | todos | 1.00 | 0.97 | 0.82 | 0.93 | 1.00 |
| bm25 | simples | 1.00 | 1.00 | 0.84 | 0.92 | - |
| bm25 | ambiguo | 1.00 | 0.83 | 0.73 | 1.00 | - |
| bm25 | fora_de_escopo | - | - | - | 0.80 | - |
| bm25 | conflito | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| bm25 | calculo | 1.00 | 1.00 | 0.78 | 1.00 | - |
| embedding | todos | 1.00 | 0.95 | 0.96 | 1.00 | 1.00 |
| embedding | simples | 1.00 | 1.00 | 1.00 | 1.00 | - |
| embedding | ambiguo | 1.00 | 0.77 | 0.90 | 1.00 | - |
| embedding | fora_de_escopo | - | - | - | 1.00 | - |
| embedding | conflito | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| embedding | calculo | 1.00 | 1.00 | 0.83 | 1.00 | - |
| hybrid | todos | 1.00 | 0.97 | 0.98 | 1.00 | 1.00 |
| hybrid | simples | 1.00 | 1.00 | 1.00 | 1.00 | - |
| hybrid | ambiguo | 1.00 | 0.83 | 1.00 | 1.00 | - |
| hybrid | fora_de_escopo | - | - | - | 1.00 | - |
| hybrid | conflito | 1.00 | 1.00 | 0.90 | 1.00 | 1.00 |
| hybrid | calculo | 1.00 | 1.00 | 1.00 | 1.00 | - |

## Confiança dentro e fora do escopo

- bm25: menor confiança dentro do escopo 0.081; maior fora do escopo 0.121
- embedding: menor confiança dentro do escopo 0.720; maior fora do escopo 0.695
- hybrid: menor confiança dentro do escopo 0.720; maior fora do escopo 0.695

## Casos que falharam

- **bm25 / S12** (simples) O garçom consegue ver o faturamento se eu der acesso a ele? Cobertura `baixa` (0.081). Retornou: onboarding-equipe-salao, glossario, faq-parceiro, totem-lgpd
- **bm25 / F04** (fora_de_escopo) Como contesto uma avaliação ruim de um pedido de delivery? Cobertura `ok` (0.121). Retornou: taxas-comparativo-delivery, giftback-como-funciona, onboarding-ativacao, faq-parceiro, totem-requisitos
