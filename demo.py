"""Mode démonstration : un comité des fêtes fictif, avec 3 ans d'historique.

Activé par la configuration `backend = "demo"` (section [comite] des secrets).
Chaque visiteur reçoit sa propre copie des données, en mémoire : il peut tout essayer,
rien n'est enregistré et rien n'est visible des autres visiteurs. Aucune connexion Google.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import metier
import stock as stk
from referentiel import MANIFESTATION_GENERALE, TABLES, categories
from stockage import Backend, lire_config

NOM_DEMO = "Comité des Fêtes de Vallon-sur-Brume"
VILLE = "Vallon-sur-Brume"
UTILISATEUR = "visiteur@demo"


def est_demo() -> bool:
    return str(lire_config().get("backend", "")).strip().lower() == "demo"


# ================================================================== stockage en mémoire
class BackendMemoire(Backend):
    nom = "Démonstration : données fictives, effacées à la fermeture de la page"

    def __init__(self, tables: dict[str, pd.DataFrame]):
        self.tables = {t: self._propre(t, tables.get(t, self._vide(t))) for t in TABLES}
        self.fichiers: dict[str, bytes] = {}

    @staticmethod
    def _propre(table: str, df: pd.DataFrame) -> pd.DataFrame:
        return df.reindex(columns=TABLES[table]).fillna("").astype(str).reset_index(drop=True)

    def lire(self, table):
        return self.tables[table].copy()

    def ajouter(self, table, lignes):
        if not lignes:
            return
        neuf = pd.DataFrame([self._ligne(table, l) for l in lignes], columns=TABLES[table]).astype(str)
        self.tables[table] = pd.concat([self.tables[table], neuf], ignore_index=True)

    def remplacer(self, table, df):
        self.tables[table] = self._propre(table, df)

    def supprimer_ids(self, table, ids):
        avant = len(self.tables[table])
        self.tables[table] = self.tables[table][~self.tables[table]["id"].isin(ids)].reset_index(drop=True)
        return avant - len(self.tables[table])

    def enregistrer_fichier(self, dossier, nom, contenu, mime):
        self.fichiers[f"{dossier}/{nom}"] = contenu
        return f"démonstration : « {dossier}/{nom} » (non conservé)"


def backend_demo() -> BackendMemoire:
    if "demo_backend" not in st.session_state:
        st.session_state["demo_backend"] = BackendMemoire(generer())
    return st.session_state["demo_backend"]


def reinitialiser_demo() -> None:
    st.session_state.pop("demo_backend", None)


# ================================================================== données fictives
def _cat(sens: str, code: str) -> str:
    for c in categories(sens):
        if c.split(" — ")[0] == code:
            return c
    raise KeyError(code)


MANIFS = [
    # nom, mois, jour, description
    (MANIFESTATION_GENERALE, 0, 0, "Assurance, frais bancaires, cotisations, subvention de la commune"),
    ("Repas dansant", 3, 14, "Repas, orchestre, buvette"),
    ("Brocante", 5, 18, "Emplacements, buvette, restauration"),
    ("Fête du 14 juillet", 7, 14, "Repas, feu d'artifice, bal, buvette"),
    ("Loto", 10, 12, "Cartons, lots, buvette"),
    ("Marché de Noël", 12, 7, "Exposants, buvette, animation"),
]

# Recettes et dépenses types : (sens, code, libellé, montant de base, mode, tiers)
LIGNES = {
    "Repas dansant": [
        ("Recette", "706", "Repas — réservations", 2950, "Chèque", "Participants"),
        ("Recette", "706", "Repas — entrées sur place", 380, "Espèces", "Participants"),
        ("Recette", "707", "Buvette", 640, "Espèces", ""),
        ("Dépense", "622", "Traiteur — 120 couverts", 2150, "Virement", "Traiteur Les Saveurs du Vallon"),
        ("Dépense", "622", "Orchestre", 600, "Chèque", "Orchestre Mélodie Bleue"),
        ("Dépense", "607", "Boissons buvette", 340, "Carte bancaire", "Boissons Duval"),
        ("Dépense", "651", "SACEM repas dansant", 88, "Virement", "SACEM"),
        ("Dépense", "623", "Affiches et flyers", 62, "Carte bancaire", "Imprimerie du Centre"),
    ],
    "Brocante": [
        ("Recette", "708", "Emplacements brocante", 1820, "Espèces", "Exposants"),
        ("Recette", "707", "Buvette et restauration", 1640, "Espèces", ""),
        ("Recette", "707", "Buvette — paiements carte", 560, "Carte bancaire", ""),
        ("Dépense", "607", "Boissons et alimentation", 880, "Carte bancaire", "Boissons Duval"),
        ("Dépense", "606", "Fournitures (gobelets, sacs, rubalise)", 145, "Carte bancaire", "Bricomarché"),
        ("Dépense", "623", "Panneaux et annonces", 118, "Carte bancaire", "Imprimerie du Centre"),
        ("Dépense", "637", "Arrêté d'occupation du domaine public", 35, "Chèque", f"Mairie de {VILLE}"),
        ("Dépense", "613", "Location de toilettes mobiles", 380, "Virement", "Sanitaires Services"),
    ],
    "Fête du 14 juillet": [
        ("Recette", "707", "Buvette", 2450, "Espèces", ""),
        ("Recette", "707", "Buvette — paiements carte", 780, "Carte bancaire", ""),
        ("Recette", "706", "Repas champêtre", 1480, "Espèces", "Participants"),
        ("Recette", "74", "Participation de la commune au feu d'artifice", 1200, "Virement", f"Mairie de {VILLE}"),
        ("Dépense", "622", "Feu d'artifice", 3100, "Virement", "Pyrotechnie des Monts"),
        ("Dépense", "622", "DJ et sonorisation", 520, "Chèque", "Animation Sono Plus"),
        ("Dépense", "607", "Boissons et repas", 1390, "Virement", "Boissons Duval"),
        ("Dépense", "613", "Location chapiteau", 590, "Virement", "Chapiteaux Location"),
        ("Dépense", "651", "SACEM bal du 14 juillet", 148, "Virement", "SACEM"),
        ("Dépense", "622", "Structures gonflables pour les enfants", 880, "Chèque", "Loisirs Gonflables"),
    ],
    "Loto": [
        ("Recette", "7588", "Vente des cartons", 2580, "Espèces", "Joueurs"),
        ("Recette", "707", "Buvette et pâtisseries", 690, "Espèces", ""),
        ("Dépense", "6234", "Lots (bons d'achat, électroménager)", 1750, "Carte bancaire", "Électro Vallon"),
        ("Dépense", "607", "Boissons et pâtisseries", 245, "Carte bancaire", "Boissons Duval"),
        ("Dépense", "623", "Affiches", 78, "Carte bancaire", "Imprimerie du Centre"),
    ],
    "Marché de Noël": [
        ("Recette", "708", "Emplacements exposants", 880, "Chèque", "Exposants"),
        ("Recette", "707", "Vin chaud, crêpes, buvette", 1210, "Espèces", ""),
        ("Dépense", "607", "Ingrédients et boissons", 495, "Carte bancaire", "Boissons Duval"),
        ("Dépense", "622", "Animation Père Noël", 300, "Chèque", "Animations Féeriques"),
        ("Dépense", "606", "Décorations et guirlandes", 190, "Carte bancaire", "Bricomarché"),
    ],
}

ARTICLES = [
    # clé, nom, famille, unité, prix de vente, seuil, coût d'achat, vente moyenne par fête
    ("biere_fut", "Bière pression (fût 30 L)", "Boissons", "fût", 0, 2, 92.0, 3),
    ("biere_bt", "Bière bouteille 33 cl", "Boissons", "bouteille", 2.5, 48, 0.85, 120),
    ("soda", "Soda canette 33 cl", "Boissons", "canette", 1.5, 48, 0.45, 150),
    ("eau", "Eau 50 cl", "Boissons", "bouteille", 1.0, 48, 0.22, 110),
    ("rose", "Vin rosé 75 cl", "Boissons", "bouteille", 12.0, 12, 4.10, 18),
    ("cafe", "Café dosettes", "Boissons", "pièce", 1.0, 50, 0.18, 90),
    ("chips", "Chips", "Alimentation", "sachet", 1.0, 30, 0.32, 70),
    ("saucisse", "Saucisses", "Alimentation", "kg", 0, 5, 8.90, 9),
    ("pain", "Pains hot-dog", "Alimentation", "pièce", 0, 40, 0.20, 110),
    ("gobelet", "Gobelets réutilisables", "Consommables divers", "pièce", 1.0, 100, 0.55, 40),
]

MATERIEL = [
    # clé, nom, catégorie, quantité, état, emplacement, valeur unitaire, année d'achat
    ("tables", "Tables pliantes 180 cm", "Mobilier", 40, "Bon", "Local du comité", 45, 2019),
    ("bancs", "Bancs", "Mobilier", 80, "Usé", "Local du comité", 25, 2016),
    ("chaises", "Chaises pliantes", "Mobilier", 120, "Bon", "Salle des fêtes", 12, 2021),
    ("barnum3", "Barnum 3 × 3 m", "Barnum et abri", 6, "Bon", "Local du comité", 180, 2022),
    ("barnum6", "Barnum 6 × 3 m", "Barnum et abri", 2, "À réparer", "Local du comité", 420, 2018),
    ("tireuse", "Tireuse à bière", "Cuisine et buvette", 1, "Bon", "Local du comité", 650, 2020),
    ("friteuse", "Friteuse professionnelle", "Cuisine et buvette", 2, "Bon", "Local du comité", 280, 2021),
    ("frigo", "Réfrigérateur vitrine", "Cuisine et buvette", 2, "Usé", "Salle des fêtes", 390, 2017),
    ("sono", "Sonorisation portable", "Son et lumière", 1, "Bon", "Local du comité", 850, 2023),
    ("guirlandes", "Guirlandes lumineuses 20 m", "Décoration", 10, "Bon", "Local du comité", 35, 2022),
    ("panneaux", "Panneaux de signalétique", "Signalétique", 8, "Bon", "Local du comité", 30, 2023),
]

ASSOCIATIONS = [
    ("aines", "Club des aînés", "Mme Lefèvre (présidente, fictive)", "06 00 00 00 01"),
    ("ape", "APE de l'école des Tilleuls", "M. Garnier (président, fictif)", "06 00 00 00 02"),
    ("usv", "Union sportive vallonnaise", "M. Roussel (secrétaire, fictif)", "06 00 00 00 03"),
    ("harmonie", "Harmonie municipale", "Mme Caron (présidente, fictive)", "06 00 00 00 04"),
    ("peche", "Amicale des pêcheurs", "M. Dubois (président, fictif)", "06 00 00 00 05"),
]


def _ajuster_date(annee: int, mois: int, jour: int) -> date:
    """Ramène la date au samedi le plus proche, comme une vraie fête."""
    d = date(annee, mois, min(jour, 28))
    return d + timedelta(days=(5 - d.weekday()) % 7)


def generer(aujourd_hui: date | None = None, graine: int = 2026) -> dict[str, pd.DataFrame]:
    """Trois exercices fictifs (N-2, N-1 et N jusqu'à aujourd'hui), cohérents entre eux."""
    r = random.Random(graine)
    today = aujourd_hui or date.today()
    annees = [today.year - 2, today.year - 1, today.year]
    t = {k: [] for k in TABLES}

    # ---- paramètres, utilisateur, manifestations
    t["parametres"] = [
        {"cle": "nom_association", "valeur": NOM_DEMO},
        {"cle": "mois_debut_exercice", "valeur": "1"},
        {"cle": "signataire_president", "valeur": "Claire Martin (fictive)"},
        {"cle": "signataire_tresorier", "valeur": "Paul Durand (fictif)"},
        {"cle": "signataire_secretaire", "valeur": "Sophie Bernard (fictive)"},
        {"cle": "contact_pret", "valeur": "Local du comité, rue des Écoles — 06 00 00 00 00 (fictif)"},
        {"cle": "derniere_sauvegarde", "valeur": today.isoformat()},
    ]
    for i, a in enumerate(annees):
        t["parametres"] += [
            {"cle": f"solde_debut_banque_{a}", "valeur": str(3850 + 640 * i)},
            {"cle": f"solde_debut_caisse_{a}", "valeur": str(420 + 35 * i)},
            {"cle": f"faits_{a}", "valeur": "Brocante record : plus de 120 exposants.\n"
                                            "Achat de guirlandes lumineuses pour le marché de Noël.\n"
                                            "Nouveau partenariat avec l'APE de l'école des Tilleuls."},
        ]
    t["utilisateurs"] = [{"email": UTILISATEUR, "nom": "Visiteur de la démonstration", "role": "president"}]
    t["manifestations"] = [{"nom": n, "mois": m, "actif": "oui", "description": d} for n, m, _, d in MANIFS]

    ops = t["operations"]

    def op(d: date, manif: str, sens: str, code: str, libelle: str, montant: float, mode: str, tiers: str,
           piece: str = "") -> dict:
        o = metier.nouvelle_operation(d, manif, sens, _cat(sens, code), libelle, montant, mode, tiers, piece,
                                      UTILISATEUR, 1)
        ops.append(o)
        return o

    # ---- fonctionnement général
    for a in annees:
        croissance = 1 + 0.03 * (a - annees[0])
        for d, sens, code, lib, mt, mode, tiers in [
            (date(a, 1, 20), "Recette", "756", "Cotisations des membres", 260, "Espèces", "Membres"),
            (date(a, 2, 5), "Dépense", "616", "Assurance responsabilité civile", 415, "Virement", "Assurances Mutuelles"),
            (date(a, 4, 10), "Recette", "74", "Subvention de fonctionnement", 1500, "Virement", f"Mairie de {VILLE}"),
            (date(a, 6, 2), "Recette", "754", "Don d'un commerçant", 200, "Chèque", "Boulangerie du Vallon"),
            (date(a, 9, 15), "Dépense", "626", "Timbres et téléphone", 48, "Carte bancaire", "La Poste"),
            (date(a, 3, 8), "Dépense", "606", "Petit matériel (rallonges, outillage)", 340, "Carte bancaire", "Bricomarché"),
            (date(a, 9, 27), "Dépense", "625", "Repas de remerciement des bénévoles", 680, "Chèque", "Restaurant Le Relais"),
            (date(a, 12, 10), "Dépense", "6234", "Colis de Noël des aînés", 1850, "Virement", "Épicerie fine du Vallon"),
        ]:
            if d <= today:
                op(d, MANIFESTATION_GENERALE, sens, code, lib, round(mt * croissance, 2), mode, tiers)
        for trimestre in (3, 6, 9, 12):
            d = date(a, trimestre, 28)
            if d <= today:
                op(d, MANIFESTATION_GENERALE, "Dépense", "627", f"Frais bancaires T{trimestre // 3}",
                   round(r.uniform(22, 28), 2), "Autre", "Banque")

    # ---- manifestations, stock et sorties de matériel
    articles = {}
    for cle, nom, famille, unite, prix, seuil, _, _ in ARTICLES:
        articles[cle] = metier.nouvel_id()
        t["articles"].append({"id": articles[cle], "nom": nom, "famille": famille, "unite": unite,
                              "prix_vente": prix, "seuil_alerte": seuil, "actif": "oui"})
    materiel = {}
    for cle, nom, cat, qte, etat, lieu, valeur, an in MATERIEL:
        materiel[cle] = metier.nouvel_id()
        t["materiel"].append({"id": materiel[cle], "nom": nom, "categorie": cat, "quantite": qte, "etat": etat,
                              "emplacement": lieu, "valeur_unitaire": valeur, "date_achat": f"{an}-03-01",
                              "commentaire": ""})
    stock_qte = {k: 0.0 for k in articles}
    mv = t["mouvements_stock"]
    materiel_par_fete = {"Brocante": [("tables", 20), ("barnum3", 4), ("friteuse", 1)],
                         "Fête du 14 juillet": [("tables", 30), ("bancs", 60), ("barnum6", 1), ("tireuse", 1),
                                                ("sono", 1), ("guirlandes", 6)],
                         "Marché de Noël": [("barnum3", 6), ("guirlandes", 10), ("tables", 12)]}

    for a in annees:
        croissance = 1 + 0.04 * (a - annees[0])
        for nom, mois, jour, _ in MANIFS[1:]:
            d = _ajuster_date(a, mois, jour)
            if d > today:
                continue
            piece = 0
            for sens, code, lib, base, mode, tiers in LIGNES[nom]:
                piece += 1
                montant = round(base * croissance * r.uniform(0.9, 1.1), 2)
                jour_op = d if sens == "Recette" else d - timedelta(days=r.randint(2, 12))
                op(jour_op, nom, sens, code, lib, montant, mode, tiers,
                   f"{nom[:3].upper()}-{a}-{piece:02d}" if sens == "Dépense" else "")
            # stock : achats la semaine d'avant, ventes le jour même, un peu d'offert (sorties en négatif)
            for cle, _, _, _, _, seuil, cout, vente_moy in ARTICLES:
                vendu = max(0, round(vente_moy * croissance * r.uniform(0.8, 1.2)))
                besoin = vendu + seuil - stock_qte[cle]
                if besoin > 0:
                    achat = round(besoin * 1.15)
                    mv.append(stk.mouvement(d - timedelta(days=5), articles[cle], "achat", achat, nom, UTILISATEUR,
                                            cout_unitaire=round(cout * r.uniform(0.97, 1.05), 4),
                                            commentaire="Commande fournisseur"))
                    stock_qte[cle] += achat
                mv.append(stk.mouvement(d, articles[cle], "vente", -vendu, nom, UTILISATEUR))
                stock_qte[cle] -= vendu
                if cle in ("biere_bt", "soda", "eau") and stock_qte[cle] > 6:
                    offert = r.randint(2, 6)
                    mv.append(stk.mouvement(d, articles[cle], "offert", -offert, nom, UTILISATEUR,
                                            commentaire="Bénévoles"))
                    stock_qte[cle] -= offert
            # sorties de matériel pour la fête (rendues le lendemain)
            for cle, qte in materiel_par_fete.get(nom, []):
                t["sorties_materiel"].append({
                    "id": metier.nouvel_id(), "materiel_id": materiel[cle], "quantite": qte,
                    "destination": "Manifestation", "manifestation": nom, "emprunteur": "", "contact": "",
                    "caution": "", "caution_rendue": "", "montant_location": "",
                    "date_sortie": (d - timedelta(days=1)).isoformat(),
                    "date_retour_prevue": (d + timedelta(days=1)).isoformat(),
                    "date_retour": (d + timedelta(days=1)).isoformat(), "quantite_retour": qte,
                    "etat_retour": "Bon", "commentaire": "", "saisi_par": UTILISATEUR})
    # une perte et un inventaire récents pour montrer les écarts
    mv.append(stk.mouvement(today - timedelta(days=20), articles["biere_bt"], "perte", -3, MANIFESTATION_GENERALE,
                            UTILISATEUR, commentaire="Casse au local"))
    mv.append(stk.mouvement(today - timedelta(days=10), articles["chips"], "inventaire", -4, MANIFESTATION_GENERALE,
                            UTILISATEUR, commentaire="Inventaire : écart constaté"))

    # ---- associations et prêts (rendus, un en retard, un à préparer)
    for cle, nom, contact, tel in ASSOCIATIONS:
        t["associations"].append({"id": cle, "nom": nom, "contact": contact, "telephone": tel,
                                  "email": f"{cle}@exemple.fr", "adresse": f"{VILLE}", "commentaire": "",
                                  "actif": "oui"})
    compteur: dict[int, int] = {}

    def pret(asso: str, debut: date, fin: date, statut: str, lignes: list[tuple[str, int]],
             caution: float = 0, location: float = 0) -> None:
        compteur[debut.year] = compteur.get(debut.year, 0) + 1
        pid = metier.nouvel_id()
        op_id = ""
        if location and debut <= today:
            op_id = op(debut, MANIFESTATION_GENERALE, "Recette", "7083", f"Location de matériel — {asso}",
                       location, "Chèque", dict((c, n) for c, n, _, _ in ASSOCIATIONS)[asso])["id"]
        rendu = statut == "rendu"
        t["prets"].append({
            "id": pid, "numero": f"P-{debut.year}-{compteur[debut.year]:03d}", "association_id": asso,
            "statut": statut, "date_debut": debut.isoformat(), "date_fin_prevue": fin.isoformat(),
            "date_depart": debut.isoformat() if statut in ("en_cours", "rendu") else "",
            "date_retour": fin.isoformat() if rendu else "", "caution": caution,
            "caution_rendue": "oui" if rendu and caution else "", "montant_location": location,
            "operation_id": op_id, "commentaire": "", "cree_par": UTILISATEUR,
            "cree_le": datetime.combine(debut - timedelta(days=7), datetime.min.time()).strftime("%Y-%m-%d %H:%M:%S")})
        for cle, q in lignes:
            t["prets_lignes"].append({"id": metier.nouvel_id(), "pret_id": pid, "materiel_id": materiel[cle],
                                      "quantite": q, "etat_depart": "Bon",
                                      "quantite_rendue": q if rendu else "", "etat_retour": "Bon" if rendu else ""})

    passes = [("aines", -300, 2, [("tables", 10), ("chaises", 60)], 0, 0),
              ("ape", -220, 3, [("barnum3", 2), ("tables", 8)], 100, 0),
              ("usv", -150, 2, [("sono", 1)], 200, 30),
              ("harmonie", -90, 1, [("chaises", 80)], 0, 0),
              ("ape", -45, 2, [("friteuse", 1), ("tables", 6)], 100, 0)]
    for asso, decalage, duree, lignes, caution, location in passes:
        debut = today + timedelta(days=decalage)
        pret(asso, debut, debut + timedelta(days=duree), "rendu", lignes, caution, location)
    pret("peche", today - timedelta(days=9), today - timedelta(days=3), "en_cours",
         [("barnum3", 1), ("tables", 4)], 100, 0)                                     # en retard
    pret("usv", today + timedelta(days=4), today + timedelta(days=6), "reserve",
         [("tables", 12), ("bancs", 24), ("tireuse", 1)], 150, 40)                    # à préparer

    # ---- prévisionnel de l'exercice en cours : réalisé N-1 + 3 %
    df_ops = metier.typer_operations(pd.DataFrame(ops))
    precedent = df_ops[df_ops["exercice"] == annees[1]]
    for nom, *_ in MANIFS:
        x = precedent[precedent["manifestation"] == nom]
        rec = round(x.loc[x["sens"] == "Recette", "montant"].sum() * 1.03)
        dep = round(x.loc[x["sens"] == "Dépense", "montant"].sum() * 1.03)
        t["previsionnel"].append({"exercice": annees[2], "manifestation": nom, "recettes": rec, "depenses": dep,
                                  "commentaire": "Réalisé de l'an dernier + 3 %",
                                  "maj_le": f"{annees[2]}-01-15 20:30"})

    t["journal"] = [{"horodatage": f"{today:%Y-%m-%d} 08:00:00", "utilisateur": UTILISATEUR,
                     "action": "démonstration", "detail": "Données fictives générées"}]
    return {k: pd.DataFrame(v, columns=TABLES[k]) for k, v in t.items()}
