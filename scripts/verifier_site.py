# -*- coding: utf-8 -*-
"""Vérifie l'édition servie de REG Alignment Module avant toute publication.
Usage : python3 -B -I scripts/verifier_site.py [site]
Contrôles bloquants : inventaire exact (rien hors sha256sums.txt), empreintes, diffusion.json cohérent,
noindex sur chaque page, aucune URL hors des dépôts publics autorisés, aucun lien vers le dépôt de recherche,
aucune adresse électronique, aucun chemin local. Code 0 si tout passe, 1 sinon.
"""
import hashlib, json, os, re, sys

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
ALLOWED = ("https://github.com/skiredj-prog/tenir_governance/", "https://github.com/skiredj-prog/reg-conformance/",
           "https://github.com/skiredj-prog/tenir-conformance-s1-g1/")
NOINDEX = b'<meta name="robots" content="noindex, nofollow">'
bad = []
files = sorted(os.path.relpath(os.path.join(d, f), SITE).replace(os.sep, "/") for d, _, fs in os.walk(SITE) for f in fs)
sums = {}
for line in open(os.path.join(SITE, "sha256sums.txt"), encoding="utf-8"):
    h, p = line.split(None, 1); sums[p.strip()] = h
if set(files) != set(sums) | {"sha256sums.txt"}:
    bad.append("inventaire : en trop %s, manquants %s" % (sorted(set(files) - set(sums) - {"sha256sums.txt"}), sorted(set(sums) - set(files))))
man = json.load(open(os.path.join(SITE, "diffusion.json"), encoding="utf-8"))
mfiles = {f["path"]: f["sha256"] for f in man["files"]}
for p in files:
    b = open(os.path.join(SITE, p), "rb").read(); h = hashlib.sha256(b).hexdigest()
    if p != "sha256sums.txt" and sums.get(p) != h:
        bad.append(p + " : empreinte différente de sha256sums.txt")
    if p not in ("sha256sums.txt", "diffusion.json") and mfiles.get(p) != h:
        bad.append(p + " : empreinte différente de diffusion.json")
    if p.endswith(".html") and NOINDEX not in b:
        bad.append(p + " : noindex absent")
    if b"github.com/skiredj-prog/tenir-reg-demo" in b:
        bad.append(p + " : lien vers le dépôt de recherche")
    if re.search(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}", b):
        bad.append(p + " : adresse électronique")
    if re.search(rb"[A-Za-z]:\\\\[A-Za-z]|[A-Za-z]:\\[A-Za-z]|/Users/|/home/[a-z]", b):
        bad.append(p + " : chemin local")
    for u in set(re.findall(rb"https?://[^\s\"'<>)]+", b)):
        if not u.decode("utf-8", "replace").startswith(ALLOWED):
            bad.append("%s : URL non autorisée %s" % (p, u[:80].decode("utf-8", "replace")))
for x in bad:
    print("ÉCHEC " + x)
print("site : %d fichiers, %s" % (len(files), "conforme" if not bad else "%d échec(s)" % len(bad)))
sys.exit(1 if bad else 0)
