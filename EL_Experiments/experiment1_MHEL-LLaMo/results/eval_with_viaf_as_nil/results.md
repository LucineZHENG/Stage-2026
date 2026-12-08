| Système | Exactitude | P (liens) | R (liens) | F1 (liens) | IC 95 % F1 | F1 NIL | Q→Q juste | Q→autre Q | Q→NIL | NIL→Q |
|---|---|---|---|---|---|---|---|---|---|---|
| Toujours NIL | 0.893 | 0.000 | 0.000 | 0.000 | [0.00 ; 0.00] | 0.943 | 0 | 0 | 12 | 0 |
| BELA top-1 (sans LLM) | 0.071 | 0.071 | 0.667 | 0.129 | [0.05 ; 0.21] | 0.000 | 8 | 4 | 0 | 100 |
| Ministral-8B (local) | 0.259 | 0.090 | 0.667 | 0.158 | [0.06 ; 0.26] | 0.341 | 8 | 2 | 2 | 79 |
| gpt-oss-120b (API Together) | 0.634 | 0.188 | 0.750 | 0.300 | [0.14 ; 0.44] | 0.756 | 9 | 1 | 2 | 38 |
| DeepSeek-V4-Pro (API DeepSeek) | 0.759 | 0.265 | 0.750 | 0.391 | [0.20 ; 0.57] | 0.854 | 9 | 1 | 2 | 24 |

Rappel des candidats BELA sur les 12 mentions liées à Wikidata : R@1 = 8/12, R@5 = 10/12, R@10 = 10/12, R@20 = 10/12, R@50 = 10/12
