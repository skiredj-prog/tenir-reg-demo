#!/usr/bin/env python3
"""Édition publique restreinte de la démo TENIR/REG : les pages et les preuves, rien d'autre.

Construit, depuis les fichiers d'un commit précis du dépôt (lus dans Git, pas
dans le dossier de travail), tout ce que GitHub Pages doit servir :

* les trois pages (index.html, output/configurator.html, output/report.html),
  copiées avec la balise noindex, un bandeau et des liens adaptés : un lien vers
  un document du dépôt mène à ce document sur GitHub, au même commit ; un lien
  vers references/ ou PRODUCT.md est retiré ;
* les sept fichiers de preuve du dossier signé (output/*.json, output/*.pem),
  copiés octet pour octet ;
* edition.json (provenance de chaque fichier servi) et sha256sums.txt.

Deux des pages, configurator.html et report.html, font partie du dossier signé :
leurs copies servies diffèrent donc des octets signés. edition.json donne, pour
chacune, l'empreinte du fichier source, qui est celle du reçu signé.

Chaque contrôle échoue fermé : un fichier en trop ou manquant, une preuve qui ne
correspond plus au reçu, un lien qui sort de l'édition, une page sans bandeau ou
sans noindex, ou un chemin local arrête la construction. Ce script ne vérifie
pas la signature Ed25519 du reçu : verify.py le fait.

Bibliothèque standard et git seulement :

  python publication/build_public_edition.py --out dist/public-edition --commit "$(git rev-parse HEAD)"
  python publication/build_public_edition.py --check dist/public-edition --commit "$(git rev-parse HEAD)"
"""
from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = "skiredj-prog/tenir-reg-demo"
SCHEMA = "tenir-reg-demo/public-edition/v1"
BUILDER = "publication/build_public_edition.py"
EDITION_GUIDE = "publication/README.md"

PAGES = ("index.html", "output/configurator.html", "output/report.html")
PROOFS = (
    "output/configuration-catalogue.json",
    "output/evidence.json",
    "output/evidence.public.pem",
    "output/receipt.json",
    "output/signal.public.pem",
    "output/test-results.json",
    "output/verification.json",
)
METADATA = ("edition.json", "sha256sums.txt")
SERVED = frozenset(PAGES + PROOFS + METADATA)
# Les huit fichiers que le reçu signé (schéma demo-files/v2) couvre.
SIGNED = frozenset({
    "configuration-catalogue.json", "configurator.html", "evidence.json", "evidence.public.pem",
    "report.html", "signal.public.pem", "test-results.json", "verification.json",
})
# Documents du dépôt cités par les pages : liés sur GitHub au commit de l'édition, jamais servis.
REPOSITORY_DOCUMENTS = ("DIAGNOSTIC_ATELIER.md", "README.md", "REFERENCE_ALIGNMENT.md")
# Liens réécrits attendus, par page et par document : tout écart arrête la construction.
EXPECTED_REWRITES = {
    "index.html": {"DIAGNOSTIC_ATELIER.md": 2, "README.md": 1},
    "output/configurator.html": {"REFERENCE_ALIGNMENT.md": 1},
    "output/report.html": {"README.md": 1, "REFERENCE_ALIGNMENT.md": 1},
}
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
ROBOTS = '<meta name="robots" content="noindex, nofollow">'
BANNER_GUARD = 'data-guard="public-edition-banner"'
SKIP_LINK = re.compile(r'\s*<a\b[^>]*\bclass="skip(?:-link)?"[^>]*>.*?</a>', re.S)
# Chemins absolus de poste de travail et dossiers personnels. Les messages d'erreur
# nomment le motif et le fichier, jamais la valeur trouvée.
LOCAL_PATHS = (
    ("chemin Windows", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:\\{1,2}[A-Za-z0-9 ._$-]")),
    ("chemin Windows", re.compile(r"(?i)(?<![a-z0-9])[a-z]:/(?:users|documents and settings|windows)/")),
    ("dossier personnel", re.compile(r"/(?:Users|home)/[^/\s\"'<>]+/")),
    ("dossier personnel", re.compile(r"(?i)\b(?:appdata|onedrive)\b|t[ée]l[ée]chargements|\b(?:downloads|desktop)[\\/]")),
    ("URL file:", re.compile(r"(?i)\bfile:/")),
)

STYLE = (
    '<style id="public-edition-style">'
    ".public-edition{margin:0;padding:0;background:var(--warn-soft,#332819);"
    "border-bottom:1px solid var(--amber,#e0c17a);color:var(--text,#ece8e1)}"
    ".public-edition .public-edition-text{box-sizing:border-box;max-width:1340px;margin:0 auto;"
    "padding:10px 16px;font:14px/1.5 'Segoe UI',Arial,sans-serif;color:var(--text,#ece8e1);overflow-wrap:anywhere}"
    ".public-edition .public-edition-text strong{font-weight:600}"
    ".public-edition .public-edition-text a{color:var(--text,#ece8e1);text-decoration:underline;text-underline-offset:2px;"
    "white-space:nowrap}"
    ".public-edition .public-edition-text a:focus-visible{outline:2px solid var(--accent,#e0c17a);outline-offset:2px}"
    ".public-edition-omitted{color:var(--muted,#b7aea3)}"
    "</style>"
)
SOURCES_NOTE = (
    '<p class="public-edition-omitted" data-fr="Ces pièces sources ne sont pas servies par cette édition restreinte." '
    'data-en="These source documents are not served by this restricted edition.">'
    "Ces pièces sources ne sont pas servies par cette édition restreinte.</p>"
)
PROVENANCE_NOTE = (
    '<span data-fr="Provenance des pièces originales : non publiée dans cette édition" '
    'data-en="Original source provenance: not published in this edition">'
    "Provenance des pièces originales : non publiée dans cette édition</span>"
)


class EditionError(ValueError):
    """L'édition ne peut pas être construite ou ne respecte pas ses invariants."""


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def banner(commit: str) -> str:
    short = commit[:7]
    guide = f"https://github.com/{REPOSITORY}/blob/{commit}/{EDITION_GUIDE}"
    return (
        f'<section class="public-edition" aria-labelledby="public-edition-title" {BANNER_GUARD}>'
        '<p class="public-edition-text" role="note">'
        '<strong id="public-edition-title" data-fr="Édition publique restreinte." '
        'data-en="Restricted public edition.">Édition publique restreinte.</strong> '
        '<span data-fr="Atelier pédagogique et de diagnostic, prototype non officiel. Scénarios simulés : '
        'rien ici n’établit une conformité ni une exécution réelle." '
        'data-en="Teaching and diagnostic workshop, unofficial prototype. Simulated scenarios: '
        'nothing here establishes conformance or a real execution.">'
        "Atelier pédagogique et de diagnostic, prototype non officiel. Scénarios simulés : "
        "rien ici n’établit une conformité ni une exécution réelle.</span> "
        f'<a href="{guide}"><span data-fr="Provenance (commit {short})" data-en="Provenance (commit {short})">'
        f"Provenance (commit {short})</span></a>"
        "</p></section>"
    )


class GitSource:
    """Lit chaque fichier tel qu'il est enregistré au commit, sans regarder le dossier de travail."""

    def __init__(self, root: Path, commit: str):
        self.root, self.commit = Path(root), commit

    def read(self, path: str) -> bytes:
        try:
            done = subprocess.run(["git", "-C", str(self.root), "cat-file", "blob", f"{self.commit}:{path}"],
                                  capture_output=True, check=False)
        except OSError as error:
            raise EditionError("git est introuvable : les sources ne peuvent pas être lues au commit") from error
        if done.returncode != 0:
            raise EditionError(f"{path} est absent du commit {self.commit[:12]}, ou ce commit est inconnu du dépôt")
        return done.stdout


class DirectorySource:
    """Lit les fichiers d'un dossier ; réservé aux tests du constructeur."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def read(self, path: str) -> bytes:
        file = self.root / path
        if not file.is_file() or file.is_symlink():
            raise EditionError(f"{path} est absent des sources")
        return file.read_bytes()


def _replace_once(text: str, old: str, new: str, what: str) -> str:
    count = text.count(old)
    if count != 1:
        raise EditionError(f"{what} : {count} occurrence(s) au lieu d'une")
    return text.replace(old, new, 1)


def _sub_once(pattern: re.Pattern, text: str, replacement, what: str) -> str:
    result, count = pattern.subn(replacement, text)
    if count != 1:
        raise EditionError(f"{what} : {count} occurrence(s) au lieu d'une")
    return result


def _resolve(page: str, path: str) -> str:
    """Chemin, relatif à la racine de l'édition, d'un lien relatif d'une page."""
    target = posixpath.normpath(posixpath.join(posixpath.dirname(page), unquote(path)))
    if target in (".", "..") or target.startswith("../") or target.startswith("/") or "\\" in target:
        raise EditionError(f"{page} : lien hors de l'édition")
    return target


def _rewrite_repository_links(page: str, text: str, commit: str, log: list) -> str:
    counts: dict[str, int] = {}

    def rewrite(match: re.Match) -> str:
        link = match.group(2)
        parts = urlsplit(link)
        if parts.scheme or parts.netloc or not parts.path:
            return match.group(0)
        target = _resolve(page, parts.path)
        if target not in REPOSITORY_DOCUMENTS:
            return match.group(0)
        counts[target] = counts.get(target, 0) + 1
        new = f"https://github.com/{REPOSITORY}/blob/{commit}/{target}" + (f"#{parts.fragment}" if parts.fragment else "")
        log.append({"page": page, "source_link": link, "served_link": new})
        return match.group(1) + new + match.group(3)

    text = re.sub(r'(<a\b[^>]*?\bhref=")([^"]*)(")', rewrite, text)
    if counts != EXPECTED_REWRITES[page]:
        raise EditionError(f"{page} : liens vers les documents du dépôt inattendus ({counts})")
    return text


def _remove_unpublished_links(page: str, text: str, log: list) -> str:
    if page == "index.html":
        pattern = re.compile(r'<ul class="sources-list">(.*?)</ul>', re.S)
        found = pattern.findall(text)
        if len(found) != 1:
            raise EditionError(f"{page} : liste des pièces sources introuvable ou multiple")
        links = re.findall(r'href="([^"]*)"', found[0])
        if not links or any(not link.startswith("references/") for link in links):
            raise EditionError(f"{page} : la liste des pièces sources a changé ; revoir le constructeur")
        text = _sub_once(pattern, text, lambda _m: SOURCES_NOTE, f"{page} : liste des pièces sources")
        log.extend({"page": page, "source_link": link, "served_link": None} for link in links)
        text = _sub_once(re.compile(r'<a href="PRODUCT\.md"[^>]*>[^<]*</a>'), text, "", f"{page} : lien vers PRODUCT.md")
        log.append({"page": page, "source_link": "PRODUCT.md", "served_link": None})
    elif page == "output/configurator.html":
        text = _sub_once(re.compile(r'<a href="\.\./PRODUCT\.md"[^>]*>[^<]*</a>'), text, "", f"{page} : lien vers PRODUCT.md")
        log.append({"page": page, "source_link": "../PRODUCT.md", "served_link": None})
    elif page == "output/report.html":
        text = _sub_once(re.compile(r'<a href="\.\./references/manifest\.json">\s*<span\b[^>]*>[^<]*</span>\s*</a>'), text,
                         lambda _m: PROVENANCE_NOTE, f"{page} : lien vers references/manifest.json")
        log.append({"page": page, "source_link": "../references/manifest.json", "served_link": None})
    return text


def transform_page(page: str, text: str, commit: str, log: list) -> str:
    if ROBOTS in text or BANNER_GUARD in text:
        raise EditionError(f"{page} : la source porte déjà une balise robots ou un bandeau d'édition")
    text = _replace_once(text, '<meta charset="utf-8">', '<meta charset="utf-8">' + ROBOTS, f"{page} : balise charset")
    text = _replace_once(text, "</head>", STYLE + "</head>", f"{page} : fin de l'en-tête")
    body = text.find("<body>")
    if body < 0 or text.count("<body>") != 1:
        raise EditionError(f"{page} : balise <body> introuvable ou multiple")
    skip = SKIP_LINK.match(text, body + len("<body>"))
    if not skip:
        raise EditionError(f"{page} : lien d'évitement introuvable en tête de page")
    text = text[:skip.end()] + banner(commit) + text[skip.end():]
    text = _remove_unpublished_links(page, text, log)
    return _rewrite_repository_links(page, text, commit, log)


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []

    def handle_starttag(self, _tag, attributes):
        self.links.extend(value for name, value in attributes if name in ("href", "src", "action") and value is not None)


def _check_links(page: str, text: str, served: frozenset, commit: str) -> None:
    parser = _Links()
    parser.feed(text)
    parser.close()
    own = f"https://github.com/{REPOSITORY}/"
    allowed_own = {f"{own}blob/{commit}/{name}" for name in (*REPOSITORY_DOCUMENTS, EDITION_GUIDE)}
    for link in parser.links:
        parts = urlsplit(link)
        if parts.scheme or parts.netloc:
            if parts.scheme != "https" or parts.netloc != "github.com":
                raise EditionError(f"{page} : lien externe hors de github.com ({parts.scheme or 'sans schéma'})")
            if link.startswith(own) and link.split("#", 1)[0] not in allowed_own:
                raise EditionError(f"{page} : lien vers un fichier du dépôt qui n'est pas autorisé")
            continue
        if not parts.path:
            continue
        target = _resolve(page, parts.path)
        if target not in served:
            raise EditionError(f"{page} : lien vers un fichier non servi : {target}")


def _check_local_paths(name: str, content: bytes) -> None:
    text = content.decode("utf-8")
    for label, pattern in LOCAL_PATHS:
        if pattern.search(text):
            raise EditionError(f"{name} : {label} détecté (valeur non affichée)")


def _check_receipt(source) -> dict:
    receipt = json.loads(source.read("output/receipt.json"))
    payload = receipt.get("payload", {})
    files = payload.get("files")
    if payload.get("schema") != "demo-files/v2" or not isinstance(files, dict) or set(files) != SIGNED:
        raise EditionError("Le reçu signé ne couvre pas les huit fichiers attendus du dossier v2")
    if payload.get("production") is not False:
        raise EditionError("Le reçu signé ne déclare pas production: false")
    for name, expected in files.items():
        if _sha256(source.read("output/" + name)) != expected:
            raise EditionError(f"output/{name} ne correspond pas à l'empreinte du reçu signé")
    return files


def _sha256sums(contents: dict[str, bytes]) -> bytes:
    lines = [f"{_sha256(contents[name])}  {name}\n" for name in sorted(contents) if name != "sha256sums.txt"]
    return "".join(lines).encode("utf-8")


def render_edition(source, commit: str) -> dict[str, bytes]:
    """Contenu complet de l'édition, en mémoire : {chemin servi: octets}."""
    if not COMMIT.fullmatch(commit or ""):
        raise EditionError("Le commit doit être un SHA-1 complet de 40 caractères hexadécimaux, en minuscules")
    receipt_files = _check_receipt(source)
    for linked in (*REPOSITORY_DOCUMENTS, EDITION_GUIDE):
        source.read(linked)  # chaque lien vers GitHub doit viser un fichier présent au commit
    contents: dict[str, bytes] = {}
    entries, links = [], []
    for page in PAGES:
        original = source.read(page)
        served = transform_page(page, original.decode("utf-8"), commit, links).encode("utf-8")
        contents[page] = served
        entry = {"path": page, "sha256": _sha256(served), "bytes": len(served),
                 "source": page, "source_sha256": _sha256(original),
                 "changes": ["noindex", "banner", "links"], "signed_in_receipt": page.startswith("output/")}
        if entry["signed_in_receipt"]:
            if entry["source_sha256"] != receipt_files[page[len("output/"):]]:
                raise EditionError(f"{page} : empreinte source différente de celle du reçu")
        entries.append(entry)
    for proof in PROOFS:
        data = source.read(proof)
        contents[proof] = data
        entry = {"path": proof, "sha256": _sha256(data), "bytes": len(data),
                 "source": proof, "source_sha256": _sha256(data), "changes": [],
                 "signed_in_receipt": proof[len("output/"):] in receipt_files}
        entries.append(entry)
    edition = {
        "schema": SCHEMA,
        "repository": REPOSITORY,
        "source_commit": commit,
        "builder": BUILDER,
        "notice": ("Édition publique restreinte de la démo : seuls ces fichiers sont servis. Les pages HTML sont des "
                   "copies de présentation (balise noindex, bandeau, liens adaptés) ; les fichiers de preuve sont "
                   "identiques à ceux du dépôt au commit source. Le dossier signé se vérifie sur le dépôt à ce commit : "
                   "python verify.py output --public-key output/evidence.public.pem. Cette édition n'établit aucune "
                   "conformité ni aucune exécution réelle."),
        "files": entries,
        "links": links,
    }
    contents["edition.json"] = (json.dumps(edition, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    contents["sha256sums.txt"] = _sha256sums(contents)
    check_contents(contents, source, commit)
    return contents


def check_contents(contents: dict[str, bytes], source, commit: str) -> None:
    """Invariants de l'édition ; lève EditionError au premier écart."""
    if set(contents) != SERVED:
        extra, missing = sorted(set(contents) - SERVED), sorted(SERVED - set(contents))
        raise EditionError(f"Fichiers de l'édition inattendus : en trop {extra}, manquants {missing}")
    for proof in PROOFS:
        if contents[proof] != source.read(proof):
            raise EditionError(f"{proof} diffère du fichier du dépôt")
    for page in PAGES:
        text = contents[page].decode("utf-8")
        head = text[:text.find("</head>")]
        if head.count(ROBOTS) != 1 or text.count(ROBOTS) != 1:
            raise EditionError(f"{page} : balise noindex absente ou multiple")
        if text.count(BANNER_GUARD) != 1 or text.find(BANNER_GUARD) < text.find("<body>"):
            raise EditionError(f"{page} : bandeau absent, multiple ou hors du corps")
        if f"(commit {commit[:7]})" not in text:
            raise EditionError(f"{page} : le bandeau ne nomme pas le commit source")
        _check_links(page, text, SERVED, commit)
    for name, content in contents.items():
        _check_local_paths(name, content)
    edition = json.loads(contents["edition.json"])
    if edition.get("schema") != SCHEMA or edition.get("source_commit") != commit:
        raise EditionError("edition.json : schéma ou commit inattendu")
    listed = {entry["path"]: entry for entry in edition.get("files", [])}
    if set(listed) != set(PAGES + PROOFS):
        raise EditionError("edition.json ne liste pas exactement les pages et les preuves")
    for name, entry in listed.items():
        if entry["sha256"] != _sha256(contents[name]) or entry["bytes"] != len(contents[name]):
            raise EditionError(f"edition.json : empreinte de {name} incorrecte")
    if contents["sha256sums.txt"] != _sha256sums(contents):
        raise EditionError("sha256sums.txt ne correspond pas aux fichiers servis")


def write_edition(contents: dict[str, bytes], out: Path) -> None:
    out = Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise EditionError(f"Le dossier de sortie existe et n'est pas vide : {out}")
    for name in sorted(contents):
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents[name])


def read_directory(directory: Path) -> dict[str, bytes]:
    directory = Path(directory)
    if not directory.is_dir():
        raise EditionError(f"Dossier introuvable : {directory}")
    contents = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise EditionError(f"Lien symbolique dans l'édition : {path.relative_to(directory).as_posix()}")
        if path.is_file():
            contents[path.relative_to(directory).as_posix()] = path.read_bytes()
    return contents


def check_directory(directory: Path, source, commit: str) -> None:
    """Vérifie un dossier d'édition existant : reconstruction identique, puis invariants."""
    found = read_directory(directory)
    expected = render_edition(source, commit)
    if found != expected:
        differing = sorted(name for name in set(found) | set(expected) if found.get(name) != expected.get(name))
        raise EditionError(f"L'édition diffère de sa reconstruction au commit {commit[:12]} : {differing}")
    check_contents(found, source, commit)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Construire ou vérifier l'édition publique restreinte de la démo")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="Dossier à créer (absent ou vide)")
    action.add_argument("--check", type=Path, help="Dossier d'édition existant à vérifier")
    parser.add_argument("--commit", required=True, help="SHA complet du commit source")
    parser.add_argument("--root", type=Path, default=ROOT, help="Racine du dépôt Git")
    args = parser.parse_args(argv)
    source = GitSource(args.root, args.commit)
    try:
        if args.out:
            contents = render_edition(source, args.commit)
            write_edition(contents, args.out)
            check_directory(args.out, source, args.commit)
            verb = "construite"
        else:
            check_directory(args.check, source, args.commit)
            contents = read_directory(args.check)
            verb = "vérifiée"
    except EditionError as error:
        print(f"ÉCHEC : {error}", file=sys.stderr)
        return 1
    print(f"Édition {verb} : {len(contents)} fichiers ({len(PAGES)} pages, {len(PROOFS)} preuves, "
          f"{len(METADATA)} fichiers de provenance), commit {args.commit[:12]}, "
          f"edition.json sha256 {_sha256(contents['edition.json'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
