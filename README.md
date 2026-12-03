# MaintiDoc — Livrable 2 (L2) : Ingestion, Indexation Qdrant, Recherche Multimodale & Contrôle d'Accès

- **Équipe :** Yassir Ouahla & Rim Zaki (`Yassir_Ouahla_Rim_Zaki`)
- **Dépôt GitHub :** [https://github.com/Rimzaky19/maintidoc--RimZAKI-YassirOUAHLA.git](https://github.com/Rimzaky19/maintidoc--RimZAKI-YassirOUAHLA.git)
- **Tag Livrable 2 :** `v0.2-L2`

---

## 1. Présentation du projet

**MaintiDoc** est un système **RAG Multimodal et Sécurisé** dédié à la maintenance industrielle de deux familles d'équipements :
- **Famille 1 (`onduleurs_solaires`)** : Onduleurs photovoltaïques `OND-PV-100K-01` et `OND-PV-050K-02` (15 PDFs + photos terrain).
- **Famille 2 (`stockage_bess`)** : Conteneurs de stockage batteries Lithium-Ion `BESS-CONT-01` (15 PDFs + photos terrain).

Il couvre l'ensemble du périmètre du **Livrable 2** :
1. **Ingestion documentaire (`src/ingestion/pipeline.py`)** : lecture de `corpus/inventaire.csv` (35 documents : 27 PDF texte, 2 PDF scannés OCR, 6 images VLM/OCR), découpage structurel en **139 chunks** avec métadonnées complètes (`corpus/chunks_ingeres.json`).
2. **Indexation Texte & Images dans Qdrant (`src/indexation/qdrant_indexer.py`)** : vectorisation normalisée `384D` (distance `Cosine`), collection `maintidoc_documents` (`117` points texte + `22` points image), synchronisation HTTP Qdrant (`docker-compose.yml`, port `6333`) et persistance locale (`corpus/qdrant_index.json`).
3. **Recherche Multimodale & Fusion RRF (`src/recherche/moteur_multimodal.py`)** : recherche textuelle, recherche visuelle, recherche par photo et fusion *Reciprocal Rank Fusion* ($k=60$).
4. **Contrôle d'accès RBAC & Sécurité (`src/acces/controle_acces.py`, `config/utilisateurs.yaml`, `tests/test_acces.py`)** : pré-filtrage Qdrant par `groupe_acces` (`techniciens_solaires`, `techniciens_bess`, `responsables`), neutralisation de la *Prompt Injection* (`note_service_piegee_bess.pdf`) et **5 tests automatiques** validés.
5. **Évaluation sur 20 questions (`scripts/evaluer_recherche.py`, `eval/questions_test.csv`, `eval/benchmark_outils.csv`)** : comparaison **Texte Seul** vs **Texte + Images (Multimodale RRF)** sur `Recall@5`, `Hit@5` et `MRR@10`.
6. **Veille Technologique RAG (`docs/veille/veille_rag.pdf`, `docs/veille/veille_rag.md`, `docs/veille/sources_veille.csv`)** : synthèse de 4 pages appuyée sur **12 sources vérifiées**.

---

## 2. Arborescence du projet

```text
MaintiDoc_project/
├── README.md
├── COMMANDES_TERMINAL.md
├── .gitignore
├── .env.example
├── requirements.txt
├── docker-compose.yml
├── config/
│   └── utilisateurs.yaml
├── corpus/
│   ├── inventaire.csv
│   ├── prompts_corpus.md
│   ├── chunks_ingeres.json
│   ├── qdrant_index.json
│   └── documents/ (famille_1/, famille_2/, images/)
├── src/
│   ├── ingestion/pipeline.py
│   ├── indexation/qdrant_indexer.py
│   ├── recherche/moteur_multimodal.py
│   └── acces/controle_acces.py
├── scripts/
│   ├── ingest.py
│   ├── evaluer_recherche.py
│   └── query.py
├── tests/
│   └── test_acces.py
├── eval/
│   ├── questions_test.csv
│   └── benchmark_outils.csv
└── docs/
    ├── diagrammes/
    └── veille/
        ├── veille_rag.pdf
        ├── veille_rag.md
        └── sources_veille.csv
```

---

## 3. Installation et Commandes d'Exécution

```bash
# (Optionnel) Installer les dépendances et lancer Qdrant via Docker
pip install -r requirements.txt
docker compose up -d

# 1. Ingestion (extraction, OCR, découpage, métadonnées) + Indexation Qdrant (Texte & Images)
python scripts/ingest.py

# 2. Démonstration de la recherche multimodale (Textuelle, Visuelle, par Photo et Fusion RRF)
python src/recherche/moteur_multimodal.py

# 3. Exécution des 5 tests automatiques du contrôle d'accès RBAC & sécurité
python tests/test_acces.py

# 4. Évaluation comparative sur 20 questions (Texte Seul vs Texte + Images : Recall@5 & MRR@10)
python scripts/evaluer_recherche.py

# 5. Interrogation interactive des PDFs et images dans le terminal
python scripts/query.py
```

*(Voir aussi [COMMANDES_TERMINAL.md](./COMMANDES_TERMINAL.md) pour la liste détaillée de toutes les commandes commentées.)*

---

## 4. Résultats clés (Livrable 2)

| Mode de recherche | Recall@5 | Hit@5 | MRR@10 | Questions Texte (Q01–Q12) | Questions Visuelles/Photo (Q13–Q20) | Latence moy. |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Recherche Texte Seul (PDF)** | `0.5833` (`58.3%`) | `65.0%` | `0.6562` | `91.7%` | `8.3%` | `11.72 ms` |
| **Recherche Texte + Images (Multimodale RRF)** | **`0.9333` (`93.3%`)** | **`100.0%`** | **`1.0000`** | **`91.7%`** | **`95.8%`** | `22.98 ms` |

- **Tests automatiques RBAC (`tests/test_acces.py`)** : **5 / 5 OK** (`0 %` de fuite inter-groupes, blocage des comptes non habilités/désactivés, neutralisation de la *Prompt Injection* de `note_service_piegee_bess.pdf`).
