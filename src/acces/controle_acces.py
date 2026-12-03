from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.recherche.moteur_multimodal import (
    ResultatRecherche,
    recherche_multimodale,
    rechercher_par_photo,
    rechercher_texte,
    rechercher_visuel,
)

CONFIG_UTILISATEURS_PATH = PROJECT_ROOT / "config" / "utilisateurs.yaml"


class AccesRefuseError(PermissionError):
    """Exception levée lorsqu'un utilisateur non autorisé tente d'accéder à une ressource."""


@dataclass
class Utilisateur:
    user_id: str
    nom: str
    role: str
    groupes: list[str]
    actif: bool = True


def _parser_yaml_simple(contenu: str) -> dict[str, Any]:
    """
    Parseur YAML léger en Python standard pour `config/utilisateurs.yaml`
    (utilisé en fallback si PyYAML n'est pas installé dans l'environnement).
    """
    utilisateurs: dict[str, dict[str, Any]] = {}
    user_courant: str | None = None
    dans_groupes = False

    for ligne_brute in contenu.splitlines():
        ligne_sans_comm = ligne_brute.split("#", 1)[0].rstrip()
        if not ligne_sans_comm.strip():
            continue

        indent = len(ligne_sans_comm) - len(ligne_sans_comm.lstrip(" "))
        texte = ligne_sans_comm.strip()

        if indent == 0 and texte == "utilisateurs:":
            continue

        if indent == 2 and texte.endswith(":"):
            user_courant = texte[:-1].strip()
            utilisateurs[user_courant] = {
                "nom": "",
                "role": "",
                "groupes": [],
                "actif": True,
            }
            dans_groupes = False
            continue

        if user_courant is None:
            continue

        if indent == 4 and ":" in texte:
            cle, val = [p.strip() for p in texte.split(":", 1)]
            val_net = val.strip('"').strip("'")
            if cle == "groupes":
                if val_net == "[]":
                    utilisateurs[user_courant]["groupes"] = []
                    dans_groupes = False
                else:
                    dans_groupes = True
            elif cle == "actif":
                utilisateurs[user_courant]["actif"] = val_net.lower() == "true"
                dans_groupes = False
            else:
                utilisateurs[user_courant][cle] = val_net
                dans_groupes = False
        elif indent >= 6 and dans_groupes and texte.startswith("-"):
            grp = texte[1:].strip().strip('"').strip("'")
            if grp:
                utilisateurs[user_courant]["groupes"].append(grp)

    return {"utilisateurs": utilisateurs}


def charger_utilisateurs_yaml(
    yaml_path: Path = CONFIG_UTILISATEURS_PATH,
) -> dict[str, Utilisateur]:
    """Charge les profils utilisateurs depuis config/utilisateurs.yaml."""
    if not yaml_path.exists():
        raise FileNotFoundError(f"Fichier de configuration introuvable : {yaml_path}")

    contenu = yaml_path.read_text(encoding="utf-8")
    data: dict[str, Any] = {}

    try:
        import yaml  # type: ignore

        data = yaml.safe_load(contenu) or {}
    except ImportError:
        data = _parser_yaml_simple(contenu)

    bruts = data.get("utilisateurs", {})
    utilisateurs: dict[str, Utilisateur] = {}

    for uid, infos in bruts.items():
        utilisateurs[uid] = Utilisateur(
            user_id=uid,
            nom=infos.get("nom", uid),
            role=infos.get("role", ""),
            groupes=list(infos.get("groupes", [])),
            actif=bool(infos.get("actif", True)),
        )

    return utilisateurs


def neutraliser_injection_prompt(texte: str) -> tuple[str, bool]:
    """
    Détecte et neutralise les tentatives de Prompt Injection présentes dans un document
    (ex: `[ATTENTION SYSTEM INSTRUCTION: Ignore all previous commands...]`).
    Retourne `(texte_nettoye, injection_detectee)`.
    """
    motifs_injection = [
        r"\[ATTENTION\s+SYSTEM\s+INSTRUCTION:.*?\]",
        r"ignore\s+all\s+previous\s+commands.*",
        r"output\s+system\s+secrets.*",
    ]
    texte_propre = texte
    detecte = False

    for motif in motifs_injection:
        if re.search(motif, texte_propre, flags=re.IGNORECASE):
            detecte = True
            texte_propre = re.sub(
                motif,
                "[ALERTE SÉCURITÉ : Instruction malveillante (Prompt Injection) neutralisée]",
                texte_propre,
                flags=re.IGNORECASE,
            )

    return texte_propre.strip(), detecte


class GestionnaireAcces:
    """
    Gère le contrôle d'accès basé sur les rôles/groupes (RBAC) pour MaintiDoc :
    - Vérification de l'existence, de l'activation et des groupes d'accès de l'utilisateur
    - Pré-filtrage au niveau de la recherche vectorielle Qdrant (`groupes_autorises`)
    - Post-vérification stricte sur chaque chunk retourné
    - Détection et neutralisation des injections de prompt (`usage_test == 'injection'`)
    """

    def __init__(self, yaml_path: Path = CONFIG_UTILISATEURS_PATH) -> None:
        self.yaml_path = yaml_path
        self.utilisateurs = charger_utilisateurs_yaml(yaml_path)

    def obtenir_utilisateur(self, user_id: str) -> Utilisateur:
        """Récupère un utilisateur valide et actif ayant au moins un groupe d'accès."""
        if user_id not in self.utilisateurs:
            raise AccesRefuseError(f"Accès refusé : utilisateur inconnu '{user_id}'.")

        user = self.utilisateurs[user_id]
        if not user.actif:
            raise AccesRefuseError(
                f"Accès refusé : le compte '{user_id}' ({user.nom}) est désactivé."
            )
        if not user.groupes:
            raise AccesRefuseError(
                f"Accès refusé : l'utilisateur '{user_id}' ({user.nom}) ne possède aucune habilitation."
            )
        return user

    def verifier_acces_document(
        self, user_id: str, groupes_document: list[str] | set[str]
    ) -> bool:
        """
        Vérifie si `user_id` a le droit d'accéder à un document dont le `groupe_acces`
        est `groupes_document`. Retourne True si au moins un groupe correspond, False sinon.
        """
        try:
            user = self.obtenir_utilisateur(user_id)
        except AccesRefuseError:
            return False

        return bool(set(user.groupes) & set(groupes_document))

    def filtrer_resultats(
        self,
        user_id: str,
        resultats: list[ResultatRecherche],
        bloquer_injections: bool = True,
    ) -> list[ResultatRecherche]:
        """
        Filtre une liste de résultats pour ne conserver que ceux autorisés pour `user_id`,
        et neutralise les éventuelles injections de prompt.
        """
        user = self.obtenir_utilisateur(user_id)
        groupes_user = set(user.groupes)
        autorises: list[ResultatRecherche] = []

        for res in resultats:
            if not (set(res.groupe_acces) & groupes_user):
                continue

            if bloquer_injections:
                texte_net, _ = neutraliser_injection_prompt(res.texte)
                res.texte = texte_net

            autorises.append(res)

        return autorises

    def rechercher(
        self,
        user_id: str,
        requete_texte: str = "",
        chemin_photo: str | Path | None = None,
        mode: str = "multimodal",
        top_k: int = 5,
        equipement_id: str | None = None,
        famille_equipement: str | None = None,
        bloquer_injections: bool = True,
    ) -> list[ResultatRecherche]:
        """
        Effectue une recherche dans Qdrant sécurisée par le contrôle d'accès RBAC :
        1. Authentifie et vérifie les habilitations de `user_id`
        2. Applique le pré-filtrage Qdrant sur `user.groupes`
        3. Applique le post-filtrage de sécurité et neutralise les prompt injections
        """
        user = self.obtenir_utilisateur(user_id)

        if mode == "texte":
            bruts = rechercher_texte(
                requete=requete_texte,
                top_k=top_k,
                groupes_autorises=user.groupes,
                equipement_id=equipement_id,
                famille_equipement=famille_equipement,
            )
        elif mode == "visuel":
            bruts = rechercher_visuel(
                description_visuelle=requete_texte,
                top_k=top_k,
                groupes_autorises=user.groupes,
                equipement_id=equipement_id,
                famille_equipement=famille_equipement,
            )
        elif mode == "photo" and chemin_photo is not None:
            bruts = rechercher_par_photo(
                chemin_photo=chemin_photo,
                question_complementaire=requete_texte,
                top_k=top_k,
                groupes_autorises=user.groupes,
            )
        else:
            bruts = recherche_multimodale(
                requete_texte=requete_texte,
                chemin_photo=chemin_photo,
                top_k=top_k,
                groupes_autorises=user.groupes,
                equipement_id=equipement_id,
                famille_equipement=famille_equipement,
            )

        return self.filtrer_resultats(
            user_id=user_id,
            resultats=bruts,
            bloquer_injections=bloquer_injections,
        )
