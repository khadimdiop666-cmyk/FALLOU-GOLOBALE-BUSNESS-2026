from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, jsonify, render_template_string
)

import sqlite3
import os
import uuid
import json
from datetime import date, timedelta

from functools import wraps
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

# =====================================
# CONFIGURATION
# =====================================

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "cle-temporaire-a-remplacer-en-production"
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "fallou_boutique.db")

UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

EXTENSIONS_AUTORISEES = {"jpg", "jpeg", "png", "webp"}
EXTENSIONS_VIDEO_AUTORISEES = {"mp4", "webm", "ogg"}
TAILLE_MAX_VIDEO = 80 * 1024 * 1024

CATEGORIES = [
    "Vêtements filles",
    "Vêtements garçons",
    "Chaussures"
]

STATUTS_COMMANDES = [
    "Nouvelle",
    "Confirmée",
    "En préparation",
    "Livrée",
    "Annulée"
]

MODES_PAIEMENT = [
    "Wave",
    "Orange Money",
    "Espèces"
]

ADMIN_NOM = os.environ.get("ADMIN_USERNAME", "admin")

ADMIN_MOT_DE_PASSE = os.environ.get(
    "ADMIN_PASSWORD", "Fallou2026!"
)


# =====================================
# CODES PROMO PRIVÉS
# =====================================

CODES_PROMO = {
    "FALLOU221": 10,
    "FALLOU22115": 15,
    "FALLOU22120": 20
}


def calculer_reduction_promo(code, sous_total):

    code = str(code or "").strip().upper()

    if not code:
        return {
            "valide": True,
            "code": "",
            "taux": 0,
            "montant": 0
        }

    taux = CODES_PROMO.get(code)

    if taux is None:
        return {
            "valide": False,
            "message": "Code promo invalide."
        }

    montant = round(sous_total * taux / 100)

    return {
        "valide": True,
        "code": code,
        "taux": taux,
        "montant": montant
    }


# =====================================
# CONNEXION À LA BASE DE DONNÉES
# =====================================

def get_db():
    connexion = sqlite3.connect(DATABASE)
    connexion.row_factory = sqlite3.Row
    return connexion


# =====================================
# CALCUL DES CODES PROMO
# =====================================

def calculer_code_promo(code, sous_total):

    code = str(code or "").strip().upper()

    if not code:
        return {
            "valide": True,
            "code": "",
            "pourcentage": 0,
            "reduction": 0,
            "total": sous_total
        }

    pourcentage = CODES_PROMO.get(code)

    if pourcentage is None:
        return {
            "valide": False,
            "message": "Code promotionnel invalide."
        }

    reduction = round(sous_total * pourcentage / 100)

    return {
        "valide": True,
        "code": code,
        "pourcentage": pourcentage,
        "reduction": reduction,
        "total": max(0, sous_total - reduction)
    }


def ajouter_colonne_si_absente(connexion, table, colonne, definition):

    colonnes = [
        ligne["name"]
        for ligne in connexion.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
    ]

    if colonne not in colonnes:
        connexion.execute(
            f"ALTER TABLE {table} ADD COLUMN {colonne} {definition}"
        )


# =====================================
# INITIALISATION ET MIGRATION
# =====================================

def initialiser_base():

    connexion = get_db()

    # PRODUITS
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS produits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            description TEXT,
            prix INTEGER NOT NULL,
            categorie TEXT NOT NULL,
            image TEXT,
            stock INTEGER DEFAULT 0,
            date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    ajouter_colonne_si_absente(connexion, "produits", "tailles", "TEXT DEFAULT ''")
    ajouter_colonne_si_absente(connexion, "produits", "couleurs", "TEXT DEFAULT ''")
    ajouter_colonne_si_absente(connexion, "produits", "promotion", "INTEGER DEFAULT 0")
    ajouter_colonne_si_absente(connexion, "produits", "image2", "TEXT DEFAULT ''")
    ajouter_colonne_si_absente(connexion, "produits", "image3", "TEXT DEFAULT ''")
    ajouter_colonne_si_absente(connexion, "produits", "video", "TEXT DEFAULT ''")

    # CLIENTS
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            telephone TEXT UNIQUE NOT NULL,
            mot_de_passe TEXT NOT NULL,
            date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # FAVORIS
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS favoris (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            produit_id INTEGER NOT NULL,
            UNIQUE(client_id, produit_id)
        )
    """)

    # COMMANDES
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS commandes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_nom TEXT NOT NULL,
            telephone TEXT NOT NULL,
            adresse TEXT NOT NULL,
            produits TEXT NOT NULL,
            total INTEGER NOT NULL,
            mode_paiement TEXT DEFAULT 'Espèces',
            statut TEXT DEFAULT 'Nouvelle',
            date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # COLONNES SUPPLÉMENTAIRES POUR LES COMMANDES
    ajouter_colonne_si_absente(connexion, "commandes", "mode_paiement", "TEXT DEFAULT 'Espèces'")
    ajouter_colonne_si_absente(connexion, "commandes", "code_promo", "TEXT DEFAULT ''")
    ajouter_colonne_si_absente(connexion, "commandes", "sous_total", "INTEGER DEFAULT 0")
    ajouter_colonne_si_absente(connexion, "commandes", "reduction", "INTEGER DEFAULT 0")
    ajouter_colonne_si_absente(connexion, "commandes", "taux_reduction", "INTEGER DEFAULT 0")
    ajouter_colonne_si_absente(connexion, "commandes", "pourcentage_promo", "INTEGER DEFAULT 0")

    # ADMINISTRATEURS
    connexion.execute("""
        CREATE TABLE IF NOT EXISTS administrateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_utilisateur TEXT UNIQUE NOT NULL,
            mot_de_passe TEXT NOT NULL
        )
    """)

    # AVIS
    table_avis = connexion.execute("""
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name = 'avis'
    """).fetchone()

    if table_avis is None:

        connexion.execute("""
            CREATE TABLE avis (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER,
                nom_client TEXT NOT NULL,
                telephone_client TEXT DEFAULT '',
                produit_id INTEGER NOT NULL,
                note INTEGER NOT NULL,
                commentaire TEXT NOT NULL,
                statut TEXT DEFAULT 'En attente',
                date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    else:

        colonnes_avis = [
            ligne["name"]
            for ligne in connexion.execute(
                "PRAGMA table_info(avis)"
            ).fetchall()
        ]

        if "nom_client" not in colonnes_avis:

            connexion.execute(
                "ALTER TABLE avis RENAME TO avis_ancienne_migration"
            )

            connexion.execute("""
                CREATE TABLE avis (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER,
                    nom_client TEXT NOT NULL,
                    telephone_client TEXT DEFAULT '',
                    produit_id INTEGER NOT NULL,
                    note INTEGER NOT NULL,
                    commentaire TEXT NOT NULL,
                    statut TEXT DEFAULT 'En attente',
                    date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            connexion.execute("""
                INSERT INTO avis (
                    id, client_id, nom_client, telephone_client,
                    produit_id, note, commentaire, statut, date_creation
                )
                SELECT
                    a.id,
                    a.client_id,
                    COALESCE(c.nom, 'Ancien client'),
                    COALESCE(c.telephone, ''),
                    a.produit_id,
                    a.note,
                    a.commentaire,
                    a.statut,
                    a.date_creation
                FROM avis_ancienne_migration AS a
                LEFT JOIN clients AS c ON c.id = a.client_id
            """)

            connexion.execute("DROP TABLE avis_ancienne_migration")

    # ADMINISTRATEUR INITIAL
    administrateur = connexion.execute(
        "SELECT id FROM administrateurs WHERE nom_utilisateur = ?",
        (ADMIN_NOM,)
    ).fetchone()

    if administrateur is None:

        connexion.execute("""
            INSERT INTO administrateurs
            (nom_utilisateur, mot_de_passe)
            VALUES (?, ?)
        """, (
            ADMIN_NOM,
            generate_password_hash(ADMIN_MOT_DE_PASSE)
        ))

    connexion.commit()
    connexion.close()


# =====================================
# CALCUL DU PANIER CÔTÉ SERVEUR
# =====================================

def calculer_panier_serveur(produits, code_promo=""):

    if not isinstance(produits, list) or not produits:
        return None, "Le panier est vide ou invalide."

    db = get_db()

    produits_valides = []
    sous_total = 0

    try:

        for article in produits:

            if not isinstance(article, dict):
                return None, "Un article du panier est invalide."

            try:
                produit_id = int(
                    article.get("id") or article.get("produit_id")
                )

                quantite = int(
                    article.get("quantite") or article.get("quantity") or 1
                )

            except (ValueError, TypeError):
                return None, "Identifiant ou quantité invalide."

            if produit_id <= 0 or quantite <= 0:
                return None, "Identifiant ou quantité invalide."

            produit = db.execute("""
                SELECT *
                FROM produits
                WHERE id = ?
            """, (produit_id,)).fetchone()

            if produit is None:
                return None, "Un produit du panier n'existe plus."

            stock = int(produit["stock"] or 0)

            if quantite > stock:
                return None, (
                    f"Stock insuffisant pour {produit['nom']}. "
                    f"Stock disponible : {stock}."
                )

            prix = int(produit["prix"])

            promotion_produit = int(produit["promotion"] or 0)

            if promotion_produit < 0 or promotion_produit > 100:
                promotion_produit = 0

            prix_final = round(
                prix * (100 - promotion_produit) / 100
            )

            taille = str(article.get("taille") or "").strip()
            couleur = str(article.get("couleur") or "").strip()

            tailles_disponibles = [
                t.strip()
                for t in (produit["tailles"] or "").split(",")
                if t.strip()
            ]

            couleurs_disponibles = [
                c.strip()
                for c in (produit["couleurs"] or "").split(",")
                if c.strip()
            ]

            if taille and tailles_disponibles:
                if taille not in tailles_disponibles:
                    return None, (
                        f"La taille choisie pour {produit['nom']} "
                        "n'est pas disponible."
                    )

            if couleur and couleurs_disponibles:
                if couleur not in couleurs_disponibles:
                    return None, (
                        f"La couleur choisie pour {produit['nom']} "
                        "n'est pas disponible."
                    )

            montant_article = prix_final * quantite
            sous_total += montant_article

            produits_valides.append({
                "id": produit_id,
                "nom": produit["nom"],
                "prix": prix_final,
                "quantite": quantite,
                "taille": taille,
                "couleur": couleur,
                "promotion_produit": promotion_produit,
                "total": montant_article
            })

        resultat_promo = calculer_reduction_promo(
            code_promo,
            sous_total
        )

        if not resultat_promo["valide"]:
            return None, resultat_promo["message"]

        reduction = resultat_promo["montant"]
        total = sous_total - reduction

        if total <= 0:
            return None, "Le total de la commande est invalide."

        return {
            "produits": produits_valides,
            "sous_total": sous_total,
            "code_promo": resultat_promo["code"],
            "taux_reduction": resultat_promo["taux"],
            "reduction": reduction,
            "total": total
        }, None

    finally:
        db.close()


# =====================================
# PROTECTION ADMINISTRATEUR
# =====================================

def administrateur_requis(fonction):

    @wraps(fonction)
    def decorateur(*args, **kwargs):

        if not session.get("admin_connecte"):

            flash(
                "Connectez-vous pour accéder à l'administration.",
                "warning"
            )

            return redirect(url_for("connexion"))

        return fonction(*args, **kwargs)

    return decorateur


# =====================================
# GESTION DES PHOTOS
# =====================================

def photo_autorisee(fichier):

    if not fichier or "." not in fichier.filename:
        return False

    extension = fichier.filename.rsplit(".", 1)[1].lower()

    return extension in EXTENSIONS_AUTORISEES


def enregistrer_photo(fichier):

    if not fichier or fichier.filename == "":
        return None

    if not photo_autorisee(fichier):
        return None

    extension = secure_filename(
        fichier.filename.rsplit(".", 1)[1].lower()
    )

    nom_fichier = f"{uuid.uuid4().hex}.{extension}"

    chemin = os.path.join(UPLOAD_FOLDER, nom_fichier)

    fichier.save(chemin)

    return f"uploads/{nom_fichier}"


def supprimer_fichier_photo(chemin_photo):

    if not chemin_photo:
        return

    chemin = os.path.join(BASE_DIR, "static", chemin_photo)

    if os.path.isfile(chemin):
        os.remove(chemin)


def recuperer_photos_formulaire():

    fichiers = request.files.getlist("images")

    ancienne_photo = request.files.get("image")

    if not fichiers or not any(f.filename for f in fichiers):

        fichiers = []

        if ancienne_photo and ancienne_photo.filename:
            fichiers.append(ancienne_photo)

    fichiers = [
        fichier for fichier in fichiers
        if fichier and fichier.filename
    ]

    if len(fichiers) > 3:
        return None, "Vous pouvez ajouter 3 photos maximum."

    photos = []

    for fichier in fichiers:

        if not photo_autorisee(fichier):
            return None, "Format non autorisé. Utilisez JPG, PNG ou WEBP."

        photos.append(enregistrer_photo(fichier))

    return photos, None


def photos_produit(produit):

    return [
        produit["image"] if produit["image"] else "",
        produit["image2"] if produit["image2"] else "",
        produit["image3"] if produit["image3"] else ""
    ]


# =====================================
# GESTION DES VIDÉOS
# =====================================

def video_autorisee(fichier):

    if not fichier or not fichier.filename:
        return False

    if "." not in fichier.filename:
        return False

    extension = fichier.filename.rsplit(".", 1)[1].lower()

    return extension in EXTENSIONS_VIDEO_AUTORISEES


def taille_fichier(fichier):

    try:
        position = fichier.stream.tell()
        fichier.stream.seek(0, os.SEEK_END)
        taille = fichier.stream.tell()
        fichier.stream.seek(position)

        return taille

    except (OSError, AttributeError):
        return 0


def enregistrer_video(fichier):

    if not fichier or not fichier.filename:
        return None, "Aucune vidéo sélectionnée."

    if not video_autorisee(fichier):
        return None, "Format vidéo non autorisé. Utilisez MP4, WEBM ou OGG."

    taille = taille_fichier(fichier)

    if taille > TAILLE_MAX_VIDEO:
        return None, "La vidéo dépasse la limite de 80 Mo."

    extension = secure_filename(
        fichier.filename.rsplit(".", 1)[1].lower()
    )

    nom_fichier = f"video_{uuid.uuid4().hex}.{extension}"

    chemin = os.path.join(UPLOAD_FOLDER, nom_fichier)

    fichier.save(chemin)

    return f"uploads/{nom_fichier}", None


def supprimer_fichier_video(chemin_video):

    if not chemin_video:
        return

    supprimer_fichier_photo(chemin_video)


# =====================================
# ACCUEIL ET AVIS PUBLIÉS
# =====================================

@app.route("/")
def accueil():

    connexion = get_db()

    produits = connexion.execute("""
        SELECT * FROM produits
        ORDER BY id DESC
    """).fetchall()

    avis = connexion.execute("""
        SELECT *
        FROM avis
        WHERE statut = 'Publié'
        ORDER BY date_creation DESC
    """).fetchall()

    avis_par_produit = {}

    for commentaire in avis:

        produit_id = commentaire["produit_id"]

        if produit_id not in avis_par_produit:
            avis_par_produit[produit_id] = []

        avis_par_produit[produit_id].append(commentaire)

    connexion.close()

    return render_template(
        "index.html",
        produits=produits,
        avis_par_produit=avis_par_produit
    )


# =====================================
# AJOUTER UN AVIS CLIENT
# =====================================

@app.route("/avis/ajouter/<int:produit_id>", methods=["POST"])
def ajouter_avis(produit_id):

    nom_client = request.form.get("nom_client", "").strip()
    telephone = request.form.get("telephone_client", "").strip()
    commentaire = request.form.get("commentaire", "").strip()

    try:
        note = int(request.form.get("note", "0"))
    except (ValueError, TypeError):
        note = 0

    if len(nom_client) < 2:
        flash("Veuillez saisir votre nom.", "danger")
        return redirect(url_for("accueil"))

    if note < 1 or note > 5:
        flash("Veuillez choisir une note entre 1 et 5 étoiles.", "danger")
        return redirect(url_for("accueil"))

    if len(commentaire) < 3:
        flash("Votre commentaire est trop court.", "danger")
        return redirect(url_for("accueil"))

    if len(commentaire) > 2000:
        flash("Votre commentaire est trop long.", "danger")
        return redirect(url_for("accueil"))

    db = get_db()

    produit = db.execute(
        "SELECT id FROM produits WHERE id = ?",
        (produit_id,)
    ).fetchone()

    if produit is None:
        db.close()
        flash("Cet article n'existe pas.", "danger")
        return redirect(url_for("accueil"))

    db.execute("""
        INSERT INTO avis (
            nom_client,
            telephone_client,
            produit_id,
            note,
            commentaire,
            statut
        )
        VALUES (?, ?, ?, ?, ?, 'En attente')
    """, (
        nom_client,
        telephone,
        produit_id,
        note,
        commentaire
    ))

    db.commit()
    db.close()

    flash(
        "Merci pour votre avis ! Il sera visible après validation.",
        "success"
    )

    return redirect(url_for("accueil"))


# =====================================
# VERIFIER ET CALCULER UN CODE PROMO
# =====================================

@app.route("/commande/calculer", methods=["POST"])
def calculer_commande():

    donnees = request.get_json(silent=True) or {}

    produits = donnees.get("produits") or donnees.get("items") or []
    code_promo = donnees.get("code_promo", "")

    resultat, erreur = calculer_panier_serveur(
        produits,
        code_promo
    )

    if erreur:
        return jsonify({
            "success": False,
            "message": erreur
        }), 400

    return jsonify({
        "success": True,
        "sous_total": resultat["sous_total"],
        "code_promo": resultat["code_promo"],
        "taux_reduction": resultat["taux_reduction"],
        "reduction": resultat["reduction"],
        "total": resultat["total"],
        "produits": resultat["produits"]
    })


# =====================================
# VÉRIFIER UN CODE PROMO
# =====================================

@app.route("/commande/verifier-promo", methods=["POST"])
def verifier_promo():

    donnees = request.get_json(silent=True) or {}

    code = donnees.get("code", "")

    try:
        sous_total = int(donnees.get("sous_total", 0))
    except (ValueError, TypeError):
        return jsonify({
            "success": False,
            "message": "Montant invalide."
        }), 400

    if sous_total <= 0:
        return jsonify({
            "success": False,
            "message": "Votre panier est vide."
        }), 400

    resultat = calculer_code_promo(code, sous_total)

    if not resultat["valide"]:
        return jsonify({
            "success": False,
            "message": resultat["message"]
        }), 400

    return jsonify({
        "success": True,
        "code": resultat["code"],
        "pourcentage": resultat["pourcentage"],
        "reduction": resultat["reduction"],
        "total": resultat["total"],
        "message": "Code promo appliqué avec succès !"
    })


# =====================================
# ENREGISTRER UNE COMMANDE
# =====================================

@app.route("/commande/enregistrer", methods=["POST"])
def enregistrer_commande():

    donnees = request.get_json(silent=True)

    if donnees is None:
        donnees = request.form.to_dict()

    nom = str(
        donnees.get("client_nom")
        or donnees.get("nom")
        or ""
    ).strip()

    telephone = str(
        donnees.get("telephone")
        or donnees.get("client_telephone")
        or ""
    ).strip()

    adresse = str(
        donnees.get("adresse")
        or donnees.get("client_adresse")
        or ""
    ).strip()

    mode_paiement = str(
        donnees.get("mode_paiement")
        or donnees.get("payment_method")
        or "Espèces"
    ).strip()

    produits = (
        donnees.get("produits")
        or donnees.get("items")
        or []
    )

    code_promo = donnees.get("code_promo", "")

    if isinstance(produits, str):

        try:
            produits = json.loads(produits)
        except (ValueError, TypeError):
            produits = []

    if not nom or len(nom) < 2:
        return jsonify({
            "success": False,
            "message": "Veuillez saisir un nom valide."
        }), 400

    if not telephone:
        return jsonify({
            "success": False,
            "message": "Le téléphone est obligatoire."
        }), 400

    if not adresse:
        return jsonify({
            "success": False,
            "message": "L'adresse est obligatoire."
        }), 400

    if mode_paiement not in MODES_PAIEMENT:
        return jsonify({
            "success": False,
            "message": "Choisissez un mode de paiement valide (Wave, Orange Money ou Espèces)."
        }), 400

    resultat, erreur = calculer_panier_serveur(
        produits,
        code_promo
    )

    if erreur:
        return jsonify({
            "success": False,
            "message": erreur
        }), 400

    produits_json = json.dumps(
        resultat["produits"],
        ensure_ascii=False
    )

    db = get_db()

    curseur = db.execute("""
        INSERT INTO commandes (
            client_nom,
            telephone,
            adresse,
            produits,
            total,
            mode_paiement,
            code_promo,
            sous_total,
            reduction,
            pourcentage_promo,
            taux_reduction,
            statut
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Nouvelle')
    """, (
        nom,
        telephone,
        adresse,
        produits_json,
        resultat["total"],
        mode_paiement,
        resultat["code_promo"],
        resultat["sous_total"],
        resultat["reduction"],
        resultat["taux_reduction"],
        resultat["taux_reduction"]
    ))

    commande_id = curseur.lastrowid

    db.commit()
    db.close()

    return jsonify({
        "success": True,
        "message": "Votre commande a été enregistrée.",
        "commande_id": commande_id,
        "mode_paiement": mode_paiement,
        "sous_total": resultat["sous_total"],
        "code_promo": resultat["code_promo"],
        "taux_reduction": resultat["taux_reduction"],
        "pourcentage_promo": resultat["taux_reduction"],
        "reduction": resultat["reduction"],
        "total": resultat["total"],
        "produits": resultat["produits"]
    }), 201


# =====================================
# CONNEXION ADMINISTRATEUR
# =====================================

@app.route("/connexion", methods=["GET", "POST"])
def connexion():

    if request.method == "POST":

        nom = request.form.get("nom_utilisateur", "").strip()
        mot_de_passe = request.form.get("mot_de_passe", "")

        db = get_db()

        admin = db.execute("""
            SELECT * FROM administrateurs
            WHERE nom_utilisateur = ?
        """, (nom,)).fetchone()

        db.close()

        if admin and check_password_hash(
            admin["mot_de_passe"], mot_de_passe
        ):

            session.clear()
            session["admin_connecte"] = True
            session["admin_nom"] = admin["nom_utilisateur"]

            flash("Connexion réussie !", "success")

            return redirect(url_for("administration"))

        flash("Identifiants incorrects.", "danger")

    return render_template("connexion.html")


# =====================================
# DÉCONNEXION ADMINISTRATEUR
# =====================================

@app.route("/deconnexion")
@administrateur_requis
def deconnexion():

    session.clear()

    flash("Vous êtes déconnecté.", "success")

    return redirect(url_for("connexion"))


# =====================================
# TABLEAU DE BORD ADMIN
# =====================================

@app.route("/admin")
@administrateur_requis
def administration():

    db = get_db()

    nombre_produits = db.execute(
        "SELECT COUNT(*) AS total FROM produits"
    ).fetchone()["total"]

    nombre_commandes = db.execute(
        "SELECT COUNT(*) AS total FROM commandes"
    ).fetchone()["total"]

    nombre_clients = db.execute(
        "SELECT COUNT(*) AS total FROM clients"
    ).fetchone()["total"]

    nombre_avis = db.execute(
        "SELECT COUNT(*) AS total FROM avis"
    ).fetchone()["total"]

    nombre_avis_en_attente = db.execute("""
        SELECT COUNT(*) AS total
        FROM avis
        WHERE statut = 'En attente'
    """).fetchone()["total"]

    produits = db.execute("""
        SELECT * FROM produits
        ORDER BY id DESC
    """).fetchall()

    db.close()

    return render_template(
        "admin.html",
        produits=produits,
        nombre_produits=nombre_produits,
        nombre_commandes=nombre_commandes,
        nombre_clients=nombre_clients,
        nombre_avis=nombre_avis,
        nombre_avis_en_attente=nombre_avis_en_attente
    )


# =====================================
# STATISTIQUES AVANCÉES
# =====================================

@app.route("/admin/statistiques")
@administrateur_requis
def statistiques_avancees():

    from collections import defaultdict

    db = get_db()

    aujourd_hui = date.today()
    debut_semaine = aujourd_hui - timedelta(days=aujourd_hui.weekday())
    debut_mois = aujourd_hui.replace(day=1)

    def chiffre_affaires(debut=None):

        if debut:
            resultat = db.execute("""
                SELECT COALESCE(SUM(total), 0) AS total
                FROM commandes
                WHERE statut = 'Livrée'
                AND date(date_creation) >= ?
            """, (debut.isoformat(),)).fetchone()
        else:
            resultat = db.execute("""
                SELECT COALESCE(SUM(total), 0) AS total
                FROM commandes
                WHERE statut = 'Livrée'
            """).fetchone()

        return resultat["total"] or 0

    ca_total = chiffre_affaires()
    ca_jour = chiffre_affaires(aujourd_hui)
    ca_semaine = chiffre_affaires(debut_semaine)
    ca_mois = chiffre_affaires(debut_mois)

    commandes_statuts = db.execute("""
        SELECT statut, COUNT(*) AS total
        FROM commandes
        GROUP BY statut
    """).fetchall()

    statistiques_statuts = {
        statut: 0 for statut in STATUTS_COMMANDES
    }

    for ligne in commandes_statuts:
        statistiques_statuts[ligne["statut"]] = ligne["total"]

    nombre_commandes = sum(statistiques_statuts.values())

    nombre_produits = db.execute("""
        SELECT COUNT(*) AS total
        FROM produits
    """).fetchone()["total"]

    stock_total = db.execute("""
        SELECT COALESCE(SUM(stock), 0) AS total
        FROM produits
    """).fetchone()["total"]

    produits_rupture = db.execute("""
        SELECT *
        FROM produits
        WHERE stock <= 0
        ORDER BY nom
    """).fetchall()

    produits_stock_faible = db.execute("""
        SELECT *
        FROM produits
        WHERE stock > 0 AND stock <= 5
        ORDER BY stock ASC
    """).fetchall()

    commandes_livrees = db.execute("""
        SELECT produits
        FROM commandes
        WHERE statut = 'Livrée'
    """).fetchall()

    ventes = defaultdict(lambda: {
        "nom": "",
        "quantite": 0,
        "montant": 0
    })

    for commande in commandes_livrees:

        try:
            articles = json.loads(commande["produits"])

            if not isinstance(articles, list):
                continue

            for article in articles:

                if not isinstance(article, dict):
                    continue

                produit_id = article.get("id") or article.get("produit_id")

                if produit_id is None:
                    continue

                produit_id = str(produit_id)

                quantite = int(
                    article.get("quantite", article.get("quantity", 0))
                )

                if quantite <= 0:
                    continue

                ventes[produit_id]["nom"] = article.get(
                    "nom", "Produit inconnu"
                )

                ventes[produit_id]["quantite"] += quantite

                montant = article.get("total")

                if montant is None:
                    montant = int(article.get("prix", 0)) * quantite

                ventes[produit_id]["montant"] += int(montant)

        except (ValueError, TypeError, json.JSONDecodeError):
            continue

    produits_populaires = sorted(
        ventes.values(),
        key=lambda produit: produit["quantite"],
        reverse=True
    )[:10]

    evolution_ventes = []

    for i in range(6, -1, -1):

        jour = aujourd_hui - timedelta(days=i)

        resultat = db.execute("""
            SELECT COALESCE(SUM(total), 0) AS total
            FROM commandes
            WHERE statut = 'Livrée'
            AND date(date_creation) = ?
        """, (jour.isoformat(),)).fetchone()

        evolution_ventes.append({
            "date": jour.strftime("%d/%m"),
            "total": resultat["total"] or 0
        })

    nombre_clients = db.execute("""
        SELECT COUNT(*) AS total
        FROM clients
    """).fetchone()["total"]

    nombre_avis = db.execute("""
        SELECT COUNT(*) AS total
        FROM avis
    """).fetchone()["total"]

    db.close()

    dates_graphique = [jour["date"] for jour in evolution_ventes]
    ventes_graphique = [jour["total"] for jour in evolution_ventes]
    statuts_graphique = list(statistiques_statuts.keys())
    commandes_graphique = list(statistiques_statuts.values())
    produits_graphique = [produit["nom"] for produit in produits_populaires]
    quantites_graphique = [produit["quantite"] for produit in produits_populaires]

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="fr">

    <head>
        <meta charset="UTF-8">
        <meta name="viewport"
              content="width=device-width, initial-scale=1">

        <meta name="theme-color" content="#080808">

        <title>Statistiques - FALLOU GOLOBALE BUSNESS</title>

        <style>
            * {
                box-sizing: border-box;
            }

            body {
                margin: 0;
                padding: 25px;
                background: #080808;
                color: white;
                font-family: Arial, sans-serif;
            }

            h1, h2 {
                color: #d6ad60;
            }

            .retour {
                display: inline-block;
                color: #d6ad60;
                text-decoration: none;
                margin-bottom: 25px;
            }

            .retour:hover {
                color: white;
            }

            .grille {
                display: grid;
                grid-template-columns:
                    repeat(auto-fit, minmax(210px, 1fr));
                gap: 18px;
                margin: 25px 0;
            }

            .carte {
                background: #151515;
                border: 1px solid #333;
                border-radius: 14px;
                padding: 22px;
            }

            .carte p {
                color: #aaa;
                margin-bottom: 10px;
            }

            .valeur {
                color: #d6ad60;
                font-size: 25px;
                font-weight: bold;
            }

            .section {
                background: #151515;
                border: 1px solid #333;
                border-radius: 14px;
                padding: 22px;
                margin-bottom: 22px;
                overflow-x: auto;
            }

            .graphique {
                position: relative;
                width: 100%;
                height: 350px;
                margin-top: 20px;
            }

            .graphique-petit {
                position: relative;
                width: 100%;
                max-width: 550px;
                height: 350px;
                margin: 20px auto 0;
            }

            table {
                width: 100%;
                border-collapse: collapse;
                min-width: 350px;
            }

            th, td {
                padding: 13px;
                text-align: left;
                border-bottom: 1px solid #333;
            }

            th {
                color: #d6ad60;
            }

            tr:hover {
                background: #202020;
            }

            .alerte {
                color: #ff7777;
            }

            .succes {
                color: #75e6a1;
            }

            .sous-titre {
                color: #aaa;
                font-size: 14px;
                margin-top: -8px;
            }

            @media(max-width: 600px) {
                body {
                    padding: 15px;
                }

                .valeur {
                    font-size: 21px;
                }

                .section {
                    padding: 15px;
                }

                .graphique {
                    height: 280px;
                }

                .graphique-petit {
                    height: 280px;
                }
            }
        </style>
    </head>

    <body>

        <h1>📊 STATISTIQUES AVANCÉES</h1>

        <a class="retour" href="{{ url_for('administration') }}">
            ← Retour à l'administration
        </a>

        <h2>Chiffre d'affaires</h2>

        <div class="grille">

            <div class="carte">
                <p>CA TOTAL</p>
                <div class="valeur">
                    {{ "{:,}".format(ca_total).replace(",", " ") }} FCFA
                </div>
            </div>

            <div class="carte">
                <p>AUJOURD'HUI</p>
                <div class="valeur">
                    {{ "{:,}".format(ca_jour).replace(",", " ") }} FCFA
                </div>
            </div>

            <div class="carte">
                <p>CETTE SEMAINE</p>
                <div class="valeur">
                    {{ "{:,}".format(ca_semaine).replace(",", " ") }} FCFA
                </div>
            </div>

            <div class="carte">
                <p>CE MOIS</p>
                <div class="valeur">
                    {{ "{:,}".format(ca_mois).replace(",", " ") }} FCFA
                </div>
            </div>

        </div>

        <h2>Activité de la boutique</h2>

        <div class="grille">

            <div class="carte">
                <p>COMMANDES TOTALES</p>
                <div class="valeur">{{ nombre_commandes }}</div>
            </div>

            <div class="carte">
                <p>PRODUITS</p>
                <div class="valeur">{{ nombre_produits }}</div>
            </div>

            <div class="carte">
                <p>CLIENTS INSCRITS</p>
                <div class="valeur">{{ nombre_clients }}</div>
            </div>

            <div class="carte">
                <p>AVIS CLIENTS</p>
                <div class="valeur">{{ nombre_avis }}</div>
            </div>

            <div class="carte">
                <p>UNITÉS EN STOCK</p>
                <div class="valeur">{{ stock_total }}</div>
            </div>

        </div>

        <div class="section">

            <h2>📈 Évolution du chiffre d'affaires sur 7 jours</h2>

            <p class="sous-titre">
                Seules les commandes livrées sont prises en compte.
            </p>

            <div class="graphique">
                <canvas id="graphiqueVentes"></canvas>
            </div>

        </div>

        <div class="section">

            <h2>🥧 Répartition des commandes par statut</h2>

            <div class="graphique-petit">
                <canvas id="graphiqueCommandes"></canvas>
            </div>

        </div>

        <div class="section">

            <h2>Commandes par statut</h2>

            <table>
                <tr>
                    <th>Statut</th>
                    <th>Nombre</th>
                </tr>

                {% for statut, total in statistiques_statuts.items() %}
                <tr>
                    <td>{{ statut }}</td>
                    <td>{{ total }}</td>
                </tr>
                {% endfor %}
            </table>

        </div>

        <div class="section">

            <h2>🏆 Comparaison des produits les plus vendus</h2>

            {% if produits_populaires %}

            <div class="graphique">
                <canvas id="graphiqueProduits"></canvas>
            </div>

            {% else %}

            <p>Aucune vente livrée pour le moment.</p>

            {% endif %}

        </div>

        <div class="section">

            <h2>🏆 Produits les plus vendus</h2>

            {% if produits_populaires %}

            <table>
                <tr>
                    <th>Produit</th>
                    <th>Quantité vendue</th>
                    <th>Montant des articles</th>
                </tr>

                {% for produit in produits_populaires %}

                <tr>
                    <td>{{ produit.nom }}</td>
                    <td>{{ produit.quantite }}</td>
                    <td>
                        {{ "{:,}".format(produit.montant).replace(",", " ") }}
                        FCFA
                    </td>
                </tr>

                {% endfor %}
            </table>

            {% else %}

            <p>Aucune vente livrée pour le moment.</p>

            {% endif %}

        </div>

        <div class="section">

            <h2>📦 État du stock</h2>

            <h3 class="alerte">
                Produits en rupture : {{ produits_rupture | length }}
            </h3>

            {% for produit in produits_rupture %}
                <p class="alerte">
                    {{ produit.nom }} — Rupture de stock
                </p>
            {% endfor %}

            <h3 style="color:#e9c46a">
                Stock faible : {{ produits_stock_faible | length }}
            </h3>

            {% for produit in produits_stock_faible %}
                <p>
                    {{ produit.nom }} — {{ produit.stock }} restant(s)
                </p>
            {% endfor %}

            {% if not produits_rupture and not produits_stock_faible %}
                <p class="succes">
                    Tous les produits ont un stock supérieur à 5.
                </p>
            {% endif %}

        </div>

        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>

        <script>

            const datesVentes = {{ dates_graphique | tojson }};
            const montantsVentes = {{ ventes_graphique | tojson }};

            const statutsCommandes = {{ statuts_graphique | tojson }};
            const nombresCommandes = {{ commandes_graphique | tojson }};

            const nomsProduits = {{ produits_graphique | tojson }};
            const quantitesProduits = {{ quantites_graphique | tojson }};

            function formaterFCFA(valeur) {
                return new Intl.NumberFormat("fr-FR").format(valeur) + " FCFA";
            }

            new Chart(document.getElementById("graphiqueVentes"), {

                type: "line",

                data: {
                    labels: datesVentes,

                    datasets: [{
                        label: "Chiffre d'affaires",
                        data: montantsVentes,

                        borderColor: "#d6ad60",
                        backgroundColor: "rgba(214,173,96,0.15)",

                        borderWidth: 3,
                        fill: true,
                        tension: 0.35,

                        pointBackgroundColor: "#ffffff",
                        pointBorderColor: "#d6ad60",
                        pointRadius: 5
                    }]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    interaction: {
                        intersect: false,
                        mode: "index"
                    },

                    plugins: {
                        legend: {
                            labels: {
                                color: "#ffffff"
                            }
                        },

                        tooltip: {
                            callbacks: {
                                label: function(context) {
                                    return formaterFCFA(context.raw);
                                }
                            }
                        }
                    },

                    scales: {
                        x: {
                            ticks: {
                                color: "#ffffff"
                            },
                            grid: {
                                color: "#333333"
                            }
                        },

                        y: {
                            beginAtZero: true,

                            ticks: {
                                color: "#ffffff",

                                callback: function(value) {
                                    return new Intl.NumberFormat("fr-FR")
                                        .format(value);
                                }
                            },

                            grid: {
                                color: "#333333"
                            }
                        }
                    }
                }

            });

            new Chart(document.getElementById("graphiqueCommandes"), {

                type: "doughnut",

                data: {
                    labels: statutsCommandes,

                    datasets: [{
                        label: "Commandes",

                        data: nombresCommandes,

                        backgroundColor: [
                            "#d6ad60",
                            "#16834a",
                            "#2878d0",
                            "#b42318",
                            "#8b5cf6",
                            "#e9c46a"
                        ],

                        borderColor: "#151515",
                        borderWidth: 3
                    }]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    plugins: {
                        legend: {
                            position: "bottom",

                            labels: {
                                color: "#ffffff",
                                padding: 18
                            }
                        }
                    }
                }

            });

            const zoneProduits = document.getElementById("graphiqueProduits");

            if (zoneProduits) {

                new Chart(zoneProduits, {

                    type: "bar",

                    data: {
                        labels: nomsProduits,

                        datasets: [{
                            label: "Quantités vendues",

                            data: quantitesProduits,

                            backgroundColor: "#d6ad60",
                            borderColor: "#ffffff",
                            borderWidth: 1,
                            borderRadius: 6
                        }]
                    },

                    options: {
                        indexAxis: "y",

                        responsive: true,
                        maintainAspectRatio: false,

                        plugins: {
                            legend: {
                                labels: {
                                    color: "#ffffff"
                                }
                            }
                        },

                        scales: {
                            x: {
                                beginAtZero: true,

                                ticks: {
                                    color: "#ffffff",
                                    precision: 0
                                },

                                grid: {
                                    color: "#333333"
                                }
                            },

                            y: {
                                ticks: {
                                    color: "#ffffff"
                                },

                                grid: {
                                    color: "#333333"
                                }
                            }
                        }
                    }

                });

            }

        </script>

    </body>
    </html>
    """,
    ca_total=ca_total,
    ca_jour=ca_jour,
    ca_semaine=ca_semaine,
    ca_mois=ca_mois,
    nombre_commandes=nombre_commandes,
    nombre_produits=nombre_produits,
    nombre_clients=nombre_clients,
    nombre_avis=nombre_avis,
    stock_total=stock_total,
    statistiques_statuts=statistiques_statuts,
    produits_populaires=produits_populaires,
    evolution_ventes=evolution_ventes,
    produits_rupture=produits_rupture,
    produits_stock_faible=produits_stock_faible,
    dates_graphique=dates_graphique,
    ventes_graphique=ventes_graphique,
    statuts_graphique=statuts_graphique,
    commandes_graphique=commandes_graphique,
    produits_graphique=produits_graphique,
    quantites_graphique=quantites_graphique
    )


# =====================================
# LISTE DES COMMANDES DANS ADMIN
# =====================================

@app.route("/admin/commandes")
@administrateur_requis
def administration_commandes():

    db = get_db()

    commandes = db.execute("""
        SELECT *
        FROM commandes
        ORDER BY date_creation DESC, id DESC
    """).fetchall()

    db.close()

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Commandes - FALLOU GOLOBALE BUSNESS</title>
        <style>
            * { box-sizing: border-box; }
            body {
                margin: 0;
                padding: 25px;
                background: #080808;
                color: white;
                font-family: Arial, sans-serif;
            }
            h1 { color: #d6ad60; }
            .retour {
                display: inline-block;
                margin: 15px 0 25px;
                color: #d6ad60;
                text-decoration: none;
            }
            .commande {
                background: #151515;
                border: 1px solid #333;
                border-radius: 12px;
                padding: 20px;
                margin-bottom: 18px;
            }
            .commande h2 { color: #d6ad60; }
            .total {
                color: #d6ad60;
                font-weight: bold;
                font-size: 20px;
            }
            .paiement-badge {
                display: inline-block;
                padding: 5px 10px;
                border-radius: 6px;
                background: #231f2e;
                color: #ffd166;
                font-weight: bold;
            }
            select, button {
                padding: 10px;
                border-radius: 6px;
                border: none;
                margin-top: 8px;
            }
            button {
                background: #d6ad60;
                color: black;
                font-weight: bold;
                cursor: pointer;
            }
            pre {
                white-space: pre-wrap;
                overflow-wrap: anywhere;
                color: #ddd;
                font-family: Arial, sans-serif;
            }
            .vide { color: #aaa; }
            .promo {
                color: #75e6a1;
                font-weight: bold;
            }
        </style>
    </head>
    <body>
        <h1>GESTION DES COMMANDES</h1>
        <a class="retour" href="{{ url_for('administration') }}">
            ← Retour au tableau de bord
        </a>

        {% if commandes %}
            {% for commande in commandes %}
                <div class="commande">
                    <h2>Commande #{{ commande.id }}</h2>

                    <p><strong>Client :</strong>
                        {{ commande.client_nom }}</p>

                    <p><strong>Téléphone :</strong>
                        {{ commande.telephone }}</p>

                    <p><strong>Adresse :</strong>
                        {{ commande.adresse }}</p>

                    <p><strong>Mode de paiement :</strong>
                        <span class="paiement-badge">{{ commande.mode_paiement or 'Espèces' }}</span></p>

                    <p><strong>Date :</strong>
                        {{ commande.date_creation }}</p>

                    {% if commande.code_promo %}
                        <p class="promo">
                            Code promo : {{ commande.code_promo }}
                            ({{ commande.taux_reduction }} %)
                        </p>

                        <p>
                            Sous-total :
                            {{ "{:,}".format(commande.sous_total).replace(",", " ") }}
                            FCFA
                        </p>

                        <p>
                            Réduction :
                            -{{ "{:,}".format(commande.reduction).replace(",", " ") }}
                            FCFA
                        </p>
                    {% endif %}

                    <p class="total">
                        Total :
                        {{ "{:,}".format(commande.total).replace(",", " ") }}
                        FCFA
                    </p>

                    <p><strong>Produits commandés :</strong></p>
                    <pre>{{ commande.produits }}</pre>

                    <p><strong>Statut actuel :</strong>
                        {{ commande.statut }}</p>

                    <form method="POST"
                          action="{{ url_for('modifier_statut_commande', commande_id=commande.id) }}">

                        <label>Modifier le statut :</label><br>

                        <select name="statut" required>
                            {% for statut in statuts %}
                                <option value="{{ statut }}"
                                    {% if statut == commande.statut %}selected{% endif %}>
                                    {{ statut }}
                                </option>
                            {% endfor %}
                        </select>

                        <button type="submit">Enregistrer le statut</button>
                    </form>
                </div>
            {% endfor %}
        {% else %}
            <p class="vide">Aucune commande enregistrée pour le moment.</p>
        {% endif %}
    </body>
    </html>
    """, commandes=commandes, statuts=STATUTS_COMMANDES)


# =====================================
# MODIFIER LE STATUT D'UNE COMMANDE
# =====================================

@app.route(
    "/admin/commandes/<int:commande_id>/statut",
    methods=["POST"]
)
@administrateur_requis
def modifier_statut_commande(commande_id):

    statut = request.form.get("statut", "").strip()

    if statut not in STATUTS_COMMANDES:
        flash("Statut de commande invalide.", "danger")
        return redirect(url_for("administration_commandes"))

    db = get_db()

    resultat = db.execute("""
        UPDATE commandes
        SET statut = ?
        WHERE id = ?
    """, (statut, commande_id))

    db.commit()
    db.close()

    if resultat.rowcount:
        flash("Statut de la commande modifié.", "success")
    else:
        flash("Commande introuvable.", "danger")

    return redirect(url_for("administration_commandes"))


# =====================================
# GESTION DES AVIS DANS L'ADMIN
# =====================================

@app.route("/admin/avis")
@administrateur_requis
def administration_avis():

    db = get_db()

    avis = db.execute("""
        SELECT
            avis.*,
            produits.nom AS nom_produit
        FROM avis
        LEFT JOIN produits ON produits.id = avis.produit_id
        ORDER BY
            CASE WHEN avis.statut = 'En attente' THEN 0 ELSE 1 END,
            avis.date_creation DESC
    """).fetchall()

    nombre_en_attente = db.execute("""
        SELECT COUNT(*) AS total
        FROM avis
        WHERE statut = 'En attente'
    """).fetchone()["total"]

    db.close()

    return render_template(
        "avis_admin.html",
        avis=avis,
        nombre_en_attente=nombre_en_attente
    )


# =====================================
# PUBLIER UN AVIS
# =====================================

@app.route("/admin/avis/<int:avis_id>/valider", methods=["POST"])
@administrateur_requis
def valider_avis(avis_id):

    db = get_db()

    resultat = db.execute("""
        UPDATE avis
        SET statut = 'Publié'
        WHERE id = ?
    """, (avis_id,))

    db.commit()
    db.close()

    if resultat.rowcount:
        flash("Avis publié sur la boutique.", "success")
    else:
        flash("Avis introuvable.", "danger")

    return redirect(url_for("administration_avis"))


# =====================================
# REFUSER UN AVIS
# =====================================

@app.route("/admin/avis/<int:avis_id>/refuser", methods=["POST"])
@administrateur_requis
def refuser_avis(avis_id):

    db = get_db()

    resultat = db.execute("""
        UPDATE avis
        SET statut = 'Refusé'
        WHERE id = ?
    """, (avis_id,))

    db.commit()
    db.close()

    if resultat.rowcount:
        flash("Avis refusé.", "success")
    else:
        flash("Avis introuvable.", "danger")

    return redirect(url_for("administration_avis"))


# =====================================
# SUPPRIMER UN AVIS
# =====================================

@app.route("/admin/avis/<int:avis_id>/supprimer", methods=["POST"])
@administrateur_requis
def supprimer_avis(avis_id):

    db = get_db()

    resultat = db.execute(
        "DELETE FROM avis WHERE id = ?",
        (avis_id,)
    )

    db.commit()
    db.close()

    if resultat.rowcount:
        flash("Avis supprimé définitivement.", "success")
    else:
        flash("Avis introuvable.", "danger")

    return redirect(url_for("administration_avis"))


# =====================================
# AJOUTER UN PRODUIT
# =====================================

@app.route("/admin/ajouter", methods=["GET", "POST"])
@administrateur_requis
def ajouter_produit():

    if request.method == "POST":

        nom = request.form.get("nom", "").strip()
        description = request.form.get("description", "").strip()
        categorie = request.form.get("categorie", "").strip()
        tailles = request.form.get("tailles", "").strip()
        couleurs = request.form.get("couleurs", "").strip()

        try:
            prix = int(request.form.get("prix", "0"))
            stock = int(request.form.get("stock", "0"))
            promotion = int(request.form.get("promotion", "0"))

        except ValueError:
            flash("Vérifiez les nombres saisis.", "danger")
            return redirect(url_for("ajouter_produit"))

        if not nom or categorie not in CATEGORIES:
            flash("Nom ou catégorie invalide.", "danger")
            return redirect(url_for("ajouter_produit"))

        if prix <= 0 or stock < 0 or promotion < 0 or promotion > 100:
            flash(
                "Vérifiez le prix, le stock et la promotion.",
                "danger"
            )
            return redirect(url_for("ajouter_produit"))

        photos, erreur = recuperer_photos_formulaire()

        if erreur:
            flash(erreur, "danger")
            return redirect(url_for("ajouter_produit"))

        fichier_video = request.files.get("video")
        video = ""

        if fichier_video and fichier_video.filename:
            video, erreur_video = enregistrer_video(fichier_video)

            if erreur_video:
                flash(erreur_video, "danger")
                return redirect(url_for("ajouter_produit"))

        image = photos[0] if len(photos) > 0 else ""
        image2 = photos[1] if len(photos) > 1 else ""
        image3 = photos[2] if len(photos) > 2 else ""

        db = get_db()

        db.execute("""
            INSERT INTO produits (
                nom, description, prix, categorie,
                image, image2, image3, video, stock,
                tailles, couleurs, promotion
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            nom, description, prix, categorie,
            image, image2, image3, video, stock,
            tailles, couleurs, promotion
        ))

        db.commit()
        db.close()

        flash("Produit ajouté avec succès !", "success")

        return redirect(url_for("administration"))

    return render_template(
        "ajouter_produit.html",
        categories=CATEGORIES
    )


# =====================================
# MODIFIER UN PRODUIT
# =====================================

@app.route("/admin/modifier/<int:produit_id>", methods=["GET", "POST"])
@administrateur_requis
def modifier_produit(produit_id):

    db = get_db()

    produit = db.execute(
        "SELECT * FROM produits WHERE id = ?",
        (produit_id,)
    ).fetchone()

    if produit is None:
        db.close()
        flash("Produit introuvable.", "danger")
        return redirect(url_for("administration"))

    if request.method == "POST":

        nom = request.form.get("nom", "").strip()
        description = request.form.get("description", "").strip()
        categorie = request.form.get("categorie", "").strip()
        tailles = request.form.get("tailles", "").strip()
        couleurs = request.form.get("couleurs", "").strip()

        try:
            prix = int(request.form.get("prix", "0"))
            stock = int(request.form.get("stock", "0"))
            promotion = int(request.form.get("promotion", "0"))

        except ValueError:
            db.close()
            flash("Vérifiez les nombres saisis.", "danger")
            return redirect(
                url_for("modifier_produit", produit_id=produit_id)
            )

        if not nom or categorie not in CATEGORIES:
            db.close()
            flash("Nom ou catégorie invalide.", "danger")
            return redirect(
                url_for("modifier_produit", produit_id=produit_id)
            )

        if prix <= 0 or stock < 0 or promotion < 0 or promotion > 100:
            db.close()
            flash(
                "Vérifiez le prix, le stock et la promotion.",
                "danger"
            )
            return redirect(
                url_for("modifier_produit", produit_id=produit_id)
            )

        anciennes_photos = photos_produit(produit)

        nouvelles_photos, erreur = recuperer_photos_formulaire()

        if erreur:
            db.close()
            flash(erreur, "danger")
            return redirect(
                url_for("modifier_produit", produit_id=produit_id)
            )

        anciennes_photos_a_supprimer = []

        if nouvelles_photos is not None and len(nouvelles_photos) > 0:

            photos = nouvelles_photos

            anciennes_photos_a_supprimer = [
                photo for photo in anciennes_photos if photo
            ]

            image = photos[0] if len(photos) > 0 else ""
            image2 = photos[1] if len(photos) > 1 else ""
            image3 = photos[2] if len(photos) > 2 else ""

        else:
            image = anciennes_photos[0]
            image2 = anciennes_photos[1]
            image3 = anciennes_photos[2]

        ancienne_video = produit["video"] if produit["video"] else ""
        video = ancienne_video

        supprimer_video = request.form.get("supprimer_video") == "1"
        ancienne_video_a_supprimer = ""

        if supprimer_video:
            video = ""
            ancienne_video_a_supprimer = ancienne_video

        fichier_video = request.files.get("video")

        if fichier_video and fichier_video.filename:

            nouvelle_video, erreur_video = enregistrer_video(fichier_video)

            if erreur_video:
                db.close()
                flash(erreur_video, "danger")
                return redirect(
                    url_for("modifier_produit", produit_id=produit_id)
                )

            if ancienne_video:
                ancienne_video_a_supprimer = ancienne_video

            video = nouvelle_video

        db.execute("""
            UPDATE produits
            SET nom = ?, description = ?, prix = ?,
                categorie = ?, image = ?, image2 = ?,
                image3 = ?, video = ?, stock = ?, tailles = ?,
                couleurs = ?, promotion = ?
            WHERE id = ?
        """, (
            nom, description, prix, categorie,
            image, image2, image3, video, stock,
            tailles, couleurs, promotion,
            produit_id
        ))

        db.commit()
        db.close()

        for ancienne in anciennes_photos_a_supprimer:
            supprimer_fichier_photo(ancienne)

        if ancienne_video_a_supprimer:
            supprimer_fichier_video(ancienne_video_a_supprimer)

        flash("Produit modifié avec succès !", "success")

        return redirect(url_for("administration"))

    db.close()

    return render_template(
        "modifier_produit.html",
        produit=produit,
        categories=CATEGORIES
    )


# =====================================
# SUPPRIMER UN PRODUIT
# =====================================

@app.route("/admin/supprimer/<int:produit_id>", methods=["POST"])
@administrateur_requis
def supprimer_produit(produit_id):

    db = get_db()

    produit = db.execute(
        "SELECT * FROM produits WHERE id = ?",
        (produit_id,)
    ).fetchone()

    if produit:

        db.execute(
            "DELETE FROM avis WHERE produit_id = ?",
            (produit_id,)
        )

        db.execute(
            "DELETE FROM favoris WHERE produit_id = ?",
            (produit_id,)
        )

        db.execute(
            "DELETE FROM produits WHERE id = ?",
            (produit_id,)
        )

        db.commit()

        for photo in photos_produit(produit):
            if photo:
                supprimer_fichier_photo(photo)

        if produit["video"]:
            supprimer_fichier_video(produit["video"])

        flash("Produit supprimé.", "success")

    else:
        flash("Produit introuvable.", "danger")

    db.close()

    return redirect(url_for("administration"))


# =====================================
# ERREUR : FICHIER TROP VOLUMINEUX
# =====================================

@app.errorhandler(413)
def fichier_trop_volumineux(erreur):

    return (
        "Fichier trop volumineux. Taille maximale totale : 100 Mo. "
        "Une vidéo ne doit pas dépasser 80 Mo.",
        413
    )


# =====================================
# LANCEMENT
# =====================================

initialiser_base()

if __name__ == "__main__":

    app.run(host="0.0.0.0", port=5000, debug=True)