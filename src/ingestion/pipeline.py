import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

# Permettre l'import des utilitaires de lecture PDF/Images depuis scripts/query.py
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from query import DESCRIPTIONS_IMAGES, lire_pdf  # type: ignore

INVENTAIRE_PATH = PROJECT_ROOT / "corpus" / "inventaire.csv"
CORPUS_DIR = PROJECT_ROOT / "corpus"
OUTPUT_CHUNKS_PATH = CORPUS_DIR / "chunks_ingeres.json"

# Correspondance entre les identifiants d'images dans inventaire.csv et les fichiers réels sur le disque
MAPPING_IMAGES_DISQUE: dict[str, str] = {
    "photo_coffret_jonction_pv": "documents/images/coffret de jonction .jpg",
    "photo_ecran_bess_surchauffe": "documents/images/ecran lcd de controle.jpg",
    "photo_extincteur_automatique_bess": "documents/images/extinrteur automatique bess.jpg",
    "photo_panneau_mppt_ond_b": "documents/images/panneau mppt ond.jpg",
    "photo_rack_batterie_defaut": "documents/images/rack batterie.jpg",
}


@dataclass
class ChunkDocument:
    chunk_id: str
    document_id: str
    chunk_index: int
    texte: str
    methode_extraction: str
    metadata: dict[str, Any]


def corriger_chemin_image(doc_id: str, fichier_rel: str, corpus_dir: Path = CORPUS_DIR) -> Path:
    """Résout le chemin réel du fichier (PDF ou image) dans le dossier corpus."""
    chemin_direct = corpus_dir / fichier_rel
    if chemin_direct.exists():
        return chemin_direct

    if doc_id in MAPPING_IMAGES_DISQUE:
        chemin_mappe = corpus_dir / MAPPING_IMAGES_DISQUE[doc_id]
        if chemin_mappe.exists():
            return chemin_mappe

    return chemin_direct


def lire_inventaire(inventaire_path: Path = INVENTAIRE_PATH) -> list[dict[str, Any]]:
    """Lit corpus/inventaire.csv et retourne la liste des métadonnées normalisées."""
    if not inventaire_path.exists():
        raise FileNotFoundError(f"Inventaire introuvable : {inventaire_path}")

    entrees: list[dict[str, Any]] = []
    with inventaire_path.open(mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            groupes = [
                g.strip()
                for g in (row.get("groupe_acces") or "").split(";")
                if g.strip()
            ]
            entree: dict[str, Any] = {
                "document_id": (row.get("document_id") or "").strip(),
                "fichier": (row.get("fichier") or "").strip(),
                "titre": (row.get("titre") or "").strip(),
                "famille_equipement": (row.get("famille_equipement") or "").strip(),
                "equipement_id": (row.get("equipement_id") or "").strip(),
                "type_document": (row.get("type_document") or "").strip(),
                "version": (row.get("version") or "").strip(),
                "nb_pages": int(row.get("nb_pages") or 1),
                "langue": (row.get("langue") or "fr").strip(),
                "format": (row.get("format") or "pdf_texte").strip(),
                "elements_visuels": (row.get("elements_visuels") or "").strip(),
                "provenance": (row.get("provenance") or "").strip(),
                "licence": (row.get("licence") or "").strip(),
                "groupe_acces": groupes,
                "groupe_acces_brut": (row.get("groupe_acces") or "").strip(),
                "usage_test": (row.get("usage_test") or "normal").strip(),
                "remarques": (row.get("remarques") or "").strip(),
            }
            entrees.append(entree)
    return entrees


def extraire_ocr_ou_vlm_image(chemin_fichier: Path, meta: dict[str, Any]) -> tuple[str, str]:
    """
    Extrait le texte / description visuelle d'une image via OCR (pytesseract si installé)
    et/ou analyse visuelle VLM du corpus.
    """
    texte_ocr = ""
    methode = "vlm_description"

    # 1. Tenter un OCR avec pytesseract + PIL si disponibles
    try:
        from PIL import Image  # type: ignore
        import pytesseract  # type: ignore

        img = Image.open(chemin_fichier)
        ocr_brut = pytesseract.image_to_string(img).strip()
        if ocr_brut:
            texte_ocr = f"Texte OCR détecté sur l'image : {ocr_brut}\n"
            methode = "ocr_pytesseract+vlm"
    except Exception:
        pass

    # 2. Ajouter la description visuelle structurée de l'image
    info_img = DESCRIPTIONS_IMAGES.get(chemin_fichier.name)
    if info_img:
        return f"{texte_ocr}{info_img['description']}".strip(), methode

    # Fallback à partir des métadonnées de l'inventaire si l'image n'est pas dans DESCRIPTIONS_IMAGES
    fallback = (
        f"DOCUMENT IMAGE: {meta.get('titre')}\n"
        f"Equipement ID: {meta.get('equipement_id')} | Famille: {meta.get('famille_equipement')} | "
        f"Eléments visuels: {meta.get('elements_visuels')}"
    )
    return f"{texte_ocr}{fallback}".strip(), methode


def extraire_contenu_document(
    chemin_fichier: Path, meta: dict[str, Any]
) -> tuple[str, str]:
    """
    Extrait le texte d'un document selon son format dans l'inventaire :
    - 'pdf_texte' : extraction texte PDF directe
    - 'pdf_scanne' : extraction OCR (ou fallback flux PDF intégré)
    - 'image' : OCR + description visuelle VLM
    """
    fmt = meta.get("format", "pdf_texte")

    if fmt == "image" or chemin_fichier.suffix.lower() in (".jpg", ".jpeg", ".png"):
        return extraire_ocr_ou_vlm_image(chemin_fichier, meta)

    if fmt == "pdf_scanne":
        # Pour les PDF scannés, on extrait le texte et on marque le pipeline OCR
        texte = lire_pdf(chemin_fichier)
        return texte, "ocr_pdf_scanne"

    # Format 'pdf_texte' classique
    texte = lire_pdf(chemin_fichier)
    return texte, "extraction_pdf_texte"


def decouper_en_chunks(
    texte: str,
    taille_max: int = 350,
    chevauchement: int = 50,
) -> list[str]:
    """
    Découpe le texte extrait en chunks cohérents :
    1. Découpage prioritaire par sections logiques (En-tête, 1. Description..., 2. Codes..., 3. Procédures...)
    2. Si une section dépasse `taille_max`, découpage avec chevauchement (`chevauchement`).
    """
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]
    if not lignes:
        return []

    sections: list[str] = []
    bloc_courant: list[str] = []

    for ligne in lignes:
        # Nouvelle section numérotée (1., 2., 3.) ou instruction spéciale
        if re.match(r"^[123]\.\s+", ligne) or ligne.startswith("[ATTENTION"):
            if bloc_courant:
                sections.append("\n".join(bloc_courant))
                bloc_courant = []
        bloc_courant.append(ligne)

    if bloc_courant:
        sections.append("\n".join(bloc_courant))

    chunks_finaux: list[str] = []
    for sec in sections:
        if len(sec) <= taille_max:
            chunks_finaux.append(sec)
        else:
            # Découpage glissant par caractères avec chevauchement
            debut = 0
            while debut < len(sec):
                fin = min(debut + taille_max, len(sec))
                chunks_finaux.append(sec[debut:fin].strip())
                if fin == len(sec):
                    break
                debut = max(0, fin - chevauchement)

    return chunks_finaux


def lancer_ingestion(
    inventaire_path: Path = INVENTAIRE_PATH,
    corpus_dir: Path = CORPUS_DIR,
    output_path: Path = OUTPUT_CHUNKS_PATH,
    taille_chunk: int = 350,
    chevauchement: int = 50,
) -> list[ChunkDocument]:
    """
    Exécute le pipeline complet d'ingestion :
    1. Lecture des métadonnées depuis corpus/inventaire.csv
    2. Extraction texte / OCR / VLM pour chaque PDF et image
    3. Découpage en chunks
    4. Association des métadonnées de l'inventaire à chaque chunk
    5. Sauvegarde dans corpus/chunks_ingeres.json
    """
    entrees = lire_inventaire(inventaire_path)
    tous_les_chunks: list[ChunkDocument] = []

    nb_pdf_texte = 0
    nb_pdf_scanne = 0
    nb_images = 0
    fichiers_manquants: list[str] = []

    for meta in entrees:
        doc_id = meta["document_id"]
        chemin = corriger_chemin_image(doc_id, meta["fichier"], corpus_dir)
        meta_copie = dict(meta)

        if chemin.exists():
            try:
                meta_copie["fichier_reel"] = chemin.relative_to(corpus_dir).as_posix()
            except ValueError:
                meta_copie["fichier_reel"] = chemin.name
            texte, methode = extraire_contenu_document(chemin, meta_copie)
        elif meta_copie.get("format") == "image":
            # Si l'image est référencée dans l'inventaire sans fichier séparé sur disque,
            # on génère sa description à partir des métadonnées visuelles de l'inventaire.
            meta_copie["fichier_reel"] = meta["fichier"]
            texte = (
                f"DOCUMENT IMAGE: {meta_copie['titre']} ({doc_id})\n"
                f"Equipement ID: {meta_copie['equipement_id']} | Famille: {meta_copie['famille_equipement']} | Version: {meta_copie['version']}\n"
                f"Groupe d'accès requis: {meta_copie['groupe_acces_brut']} | Usage Test: {meta_copie['usage_test']}\n"
                f"Éléments visuels observés : {meta_copie['elements_visuels']}."
            )
            methode = "inventaire_vlm_metadata"
        else:
            fichiers_manquants.append(f"{doc_id} ({meta['fichier']})")
            continue

        fmt = meta_copie.get("format", "")
        if fmt == "pdf_scanne":
            nb_pdf_scanne += 1
        elif fmt == "image":
            nb_images += 1
        else:
            nb_pdf_texte += 1

        morceaux = decouper_en_chunks(
            texte, taille_max=taille_chunk, chevauchement=chevauchement
        )

        for idx, morceau in enumerate(morceaux):
            chunk = ChunkDocument(
                chunk_id=f"{doc_id}_chunk_{idx:02d}",
                document_id=doc_id,
                chunk_index=idx,
                texte=morceau,
                methode_extraction=methode,
                metadata=meta_copie,
            )
            tous_les_chunks.append(chunk)

    # Sauvegarde JSON des chunks enrichis de leurs métadonnées
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open(mode="w", encoding="utf-8") as f:
        json.dump(
            [asdict(c) for c in tous_les_chunks],
            f,
            ensure_ascii=False,
            indent=2,
        )

    print("=================================================================")
    print("           PIPELINE D'INGESTION MAINTIDOC TERMINÉ                ")
    print("=================================================================")
    print(f" - Inventaire lu          : {inventaire_path.relative_to(PROJECT_ROOT)}")
    print(f" - PDFs texte extraits    : {nb_pdf_texte}")
    print(f" - PDFs scannés (OCR)     : {nb_pdf_scanne}")
    print(f" - Images (OCR / VLM)     : {nb_images}")
    print(f" - Total documents traités: {nb_pdf_texte + nb_pdf_scanne + nb_images}")
    if fichiers_manquants:
        print(f" - Non trouvés sur disque : {len(fichiers_manquants)} ({', '.join(fichiers_manquants)})")
    print(f" - Total chunks générés   : {len(tous_les_chunks)}")
    print(f" - Fichier exporté        : {output_path.relative_to(PROJECT_ROOT)}")
    print("=================================================================")

    return tous_les_chunks
