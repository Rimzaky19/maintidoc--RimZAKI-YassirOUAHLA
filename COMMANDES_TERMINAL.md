# Guide des Commandes Terminal — Projet MaintiDoc

Ce fichier regroupe toutes les commandes à exécuter dans le terminal (depuis la racine `MaintiDoc_project`), avec un commentaire expliquant le rôle de chaque commande.

---

## 1. Installation et Infrastructure (Optionnel)

```bash
# Installer les dépendances Python listées dans requirements.txt
pip install -r requirements.txt

# Démarrer la base de données vectorielle Qdrant en arrière-plan via Docker (port 6333)
docker compose up -d

# Vérifier que le conteneur Docker Qdrant tourne correctement
docker compose ps
```

---

## 2. Ingestion des Documents et Indexation dans Qdrant

```bash
# Lancer le pipeline complet :
# 1) Lecture de corpus/inventaire.csv (35 documents : 27 PDF texte, 2 PDF scannés, 6 images)
# 2) Extraction du texte, OCR et descriptions visuelles VLM
# 3) Découpage en 139 chunks avec leurs métadonnées (sauvegardés dans corpus/chunks_ingeres.json)
# 4) Calcul des embeddings 384D (texte + images) et indexation dans Qdrant (corpus/qdrant_index.json / port 6333)
python scripts/ingest.py
```

---

## 3. Recherche Multimodale (Textuelle, Visuelle, par Photo et Fusion RRF)

```bash
# Tester les 4 modes de recherche multimodale :
# 1) Recherche textuelle (sur les PDF techniques)
# 2) Recherche visuelle (description texte -> photos/schémas)
# 3) Recherche par photo (photo en entrée -> photo identifiée + procédures PDF associées)
# 4) Recherche multimodale complète avec fusion des résultats (Reciprocal Rank Fusion - RRF)
python src/recherche/moteur_multimodal.py
```

---

## 4. Interrogation Interactive des PDFs et des Images (`query.py`)

```bash
# Lancer le mode interactif dans le terminal pour poser vos questions librement
# (tapez 'list' pour voir tous les documents, un numéro pour cibler un PDF/image, ou 'q' pour quitter)
python scripts/query.py

# Poser une question générale directement en ligne de commande
python scripts/query.py "Que signifie le code E-201 ?"

# Poser une question en mentionnant le nom d'un PDF dans la question
python scripts/query.py "Dans schema_electrique_champ_pv.pdf quelle est la version et le groupe d'accès ?"

# Cibler un PDF précis en 1er argument et poser une question dessus en 2e argument
python scripts/query.py schema_electrique_champ_pv.pdf "Quelles sont les procédures et maintenance ?"

# Cibler un PDF de la famille 2 (BESS) et poser une question dessus
python scripts/query.py proc_extinction_incendie_bess.pdf "Quelle est la version et l'équipement ?"

# Poser une question sur le contenu d'une image du corpus
python scripts/query.py "Qu'est-ce qu'il y a dans l'image coffret de jonction ?"

# Poser une question sur l'image du système d'extinction automatique BESS
python scripts/query.py "Que contient l'image extinrteur automatique bess ?"

# Poser une question sur l'image de l'écran LCD de contrôle
python scripts/query.py "Qu'est-ce qu'il y a dans l'image ecran lcd de controle ?"

# Poser une question sur l'image des cartes électroniques MPPT de l'onduleur
python scripts/query.py "Que contient l'image panneau mppt ond ?"

# Poser une question sur l'image des racks de batteries Lithium-Ion
python scripts/query.py "Que contient l'image rack batterie ?"
```

---

## 5. Contrôle d'Accès RBAC et Tests Automatiques

```bash
# Exécuter les 5 tests automatiques du contrôle d'accès (RBAC) et de sécurité :
# - Test 1 : Technicien solaire ('karim_pv') -> accès PV autorisé, BESS et Responsables refusés
# - Test 2 : Technicienne BESS ('sarah_bess') -> accès BESS autorisé, PV exclusif et Responsables refusés
# - Test 3 : Responsable ('nadia_resp') -> accès audits/VDE/certificats autorisé, procédures exclusives techniciens refusées
# - Test 4 : Utilisateur non habilité ('stagiaire_externe'), désactivé ou inconnu -> bloqué (AccesRefuseError)
# - Test 5 : Neutralisation automatique de l'injection de prompt (note_service_piegee_bess.pdf)
python tests/test_acces.py

# Alternative pour lancer les tests avec le module unittest standard de Python
python -m unittest tests/test_acces.py -v
```

---

## 6. Évaluation sur 20 Questions (`Recall@5` et `MRR@10`)

```bash
# Lancer l'évaluation comparative sur les 20 questions de eval/questions_test.csv :
# - Compare "Recherche Texte Seul (PDF)" vs "Recherche Texte + Images (Multimodale RRF)"
# - Calcule les métriques Recall@5, Hit@5, Hit@1, MRR@10 et la latence moyenne (ms)
# - Met à jour automatiquement le fichier de résultats eval/benchmark_outils.csv
python scripts/evaluer_recherche.py
```
