| Système | Exactitude | P (liens) | R (liens) | F1 (liens) | IC 95 % F1 | F1 NIL | Q→Q juste | Q→autre Q | Q→NIL | NIL→Q |
|---|---|---|---|---|---|---|---|---|---|---|
| Toujours NIL | 0.892 | 0.000 | 0.000 | 0.000 | [0.00 ; 0.00] | 0.943 | 0 | 0 | 12 | 0 |
| BELA top-1 (sans LLM) | 0.072 | 0.072 | 0.667 | 0.130 | [0.05 ; 0.22] | 0.000 | 8 | 4 | 0 | 99 |
| Ministral-8B (local) | 0.261 | 0.091 | 0.667 | 0.160 | [0.07 ; 0.26] | 0.344 | 8 | 2 | 2 | 78 |
| gpt-oss-120b (API Together) | 0.640 | 0.191 | 0.750 | 0.305 | [0.15 ; 0.45] | 0.761 | 9 | 1 | 2 | 37 |
| DeepSeek-V4-Pro (API DeepSeek) | 0.766 | 0.273 | 0.750 | 0.400 | [0.20 ; 0.57] | 0.859 | 9 | 1 | 2 | 23 |

Rappel des candidats BELA sur les 12 mentions liées à Wikidata : R@1 = 8/12, R@5 = 10/12, R@10 = 10/12, R@20 = 10/12, R@50 = 10/12
