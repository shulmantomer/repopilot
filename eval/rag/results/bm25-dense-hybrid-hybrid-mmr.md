# Retrieval eval at `d340feab54`

Index: 427 code, 811 commit, 60 config, 223 doc, 238 test

Dense model: BAAI/bge-small-en-v1.5, query instruction "Represent this sentence for searching relevant passages: "

| Mode | recall@5 | MRR@10 | code r@5 | tests r@5 | docs r@5 | history r@5 | conventions r@5 |
|---|---|---|---|---|---|---|---|
| bm25 | 0.80 | 0.555 | 0.80 | 0.75 | 0.80 | 0.75 | 1.00 |
| dense | 0.80 | 0.639 | 0.70 | 1.00 | 0.80 | 1.00 | 0.50 |
| hybrid | 0.84 | 0.623 | 0.80 | 1.00 | 0.80 | 0.75 | 1.00 |
| hybrid-mmr | 0.84 | 0.587 | 0.80 | 1.00 | 0.80 | 0.75 | 1.00 |

## Per question (rank of the first hit, or -)

| Question | Category | bm25 | dense | hybrid | hybrid-mmr |
|---|---|---|---|---|---|
| g01 | code | 3 | 1 | 2 | 3 |
| g02 | code | 3 | 3 | 2 | 2 |
| g03 | code | 4 | 7 | 3 | 4 |
| g04 | code | 6 | 1 | 1 | 1 |
| g05 | code | 1 | 1 | 1 | 1 |
| g06 | code | - | - | - | - |
| g07 | code | 1 | 1 | 1 | 1 |
| g08 | code | 2 | 2 | 2 | 3 |
| g09 | code | 1 | - | - | - |
| g10 | code | 1 | 1 | 1 | 1 |
| g11 | tests | 6 | 2 | 2 | 3 |
| g12 | tests | 2 | 1 | 1 | 1 |
| g13 | tests | 4 | 1 | 2 | 3 |
| g14 | tests | 3 | 2 | 1 | 1 |
| g15 | docs | 1 | 1 | 1 | 1 |
| g16 | docs | 3 | 1 | 2 | 3 |
| g17 | docs | 1 | 3 | 2 | 2 |
| g18 | docs | 1 | 1 | 1 | 1 |
| g19 | docs | - | - | - | - |
| g20 | history | 1 | 1 | 1 | 1 |
| g21 | history | - | 1 | - | - |
| g22 | history | 5 | 3 | 4 | 4 |
| g23 | history | 1 | 3 | 1 | 1 |
| g24 | conventions | 1 | 1 | 1 | 1 |
| g25 | conventions | 2 | - | 2 | 2 |
