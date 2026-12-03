# Édition publique restreinte

La démo reste un atelier pédagogique et de diagnostic. Ce dossier construit la
seule partie du dépôt que GitHub Pages doit servir : les trois pages et les
preuves du dossier signé. Le reste du dépôt (documents, `references/`, code,
tests) n'est pas publié par Pages ; il reste visible sur GitHub, avec son
historique.

## Ce qui est servi

| Fichier | Traitement |
| --- | --- |
| `index.html` | balise noindex, bandeau, liens adaptés |
| `output/configurator.html`, `output/report.html` | balise noindex, bandeau, liens adaptés |
| `output/configuration-catalogue.json`, `output/evidence.json`, `output/receipt.json`, `output/test-results.json`, `output/verification.json`, `output/evidence.public.pem`, `output/signal.public.pem` | copiés octet pour octet |
| `edition.json` | provenance de chaque fichier servi : empreinte, fichier source, empreinte source, traitements, liens réécrits ou retirés |
| `sha256sums.txt` | empreintes de tous les fichiers servis, au format `sha256sum -c` |

Le bandeau dit, en français et en anglais : « Édition publique restreinte.
Atelier pédagogique et de diagnostic, prototype non officiel. Scénarios
simulés : rien ici n'établit une conformité ni une exécution réelle. » Il
renvoie à ce fichier au commit de l'édition.

Les liens des pages vers `README.md`, `DIAGNOSTIC_ATELIER.md` et
`REFERENCE_ALIGNMENT.md` mènent à ces documents sur GitHub, au même commit. Les
liens vers `PRODUCT.md` et vers `references/` (architectures, guides, manifestes)
sont retirés, et la liste des pièces sources de l'accueil est remplacée par une
phrase qui dit qu'elles ne sont pas servies.

## Le dossier signé

`configurator.html` et `report.html` font partie du dossier signé : le reçu
(`output/receipt.json`) donne leur empreinte. Leurs copies servies portent le
bandeau et la balise noindex, donc leurs octets diffèrent de ceux du reçu.
`edition.json` donne, pour chacune, l'empreinte du fichier source, qui est celle
du reçu. Le dossier signé se vérifie sur le dépôt, au commit de l'édition :

```
python verify.py output --public-key output/evidence.public.pem
```

La signature est locale, à clé éphémère : elle protège l'intégrité des fichiers
du dossier par rapport à la clé publiée avec eux. Ce n'est ni une signature de
provenance ni une vérification indépendante.

## Construire et vérifier

Bibliothèque standard de Python et git ; les sources sont lues dans Git, au
commit donné, et non dans le dossier de travail.

```
python publication/build_public_edition.py --out dist/public-edition --commit "$(git rev-parse HEAD)"
python publication/build_public_edition.py --check dist/public-edition --commit "$(git rev-parse HEAD)"
python -m unittest publication.test_build_public_edition -v
```

La construction échoue au premier écart : fichier en trop ou manquant, preuve
qui ne correspond plus au reçu, page sans bandeau ou sans noindex, lien qui
mène hors de l'édition, lien d'un type ou d'un hôte inattendu, chemin local de
poste de travail, page source dont les liens ont changé. Les messages nomment
le fichier et le motif, jamais la valeur d'un chemin local. `--check`
reconstruit l'édition au commit et la compare octet pour octet au dossier donné.

Ce dossier est hors de `tests/` : il n'entre ni dans l'empreinte des sources de
la recette signée ni dans les kits de `package_demo.py`.

## Publication

Le workflow `.github/workflows/public-edition.yml` construit et vérifie
l'édition à chaque push sur `main` et à chaque pull request, sans rien publier.
Il ne publie que lancé à la main depuis `main` (Actions > public edition > Run
workflow, case « deploy »), puis approuvé dans l'environnement `github-pages`.

Réglages à faire par le propriétaire du dépôt, dans cet ordre, avant toute
fusion qui amène ce workflow sur `main` :

1. Settings > Environments > `github-pages` : « Required reviewers » avec le
   propriétaire ; « Deployment branches and tags » limité à `main`.
2. Settings > Pages > Source : « GitHub Actions ». Sans ce changement, chaque
   fusion dans `main` republie tout le dépôt par l'ancien build depuis la
   branche.

Le changement de source ne publie rien par lui-même : vérifier ensuite que le
site sert encore le dernier déploiement, jusqu'au premier déploiement approuvé
de l'édition. Après celui-ci, les anciennes adresses (`references/`, documents,
code) répondent 404. Les copies déjà indexées, archivées ou mises en cache, et
l'historique Git public, ne sont pas effacés par cette publication.
