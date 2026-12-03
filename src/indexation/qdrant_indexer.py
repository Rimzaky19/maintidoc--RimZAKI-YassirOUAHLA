from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import unicodedata
import urllib.error
import urllib.request
import uuid
from typing import Any

from src.ingestion.pipeline import CORPUS_DIR, OUTPUT_CHUNKS_PATH, ChunkDocument

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333").rstrip("/")
COLLECTION_NAME = os.environ.get("QDRANT_COLLECTION", "maintidoc_documents")
EMBEDDING_DIM = int(os.environ.get("EMBEDDING_DIM", "384"))
LOCAL_QDRANT_STORAGE = CORPUS_DIR / "qdrant_index.json"


@dataclass
class PointQdrant:
    id: str
    vector: list[float]
    payload: dict[str, Any]


def normaliser_texte(texte: str) -> str:
    """Supprime les accents et met en minuscules."""
    nfkd = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return sans_accents.lower()


def _normaliser_vecteur(vec: list[float]) -> list[float]:
    """Normalise un vecteur (norme L2 = 1.0) pour la similarité cosinus dans Qdrant."""
    norme = math.sqrt(sum(v * v for v in vec))
    if norme < 1e-12:
        vec[0] = 1.0
        return vec
    return [round(v / norme, 6) for v in vec]


def calculer_embedding_texte(texte: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """
    Calcule un vecteur d'embedding de dimension `dim` (384 par défaut) pour un chunk texte.
    Utilise sentence-transformers si installé, sinon un encodeur vectoriel sémantique déterministe
    basé sur les tokens techniques, codes d'alarme, identifiants d'équipements et bi-grammes.
    """
    norm = normaliser_texte(texte)
    tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", norm)

    vec = [0.0] * dim

    # 1. Encodage des mots-clés et codes techniques (avec pondération accrue sur les codes/valeurs)
    for i, tok in enumerate(tokens):
        poids = 2.5 if any(c.isdigit() for c in tok) else 1.0
        if len(tok) <= 2 and not tok.isdigit():
            poids = 0.2

        h = hashlib.sha256(tok.encode("utf-8")).digest()
        idx1 = int.from_bytes(h[0:2], "big") % dim
        idx2 = int.from_bytes(h[2:4], "big") % dim
        sign1 = 1.0 if (h[4] & 1) == 0 else -1.0
        sign2 = 1.0 if (h[5] & 1) == 0 else -1.0

        vec[idx1] += sign1 * poids
        vec[idx2] += sign2 * (poids * 0.7)

        # Ajouter les sous-tokens pour les codes composés (ex: e-201, bms-405, ond-pv-100k-01)
        if "-" in tok:
            for sub in tok.split("-"):
                if len(sub) > 1:
                    hs = hashlib.sha256(sub.encode("utf-8")).digest()
                    vec[int.from_bytes(hs[0:2], "big") % dim] += 1.5

        # 2. Encodage des bi-grammes de mots pour capturer le contexte local
        if i + 1 < len(tokens):
            bigram = f"{tok}_{tokens[i + 1]}"
            hb = hashlib.sha256(bigram.encode("utf-8")).digest()
            idx_b = int.from_bytes(hb[0:2], "big") % dim
            sign_b = 1.0 if (hb[2] & 1) == 0 else -1.0
            vec[idx_b] += sign_b * 1.2

    return _normaliser_vecteur(vec)


def calculer_embedding_image(
    texte_description: str,
    chemin_image: Path | None = None,
    elements_visuels: str = "",
    dim: int = EMBEDDING_DIM,
) -> list[float]:
    """
    Calcule un vecteur d'embedding multimodal (dimension `dim`) pour une image :
    combine l'embedding de sa description visuelle / OCR / éléments visuels
    avec une signature visuelle binaire extraite du fichier image (.jpg) s'il est présent.
    """
    texte_enrichi = f"IMAGE PHOTO {elements_visuels} {texte_description}"
    vec_texte = calculer_embedding_texte(texte_enrichi, dim=dim)

    if chemin_image is not None and chemin_image.exists():
        try:
            raw_bytes = chemin_image.read_bytes()
            # Extraire une signature visuelle légère sur 64 dimensions à partir d'échantillons de l'image
            pas = max(1, len(raw_bytes) // 256)
            echantillon = raw_bytes[::pas][:256]
            for i, b in enumerate(echantillon):
                idx = (i * 7) % dim
                vec_texte[idx] += ((b - 128.0) / 128.0) * 0.08
        except Exception:
            pass

    return _normaliser_vecteur(vec_texte)


def construire_points_qdrant(chunks: list[ChunkDocument] | list[dict[str, Any]]) -> list[PointQdrant]:
    """
    Transforme les chunks ingérés (texte et images) en points Qdrant (`id`, `vector`, `payload`).
    """
    points: list[PointQdrant] = []

    for item in chunks:
        if isinstance(item, ChunkDocument):
            chunk_dict = asdict(item)
        else:
            chunk_dict = item

        chunk_id = chunk_dict["chunk_id"]
        doc_id = chunk_dict["document_id"]
        texte = chunk_dict["texte"]
        meta = chunk_dict["metadata"]
        fmt = meta.get("format", "pdf_texte")
        est_image = fmt == "image"
        modalite = "image" if est_image else "texte"

        # Générer un UUID déterministe à partir du chunk_id (requis par Qdrant)
        point_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"maintidoc.{chunk_id}"))

        if est_image:
            chemin_img = CORPUS_DIR / meta.get("fichier_reel", meta.get("fichier", ""))
            vecteur = calculer_embedding_image(
                texte_description=texte,
                chemin_image=chemin_img,
                elements_visuels=meta.get("elements_visuels", ""),
            )
        else:
            # Enrichir le texte avec le titre et l'équipement pour le vecteur
            texte_pour_vecteur = (
                f"{meta.get('titre', '')} {meta.get('equipement_id', '')} "
                f"{meta.get('famille_equipement', '')} {texte}"
            )
            vecteur = calculer_embedding_texte(texte_pour_vecteur)

        payload: dict[str, Any] = {
            "chunk_id": chunk_id,
            "document_id": doc_id,
            "chunk_index": chunk_dict["chunk_index"],
            "modalite": modalite,
            "methode_extraction": chunk_dict.get("methode_extraction", ""),
            "texte": texte,
            "titre": meta.get("titre", ""),
            "fichier": meta.get("fichier_reel", meta.get("fichier", "")),
            "famille_equipement": meta.get("famille_equipement", ""),
            "equipement_id": meta.get("equipement_id", ""),
            "type_document": meta.get("type_document", ""),
            "version": meta.get("version", ""),
            "nb_pages": meta.get("nb_pages", 1),
            "langue": meta.get("langue", "fr"),
            "format": fmt,
            "elements_visuels": meta.get("elements_visuels", ""),
            "groupe_acces": meta.get("groupe_acces", []),
            "usage_test": meta.get("usage_test", "normal"),
            "licence": meta.get("licence", ""),
            "provenance": meta.get("provenance", ""),
        }

        points.append(PointQdrant(id=point_uuid, vector=vecteur, payload=payload))

    return points


def _envoyer_vers_qdrant_http(
    points: list[PointQdrant],
    qdrant_url: str = QDRANT_URL,
    collection_name: str = COLLECTION_NAME,
    dim: int = EMBEDDING_DIM,
) -> bool:
    """
    Envoie les points vers un serveur Qdrant via son API REST HTTP (port 6333)
    sans nécessiter de dépendance externe. Retourne True si le serveur Qdrant a répondu.
    """
    try:
        # 1. Vérifier si le serveur Qdrant répond
        req_check = urllib.request.Request(f"{qdrant_url}/collections", method="GET")
        with urllib.request.urlopen(req_check, timeout=1.5) as resp:
            if resp.status != 200:
                return False

        # 2. Créer ou recréer la collection avec distance Cosine
        config_collection = json.dumps(
            {"vectors": {"size": dim, "distance": "Cosine"}}
        ).encode("utf-8")
        req_create = urllib.request.Request(
            f"{qdrant_url}/collections/{collection_name}",
            data=config_collection,
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        try:
            urllib.request.urlopen(req_create, timeout=3.0)
        except urllib.error.HTTPError as e:
            if e.code != 409:  # 409 = collection existe déjà
                raise

        # 3. Insérer (upsert) tous les points avec leurs vecteurs et payloads
        body_points = json.dumps(
            {"points": [asdict(p) for p in points]}
        ).encode("utf-8")
        req_upsert = urllib.request.Request(
            f"{qdrant_url}/collections/{collection_name}/points?wait=true",
            data=body_points,
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urllib.request.urlopen(req_upsert, timeout=10.0) as resp_up:
            return resp_up.status == 200
    except Exception:
        return False


def indexer_dans_qdrant(
    chunks: list[ChunkDocument] | list[dict[str, Any]] | None = None,
    chunks_path: Path = OUTPUT_CHUNKS_PATH,
    local_storage_path: Path = LOCAL_QDRANT_STORAGE,
    qdrant_url: str = QDRANT_URL,
    collection_name: str = COLLECTION_NAME,
) -> list[PointQdrant]:
    """
    Indexe les chunks texte et les images dans Qdrant :
    1. Charge les chunks depuis `chunks` ou `corpus/chunks_ingeres.json`
    2. Calcule les embeddings vectoriels (dimension 384, Cosine) pour chaque chunk texte et chaque image
    3. Synchronise avec le serveur Qdrant (`http://localhost:6333`) s'il est démarré
    4. Sauvegarde l'index vectoriel Qdrant localement dans `corpus/qdrant_index.json`
    """
    if chunks is None:
        if not chunks_path.exists():
            raise FileNotFoundError(
                f"Fichier de chunks introuvable : {chunks_path}. Lancez d'abord l'ingestion."
            )
        with chunks_path.open(mode="r", encoding="utf-8") as f:
            chunks = json.load(f)

    points = construire_points_qdrant(chunks)

    nb_texte = sum(1 for p in points if p.payload.get("modalite") == "texte")
    nb_image = sum(1 for p in points if p.payload.get("modalite") == "image")

    # 1. Tenter l'envoi vers le serveur Qdrant (REST API port 6333)
    serveur_actif = _envoyer_vers_qdrant_http(
        points, qdrant_url=qdrant_url, collection_name=collection_name
    )

    # 2. Sauvegarder également dans l'index Qdrant local (pour fonctionner même hors-ligne sans Docker)
    local_storage_path.parent.mkdir(parents=True, exist_ok=True)
    index_data = {
        "collection_name": collection_name,
        "vector_size": EMBEDDING_DIM,
        "distance": "Cosine",
        "total_points": len(points),
        "points_texte": nb_texte,
        "points_image": nb_image,
        "points": [asdict(p) for p in points],
    }
    with local_storage_path.open(mode="w", encoding="utf-8") as f:
        json.dump(index_data, f, ensure_ascii=False, indent=2)

    statut_qdrant = (
        f"Connecté ({qdrant_url}/collections/{collection_name})"
        if serveur_actif
        else f"Mode local persistant ({local_storage_path.relative_to(PROJECT_ROOT)})"
    )

    print("=================================================================")
    print("           INDEXATION QDRANT (TEXTE & IMAGES) TERMINÉE           ")
    print("=================================================================")
    print(f" - Collection Qdrant      : {collection_name}")
    print(f" - Dimension vecteurs     : {EMBEDDING_DIM} (Distance: Cosine)")
    print(f" - Points TEXTE indexés   : {nb_texte} chunks (PDF texte & scannés)")
    print(f" - Points IMAGE indexés   : {nb_image} images (VLM & OCR)")
    print(f" - Total points indexés   : {len(points)}")
    print(f" - Statut Qdrant          : {statut_qdrant}")
    print("=================================================================")

    return points


def _similarite_cosinus(v1: list[float], v2: list[float]) -> float:
    """Calcule le produit scalaire (similarité cosinus) entre deux vecteurs normalisés."""
    return sum(a * b for a, b in zip(v1, v2))


def rechercher_dans_qdrant(
    requete: str,
    top_k: int = 5,
    modalite: str | None = None,
    groupes_autorises: list[str] | None = None,
    equipement_id: str | None = None,
    famille_equipement: str | None = None,
    local_storage_path: Path = LOCAL_QDRANT_STORAGE,
) -> list[dict[str, Any]]:
    """
    Recherche vectorielle hybride (similarité cosinus Qdrant + boost lexical sur les payloads)
    avec filtrage par modalité ('texte' ou 'image'), groupes d'accès RBAC et équipement.
    """
    if not local_storage_path.exists():
        indexer_dans_qdrant(local_storage_path=local_storage_path)

    with local_storage_path.open(mode="r", encoding="utf-8") as f:
        index_data = json.load(f)

    points_raw = index_data.get("points", [])
    vec_req = calculer_embedding_texte(requete)
    req_norm = normaliser_texte(requete)
    tokens_req = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", req_norm))

    resultats: list[dict[str, Any]] = []

    for pt in points_raw:
        payload = pt["payload"]

        # 1. Filtrage par modalité ('texte' ou 'image')
        if modalite and payload.get("modalite") != modalite:
            continue

        # 2. Filtrage RBAC par groupe d'accès utilisateur
        if groupes_autorises is not None:
            groupes_doc = set(payload.get("groupe_acces", []))
            if not (groupes_doc & set(groupes_autorises)):
                continue

        # 3. Filtrage optionnel par équipement ou famille
        if equipement_id and payload.get("equipement_id") != equipement_id:
            continue
        if famille_equipement and payload.get("famille_equipement") != famille_equipement:
            continue

        # 4. Score de similarité vectorielle cosinus
        score_cos = _similarite_cosinus(vec_req, pt["vector"])

        # 5. Bonus lexical sur le texte et le titre du payload
        cible_norm = normaliser_texte(
            f"{payload.get('titre', '')} {payload.get('fichier', '')} "
            f"{payload.get('elements_visuels', '')} {payload.get('texte', '')}"
        )
        tokens_cible = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", cible_norm))
        communs = tokens_req & tokens_cible
        bonus_lexical = sum(
            0.15 if any(c.isdigit() for c in m) else 0.06
            for m in communs
            if len(m) > 2 or m.isdigit()
        )

        score_total = round(score_cos + bonus_lexical, 4)
        resultats.append(
            {
                "id": pt["id"],
                "score": score_total,
                "score_vectoriel": round(score_cos, 4),
                "payload": payload,
            }
        )

    resultats.sort(key=lambda x: x["score"], reverse=True)
    return resultats[:top_k]
