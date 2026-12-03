# Rapport Livrable 2 (L2) — Projet MaintiDoc

- **Équipe :** Yassir Ouahla & Rim Zaki (`Yassir_Ouahla_Rim_Zaki`)
- **Dépôt GitHub :** [https://github.com/Rimzaky19/maintidoc--RimZAKI-YassirOUAHLA.git](https://github.com/Rimzaky19/maintidoc--RimZAKI-YassirOUAHLA.git)
- **Tag Git :** `v0.2-L2`
- **Domaine :** Maintenance industrielle — Onduleurs Solaires Photovoltaïques (`famille_1`) & Stockage Batteries Lithium-Ion BESS (`famille_2`)

---

## 1. Objectifs du Livrable 2 et Architecture Globale

Le Livrable 2 concrétise le cœur technique du système **MaintiDoc**, un moteur **RAG Multimodal et Sécurisé** permettant aux techniciens terrain et aux responsables exploitation d'interroger efficacement la documentation technique (PDF texte, PDF scannés OCR et photos d'équipements) tout en garantissant l'étanchéité des habilitations par rôle (RBAC).

### Architecture en 5 étages

```text
[corpus/inventaire.csv + 30 PDFs + 5 Photos]
        │
        ▼ (1) INGESTION : src/ingestion/pipeline.py (scripts/ingest.py)
        │     Extraction texte PDF, OCR PDF scannés, Descriptions VLM/OCR images,
        │     Découpage structurel par sections (139 chunks) + Métadonnées inventaire
        ▼ (2) INDEXATION QDRANT : src/indexation/qdrant_indexer.py (docker-compose.yml)
        │     Collection 'maintidoc_documents' | Vecteurs normalisés 384D (Cosine)
        │     117 points TEXTE + 22 points IMAGE (API Qdrant :6333 + persistance locale)
        ▼ (3) CONTRÔLE D'ACCÈS RBAC : src/acces/controle_acces.py (config/utilisateurs.yaml)
        │     Pré-filtrage natif par groupe_acces + Post-vérification + Anti Prompt Injection
        ▼ (4) RECHERCHE MULTIMODALE : src/recherche/moteur_multimodal.py
        │     Textuelle | Visuelle (Texte -> Images) | Par Photo | Fusion RRF (k=60)
        ▼ (5) ÉVALUATION & VEILLE : scripts/evaluer_recherche.py | docs/veille/veille_rag.pdf
              20 questions (Recall@5, Hit@5, MRR@10) | 5 tests RBAC | Veille 4 pages (12 sources)
```

---

## 2. Ingestion documentaire (`src/ingestion/pipeline.py`)

Le pipeline d'ingestion s'appuie sur `corpus/inventaire.csv` comme source unique de vérité pour les métadonnées :
- **Volume traité :** **35 documents** au total :
  - **27 PDF texte** (`famille_1` et `famille_2`) extraits par parseur PDF natif / `pypdf`.
  - **2 PDF scannés** (`proc_diagnostic_isolement_pv.pdf` et `proc_nettoyage_panneaux_scanne.pdf`) traités par le canal OCR.
  - **6 entrées Images** (`coffret de jonction .jpg`, `ecran lcd de controle.jpg`, `extinrteur automatique bess.jpg`, `panneau mppt ond.jpg`, `rack batterie.jpg` et `photo_voyant_defaut_ond_a`) enrichies par OCR et descriptions visuelles structurées (VLM).
- **Stratégie de découpage (*Chunking*) :** découpage prioritaire par **sections logiques** (En-tête d'identification, `1. Description technique et consignes EPI`, `2. Codes de défaut et diagnostic`, `3. Procédures et maintenance`) avec fenêtre glissante (`taille_max=350`, `chevauchement=50`) pour ne jamais couper un code d'alarme ou un calibre de fusible.
- **Sortie générée :** **139 chunks** enrichis de toutes les métadonnées de l'inventaire (`document_id`, `titre`, `equipement_id`, `famille_equipement`, `version`, `format`, `groupe_acces`, `usage_test`) exportés dans `corpus/chunks_ingeres.json`.

---

## 3. Indexation Texte et Images dans Qdrant (`src/indexation/qdrant_indexer.py`)

- **Configuration infrastructure :** `docker-compose.yml` déploie `qdrant/qdrant:latest` sur les ports `6333` (HTTP REST) et `6334` (gRPC), paramétrable via `.env.example`.
- **Collection vectorielle :** `maintidoc_documents`, vecteurs normalisés **L2** de dimension **384**, distance **Cosine**.
- **Double modalité dans une collection unique :**
  - **117 points `modalite="texte"`** : vectorisation contextuelle enrichie du titre, de l'`equipement_id`, de la famille et du contenu du chunk (tokens techniques, codes `E-201`/`BMS-405` et bi-grammes).
  - **22 points `modalite="image"`** : vectorisation multimodale combinant les descriptions VLM/OCR, les `elements_visuels` de l'inventaire et une signature visuelle binaire extraite des fichiers `.jpg`.
- **Résilience hors-ligne :** l'indexeur synchronise automatiquement avec Qdrant (`http://localhost:6333`) si Docker est actif, et persiste également l'index structuré dans `corpus/qdrant_index.json` pour une exécution reproductible en tout environnement.

---

## 4. Recherche Multimodale et Fusion RRF (`src/recherche/moteur_multimodal.py`)

Le moteur implémente 4 modes complémentaires :
1. **Recherche Textuelle (`rechercher_texte`)** : interroge les 117 chunks PDF (ex. calibre des fusibles `gPV 25A` → `proc_remplacement_fusible_pv_v1` / `v2` au rang 1).
2. **Recherche Visuelle (`rechercher_visuel`)** : recherche *Texte → Images* sur les 22 points image (ex. *« voyant rouge système armé extinction incendie »* → `photo_extincteur_automatique_bess` au rang 1).
3. **Recherche par Photo (`rechercher_par_photo`)** : à partir d'une photo terrain (ex. `coffret de jonction .jpg`), identifie la photo, l'équipement associé (`OND-PV-100K-01`) et remonte conjointement les procédures PDF liées (`proc_remplacement_fusible_pv_v1`, `proc_diagnostic_isolement_pv`, `schema_electrique_champ_pv`).
4. **Fusion Multimodale RRF (`fusionner_resultats_rrf` & `recherche_multimodale`)** : combine les canaux textuel, visuel et photo via *Reciprocal Rank Fusion* ($k=60$) avec pondération adaptative selon l'intention visuelle et garantie de diversité multimodale.

---

## 5. Contrôle d'Accès RBAC et Sécurité (`src/acces/controle_acces.py`, `tests/test_acces.py`)

### Modèle de rôles (`config/utilisateurs.yaml`)
- `karim_pv` : `["techniciens_solaires"]` (accès exclusif au périmètre Solaire PV + fiche transversale DC 1500V).
- `sarah_bess` : `["techniciens_bess"]` (accès exclusif au périmètre Stockage BESS + fiche transversale DC 1500V).
- `nadia_resp` : `["responsables"]` (accès aux audits sécurité, réglages VDE, certificats CE, recyclage).
- `admin_hse` : accès multi-groupes (`responsables`, `techniciens_solaires`, `techniciens_bess`).
- `stagiaire_externe` (aucun groupe) & `compte_desactive` (`actif: false`) : accès systématiquement refusé (`AccesRefuseError`).

### Mécanismes de sécurité et validation automatique
- **Pré-filtrage natif** appliqué sur chaque sous-requête Qdrant avant fusion RRF + **post-vérification** applicative.
- **Défense contre l'injection de prompt indirecte (OWASP LLM01)** : `neutraliser_injection_prompt()` détecte et neutralise l'instruction piégée dans `note_service_piegee_bess.pdf`.
- **Résultat des 5 tests automatiques (`python tests/test_acces.py`)** : **5 / 5 OK (`Ran 5 tests in 0.13s — OK`)**, zéro fuite inter-groupes.

---

## 6. Évaluation Comparative sur 20 Questions (`Recall@5` & `MRR@10`)

Le script `scripts/evaluer_recherche.py` évalue **20 questions** (`eval/questions_test.csv` : 12 questions textuelles `Q01–Q12`, 6 questions visuelles `Q13–Q18`, 2 questions multimodales avec photo `Q19–Q20`) exécutées avec les vrais profils RBAC (`karim_pv`, `sarah_bess`, `nadia_resp`).

| Mode de recherche | Recall@5 | Hit@5 | MRR@10 | Hit@1 | Recall@5 Texte (`Q01–Q12`) | Recall@5 Visuel (`Q13–Q20`) | Mots-clés exacts | Latence moy. |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Recherche Texte Seul (PDF)** | `0.5833` (`58.3%`) | `65.0%` | `0.6562` | `65.0%` | `91.7%` | `8.3%` | `70.0%` | `11.7 ms` |
| **Recherche Texte + Images (Multimodale RRF)** | **`0.9333` (`93.3%`)** | **`100.0%`** | **`1.0000`** | **`100.0%`** | **`91.7%`** | **`95.8%`** | **`100.0%`** | `23.0 ms` |

**Enseignements clés :**
- Gain de **+35,0 points** sur le **Recall@5** (`58,3 % → 93,3 %`) et de **+0,3438** sur le **MRR@10** (`0,6562 → 1,0000`) grâce à la fusion multimodale.
- Sur les 8 questions visuelles/photo (`Q13–Q20`), la recherche texte seul échoue presque totalement (`8,3 %` de Recall@5), alors que la recherche multimodale atteint **`95,8 %`** de Recall@5 et **`100 %`** au rang 1 (`MRR@10 = 1.0`).
- Le surcoût de latence reste négligeable (`~23 ms` en moyenne par requête).

---

## 7. Veille Technologique RAG et Perspectives (L3)

Une veille dédiée de **4 pages** (`veille/veille_rag.pdf`, appuyée sur **12 sources vérifiées** dans `veille/sources_veille.csv` : Lewis et al. 2020, Gao et al. 2023, Wang et al. EMNLP 2024, Anthropic Contextual Retrieval 2024, Cormack et al. RRF 2009, ColPali 2024, Qdrant Docs 2025, RAGAS 2024, OWASP LLM01 & LLM08 2025) accompagne ce livrable.

**Perspectives pour le Livrable 3 :**
- Couplage avec un LLM génératif avec citations strictes des chunks sources et détection automatique des contradictions (`v1` vs `v2`).
- Ajout d'un *reranker* cross-encoder et d'une évaluation de fidélité (*Faithfulness*) de type RAGAS.
- Déploiement d'une interface utilisateur web permettant le dépôt de photos terrain et la sélection du profil RBAC.
