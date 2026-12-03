import csv
from pathlib import Path
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.acces.controle_acces import GestionnaireAcces
from src.recherche.moteur_multimodal import ResultatRecherche

QUESTIONS_CSV_PATH = PROJECT_ROOT / "eval" / "questions_test.csv"
BENCHMARK_CSV_PATH = PROJECT_ROOT / "eval" / "benchmark_outils.csv"


def calculer_recall_at_k(
    docs_ordonnes: list[str],
    docs_attendus: list[str],
    k: int = 5,
) -> float:
    """
    Calcule le Recall@K (par défaut Recall@5) pour une question :
    - Prend les K premiers documents retournés (`docs_ordonnes[:k]`)
    - Vérifie la proportion de documents pertinents retrouvés parmi les attendus
      Recall@K = |Top_K ∩ Attendus| / |Attendus|
    """
    if not docs_attendus:
        return 0.0
    top_k_docs = set(docs_ordonnes[:k])
    attendus_set = set(docs_attendus)
    nb_pertinents_trouves = len(top_k_docs & attendus_set)
    return round(nb_pertinents_trouves / len(attendus_set), 4)


def calculer_hit_at_k(
    docs_ordonnes: list[str],
    docs_attendus: list[str],
    k: int = 5,
) -> float:
    """
    Calcule le Hit@K (succès binaire à K) :
    Vaut 1.0 si au moins un document attendu figure dans les K premiers résultats, sinon 0.0.
    """
    top_k_docs = set(docs_ordonnes[:k])
    return 1.0 if (top_k_docs & set(docs_attendus)) else 0.0


def calculer_rr_at_k(
    docs_ordonnes: list[str],
    docs_attendus: list[str],
    k: int = 10,
) -> tuple[float, int, str]:
    """
    Calcule le Reciprocal Rank à K (RR@10 pour MRR@10) pour une question :
    - Cherche le rang `r` (entre 1 et K=10) du PREMIER document pertinent trouvé dans `docs_ordonnes[:k]`
    - Si trouvé au rang `r <= 10`, retourne `(1.0 / r, r, doc_id)`
    - Si aucun document pertinent n'est dans le top 10, retourne `(0.0, 0, "")`
    """
    attendus_set = set(docs_attendus)
    for rang, doc_id in enumerate(docs_ordonnes[:k], start=1):
        if doc_id in attendus_set:
            return round(1.0 / rang, 4), rang, doc_id
    return 0.0, 0, ""


def charger_questions_test(csv_path: Path = QUESTIONS_CSV_PATH) -> list[dict[str, Any]]:
    """Charge les 20 questions d'évaluation depuis eval/questions_test.csv."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Fichier de questions introuvable : {csv_path}")

    questions: list[dict[str, Any]] = []
    with csv_path.open(mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            attendus = [
                d.strip()
                for d in (row.get("documents_attendus") or "").split(";")
                if d.strip()
            ]
            questions.append(
                {
                    "question_id": (row.get("question_id") or "").strip(),
                    "categorie": (row.get("categorie") or "").strip(),
                    "question": (row.get("question") or "").strip(),
                    "photo_entree": (row.get("photo_entree") or "").strip(),
                    "utilisateur": (row.get("utilisateur") or "admin_hse").strip(),
                    "documents_attendus": attendus,
                    "mots_cles_attendus": (row.get("mots_cles_attendus") or "").strip(),
                }
            )
    return questions


def evaluer_resultats_question(
    resultats: list[ResultatRecherche],
    docs_attendus: list[str],
    mot_cle_attendu: str,
) -> dict[str, Any]:
    """
    Évalue les résultats retournés (jusqu'à top 10) avec :
    - Recall@5 (proportion de documents attendus présents dans le top 5)
    - Hit@5 (au moins 1 document attendu présent dans le top 5)
    - RR@10 (1 / rang du 1er document pertinent dans le top 10, pour calculer le MRR@10)
    """
    # Dédupliquer les documents par ordre de rang dans les chunks retournés
    docs_ordonnes: list[str] = []
    for r in resultats:
        if r.document_id not in docs_ordonnes:
            docs_ordonnes.append(r.document_id)

    recall_5 = calculer_recall_at_k(docs_ordonnes, docs_attendus, k=5)
    hit_1 = calculer_hit_at_k(docs_ordonnes, docs_attendus, k=1)
    hit_3 = calculer_hit_at_k(docs_ordonnes, docs_attendus, k=3)
    hit_5 = calculer_hit_at_k(docs_ordonnes, docs_attendus, k=5)
    rr_10, rang_trouve, doc_trouve = calculer_rr_at_k(docs_ordonnes, docs_attendus, k=10)

    texte_concat = " ".join(f"{r.titre} {r.texte}" for r in resultats[:5]).lower()
    mot_trouve = (
        1.0
        if (not mot_cle_attendu or mot_cle_attendu.lower() in texte_concat)
        else 0.0
    )

    return {
        "rang": rang_trouve,
        "doc_trouve": doc_trouve,
        "recall_5": recall_5,
        "hit_1": hit_1,
        "hit_3": hit_3,
        "hit_5": hit_5,
        "rr_10": rr_10,
        "mot_cle_trouve": mot_trouve,
        "top_docs": docs_ordonnes[:5],
    }


def lancer_evaluation(
    questions_path: Path = QUESTIONS_CSV_PATH,
    benchmark_path: Path = BENCHMARK_CSV_PATH,
    top_k: int = 15,
) -> dict[str, Any]:
    """
    Compare sur les 20 questions :
    1. Mode 'Recherche Texte Seul'
    2. Mode 'Recherche Texte + Images (Multimodale RRF)'
    en calculant Recall@5 et MRR@10.
    """
    questions = charger_questions_test(questions_path)
    acces = GestionnaireAcces()

    stats_modes: dict[str, dict[str, Any]] = {
        "texte_seul": {
            "nom": "Recherche Texte Seul (PDF)",
            "details": [],
            "latences_ms": [],
        },
        "texte_et_images": {
            "nom": "Recherche Texte + Images (Multimodale RRF)",
            "details": [],
            "latences_ms": [],
        },
    }

    print("=========================================================================================================")
    print("         ÉVALUATION SUR 20 QUESTIONS (RECALL@5 & MRR@10) : TEXTE SEUL vs TEXTE + IMAGES                  ")
    print("=========================================================================================================")
    print(
        f"{'ID':<4} | {'Catégorie':<16} | {'Texte Seul (Recall@5 | RR@10 | Rang)':<40} | {'Texte + Images (Recall@5 | RR@10 | Rang)':<40}"
    )
    print("-" * 107)

    for q in questions:
        qid = q["question_id"]
        cat = q["categorie"]
        texte_q = q["question"]
        photo_q = q["photo_entree"] or None
        user_id = q["utilisateur"]
        attendus = q["documents_attendus"]
        mot_cle = q["mots_cles_attendus"]

        # 1. Évaluation Mode TEXTE SEUL (top_k=15 chunks pour couvrir au moins 10 documents distincts pour MRR@10)
        t0 = time.perf_counter()
        res_texte = acces.rechercher(
            user_id=user_id,
            requete_texte=texte_q,
            mode="texte",
            top_k=top_k,
        )
        lat_txt = (time.perf_counter() - t0) * 1000.0
        ev_txt = evaluer_resultats_question(res_texte, attendus, mot_cle)
        ev_txt["question_id"] = qid
        ev_txt["categorie"] = cat
        stats_modes["texte_seul"]["details"].append(ev_txt)
        stats_modes["texte_seul"]["latences_ms"].append(lat_txt)

        # 2. Évaluation Mode TEXTE + IMAGES (Multimodal RRF)
        t1 = time.perf_counter()
        res_multi = acces.rechercher(
            user_id=user_id,
            requete_texte=texte_q,
            chemin_photo=photo_q,
            mode="multimodal",
            top_k=top_k,
        )
        lat_multi = (time.perf_counter() - t1) * 1000.0
        ev_multi = evaluer_resultats_question(res_multi, attendus, mot_cle)
        ev_multi["question_id"] = qid
        ev_multi["categorie"] = cat
        stats_modes["texte_et_images"]["details"].append(ev_multi)
        stats_modes["texte_et_images"]["latences_ms"].append(lat_multi)

        col_txt = (
            f"R@5={ev_txt['recall_5']:<4} | RR@10={ev_txt['rr_10']:<4} (rang {ev_txt['rang']})"
            if ev_txt["rang"] > 0
            else "R@5=0.0  | RR@10=0.0  (non trouvé)"
        )
        col_multi = (
            f"R@5={ev_multi['recall_5']:<4} | RR@10={ev_multi['rr_10']:<4} (rang {ev_multi['rang']})"
            if ev_multi["rang"] > 0
            else "R@5=0.0  | RR@10=0.0  (non trouvé)"
        )
        print(f"{qid:<4} | {cat:<16} | {col_txt:<40} | {col_multi:<40}")

    lignes_benchmark: list[dict[str, Any]] = []
    synthese: dict[str, Any] = {}

    for code_mode, info in stats_modes.items():
        details = info["details"]
        n_q = len(details)
        details_texte = [d for d in details if d["categorie"].startswith("texte_")]
        details_visuel = [d for d in details if not d["categorie"].startswith("texte_")]

        # Moyenne des Recall@5 et des RR@10 (MRR@10) sur les N=20 questions
        recall_at_5_moyen = sum(d["recall_5"] for d in details) / n_q
        hit_at_5_moyen = sum(d["hit_5"] for d in details) / n_q
        mrr_at_10 = sum(d["rr_10"] for d in details) / n_q
        hit_at_1 = sum(d["hit_1"] for d in details) / n_q
        taux_mots = sum(d["mot_cle_trouve"] for d in details) / n_q

        recall5_txt = sum(d["recall_5"] for d in details_texte) / max(1, len(details_texte))
        recall5_vis = sum(d["recall_5"] for d in details_visuel) / max(1, len(details_visuel))
        lat_moy = sum(info["latences_ms"]) / n_q

        resume_mode = {
            "mode_recherche": info["nom"],
            "nb_questions": n_q,
            "recall_at_5": round(recall_at_5_moyen, 4),
            "recall_at_5_pct": round(recall_at_5_moyen * 100, 1),
            "hit_at_5_pct": round(hit_at_5_moyen * 100, 1),
            "mrr_at_10": round(mrr_at_10, 4),
            "hit_at_1_pct": round(hit_at_1 * 100, 1),
            "precision_mots_cles_pct": round(taux_mots * 100, 1),
            "recall_at_5_texte_pct": round(recall5_txt * 100, 1),
            "recall_at_5_visuel_pct": round(recall5_vis * 100, 1),
            "latence_moyenne_ms": round(lat_moy, 2),
        }
        lignes_benchmark.append(resume_mode)
        synthese[code_mode] = resume_mode

    benchmark_path.parent.mkdir(parents=True, exist_ok=True)
    colonnes = [
        "mode_recherche",
        "nb_questions",
        "recall_at_5",
        "recall_at_5_pct",
        "hit_at_5_pct",
        "mrr_at_10",
        "hit_at_1_pct",
        "precision_mots_cles_pct",
        "recall_at_5_texte_pct",
        "recall_at_5_visuel_pct",
        "latence_moyenne_ms",
    ]
    with benchmark_path.open(mode="w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=colonnes)
        writer.writeheader()
        writer.writerows(lignes_benchmark)

    print("\n=========================================================================================================")
    print("                            RÉSULTATS GLOBAUX : RECALL@5 ET MRR@10                                       ")
    print("=========================================================================================================")
    for b in lignes_benchmark:
        print(f" ► {b['mode_recherche']} :")
        print(
            f"   - Recall@5 (proportionnel) : {b['recall_at_5']} ({b['recall_at_5_pct']}%) | "
            f"Hit@5 (au moins 1 doc) : {b['hit_at_5_pct']}%"
        )
        print(
            f"   - MRR@10                   : {b['mrr_at_10']} (Hit@1 : {b['hit_at_1_pct']}%)"
        )
        print(
            f"   - Recall@5 Questions Texte : {b['recall_at_5_texte_pct']}% | "
            f"Recall@5 Questions Visuelles : {b['recall_at_5_visuel_pct']}%"
        )
        print(
            f"   - Mots-clés exacts trouvés : {b['precision_mots_cles_pct']}% | "
            f"Latence moyenne : {b['latence_moyenne_ms']} ms"
        )
    print("=========================================================================================================")
    print(f" Fichier CSV mis à jour : {benchmark_path.relative_to(PROJECT_ROOT)}")

    return synthese


if __name__ == "__main__":
    lancer_evaluation()
