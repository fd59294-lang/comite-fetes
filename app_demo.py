"""Point d'entrée de la version de démonstration.

Streamlit n'accepte qu'une seule appli par fichier d'un même dépôt : la démo démarre donc
par ce fichier, qui lance exactement le même logiciel que app.py. Le mode démonstration
vient uniquement du secret [comite] backend = "demo" de l'appli de démo.
"""
import streamlit as st  # noqa: F401  (Streamlit vérifie la présence de cet import)

import app

app.main()
