"""
Génère une page web interactive à partir des résultats du pipeline.

Sortie : docs/index.html, un fichier autonome publiable sur GitHub Pages.

Dépendance supplémentaire : pip install plotly
"""

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

def racine_du_projet():
    """Remonte depuis ce fichier jusqu'au dossier qui contient results/.

    Comme ça le script marche qu'il soit placé à la racine du dépôt ou dans src/.
    """
    dossier = Path(__file__).resolve().parent
    for candidat in [dossier] + list(dossier.parents):
        if (candidat / "results").is_dir():
            return candidat
    raise FileNotFoundError("Dossier results/ introuvable en remontant depuis le script")


BASE_DIR = racine_du_projet()
DATA_CLEAN_DIR = BASE_DIR / "data_clean"
RESULTS_DIR = BASE_DIR / "results"
DOCS_DIR = BASE_DIR / "docs"

ANNEE = 2002

PORTS_ILWU = [7597, 4977, 7598, 5605, 5263, 4489, 238, 2715, 4777]

LOCKOUT_DEBUT = "2002-09-27"
LOCKOUT_FIN = "2002-10-09"

MOIS_CALMES = [2, 3, 6]

# En deçà de ce nombre d'escales mondiales, le jour n'a pas été collecté
SEUIL_JOUR_COUVERT = 500

# Noms de colonnes dans results/composantes_connexes_2002.csv.
# Le script les affiche au lancement : si ça ne correspond pas, corrige ici.
COLONNE_NOEUDS = "nb_noeuds"
COLONNE_GEANTE = "taille_composante_geante"

COULEUR_LIGNE = "#1f4e79"
COULEUR_LOCKOUT = "#b2182b"
COULEUR_SECONDAIRE = "#e08214"


# ------------------------------------------------------------------ données

def charger_sejours():
    """Charge les séjours nettoyés avec les colonnes de date converties."""
    chemin = DATA_CLEAN_DIR / f"stays_basic_info_{ANNEE}_clean.parquet"
    df = pd.read_parquet(chemin)
    df["ARRIVAL DATE"] = pd.to_datetime(df["ARRIVAL DATE"])
    df["SAILING DATE"] = pd.to_datetime(df["SAILING DATE"])
    return df


def escales_par_jour(df, colonne_date, place_ids=None):
    """Nombre d'escales par jour, sur toute l'année.

    colonne_date vaut "ARRIVAL DATE" pour les arrivées, "SAILING DATE" pour
    les départs. Si place_ids est fourni, on ne compte que ces ports.
    """
    if place_ids is not None:
        df = df[df["PLACE ID"].isin(place_ids)]

    jours = df[colonne_date].dt.normalize()
    compte = df.groupby(jours).size()

    plage = pd.date_range(f"{ANNEE}-01-01", f"{ANNEE}-12-31", freq="D")
    compte = compte.reindex(plage, fill_value=0)
    return compte


def jours_couverts(df):
    """Masque booléen des jours effectivement collectés."""
    mondial = escales_par_jour(df, "ARRIVAL DATE")
    return mondial >= SEUIL_JOUR_COUVERT


def part_du_mondial(df, place_ids, colonne_date="ARRIVAL DATE"):
    """Part (%) du trafic mondial captée par un groupe de ports, par jour."""
    mondial = escales_par_jour(df, colonne_date)
    groupe = escales_par_jour(df, colonne_date, place_ids)

    part = 100 * groupe / mondial
    part[~jours_couverts(df)] = float("nan")
    return part


def lire_csv_resultat(nom_fichier):
    """Lit un CSV de results/ en traitant la première colonne comme un index de dates."""
    chemin = RESULTS_DIR / nom_fichier
    df = pd.read_csv(chemin)
    colonne_date = df.columns[0]
    df[colonne_date] = pd.to_datetime(df[colonne_date])
    df = df.set_index(colonne_date)
    return df


# ------------------------------------------------------------------ figures

def ajouter_bande_lockout(fig, texte="Lock-out"):
    """Surligne la période du lock-out. texte=None pour une bande sans étiquette."""
    if texte is None:
        fig.add_vrect(
            x0=LOCKOUT_DEBUT,
            x1=LOCKOUT_FIN,
            fillcolor=COULEUR_LOCKOUT,
            opacity=0.12,
            line_width=0,
        )
        return

    fig.add_vrect(
        x0=LOCKOUT_DEBUT,
        x1=LOCKOUT_FIN,
        fillcolor=COULEUR_LOCKOUT,
        opacity=0.12,
        line_width=0,
        annotation_text=texte,
        annotation_position="top left",
        annotation_font_size=12,
        annotation_font_color=COULEUR_LOCKOUT,
    )


def mise_en_forme(fig, titre, titre_y):
    fig.update_layout(
        title=dict(text=titre, font=dict(size=17)),
        yaxis_title=titre_y,
        xaxis_title=None,
        hovermode="x unified",
        plot_bgcolor="white",
        paper_bgcolor="white",
        margin=dict(l=60, r=30, t=60, b=50),
        height=420,
        font=dict(family="system-ui, sans-serif", size=13),
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
    )
    fig.update_xaxes(showgrid=True, gridcolor="#eee")
    fig.update_yaxes(showgrid=True, gridcolor="#eee")
    return fig


def figure_densite(df_sejours):
    """δ(t) sur l'année, périodes non collectées masquées."""
    densite = lire_csv_resultat(f"densite_temporelle_{ANNEE}.csv")
    serie = densite.iloc[:, 0]

    couverts = jours_couverts(df_sejours).reindex(serie.index, fill_value=False)
    serie = serie.where(couverts)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=serie.index,
        y=serie.values,
        mode="lines",
        name="Liens actifs",
        line=dict(color=COULEUR_LIGNE, width=2),
        connectgaps=False,
        hovertemplate="%{x|%d %b}<br>%{y:.0f} liens actifs<extra></extra>",
    ))

    ajouter_bande_lockout(fig)
    return mise_en_forme(fig, "Densité temporelle δ(t)", "Liens actifs")


def fenetre_entierement_collectee(couverts, debut, duree=14):
    """Vrai si les `duree` jours à partir de `debut` sont tous collectés."""
    fin = debut + pd.Timedelta(days=duree - 1)
    jours = couverts[debut:fin]
    return len(jours) == duree and jours.all()


def part_geante_par_fenetre(df_sejours):
    """Part (%) des nœuds dans la composante géante, par fenêtre de 14 jours.

    Les fenêtres à cheval sur une frontière de collecte contiennent moins de
    liens, donc un graphe artificiellement fragmenté : elles valent NaN.
    """
    comp = lire_csv_resultat(f"composantes_connexes_{ANNEE}.csv")
    print("Colonnes de composantes_connexes :", list(comp.columns))

    valeurs = 100 * comp[COLONNE_GEANTE] / comp[COLONNE_NOEUDS]

    couverts = jours_couverts(df_sejours)
    complete = [fenetre_entierement_collectee(couverts, d) for d in comp.index]
    complete = pd.Series(complete, index=comp.index)

    return valeurs.where(complete)


def fenetre_du_lockout(valeurs):
    """La fenêtre retenue qui contient le début du lock-out, ou None."""
    debut = pd.Timestamp(LOCKOUT_DEBUT)
    for date in valeurs.dropna().index:
        if date <= debut <= date + pd.Timedelta(days=13):
            return date
    return None


def figure_composantes(df_sejours):
    """Taille relative de la composante géante, par fenêtre de 14 jours.

    L'axe est volontairement dilaté : la série ne couvre qu'environ un point
    de pourcentage, et une échelle de 0 à 100 écraserait tout sur une droite.
    """
    valeurs = part_geante_par_fenetre(df_sejours)
    presentes = valeurs.dropna()

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=valeurs.index,
        y=valeurs,
        mode="lines+markers",
        name="Composante géante",
        line=dict(color=COULEUR_LIGNE, width=2),
        marker=dict(size=8),
        connectgaps=False,
        hovertemplate="Fenêtre du %{x|%d %b}<br>%{y:.2f} %% des nœuds<extra></extra>",
    ))

    date_lockout = fenetre_du_lockout(valeurs)
    if date_lockout is not None:
        fig.add_trace(go.Scatter(
            x=[date_lockout],
            y=[valeurs[date_lockout]],
            mode="markers",
            name="Fenêtre du lock-out",
            marker=dict(size=13, color=COULEUR_LOCKOUT,
                        line=dict(color="white", width=2)),
            hovertemplate="Fenêtre du lock-out<br>%{y:.2f} %% des nœuds<extra></extra>",
        ))

    ajouter_bande_lockout(fig, texte=None)

    bas = presentes.min() - 0.15
    haut = 100 + 0.10
    fig.add_annotation(
        xref="paper", yref="paper", x=0.99, y=0.04,
        text="Échelle dilatée : l'axe couvre "
             + f"{haut - bas:.1f}".replace(".", ",")
             + " point de pourcentage",
        showarrow=False, font=dict(size=11, color="#888"), align="right",
    )

    fig = mise_en_forme(fig, "Part des nœuds dans la composante géante",
                        "% des nœuds")
    fig.update_yaxes(range=[bas, haut], ticksuffix=" %")
    return fig


def figure_signal(df_sejours):
    """Part du trafic mondial captée par les ports ILWU, zoom sept-oct."""
    part = part_du_mondial(df_sejours, PORTS_ILWU)

    calme = part[part.index.month.isin(MOIS_CALMES)]
    moyenne = calme.mean()
    ecart = calme.std()

    zoom = part["2002-09-15":"2002-10-25"]

    fig = go.Figure()

    # Bande du régime normal
    fig.add_hrect(
        y0=moyenne - ecart, y1=moyenne + ecart,
        fillcolor="grey", opacity=0.13, line_width=0,
    )
    fig.add_hline(
        y=moyenne, line=dict(color="grey", dash="dash", width=1),
        annotation_text=f"Régime normal : {moyenne:.2f} %",
        annotation_position="top right",
        annotation_font_size=12,
    )

    fig.add_trace(go.Scatter(
        x=zoom.index,
        y=zoom.values,
        mode="lines+markers",
        name="Part du trafic mondial",
        line=dict(color=COULEUR_LIGNE, width=2.5),
        marker=dict(size=7),
        connectgaps=False,
        hovertemplate="%{x|%d %b}<br>%{y:.2f} %% du trafic mondial<extra></extra>",
    ))

    ajouter_bande_lockout(fig)

    fig.add_annotation(
        x="2002-10-08", y=zoom.get(pd.Timestamp("2002-10-08"), 0.28),
        text="Injonction Taft-Hartley",
        showarrow=True, arrowhead=2, ax=-60, ay=40,
        font=dict(size=12, color=COULEUR_LOCKOUT),
        arrowcolor=COULEUR_LOCKOUT,
    )

    return mise_en_forme(fig, "Part du trafic mondial captée par les ports ILWU",
                         "% du trafic mondial")


def figure_flux(df_sejours):
    """Départs et arrivées comparés sur les ports ILWU."""
    arrivees = escales_par_jour(df_sejours, "ARRIVAL DATE", PORTS_ILWU)
    departs = escales_par_jour(df_sejours, "SAILING DATE", PORTS_ILWU)

    couverts = jours_couverts(df_sejours)
    arrivees = arrivees.where(couverts)
    departs = departs.where(couverts)

    debut, fin = "2002-09-15", "2002-10-25"

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=arrivees[debut:fin].index,
        y=arrivees[debut:fin].values,
        mode="lines+markers",
        name="Arrivées",
        line=dict(color=COULEUR_LIGNE, width=2.5),
        marker=dict(size=6),
        connectgaps=False,
        hovertemplate="%{y:.0f} arrivées<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=departs[debut:fin].index,
        y=departs[debut:fin].values,
        mode="lines+markers",
        name="Départs",
        line=dict(color=COULEUR_SECONDAIRE, width=2.5),
        marker=dict(size=6),
        connectgaps=False,
        hovertemplate="%{y:.0f} départs<extra></extra>",
    ))

    ajouter_bande_lockout(fig)
    return mise_en_forme(fig, "Départs et arrivées sur les ports ILWU",
                         "Escales par jour")


# ------------------------------------------------------------------ page

GABARIT = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Détectabilité d'une perturbation portuaire, réseau maritime 2002</title>
<style>
  :root {{
    --texte: #1a1a1a;
    --gris: #666;
    --accent: #1f4e79;
    --fond: #fcfcfc;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--fond);
    color: var(--texte);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    line-height: 1.65;
  }}
  .page {{ max-width: 860px; margin: 0 auto; padding: 0 20px 80px; }}
  header {{ padding: 70px 0 40px; border-bottom: 1px solid #e3e3e3; }}
  h1 {{ font-size: 2rem; line-height: 1.25; margin: 0 0 14px; font-weight: 650; }}
  .sous-titre {{ color: var(--gris); font-size: 1.05rem; margin: 0; }}
  .meta {{ color: var(--gris); font-size: 0.9rem; margin-top: 24px; }}
  .meta a {{ color: var(--accent); }}
  .question {{
    margin: 38px 0;
    padding: 20px 24px;
    border-left: 3px solid var(--accent);
    background: #fff;
    font-size: 1.1rem;
  }}
  h2 {{
    font-size: 1.3rem;
    margin: 56px 0 6px;
    font-weight: 620;
  }}
  .etape {{
    display: inline-block;
    font-size: 0.78rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--gris);
    margin-bottom: 4px;
  }}
  p {{ margin: 14px 0; }}
  .figure {{
    background: #fff;
    border: 1px solid #e8e8e8;
    border-radius: 6px;
    padding: 8px;
    margin: 22px 0;
  }}
  .transition {{
    margin: 34px 0;
    padding: 18px 22px;
    background: #fff;
    border: 1px solid #e8e8e8;
    border-radius: 6px;
    font-size: 1rem;
  }}
  footer {{
    margin-top: 70px;
    padding-top: 28px;
    border-top: 1px solid #e3e3e3;
    color: var(--gris);
    font-size: 0.9rem;
  }}
  footer a {{ color: var(--accent); }}
  @media (max-width: 600px) {{
    h1 {{ font-size: 1.5rem; }}
    header {{ padding-top: 44px; }}
  }}
</style>
</head>
<body>
<div class="page">

<header>
  <h1>Détectabilité d'une perturbation portuaire<br>dans un réseau maritime temporel</h1>
  <p class="sous-titre">Le lock-out des ports de la côte ouest américaine, octobre 2002</p>
  <p class="meta">
    Stage de recherche au LIP6, équipe ComplexNetworks · Mohamed Ouraghene<br>
    <a href="{lien_depot}">Code et rapport sur GitHub</a>
  </p>
</header>

<div class="question">
  <strong>À quelle échelle d'observation une perturbation portuaire localisée
  devient-elle détectable dans un réseau maritime mondial ?</strong>
</div>

<p>
  Le 27 septembre 2002, l'association patronale des ports de la côte ouest américaine
  verrouille 29 terminaux en réponse à une grève du zèle du syndicat des dockers.
  La fermeture dure douze jours et prend fin le 9 octobre, après une injonction
  fédérale invoquant le Taft-Hartley Act.
</p>
<p>
  J'ai modélisé le trafic comme un <em>flot de liens</em> : un trajet entre deux ports
  n'existe pas en permanence, seulement sur l'intervalle qui sépare le départ de
  l'arrivée. Restait à savoir, sur les 877 000 mouvements enregistrés en 2002, à partir
  de quelle échelle d'observation la fermeture devient visible.
</p>

<span class="etape">Échelle 1 : le réseau mondial</span>
<h2>Les métriques globales ne voient rien</h2>
<p>
  La densité temporelle δ(t) compte les liens actifs à chaque instant. Elle ne marque
  aucune inflexion pendant la fermeture. Les interruptions de la courbe correspondent
  aux mois non collectés, la couverture des données étant partielle sur l'année.
</p>
<div class="figure">{fig_densite}</div>

<p>
  La connexité ne réagit pas davantage. Je ne garde ici que les {nb_fenetres} fenêtres de
  quatorze jours dont tous les jours sont collectés, car une fenêtre à cheval sur une
  frontière de collecte contient moins de liens et donne un graphe artificiellement
  fragmenté. Sur ces fenêtres, la plus grande composante rassemble toujours au moins
  {min_geante} % des nœuds, et celle qui couvre le lock-out atteint 100 %, la valeur
  maximale de l'année.
</p>
<div class="figure">{fig_composantes}</div>

<div class="transition">
  Ces deux résultats négatifs ne disent pas que la perturbation n'a pas eu lieu. Ils
  disent que l'échelle d'observation est inadaptée. Les ports concernés pèsent environ
  <strong>1 % du trafic mondial enregistré</strong>, et la connexité mesure l'existence
  d'un chemin, pas sa capacité : il suffit d'un seul navire pour relier deux zones, si
  bien que fermer 29 terminaux ne supprime presque jamais le dernier lien d'une paire
  de ports.
</div>

<span class="etape">Échelle 2 : les ports touchés</span>
<h2>Le signal apparaît en analyse localisée</h2>
<p>
  On mesure la part du trafic mondial captée chaque jour par les neuf principaux ports
  concernés. Rapporter au trafic mondial du même jour neutralise les variations
  d'intensité de collecte : seul un changement propre à la côte ouest fait bouger
  la courbe.
</p>
<p>
  La part recule progressivement à partir du 27 septembre et atteint son minimum le
  8 octobre, jour de l'injonction fédérale. Elle revient au régime normal dès la
  réouverture, puis le dépasse pendant quelques jours : c'est le rattrapage des navires
  accumulés au mouillage.
</p>
<div class="figure">{fig_signal}</div>

<span class="etape">Échelle 3 : la direction des flux</span>
<h2>Départs et arrivées révèlent le mécanisme</h2>
<p>
  En régime normal, les deux flux s'équilibrent : 41,0 arrivées et 38,8 départs par
  jour. Pendant la fermeture, les départs reculent de 47 % contre 25 % pour les
  arrivées.
</p>
<p>
  L'écart s'explique physiquement. La fermeture empêche immédiatement tout
  appareillage, puisqu'un navire à quai ne peut plus être chargé. Les navires déjà en
  mer, partis d'Asie une à deux semaines plus tôt, poursuivent eux leur route et
  continuent d'accoster. Le flux entrant ne décroît que progressivement, à mesure que
  les départs amont se tarissent.
</p>
<div class="figure">{fig_flux}</div>

<div class="transition">
  Cette asymétrie ne mesure pas l'ampleur de la perturbation, elle révèle son mode de
  propagation : le délai entre le blocage à la source et son effet sur les flux
  entrants.
</div>

<h2>Validation</h2>
<p>
  Deux vérifications encadrent ce résultat. Un <strong>groupe témoin</strong> de
  terminaux pétroliers de la même région, non couverts par le conflit, ne présente
  aucune baisse, ce qui écarte l'hypothèse d'un artefact de collecte régional. Un
  <strong>test de robustesse</strong> sur cinq définitions du périmètre, de 5 à 48
  ports, donne systématiquement un recul compris entre 23 % et 33 %.
</p>

<footer>
  Pipeline en Python (pandas, SciPy, NetworkX) : nettoyage, clustering spatial,
  reconstruction du flot de liens et analyse d'impact.
  Les données, de source commerciale, ne sont pas redistribuables.<br>
  <a href="{lien_depot}">Dépôt, rapport complet et limites méthodologiques</a>
</footer>

</div>
</body>
</html>
"""


def construire_page(lien_depot="https://github.com/MohamedOuraghene/stage-lip6"):
    df_sejours = charger_sejours()

    figures = {
        "fig_densite": figure_densite(df_sejours),
        "fig_composantes": figure_composantes(df_sejours),
        "fig_signal": figure_signal(df_sejours),
        "fig_flux": figure_flux(df_sejours),
    }

    # La bibliothèque JavaScript n'est embarquée qu'une fois, avec la première
    # figure. On laisse plotly choisir sa propre version : une version fixée à
    # la main risque de ne pas savoir lire les tableaux que produit plotly.py.
    html_figures = {}
    premiere = True
    for nom, fig in figures.items():
        html_figures[nom] = fig.to_html(
            full_html=False,
            include_plotlyjs="cdn" if premiere else False,
            config={"displayModeBar": False, "responsive": True},
        )
        premiere = False

    # Les chiffres du texte sont lus dans la même série que la figure, pour que
    # la prose ne puisse pas contredire le graphique.
    geante = part_geante_par_fenetre(df_sejours)

    page = GABARIT.format(
        lien_depot=lien_depot,
        nb_fenetres=int(geante.notna().sum()),
        min_geante=f"{geante.min():.1f}".replace(".", ","),
        **html_figures,
    )

    DOCS_DIR.mkdir(exist_ok=True)
    sortie = DOCS_DIR / "index.html"
    sortie.write_text(page, encoding="utf-8")

    print(f"Page générée : {sortie}")
    print(f"Taille : {sortie.stat().st_size / 1024:.0f} Ko")


if __name__ == "__main__":
    construire_page()