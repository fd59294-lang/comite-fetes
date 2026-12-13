"""Import des paiements HelloAsso (export CSV ou Excel de « Mes paiements »).

Principe :
- les colonnes sont reconnues automatiquement grâce à la liste SYNONYMES ci-dessous ;
- si une colonne n'est pas reconnue, l'utilisateur l'indique une fois : son choix est mémorisé
  (paramètre « helloasso_colonnes ») et resservira aux imports suivants ;
- chaque paiement devient une recette « Carte bancaire », avec une catégorie et une manifestation
  proposées automatiquement (modifiables avant l'import) ;
- la pièce « HA-<référence> » évite d'importer deux fois le même paiement.

Pour suivre un changement de format d'HelloAsso, il suffit d'ajouter l'intitulé dans SYNONYMES.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import unicodedata
from datetime import datetime

import pandas as pd
import streamlit as st

import metier
from commun import (backend, ecrire_parametre, journaliser, manifestations, mois_debut, operations,
                    parametre, peut_saisir, rafraichir)
from referentiel import MANIFESTATION_GENERALE, categories

CLE_MEMO = "helloasso_colonnes"
MODE = "Carte bancaire"

CHAMPS = {  # champ: (libellé affiché, obligatoire)
    "date": ("Date du paiement", True),
    "montant": ("Montant", True),
    "nom": ("Nom du payeur", False),
    "prenom": ("Prénom du payeur", False),
    "type": ("Type (adhésion, don, billetterie…)", False),
    "campagne": ("Nom du formulaire ou de la campagne", False),
    "statut": ("Statut du paiement", False),
    "reference": ("Référence ou numéro du paiement", False),
}

# Intitulés possibles, écrits en minuscules et sans accents. Les premiers sont les plus probables.
SYNONYMES = {
    "date": ["date du paiement", "date de paiement", "date paiement", "date de la commande", "date commande",
             "date"],
    "montant": ["montant du paiement", "montant paye", "montant total", "montant tarif", "montant", "total"],
    "nom": ["nom du payeur", "nom payeur", "nom de l'acheteur", "nom acheteur", "nom"],
    "prenom": ["prenom du payeur", "prenom payeur", "prenom de l'acheteur", "prenom acheteur", "prenom"],
    "type": ["type de formulaire", "type de campagne", "type de paiement", "formulaire type", "type"],
    "campagne": ["nom de la campagne", "nom du formulaire", "titre de la campagne", "campagne", "formulaire"],
    "statut": ["statut du paiement", "statut de la commande", "statut", "etat"],
    "reference": ["reference du paiement", "numero de paiement", "id paiement", "reference commande",
                  "numero de commande", "reference", "numero", "id"],
}

# Catégorie proposée selon le type ou le nom du formulaire (premier mot-clé trouvé).
REGLES_CATEGORIE = [
    (("don", "dons", "mecenat", "crowdfunding", "cagnotte"), "754"),
    (("adhesion", "cotisation", "licence", "inscription saison", "membre"), "756"),
    (("loto", "tombola", "jeu"), "7588"),
    (("emplacement", "exposant", "brocante", "stand"), "708"),
    (("boutique", "buvette", "vente", "repas sur place"), "707"),
    (("billet", "billetterie", "repas", "entree", "inscription", "evenement", "soiree", "spectacle"), "706"),
]
STATUTS_IGNORES = ("rembours", "refus", "annul", "echou", "abandon", "expir")


def _norm(texte) -> str:
    t = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", t)).strip()


def _categorie(code: str) -> str:
    return next(c for c in categories("Recette") if c.split(" — ")[0] == code)


# ------------------------------------------------------------------ lecture et reconnaissance
def lire_fichier(contenu: bytes, nom: str) -> pd.DataFrame:
    if nom.lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(contenu), dtype=str)
    else:
        df = None
        for enc in ("utf-8-sig", "latin-1"):
            try:
                df = pd.read_csv(io.BytesIO(contenu), sep=None, engine="python", dtype=str, encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if df is None:
            raise ValueError("Fichier illisible.")
    df.columns = [str(c).strip() for c in df.columns]
    return df.dropna(how="all").fillna("")


def detecter_colonnes(colonnes: list[str], memo: dict | None = None) -> dict:
    """Associe chaque champ à une colonne du fichier : mémoire d'abord, puis synonymes exacts, puis partiels."""
    memo = memo or {}
    normees = {c: _norm(c) for c in colonnes}
    choix: dict[str, str] = {}
    for champ in CHAMPS:
        if memo.get(champ) in colonnes:
            choix[champ] = memo[champ]
    for strict in (True, False):
        for champ, synonymes in SYNONYMES.items():
            if champ in choix:
                continue
            for s in synonymes:
                trouve = [c for c, n in normees.items() if c not in choix.values()
                          and (n == s if strict else (len(s) > 4 and s in n))]
                if trouve:
                    choix[champ] = trouve[0]
                    break
    return choix


def _montant(v) -> float | None:
    t = re.sub(r"[^0-9,.\-]", "", str(v))
    if t.count(",") == 1 and t.count(".") >= 1:      # 1.250,50
        t = t.replace(".", "")
    s = metier.nombres(pd.Series([t])).iloc[0]
    return None if pd.isna(s) else float(s)


def _date(v: str):
    """Accepte 15/09/2026, 15/09/2026 18:02, 2026-09-15 ou 2026-09-15T18:02:00."""
    iso = bool(re.match(r"^\s*\d{4}-\d{2}-\d{2}", v))
    return pd.to_datetime(v, dayfirst=not iso, errors="coerce")


def _categorie_auto(texte: str, defaut: str) -> str:
    n = f" {_norm(texte)} "
    for mots, code in REGLES_CATEGORIE:
        if any(f" {m}" in n for m in mots):
            return _categorie(code)
    return defaut


def _manifestation_auto(texte: str, liste: list[str], defaut: str) -> str:
    n = _norm(texte)
    for m in sorted(liste, key=len, reverse=True):
        if m != MANIFESTATION_GENERALE and _norm(m) and _norm(m) in n:
            return m
    return defaut


def analyser(df: pd.DataFrame, cols: dict, pieces_existantes: set[str], liste_manifs: list[str],
             manif_defaut: str, cat_defaut: str) -> pd.DataFrame:
    """Une ligne par paiement, avec statut : OK, Doublon, Ignoré (remboursé, refusé…) ou Erreur."""
    lignes = []
    vu: set[str] = set()
    for _, r in df.iterrows():
        val = lambda champ: str(r.get(cols.get(champ, ""), "") or "").strip()  # noqa: E731
        d = _date(val("date"))
        montant = _montant(val("montant"))
        payeur = " ".join(x for x in (val("prenom"), val("nom")) if x)
        campagne, type_ = val("campagne"), val("type")
        ref = val("reference") or hashlib.sha1(f"{val('date')}|{montant}|{payeur}|{campagne}".encode()).hexdigest()[:10]
        piece = f"HA-{ref}"
        statut, remarque = "OK", ""
        if pd.isna(d) or montant is None:
            statut, remarque = "Erreur", "date ou montant illisible"
        elif montant <= 0:
            statut, remarque = "Ignoré", "montant nul ou négatif (remboursement ?)"
        elif any(m in _norm(val("statut")) for m in STATUTS_IGNORES):
            statut, remarque = "Ignoré", f"statut « {val('statut')} »"
        elif piece in pieces_existantes or piece in vu:
            statut, remarque = "Doublon", "déjà importé"
        vu.add(piece)
        libelle = f"HelloAsso — {campagne or type_ or 'paiement en ligne'}"
        lignes.append({
            "importer": statut == "OK", "statut": statut, "remarque": remarque,
            "date": None if pd.isna(d) else d.date(), "payeur": payeur, "libelle": libelle,
            "montant": montant if montant is not None else 0.0,
            "categorie": _categorie_auto(f"{type_} {campagne}", cat_defaut),
            "manifestation": _manifestation_auto(campagne, liste_manifs, manif_defaut),
            "piece": piece,
        })
    return pd.DataFrame(lignes)


def operations_a_creer(apercu: pd.DataFrame, utilisateur: str, md: int) -> list[dict]:
    choisies = apercu[apercu["importer"] & apercu["statut"].isin(["OK", "Doublon"])]
    return [metier.nouvelle_operation(r["date"], r["manifestation"], "Recette", r["categorie"], r["libelle"],
                                      r["montant"], MODE, r["payeur"], r["piece"], utilisateur, md)
            for r in choisies.to_dict("records")]


# ------------------------------------------------------------------ écran
def page_import_helloasso():
    st.header("Importer les paiements HelloAsso")
    st.caption("Dans HelloAsso : « Mes paiements » → « Exporter ». Déposez ici le fichier obtenu (CSV ou Excel). "
               "Chaque paiement devient une recette par carte bancaire ; rien n'est enregistré sans votre validation.")
    if not peut_saisir():
        st.warning("Votre profil est en lecture seule.")
        return
    fichier = st.file_uploader("Export HelloAsso", type=["csv", "xlsx", "xls"])
    if not fichier:
        return
    try:
        df = lire_fichier(fichier.getvalue(), fichier.name)
    except Exception as e:
        st.error(f"Impossible de lire ce fichier : {e}")
        return
    if df.empty:
        st.info("Le fichier ne contient aucun paiement.")
        return

    try:
        memo = json.loads(parametre(CLE_MEMO, "{}"))
    except ValueError:
        memo = {}
    auto = detecter_colonnes(list(df.columns), memo)
    manquantes = [CHAMPS[c][0] for c, (_, oblig) in CHAMPS.items() if oblig and c not in auto]
    with st.expander("Colonnes du fichier" + (" — à compléter" if manquantes else " — reconnues automatiquement"),
                     expanded=bool(manquantes)):
        if manquantes:
            st.warning("Indiquez quelle colonne contient : " + ", ".join(manquantes) + ". Ce choix sera mémorisé.")
        options = ["(aucune)"] + list(df.columns)
        cols = {}
        grille = st.columns(2)
        for i, (champ, (libelle, oblig)) in enumerate(CHAMPS.items()):
            choix = grille[i % 2].selectbox(libelle + (" *" if oblig else ""), options,
                                            index=options.index(auto[champ]) if champ in auto else 0,
                                            key=f"ha_col_{champ}")
            if choix != "(aucune)":
                cols[champ] = choix
    if not all(c in cols for c, (_, oblig) in CHAMPS.items() if oblig):
        return

    liste = manifestations()
    c1, c2 = st.columns(2)
    manif_defaut = c1.selectbox("Manifestation si le formulaire ne correspond à aucune", liste,
                                index=liste.index(MANIFESTATION_GENERALE) if MANIFESTATION_GENERALE in liste else 0)
    cats = categories("Recette")
    cat_defaut = c2.selectbox("Catégorie si le type n'est pas reconnu", cats, index=cats.index(_categorie("756")))

    pieces = set(operations()["piece"].astype(str))
    apercu = analyser(df, cols, pieces, liste, manif_defaut, cat_defaut)
    compte = apercu["statut"].value_counts()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Prêts", int(compte.get("OK", 0)))
    m2.metric("Déjà importés", int(compte.get("Doublon", 0)))
    m3.metric("Ignorés", int(compte.get("Ignoré", 0)))
    m4.metric("En erreur", int(compte.get("Erreur", 0)))
    st.caption("Vous pouvez changer la catégorie ou la manifestation de chaque ligne, et décocher ce qu'il ne faut pas importer.")
    edite = st.data_editor(
        apercu, hide_index=True, width="stretch", key="ha_apercu",
        disabled=["statut", "remarque", "date", "payeur", "libelle", "montant", "piece"],
        column_config={
            "importer": st.column_config.CheckboxColumn("Importer"),
            "date": st.column_config.DateColumn("Date", format="DD/MM/YYYY"),
            "montant": st.column_config.NumberColumn("Montant", format="%.2f €"),
            "categorie": st.column_config.SelectboxColumn("Catégorie", options=cats, required=True),
            "manifestation": st.column_config.SelectboxColumn("Manifestation", options=liste, required=True),
            "piece": st.column_config.TextColumn("Pièce"),
        })
    a_importer = operations_a_creer(edite, st.session_state["email"], mois_debut())
    total = sum(o["montant"] for o in a_importer)
    if st.button(f"Importer {len(a_importer)} paiement(s) — {total:,.2f} €".replace(",", " ").replace(".", ","),
                 type="primary", disabled=not a_importer):
        backend().ajouter("operations", a_importer)
        nouveau_memo = {c: v for c, v in cols.items()}
        if nouveau_memo != memo:
            ecrire_parametre(CLE_MEMO, json.dumps(nouveau_memo, ensure_ascii=False))
        try:
            backend().enregistrer_fichier("Imports", f"{datetime.now():%Y-%m-%d_%Hh%M}_helloasso_{fichier.name}",
                                          fichier.getvalue(), fichier.type or "application/octet-stream")
        except Exception as e:
            st.warning(f"Import réussi, mais le fichier n'a pas pu être archivé : {e}")
        journaliser("import HelloAsso", f"{len(a_importer)} paiements depuis {fichier.name}")
        rafraichir()
        st.success(f"{len(a_importer)} paiement(s) importé(s). Le fichier d'origine est archivé dans « Imports ».")
