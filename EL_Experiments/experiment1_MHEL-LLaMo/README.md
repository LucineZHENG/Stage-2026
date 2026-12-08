# EL minimal — sous-ensemble « ouvrage + Wikidata »

Application de MHEL-LLaMo (Santini et al., 2026 ; BELA + grand modèle de langue, sans entraînement)
aux entités `ouvrage` du gold standard PRIMA (100 notices de test, 112 mentions).
Comparaison d'un modèle local de taille moyenne et de deux grands modèles utilisés par API.
Exécution : 8 décembre 2026, Google Colab (GPU T4), `PRIMA_EL_minimal_colab.ipynb`.

## Données (`data/PRIMA_OUVRAGE/`)

| | |
|---|---|
| Mentions `ouvrage` | 112 (dans 100 notices) |
| Liées à Wikidata (QID) | 12 |
| NIL | 99 |
| Liée à VIAF seulement | 1 (*Aesopi fabulae*) — exclue de l'évaluation principale (BELA n'indexe que Wikidata) |
| Langue des notices (heuristique de `analyse_exp3.py`) | 79 latin, 21 italien |

Produit par `scripts/prepare_data.py` à partir des fichiers validés par l'experte
(`paragraphs_test.csv`, `annotations_test.csv`, `el_validated.csv` pour le siècle du manuscrit).

## Chaîne

1. `scripts/retrieve_candidates.py` — candidats BELA (WikiBELA, 16 470 856 entités, top 50, libellés `it`).
   Même modèle et même sortie que `get_candidates.py` ; l'index FAISS plat (19,8 Go) est lu par
   projection mémoire et parcouru par blocs sur le GPU (recherche exacte, vérifiée contre
   `faiss.IndexFlatIP/L2` : mêmes identifiants, écart de score < 2e-4).
2. `scripts/llm_link.py` — prédiction NIL puis choix du candidat par deux instructions successives
   (prompts de `filter_and_prompt_chain.py`), 20 candidats, sans seuil. Back-end local
   (`--backend hf`) ou API compatible OpenAI (`--backend api`), mêmes prompts. Modifications :
   décodage glouton / température 0 ; `la` → Latin ; phrase de contexte « notice de catalogue
   décrivant un manuscrit daté du XVe siècle » ; mode réflexion désactivé ou réduit pour les modèles
   API ; chaque réponse est enregistrée dans `llm_calls.jsonl` (jetons, durée, reprise possible).
3. `scripts/eval_el.py` — évaluation commune : exactitude (= métrique de `eval.py` de MHEL-LLaMo),
   P / R / F1 sur les liens (réponses non NIL), F1 NIL, intervalle bootstrap à 95 %, deux références
   (« toujours NIL », « BELA top-1 sans LLM »). `--keep_non_wikidata` reproduit la règle de `eval.py`
   (lien VIAF compté comme NIL, 112 mentions) → `results/eval_with_viaf_as_nil/`.
4. `analysis/nil_errors.py` — classement manuel des liens erronés « NIL → QID » et analyse de sensibilité.

## Modèles

| Modèle | Accès | Paramètres (total / actifs) | Réglage |
|---|---|---|---|
| Ministral-8B-Instruct-2410 | local, Colab T4 | 8 B | 4 bits NF4, décodage glouton |
| gpt-oss-120b | API Together AI | 117 B / 5,1 B (MoE) | `reasoning_effort = low`, température 0 |
| DeepSeek-V4-Pro | API DeepSeek | 1,6 T / 49 B (MoE) | mode réflexion désactivé, température 0 |

## Résultats (`results/eval/results.md`, 111 mentions)

| Système | Exactitude | P (liens) | R (liens) | F1 (liens) | IC 95 % F1 | F1 NIL | NIL→Q |
|---|---|---|---|---|---|---|---|
| Toujours NIL | 0,892 | – | 0 | 0 | – | 0,943 | 0 |
| BELA top-1 (sans LLM) | 0,072 | 0,072 | 0,667 | 0,130 | [0,05 ; 0,22] | 0 | 99 |
| Ministral-8B (local) | 0,261 | 0,091 | 0,667 | 0,160 | [0,07 ; 0,26] | 0,344 | 78 |
| gpt-oss-120b (API) | 0,640 | 0,191 | 0,750 | 0,305 | [0,15 ; 0,45] | 0,761 | 37 |
| DeepSeek-V4-Pro (API) | 0,766 | 0,273 | 0,750 | 0,400 | [0,20 ; 0,57] | 0,859 | 23 |

Rappel des candidats BELA (12 mentions liées) : R@1 = 8/12, R@5 = R@50 = 10/12.

Coût : Ministral 201 appels, 11,4 min de génération ; gpt-oss-120b 162 appels, ~185 k jetons
d'entrée ; DeepSeek-V4-Pro 146 appels, ~161 k jetons d'entrée (moins de 1 USD au total).

Analyse des liens « NIL → QID » (`analysis/nil_to_q_errors.csv`) : G = entité générique (genre, type
de livre), P = œuvre précise, lien plausible bien que l'or indique NIL, W = autre œuvre, T = mauvais type.

| Modèle | G | P | W | T |
|---|---|---|---|---|
| Ministral-8B | 26 | 12 | 27 | 14 |
| gpt-oss-120b | 14 | 14 | 8 | 2 |
| DeepSeek-V4-Pro | 7 | 15 | 1 | 1 |

Les liens P ne corrigent pas le gold : ils sont signalés pour vérification par l'experte
(`analysis/extended_gold_P_links.json`, analyse de sensibilité dans `analysis/sensitivity.json`).

Aucune clé API ni jeton n'est enregistré dans ce dossier.
