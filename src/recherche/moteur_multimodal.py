from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.indexation.qdrant_indexer import (
    LOCAL_QDRANT_STORAGE,
    _similarite_cosinus,
    calculer_embedding_image,
    calculer_embedding_texte,
    indexer_dans_qdrant,
    normaliser_texte,
    rechercher_dans_qdrant,
)
from src.ingestion.pipeline import CORPUS_DIR, DESCRIPTIONS_IMAGES


@dataclass
class ResultatRecherche:
    chunk_id: str
    document_id: str
    titre: str
    modalite: str
    format_doc: str
    fichier: str
    equipement_id: str
    famille_equipement: str
    version: str
    groupe_acces: list[str]
    usage_test: str
    texte: str
    score_brut: float
    score_fusion: float
    source_recherche: str  # "textuelle", "visuelle", "photo", ou "fusion_multimodale"


def _charger_points_index(local_storage_path: Path = LOCAL_QDRANT_STORAGE) -> list[dict[str, Any]]:
    """Charge les points indexés depuis Qdrant (stockage local synchronisé)."""
    if not local_storage_path.exists():
        indexer_dans_qdrant(local_storage_path=local_storage_path)
    with local_storage_path.open(mode="r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("points", [])


def _convertir_en_resultat(item: dict[str, Any], source: str) -> ResultatRecherche:
    """Convertit un résultat brut Qdrant en objet ResultatRecherche."""
    p = item["payload"]
    sc = float(item.get("score", 0.0))
    return ResultatRecherche(
        chunk_id=p.get("chunk_id", ""),
        document_id=p.get("document_id", ""),
        titre=p.get("titre", ""),
        modalite=p.get("modalite", "texte"),
        format_doc=p.get("format", "pdf_texte"),
        fichier=p.get("fichier", ""),
        equipement_id=p.get("equipement_id", ""),
        famille_equipement=p.get("famille_equipement", ""),
        version=p.get("version", ""),
        groupe_acces=p.get("groupe_acces", []),
        usage_test=p.get("usage_test", "normal"),
        texte=p.get("texte", ""),
        score_brut=sc,
        score_fusion=sc,
        source_recherche=source,
    )


def rechercher_texte(
    requete: str,
    top_k: int = 5,
    groupes_autorises: list[str] | None = None,
    equipement_id: str | None = None,
    famille_equipement: str | None = None,
) -> list[ResultatRecherche]:
    """
    1. RECHERCHE TEXTUELLE :
    Interroge uniquement les chunks textuels (PDF texte et PDF scannés OCR) dans Qdrant.
    """
    bruts = rechercher_dans_qdrant(
        requete=requete,
        top_k=top_k,
        modalite="texte",
        groupes_autorises=groupes_autorises,
        equipement_id=equipement_id,
        famille_equipement=famille_equipement,
    )
    return [_convertir_en_resultat(r, source="textuelle") for r in bruts]


def rechercher_visuel(
    description_visuelle: str,
    top_k: int = 5,
    groupes_autorises: list[str] | None = None,
    equipement_id: str | None = None,
    famille_equipement: str | None = None,
) -> list[ResultatRecherche]:
    """
    2. RECHERCHE VISUELLE (Texte -> Images / Éléments visuels) :
    Cherche parmi les photos, schémas et descriptions visuelles VLM/OCR indexés dans Qdrant
    à partir d'une description textuelle (ex: "voyant rouge", "coffret porte-fusibles", "écran LCD alarme").
    """
    bruts = rechercher_dans_qdrant(
        requete=description_visuelle,
        top_k=top_k,
        modalite="image",
        groupes_autorises=groupes_autorises,
        equipement_id=equipement_id,
        famille_equipement=famille_equipement,
    )
    return [_convertir_en_resultat(r, source="visuelle") for r in bruts]


def resoudre_chemin_photo(photo_entree: str | Path) -> Path:
    """Résout le chemin d'une photo passée par nom, chemin relatif ou chemin absolu."""
    p = Path(photo_entree)
    if p.exists():
        return p

    # Chercher dans corpus/documents/images/
    dossier_img = CORPUS_DIR / "documents" / "images"
    candidat = dossier_img / p.name
    if candidat.exists():
        return candidat

    # Recherche floue par nom de fichier dans corpus/documents/images/
    cible_norm = normaliser_texte(p.stem)
    if dossier_img.exists():
        for img_file in dossier_img.glob("*.jpg"):
            if cible_norm in normaliser_texte(img_file.stem):
                return img_file

    return p


def rechercher_par_photo(
    chemin_photo: str | Path,
    question_complementaire: str = "",
    top_k: int = 5,
    groupes_autorises: list[str] | None = None,
) -> list[ResultatRecherche]:
    """
    3. RECHERCHE PAR PHOTO (Image -> Images similaires + Procédures PDF associées) :
    Prend une photo en entrée, extrait sa signature visuelle et sa description VLM/OCR,
    puis recherche dans Qdrant à la fois la photo correspondante et les procédures/manuels PDF liés.
    """
    photo_path = resoudre_chemin_photo(chemin_photo)
    info_vlm = DESCRIPTIONS_IMAGES.get(photo_path.name, {})
    desc_vlm = info_vlm.get("description", photo_path.stem.replace("_", " "))
    equipement_detecte = info_vlm.get("equipement_id", "")

    texte_requete_image = f"{desc_vlm} {question_complementaire}".strip()
    vec_photo = calculer_embedding_image(
        texte_description=texte_requete_image,
        chemin_image=photo_path if photo_path.exists() else None,
    )

    points_raw = _charger_points_index()
    req_norm = normaliser_texte(texte_requete_image)
    tokens_req = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", req_norm))

    candidats: list[ResultatRecherche] = []
    for pt in points_raw:
        payload = pt["payload"]

        if groupes_autorises is not None:
            if not (set(payload.get("groupe_acces", [])) & set(groupes_autorises)):
                continue

        score_cos = _similarite_cosinus(vec_photo, pt["vector"])

        # Bonus si le point correspond exactement au fichier photo fourni
        bonus = 0.0
        if photo_path.name and photo_path.name in payload.get("fichier", ""):
            bonus += 0.35

        # Bonus si c'est une procédure/manuel du même équipement que celui identifié sur la photo
        if equipement_detecte and payload.get("equipement_id") == equipement_detecte:
            bonus += 0.12

        # Bonus lexical sur les composants détectés dans l'image + question complémentaire
        cible_norm = normaliser_texte(
            f"{payload.get('titre', '')} {payload.get('texte', '')}"
        )
        tokens_cible = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", cible_norm))
        communs = tokens_req & tokens_cible
        bonus += min(0.30, len(communs) * 0.025)

        score_total = round(score_cos + bonus, 4)
        item_dict = {"score": score_total, "payload": payload}
        candidats.append(_convertir_en_resultat(item_dict, source="photo"))

    candidats.sort(key=lambda x: x.score_brut, reverse=True)

    # Garder le meilleur chunk par document pour retourner la photo identifiée + les procédures PDF associées
    retenus: list[ResultatRecherche] = []
    docs_vus: set[str] = set()
    for c in candidats:
        if c.document_id not in docs_vus:
            retenus.append(c)
            docs_vus.add(c.document_id)
            if len(retenus) >= top_k:
                break
    return retenus


def fusionner_resultats_rrf(
    listes_resultats: list[tuple[str, float, list[ResultatRecherche]]],
    top_k: int = 5,
    k_rrf: int = 60,
    garantir_diversite_multimodale: bool = True,
) -> list[ResultatRecherche]:
    """
    4. FUSION DES RÉSULTATS (Reciprocal Rank Fusion - RRF + Score vectoriel normalisé) :
    Combine plusieurs listes de résultats (textuelle, visuelle, photo) avec pondération :
      Score_RRF(d) = somme_i [ poids_i * ( 1 / (k_rrf + rang_i(d)) + 0.5 * score_norm_i(d) ) ]
    Déduplique les chunks identiques et garantit la présence conjointe Texte + Image si pertinent.
    """
    scores_cumules: dict[str, float] = {}
    objets_par_chunk: dict[str, ResultatRecherche] = {}
    sources_par_chunk: dict[str, list[str]] = {}

    for nom_source, poids_source, resultats in listes_resultats:
        if not resultats:
            continue
        max_sc = max((r.score_brut for r in resultats), default=1.0) or 1.0

        for rang, res in enumerate(resultats, start=1):
            cid = res.chunk_id
            score_rrf = 1.0 / (k_rrf + rang)
            score_norm = max(0.0, res.score_brut / max_sc)
            contribution = poids_source * (score_rrf + 0.35 * score_norm)

            scores_cumules[cid] = scores_cumules.get(cid, 0.0) + contribution
            sources_par_chunk.setdefault(cid, [])
            if nom_source not in sources_par_chunk[cid]:
                sources_par_chunk[cid].append(nom_source)

            if cid not in objets_par_chunk or res.score_brut > objets_par_chunk[cid].score_brut:
                objets_par_chunk[cid] = res

    fusionnes: list[ResultatRecherche] = []
    for cid, sc_fusion in scores_cumules.items():
        obj = objets_par_chunk[cid]
        srcs = "+".join(sources_par_chunk[cid])
        obj.score_fusion = round(sc_fusion, 4)
        obj.source_recherche = f"fusion({srcs})"
        fusionnes.append(obj)

    fusionnes.sort(key=lambda x: x.score_fusion, reverse=True)

    if not garantir_diversite_multimodale or len(fusionnes) <= top_k:
        return fusionnes[:top_k]

    # S'assurer que le top_k contient à la fois du texte et de l'image lorsque les deux modalités ont été trouvées
    top_selection = fusionnes[:top_k]
    modalites_presentes = {r.modalite for r in top_selection}

    if "image" not in modalites_presentes:
        meilleure_img = next((r for r in fusionnes[top_k:] if r.modalite == "image"), None)
        if meilleure_img is not None:
            top_selection[-1] = meilleure_img
    elif "texte" not in modalites_presentes:
        meilleur_txt = next((r for r in fusionnes[top_k:] if r.modalite == "texte"), None)
        if meilleur_txt is not None:
            top_selection[-1] = meilleur_txt

    return top_selection


def recherche_multimodale(
    requete_texte: str = "",
    chemin_photo: str | Path | None = None,
    top_k: int = 5,
    groupes_autorises: list[str] | None = None,
    equipement_id: str | None = None,
    famille_equipement: str | None = None,
) -> list[ResultatRecherche]:
    """
    Exécute la recherche multimodale complète (Textuelle + Visuelle + Par Photo)
    et fusionne les résultats via Reciprocal Rank Fusion (RRF).
    """
    listes_a_fusionner: list[tuple[str, float, list[ResultatRecherche]]] = []

    if requete_texte.strip():
        q_norm = normaliser_texte(requete_texte)
        mots_intention_visuelle = (
            "photo",
            "image",
            "voyant",
            "led",
            "ecran",
            "lcd",
            "coffret",
            "couleur",
            "visuel",
            "visible",
            "affiche",
            "jauge",
            "boitier",
            "boards",
            "busbars",
            "prismatiques",
        )
        intention_visuelle = any(m in q_norm for m in mots_intention_visuelle)

        res_txt = rechercher_texte(
            requete=requete_texte,
            top_k=top_k * 2,
            groupes_autorises=groupes_autorises,
            equipement_id=equipement_id,
            famille_equipement=famille_equipement,
        )
        res_vis = rechercher_visuel(
            description_visuelle=requete_texte,
            top_k=top_k,
            groupes_autorises=groupes_autorises,
            equipement_id=equipement_id,
            famille_equipement=famille_equipement,
        )
        poids_txt = 0.80 if intention_visuelle else 1.10
        poids_vis = 1.45 if intention_visuelle else 0.75
        listes_a_fusionner.append(("textuelle", poids_txt, res_txt))
        listes_a_fusionner.append(("visuelle", poids_vis, res_vis))

    if chemin_photo is not None and str(chemin_photo).strip():
        res_pho = rechercher_par_photo(
            chemin_photo=chemin_photo,
            question_complementaire=requete_texte,
            top_k=top_k * 2,
            groupes_autorises=groupes_autorises,
        )
        listes_a_fusionner.append(("photo", 1.1, res_pho))

    return fusionner_resultats_rrf(listes_a_fusionner, top_k=top_k)


def afficher_resultats(titre_test: str, resultats: list[ResultatRecherche]) -> None:
    print(f"\n=================================================================")
    print(f" {titre_test}")
    print(f"=================================================================")
    for i, r in enumerate(resultats, start=1):
        extrait = r.texte.replace("\n", " | ")
        if len(extrait) > 135:
            extrait = extrait[:135] + "..."
        print(
            f" {i}. [{r.modalite.upper()}] {r.document_id} ({r.chunk_id}) "
            f"| Score={r.score_fusion} | Source={r.source_recherche}\n"
            f"    Titre: {r.titre} | Équipement: {r.equipement_id} | Accès: {r.groupe_acces}\n"
            f"    Extrait: {extrait}"
        )


def main() -> None:
    # Démonstration des 4 modes de recherche multimodale
    afficher_resultats(
        "1. RECHERCHE TEXTUELLE : 'Quel calibre pour le remplacement des fusibles gPV ?'",
        rechercher_texte("Quel calibre pour le remplacement des fusibles gPV ?", top_k=3),
    )

    afficher_resultats(
        "2. RECHERCHE VISUELLE : 'voyant rouge système armé extinction incendie'",
        rechercher_visuel("voyant rouge système armé extinction incendie", top_k=3),
    )

    afficher_resultats(
        "3. RECHERCHE PAR PHOTO : 'coffret de jonction .jpg' + question fusibles",
        rechercher_par_photo(
            "coffret de jonction .jpg",
            question_complementaire="remplacement fusibles gPV 25A",
            top_k=4,
        ),
    )

    afficher_resultats(
        "4. RECHERCHE MULTIMODALE (FUSION RRF Texte + Visuel + Photo)",
        recherche_multimodale(
            requete_texte="surchauffe cellules batterie >45°C équilibrage 10mV",
            chemin_photo="rack batterie.jpg",
            top_k=4,
        ),
    )


if __name__ == "__main__":
    main()
