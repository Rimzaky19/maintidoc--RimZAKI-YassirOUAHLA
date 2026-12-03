from pathlib import Path
import sys

# Ajouter la racine du projet au PYTHONPATH pour pouvoir importer `src.ingestion` et `src.indexation`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.indexation.qdrant_indexer import indexer_dans_qdrant, rechercher_dans_qdrant
from src.ingestion.pipeline import lancer_ingestion


def main() -> None:
    # Étape 1 : Ingestion (Extraction, OCR, Découpage, Métadonnées de l'inventaire)
    chunks = lancer_ingestion()
    print()

    # Étape 2 : Indexation Texte et Images dans Qdrant
    points = indexer_dans_qdrant(chunks=chunks)

    if points:
        # Exemple de vérification : 1 recherche vectorielle TEXTE et 1 recherche vectorielle IMAGE
        print("\n--- Vérification rapide de l'index Qdrant ---")
        res_texte = rechercher_dans_qdrant(
            "Quel calibre pour le remplacement des fusibles gPV 25A ?",
            top_k=1,
            modalite="texte",
        )
        if res_texte:
            p_t = res_texte[0]["payload"]
            print(
                f" [Test Recherche TEXTE] Score={res_texte[0]['score']} | "
                f"Doc={p_t['document_id']} | Chunk={p_t['chunk_id']}\n"
                f"   -> Extrait : {p_t['texte']}"
            )

        res_img = rechercher_dans_qdrant(
            "coffret de jonction porte-fusibles DC",
            top_k=1,
            modalite="image",
        )
        if res_img:
            p_i = res_img[0]["payload"]
            print(
                f"\n [Test Recherche IMAGE] Score={res_img[0]['score']} | "
                f"Doc={p_i['document_id']} ({p_i['fichier']})\n"
                f"   -> Titre : {p_i['titre']}"
            )


if __name__ == "__main__":
    main()
