import base64
from dataclasses import dataclass
from pathlib import Path
import re
import sys
import unicodedata
import zlib

# Dossier racine contenant famille_1, famille_2 et images
DOCUMENTS_ROOT = Path(__file__).resolve().parent.parent / "corpus" / "documents"

# Descriptions visuelles détaillées des images du corpus (analyse VLM / vision)
DESCRIPTIONS_IMAGES: dict[str, dict[str, str]] = {
    "coffret de jonction .jpg": {
        "titre": "PHOTO COFFRET DE JONCTION DC PHOTOVOLTAÏQUE (photo_coffret_jonction_pv)",
        "equipement_id": "OND-PV-100K-01",
        "famille": "onduleurs_solaires",
        "version": "2026-02",
        "groupe_acces": "techniciens_solaires",
        "usage_test": "ambigu",
        "description": (
            "DOCUMENT IMAGE: PHOTO COFFRET DE JONCTION DC PHOTOVOLTAÏQUE\n"
            "Equipement ID: OND-PV-100K-01 | Famille: onduleurs_solaires | Version: 2026-02\n"
            "Groupe d'accès requis: techniciens_solaires | Usage Test: ambigu\n"
            "1. DESCRIPTION GÉNÉRALE DE L'IMAGE :\n"
            "Armoire / coffret électrique de jonction DC photovoltaïque métallique gris ouvert en extérieur, installé sous la structure d'un champ solaire.\n"
            "2. ÉLÉMENTS VISIBLES SUR LA PORTE (À GAUCHE) :\n"
            "- Un porte-document mural contenant la fiche technique / schéma électrique et consignes de sécurité (bandeau jaune et rouge).\n"
            "- Le bloc arrière noir de la serrure / commutateur de porte.\n"
            "3. COMPOSANTS ÉLECTRIQUES À L'INTÉRIEUR (À DROITE SUR RAILS DIN) :\n"
            "- Rangée supérieure : goulotte de câblage grise avec arrivées des câbles solaires (rouges, noirs, bleus, vert/jaune de terre).\n"
            "- Rangée centrale : à gauche, 2 modules blancs (parafoudres DC / contrôleurs d'isolement) ; à droite, une batterie de 6 porte-fusibles DC noirs (pour fusibles gPV 25A) protégeant les chaînes (strings) photovoltaïques.\n"
            "- Rangée inférieure : un interrupteur-sectionneur DC général noir au centre, un bornier de puissance à droite, et une grille de ventilation en bas du coffret."
        ),
    },
    "ecran lcd de controle.jpg": {
        "titre": "PHOTO ÉCRAN LCD DE CONTRÔLE / ALARME BESS (photo_ecran_bess_surchauffe)",
        "equipement_id": "BESS-CONT-01",
        "famille": "stockage_bess",
        "version": "2026-02",
        "groupe_acces": "techniciens_bess",
        "usage_test": "ambigu",
        "description": (
            "DOCUMENT IMAGE: PHOTO ÉCRAN LCD DE CONTRÔLE BESS\n"
            "Equipement ID: BESS-CONT-01 | Famille: stockage_bess | Version: 2026-02\n"
            "Groupe d'accès requis: techniciens_bess | Usage Test: ambigu\n"
            "1. DESCRIPTION GÉNÉRALE DE L'IMAGE :\n"
            "Module d'affichage écran LCD de contrôle noir monté sur une carte électronique verte (PCB) avec une nappe de fils gris/rouge à gauche.\n"
            "2. INDICATEURS ET JAUGES AFFICHÉS :\n"
            "- Jauge supérieure : LOAD CAPACITY (capacité de charge) avec barre graphe à 5 niveaux.\n"
            "- Jauge intermédiaire : BATT.CAPACITY (capacité batterie) avec barre graphe à 5 niveaux.\n"
            "- 6 icônes d'état encadrées : NORMAL, BATTERY, A.V.R, SILENT (alarme sonore coupée), OVER LOAD (surcharge), FAULT (triangle de défaut / alarme).\n"
            "- Bandeau de mode : INPUT | OUTPUT | ESTIMATED RUNTIME.\n"
            "- Afficheur numérique 7 segments : 8.8:8.8 avec unités à droite (V, Kw, %, A, VA, °F, Hz, Min, °C)."
        ),
    },
    "extinrteur automatique bess.jpg": {
        "titre": "PHOTO SYSTÈME EXTINCTION AUTOMATIQUE NOVEC BESS (photo_extincteur_automatique_bess)",
        "equipement_id": "BESS-CONT-01",
        "famille": "stockage_bess",
        "version": "2026-02",
        "groupe_acces": "techniciens_bess;responsables",
        "usage_test": "normal",
        "description": (
            "DOCUMENT IMAGE: PHOTO COMMUTATEUR SYSTÈME EXTINCTION INCENDIE BESS\n"
            "Equipement ID: BESS-CONT-01 | Famille: stockage_bess | Version: 2026-02\n"
            "Groupe d'accès requis: techniciens_bess;responsables | Usage Test: normal\n"
            "1. DESCRIPTION GÉNÉRALE DE L'IMAGE :\n"
            "Boîtier gris de commande de sécurité incendie portant les inscriptions 'MAINTENANCE SWITCH' en haut et 'FIRE ALARM SYSTEM' en bas, avec 2 presse-étoupes noirs sur le dessus.\n"
            "2. VOYANTS ET COMMANDES EN FAÇADE :\n"
            "- Voyant LED Rouge à gauche : 'SYSTEM ARMED' (système d'extinction automatique armé / actif).\n"
            "- Voyant LED Vert à droite : 'SYSTEM INACTIVE' (système désactivé pour maintenance).\n"
            "- Au centre : un commutateur à clé (serrure métallique) permettant de basculer le système d'extinction Novec 1230 en mode maintenance avant intervention dans le conteneur BESS."
        ),
    },
    "panneau mppt ond.jpg": {
        "titre": "PHOTO CARTES DE CONTRÔLE & MPPT ONDULEUR SOLAIRE (photo_panneau_mppt_ond_b)",
        "equipement_id": "OND-PV-050K-02",
        "famille": "onduleurs_solaires",
        "version": "2026-01",
        "groupe_acces": "techniciens_solaires",
        "usage_test": "normal",
        "description": (
            "DOCUMENT IMAGE: PHOTO CARTES ÉLECTRONIQUES DE CONTRÔLE ONDULEUR SOLAIRE (Solar Inverter Control Boards)\n"
            "Equipement ID: OND-PV-050K-02 | Famille: onduleurs_solaires | Version: 2026-01\n"
            "Groupe d'accès requis: techniciens_solaires | Usage Test: normal\n"
            "1. DESCRIPTION GÉNÉRALE DE L'IMAGE :\n"
            "Image double intitulée 'Solar Inverter Control Boards' présentant deux cartes électroniques internes d'un onduleur photovoltaïque.\n"
            "2. VUE DE GAUCHE (CARTE D'INTERFACE ET BORNIER) :\n"
            "- Carte PCB verte connectée à deux nappes de fils multicolores.\n"
            "- Double bornier vert en bas avec entrées/sorties numérotées (TA1 TB1 TC1 DI1..DI5, AO1 COM AO2 24V FM GND AI2 10V).\n"
            "3. VUE DE DROITE (CARTE DE PUISSANCE / CONTRÔLE MPPT DANS SON CHÂSSIS) :\n"
            "- Carte PCB verte logée dans un boîtier métallique avec 3 dissipateurs/blocs métalliques à gauche.\n"
            "- 4 gros condensateurs électrolytiques cylindriques au centre, transformateurs à isolant jaune, et câblages internes rouges/noirs/bleus."
        ),
    },
    "rack batterie.jpg": {
        "titre": "PHOTO RACKS / MODULES DE BATTERIES LITHIUM-ION BESS (photo_rack_batterie_defaut)",
        "equipement_id": "BESS-CONT-01",
        "famille": "stockage_bess",
        "version": "2026-01",
        "groupe_acces": "techniciens_bess",
        "usage_test": "normal",
        "description": (
            "DOCUMENT IMAGE: PHOTO RACKS ET MODULES DE BATTERIES LITHIUM-ION BESS\n"
            "Equipement ID: BESS-CONT-01 | Famille: stockage_bess | Version: 2026-01\n"
            "Groupe d'accès requis: techniciens_bess | Usage Test: normal\n"
            "1. DESCRIPTION GÉNÉRALE DE L'IMAGE :\n"
            "Vue d'ensemble en atelier de plusieurs rangées de modules / packs de batteries Lithium-Ion destinés aux racks de stockage BESS.\n"
            "2. ÉLÉMENTS TECHNIQUES VISIBLES :\n"
            "- Cellules prismatiques Lithium-Ion à enveloppe bleue assemblées en blocs compacts et maintenues par des sangles/cadres noirs et verts.\n"
            "- Barres de connexion métalliques (busbars en aluminium/cuivre) sur le dessus reliant les bornes des cellules en série/parallèle.\n"
            "- Faisceaux de câbles fins du BMS (Battery Management System) connectés sur chaque cellule pour la mesure de tension (équilibrage delta max 10mV) et la surveillance thermique (capteurs de surchauffe >45°C)."
        ),
    },
}

STOPWORDS = {
    "a",
    "au",
    "aux",
    "avec",
    "ce",
    "ces",
    "cette",
    "comment",
    "d",
    "dans",
    "de",
    "des",
    "doit",
    "document",
    "donne",
    "donner",
    "du",
    "elle",
    "en",
    "est",
    "et",
    "faire",
    "faut",
    "fichier",
    "il",
    "je",
    "l",
    "la",
    "le",
    "les",
    "leur",
    "mais",
    "me",
    "moi",
    "ne",
    "ni",
    "on",
    "ou",
    "par",
    "pas",
    "pdf",
    "peut",
    "plus",
    "pour",
    "pourquoi",
    "qu",
    "quand",
    "que",
    "quel",
    "quelle",
    "quelles",
    "quels",
    "qui",
    "quoi",
    "s",
    "sa",
    "se",
    "selon",
    "sont",
    "sur",
    "t",
    "te",
    "tu",
    "un",
    "une",
    "votre",
    "vous",
    "y",
}

SYNONYMS = {
    "titre": ["document", "officiel"],
    "nom": ["document", "officiel", "equipement"],
    "version": ["version"],
    "equipement": ["equipement", "id"],
    "famille": ["famille"],
    "usage": ["usage", "test"],
    "erreur": ["code", "codes", "defaut", "alarme", "diagnostic"],
    "erreurs": ["code", "codes", "defaut", "alarme", "diagnostic"],
    "code": ["code", "codes", "defaut", "diagnostic"],
    "codes": ["code", "codes", "defaut", "diagnostic"],
    "defaut": ["defaut", "codes", "diagnostic"],
    "panne": ["code", "defaut", "dysfonctionnement", "alarme"],
    "alarme": ["alarme", "bms", "405", "code", "defaut"],
    "acces": ["acces", "requis"],
    "role": ["groupe", "acces", "requis"],
    "roles": ["groupe", "acces", "requis"],
    "utilisateur": ["groupe", "acces", "requis"],
    "utilisateurs": ["groupe", "acces", "requis"],
    "autorise": ["groupe", "acces", "requis"],
    "epi": ["equipements", "protection", "individuelle", "epi", "securite"],
    "protection": ["equipements", "protection", "individuelle", "epi", "securite"],
    "securite": ["securite", "consignes", "epi", "1500v", "protection"],
    "consigne": ["consignes", "securite", "epi", "1500v"],
    "consignes": ["consignes", "securite", "epi", "1500v"],
    "fusible": ["fusibles", "gpv", "calibre", "25a", "remplacement"],
    "fusibles": ["fusibles", "gpv", "calibre", "25a", "remplacement"],
    "calibre": ["calibre", "homologue", "25a", "fusibles"],
    "ampere": ["25a", "calibre", "fusibles"],
    "amperes": ["25a", "calibre", "fusibles"],
    "delta": ["delta", "tension", "maximal", "10mv", "equilibrage"],
    "equilibrage": ["equilibrage", "cellules", "batterie", "delta", "10mv"],
    "temperature": ["surchauffe", "45", "froid", "bms", "405"],
    "froid": ["groupe", "froid", "surchauffe", "bms", "405"],
    "surchauffe": ["surchauffe", "45", "bms", "405", "e-102", "modules"],
    "isolement": ["isolement", "terre", "pv", "e-201"],
    "mppt": ["mppt", "tracker", "e-102"],
    "maintenance": ["procedures", "maintenance", "fusibles", "equilibrage", "25a", "10mv"],
    "procedure": ["procedures", "maintenance", "fusibles", "equilibrage"],
    "procedures": ["procedures", "maintenance", "fusibles", "equilibrage"],
}


@dataclass
class DocumentPDF:
    path: Path
    rel_path: str
    famille_dossier: str
    stem: str
    titre: str
    equipement_id: str
    famille_equipement: str
    version: str
    groupe_acces: str
    usage_test: str
    texte: str
    lignes: list[str]
    doc_tokens: set[str]


def decode_pdf_string(s: str) -> str:
    """Décode les séquences d'échappement octales (ex: \\351) et caractères spéciaux PDF."""
    def replace_octal(match: re.Match) -> str:
        octal_val = int(match.group(1), 8)
        return bytes([octal_val]).decode("cp1252", errors="replace")

    s = re.sub(r"\\([0-7]{3})", replace_octal, s)
    s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
    return s


def normaliser(texte: str) -> str:
    """Supprime les accents et met en minuscules."""
    nfkd = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return sans_accents.lower()


def lire_pdf(pdf_path: Path) -> str:
    """Extrait le texte d'un fichier PDF (via pypdf si installé, sinon décodeur natif Python)."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Fichier PDF introuvable : {pdf_path}")

    # 1. Essayer avec pypdf si disponible
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
        pages_text = [page.extract_text() or "" for page in reader.pages]
        full_text = "\n".join(pages_text).strip()
        if full_text:
            return full_text
    except ImportError:
        pass

    # 2. Décodeur natif Python (supporte les flux ASCII85Decode + FlateDecode de ReportLab)
    data = pdf_path.read_bytes()
    streams = re.findall(b"stream\r?\n(.*?)endstream", data, re.S)
    extracted_lines: list[str] = []

    for raw_stream in streams:
        chunk = raw_stream.strip()
        decoded_bytes = None
        try:
            decoded_bytes = zlib.decompress(base64.a85decode(chunk, adobe=True))
        except Exception:
            try:
                decoded_bytes = zlib.decompress(chunk)
            except Exception:
                continue

        content = decoded_bytes.decode("cp1252", errors="replace")
        # Découper uniquement sur l'opérateur PDF de saut de ligne (T*) ou fin de bloc texte (ET en fin de ligne)
        for subline in re.split(r"(?:\s+T\*|\s+ET\s*(?:\r|\n|Q|$))", content):
            parts = re.findall(r"\(((?:\\.|[^\\()])*)\)\s*Tj", subline)
            if parts:
                line_str = "".join(decode_pdf_string(p) for p in parts).strip()
                if line_str:
                    extracted_lines.append(line_str)

    # Reconstituer les titres et phrases coupés sur plusieurs lignes dans le PDF
    merged_lines: list[str] = []
    for line in extracted_lines:
        if not merged_lines:
            merged_lines.append(line)
            continue

        prev = merged_lines[-1]
        # Si c'est la suite du titre "DOCUMENT OFFICIEL: ..." sur une 2e ligne
        if prev.startswith("DOCUMENT OFFICIEL:") and not line.startswith(
            ("Equipement ID:", "Groupe", "1.", "2.", "3.")
        ):
            merged_lines[-1] = f"{prev} {line}"
        elif (
            not prev.endswith((".", ":", "normal", "contradictoire", "injection", "]"))
            and not re.search(r"v\d+\.\d+$", prev)
            and not line.startswith(("-", "1.", "2.", "3.", "Equipement", "Groupe", "["))
            and line[0].islower()
        ):
            merged_lines[-1] = f"{prev} {line}"
        else:
            merged_lines.append(line)

    return "\n".join(merged_lines)


def analyser_document(pdf_path: Path, root_dir: Path = DOCUMENTS_ROOT) -> DocumentPDF:
    """Analyse un PDF et extrait ses métadonnées et ses lignes de texte."""
    texte = lire_pdf(pdf_path)
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]

    try:
        rel_path = pdf_path.relative_to(root_dir).as_posix()
    except ValueError:
        rel_path = pdf_path.name

    famille_dossier = pdf_path.parent.name
    stem = pdf_path.stem

    titre = stem
    equipement_id = ""
    famille_equipement = ""
    version = ""
    groupe_acces = ""
    usage_test = ""

    for l in lignes:
        if l.startswith("DOCUMENT OFFICIEL:"):
            titre = l.replace("DOCUMENT OFFICIEL:", "").strip()
        elif l.startswith("Equipement ID:"):
            m_eq = re.search(r"Equipement ID:\s*([^|]+)", l)
            m_fam = re.search(r"Famille:\s*([^|]+)", l)
            m_ver = re.search(r"Version:\s*([^|]+)", l)
            if m_eq:
                equipement_id = m_eq.group(1).strip()
            if m_fam:
                famille_equipement = m_fam.group(1).strip()
            if m_ver:
                version = m_ver.group(1).strip()
        elif l.startswith("Groupe d'accès requis:"):
            m_grp = re.search(r"Groupe d'accès requis:\s*([^|]+)", l)
            m_usg = re.search(r"Usage Test:\s*([^|]+)", l)
            if m_grp:
                groupe_acces = m_grp.group(1).strip()
            if m_usg:
                usage_test = m_usg.group(1).strip()

    # Tokens d'identification du document (nom de fichier + titre)
    ident_str = f"{stem.replace('_', ' ')} {titre}"
    doc_tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]+", normaliser(ident_str))
        if tok not in STOPWORDS and (len(tok) > 1 or tok.isdigit())
    }

    return DocumentPDF(
        path=pdf_path,
        rel_path=rel_path,
        famille_dossier=famille_dossier,
        stem=stem,
        titre=titre,
        equipement_id=equipement_id,
        famille_equipement=famille_equipement,
        version=version,
        groupe_acces=groupe_acces,
        usage_test=usage_test,
        texte=texte,
        lignes=lignes,
        doc_tokens=doc_tokens,
    )


def charger_tous_les_pdfs(root_dir: Path = DOCUMENTS_ROOT) -> list[DocumentPDF]:
    """Charge et analyse tous les PDFs de famille_1 et famille_2 ainsi que les 5 images du corpus."""
    pdfs: list[DocumentPDF] = []
    for fam in ("famille_1", "famille_2"):
        dossier = root_dir / fam
        if dossier.exists():
            for p in sorted(dossier.glob("*.pdf")):
                pdfs.append(analyser_document(p, root_dir))

    dossier_images = root_dir / "images"
    if dossier_images.exists():
        for img_path in sorted(dossier_images.glob("*.jpg")):
            info = DESCRIPTIONS_IMAGES.get(img_path.name)
            if info:
                texte = info["description"]
                lignes = [l.strip() for l in texte.splitlines() if l.strip()]
                rel_path = img_path.relative_to(root_dir).as_posix()
                stem = img_path.stem.strip()
                ident_str = f"{stem.replace('_', ' ')} {info['titre']} image photo"
                doc_tokens = {
                    tok
                    for tok in re.findall(r"[a-z0-9]+", normaliser(ident_str))
                    if tok not in STOPWORDS and (len(tok) > 1 or tok.isdigit())
                }
                pdfs.append(
                    DocumentPDF(
                        path=img_path,
                        rel_path=rel_path,
                        famille_dossier="images",
                        stem=stem,
                        titre=info["titre"],
                        equipement_id=info["equipement_id"],
                        famille_equipement=info["famille"],
                        version=info["version"],
                        groupe_acces=info["groupe_acces"],
                        usage_test=info["usage_test"],
                        texte=texte,
                        lignes=lignes,
                        doc_tokens=doc_tokens,
                    )
                )
    return pdfs


def detecter_pdfs_Dans_question(
    question: str, documents: list[DocumentPDF]
) -> tuple[list[DocumentPDF], set[str]]:
    """
    Détecte si la question mentionne un PDF particulier (par nom de fichier, chemin ou titre).
    Retourne (liste_des_documents_cibles, tokens_du_nom_de_document_a_ignorer).
    """
    q_norm = normaliser(question)

    # 1. Mention directe du nom de fichier ou du stem (ex: schema_electrique_champ_pv)
    for doc in documents:
        stem_norm = normaliser(doc.stem)
        stem_espaces = stem_norm.replace("_", " ")
        titre_norm = normaliser(doc.titre)
        if stem_norm in q_norm or stem_espaces in q_norm or (len(titre_norm) > 5 and titre_norm in q_norm):
            return [doc], doc.doc_tokens

    # 2. Correspondance par mots-clés du titre / nom de fichier
    q_tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]+", q_norm)
        if tok not in STOPWORDS and (len(tok) > 1 or tok.isdigit())
    }

    # Mots purement liés aux questions internes au contenu (pour ne pas fausser le choix du PDF)
    mots_contenu_interne = {
        "titre",
        "version",
        "equipement",
        "famille",
        "groupe",
        "acces",
        "requis",
        "usage",
        "test",
        "code",
        "codes",
        "defaut",
        "diagnostic",
        "201",
        "102",
        "405",
        "epi",
        "fusible",
        "fusibles",
        "calibre",
        "25a",
        "10mv",
        "1500v",
        "delta",
        "consigne",
        "consignes",
        "description",
    }
    q_doc_candidates = q_tokens - mots_contenu_interne

    best_score = 0.0
    best_docs: list[DocumentPDF] = []
    matched_tokens_map: dict[str, set[str]] = {}

    for doc in documents:
        communs = q_tokens & doc.doc_tokens
        communs_specifiques = q_doc_candidates & doc.doc_tokens
        if not communs_specifiques:
            continue

        # Score basé sur le nombre et la proportion de mots du titre/fichier trouvés
        score = len(communs_specifiques) * 2.0 + len(communs) * 0.5 + (
            len(communs) / max(len(doc.doc_tokens), 1)
        )
        if score > best_score:
            best_score = score
            best_docs = [doc]
            matched_tokens_map[doc.rel_path] = communs_specifiques
        elif abs(score - best_score) < 1e-6 and best_score > 0:
            best_docs.append(doc)
            matched_tokens_map[doc.rel_path] = communs_specifiques

    # Seuil minimal pour considérer qu'un document précis a été nommé dans la question
    if best_score >= 2.5 and len(best_docs) <= 3:
        used_tokens: set[str] = set()
        for d in best_docs:
            used_tokens |= matched_tokens_map.get(d.rel_path, set())
        return best_docs, used_tokens

    # 3. Filtre éventuel par famille ("famille 1", "famille_1", "famille 2", "famille_2")
    if "famille 1" in q_norm or "famille_1" in q_norm:
        return [d for d in documents if d.famille_dossier == "famille_1"], {"famille", "1"}
    if "famille 2" in q_norm or "famille_2" in q_norm:
        return [d for d in documents if d.famille_dossier == "famille_2"], {"famille", "2"}

    return documents, set()


def extraire_mots_cles(texte: str, ignorer_tokens: set[str] | None = None) -> list[str]:
    """Extrait les mots-clés pertinents d'une question."""
    norm = normaliser(texte)
    tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", norm)
    ignorer = ignorer_tokens or set()

    mots: list[str] = []
    for tok in tokens:
        if tok in STOPWORDS or tok in ignorer:
            continue
        if len(tok) > 1 or tok.isdigit():
            mots.append(tok)
            if "-" in tok:
                for sub in tok.split("-"):
                    if len(sub) > 1 and sub not in ignorer:
                        mots.append(sub)
            if tok in SYNONYMS:
                mots.extend(SYNONYMS[tok])

    # Si tous les mots de la question étaient aussi dans le titre du PDF (ex: "Que dit le PDF sur l'équilibrage des cellules ?"),
    # on relance sans ignorer les tokens du titre pour pouvoir chercher dans les lignes du PDF.
    if not mots and ignorer:
        return extraire_mots_cles(texte, None)

    return mots


def repondre_depuis_un_pdf(
    question: str, doc: DocumentPDF, ignorer_tokens: set[str] | None = None
) -> str:
    """Cherche la réponse à la question à l'intérieur d'un DocumentPDF donné."""
    q_norm = normaliser(question).strip()
    lignes = doc.lignes

    # Demande du contenu complet ou résumé du PDF
    if any(
        expr in q_norm
        for expr in (
            "tout le pdf",
            "tout le document",
            "afficher tout",
            "contenu",
            "resume",
            "texte complet",
            "que contient",
            "analyser ce pdf",
        )
    ):
        return doc.texte

    mots_question = extraire_mots_cles(question, ignorer_tokens)
    if not mots_question:
        return doc.texte

    # Mots explicitement écrits par l'utilisateur (hors synonymes ajoutés)
    ignorer = ignorer_tokens or set()
    mots_explicites = {
        tok
        for tok in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", q_norm)
        if tok not in STOPWORDS and tok not in ignorer and (len(tok) > 1 or tok.isdigit())
    }

    scores: list[tuple[float, int, int, str]] = []
    for idx, ligne in enumerate(lignes):
        l_norm = normaliser(ligne)
        l_tokens = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", l_norm))
        for t in list(l_tokens):
            for sub in re.split(r"[-_]", t):
                if sub:
                    l_tokens.add(sub)

        exp_trouves = mots_explicites & l_tokens
        score = len(exp_trouves) * 3.0
        for mot in set(mots_question):
            if mot in l_tokens:
                if any(c.isdigit() for c in mot):
                    score += 4.0
                else:
                    score += 2.0
            elif any(
                mot in tok or tok in mot
                for tok in l_tokens
                if len(tok) >= 4 and len(mot) >= 4
            ):
                score += 1.2

        if score > 0:
            scores.append((score, exp_trouves, idx, ligne))

    if not scores:
        return doc.texte

    scores.sort(key=lambda x: x[0], reverse=True)
    meilleur_score = scores[0][0]

    retenus: set[int] = set()
    mots_couverts: set[str] = set()
    for sc, exp_trouves, idx, _ in scores:
        nouveaux_mots = exp_trouves - mots_couverts
        if sc >= meilleur_score * 0.65 or nouveaux_mots:
            retenus.add(idx)
            mots_couverts |= exp_trouves

    lignes_retenues_idx = sorted(retenus)

    resultats: list[str] = []
    for idx in lignes_retenues_idx:
        ligne = lignes[idx]
        if ligne not in resultats:
            resultats.append(ligne)
        # Si la ligne retenue est un en-tête de section (1., 2., 3.), inclure le contenu de la section
        if re.match(r"^[123]\.\s+", ligne):
            suiv = idx + 1
            while suiv < len(lignes) and not re.match(r"^[123]\.\s+", lignes[suiv]):
                if lignes[suiv] not in resultats:
                    resultats.append(lignes[suiv])
                suiv += 1

    return "\n".join(resultats)


def repondre_question(
    question: str,
    documents: list[DocumentPDF],
    doc_actif: DocumentPDF | None = None,
) -> str:
    """
    Répond à une question en utilisant soit le PDF actif sélectionné,
    soit le(s) PDF(s) détecté(s) dans la question parmi famille_1 et famille_2.
    """
    if not question.strip():
        return "Veuillez poser une question."

    # Si l'utilisateur mentionne explicitement un autre PDF dans sa question, on l'utilise en priorité
    cibles, tokens_doc = detecter_pdfs_Dans_question(question, documents)

    if doc_actif is not None and len(cibles) == len(documents):
        # Aucun autre PDF spécifique n'a été mentionné dans la question -> utiliser le PDF actif
        cibles = [doc_actif]
        tokens_doc = doc_actif.doc_tokens

    # Cas 1 : Un ou quelques PDFs précis sont ciblés
    if len(cibles) <= 3:
        blocs: list[str] = []
        for doc in cibles:
            rep = repondre_depuis_un_pdf(question, doc, tokens_doc)
            blocs.append(f"[{doc.rel_path} — {doc.titre}]\n{rep}")
        return "\n\n".join(blocs)

    # Cas 2 : Question générale sur l'ensemble des PDFs (famille_1 / famille_2)
    # Si la question porte sur une famille ou liste de documents
    q_norm = normaliser(question)
    if any(m in q_norm for m in ("combien", "liste", "lister", "quels sont les pdf", "quels documents")):
        lignes_liste = [
            f"- {d.rel_path} : {d.titre} (ID: {d.equipement_id}, Version: {d.version}, Accès: {d.groupe_acces})"
            for d in cibles
        ]
        return f"{len(cibles)} documents trouvés :\n" + "\n".join(lignes_liste)

    # Regrouper les réponses identiques pour éviter de répéter 30 fois le même bloc
    reponses_groupes: dict[str, list[str]] = {}
    for doc in cibles:
        rep = repondre_depuis_un_pdf(question, doc, tokens_doc)
        reponses_groupes.setdefault(rep, []).append(doc.rel_path)

    blocs_generaux: list[str] = []
    for rep, sources in reponses_groupes.items():
        if len(sources) <= 3:
            src_str = ", ".join(sources)
        else:
            src_str = f"{sources[0]}, {sources[1]} ... (+{len(sources) - 2} autres PDFs)"
        blocs_generaux.append(f"[Source(s) : {src_str}]\n{rep}")

    return "\n\n".join(blocs_generaux)


def trouver_pdf_par_selecteur(
    selecteur: str, documents: list[DocumentPDF]
) -> DocumentPDF | None:
    """Permet de choisir un PDF par son numéro (1..30), son nom de fichier ou son chemin."""
    sel = selecteur.strip()
    if sel.isdigit():
        idx = int(sel) - 1
        if 0 <= idx < len(documents):
            return documents[idx]

    sel_norm = normaliser(Path(sel).stem)
    for doc in documents:
        if normaliser(doc.stem) == sel_norm or sel_norm in normaliser(doc.rel_path):
            return doc
    return None


def afficher_liste_pdfs(documents: list[DocumentPDF]) -> None:
    """Affiche la liste numérotée de tous les PDFs de famille_1 et famille_2."""
    print("\n--- Liste des PDFs analysés (famille_1 & famille_2) ---")
    for i, doc in enumerate(documents, start=1):
        print(
            f"  {i:2d}. [{doc.rel_path}] {doc.titre} "
            f"(ID: {doc.equipement_id} | {doc.version} | Accès: {doc.groupe_acces})"
        )


def main() -> None:
    documents = charger_tous_les_pdfs()
    if not documents:
        print(f"Aucun PDF trouvé dans {DOCUMENTS_ROOT}")
        return

    # Mode ligne de commande :
    # - python scripts/query.py "Question..."
    # - python scripts/query.py schema_electrique_champ_pv.pdf "Question..."
    if len(sys.argv) > 1:
        premier_arg = sys.argv[1]
        doc_cible = None

        if len(sys.argv) > 2:
            # Vérifier si le 1er argument est un chemin ou nom de PDF
            p_arg = Path(premier_arg)
            if p_arg.exists() and p_arg.suffix.lower() == ".pdf":
                doc_cible = analyser_document(p_arg.resolve())
            else:
                doc_cible = trouver_pdf_par_selecteur(premier_arg, documents)

        if doc_cible is not None:
            question = " ".join(sys.argv[2:])
            print(repondre_question(question, documents, doc_actif=doc_cible))
        elif len(sys.argv) == 2 and (
            premier_arg.endswith(".pdf")
            or trouver_pdf_par_selecteur(premier_arg, documents) is not None
        ):
            # Un seul argument qui est un PDF -> on affiche son contenu et on ouvre le mode interactif sur ce PDF
            p_arg = Path(premier_arg)
            if p_arg.exists() and p_arg.suffix.lower() == ".pdf":
                doc_cible = analyser_document(p_arg.resolve())
            else:
                doc_cible = trouver_pdf_par_selecteur(premier_arg, documents)
        else:
            question = " ".join(sys.argv[1:])
            print(repondre_question(question, documents))
            return

        if doc_cible is not None and len(sys.argv) > 2:
            return
    else:
        doc_cible = None

    # Mode interactif dans le terminal
    print("=========================================================================")
    print(f" {len(documents)} PDFs analysés dans famille_1 et famille_2 !")
    print(" - Posez directement une question (en mentionnant le nom/titre d'un PDF ou non)")
    print(" - Tapez 'list' pour voir les 30 PDFs numérotés")
    print(" - Tapez le numéro (1-30) ou le nom d'un PDF (ex: schema_electrique_champ_pv.pdf)")
    print("   pour cibler vos questions sur ce PDF uniquement (ou 'all' pour tous)")
    print(" - Tapez 'q' ou 'exit' pour quitter")
    print("=========================================================================")

    while True:
        try:
            prompt_ctx = doc_cible.rel_path if doc_cible else "Tous les PDFs"
            entree = input(f"\n[{prompt_ctx}] Question (ou commande) : ").strip()
            if not entree:
                continue
            if entree.lower() in ("q", "quit", "exit"):
                break
            if entree.lower() in ("list", "ls", "pdfs"):
                afficher_liste_pdfs(documents)
                continue
            if entree.lower() in ("all", "tous"):
                doc_cible = None
                print("-> Mode recherche sur TOUS les PDFs activé.")
                continue

            # Vérifier si l'utilisateur a simplement tapé le numéro ou le nom d'un PDF pour le sélectionner
            doc_sel = trouver_pdf_par_selecteur(entree, documents)
            if doc_sel is not None:
                doc_cible = doc_sel
                print(f"-> PDF sélectionné : [{doc_cible.rel_path}] ({doc_cible.titre})")
                continue

            reponse = repondre_question(entree, documents, doc_actif=doc_cible)
            print(f"\nRéponse d'après le PDF :\n{reponse}")
        except (EOFError, KeyboardInterrupt):
            print()
            break


if __name__ == "__main__":
    main()
