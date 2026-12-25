# REG Alignment Module — édition publique restreinte

*English summary below.*

Ce dépôt ne contient que l'édition publique de **REG Alignment Module** : trois pages de présentation, sept fichiers de preuve, une page de provenance et les fichiers qui les scellent. Il est servi à l'adresse `https://tenirlabs.cc/tenir-reg-demo/`.

**Ce que ce n'est pas.** C'est un prototype non officiel, avec des scénarios simulés. Rien ici n'établit une conformité ni une exécution réelle.

## Contenu

- `site/` : les fichiers servis, et rien d'autre.
- `site/sha256sums.txt` : l'empreinte de chaque fichier servi.
- `site/diffusion.json` : pour chaque fichier, son origine (copie identique de l'édition de recherche, ou page adaptée pour la diffusion) et l'empreinte de l'édition de recherche dont il vient.
- `site/provenance.html` : la provenance et les limites, en clair.
- `scripts/verifier_site.py` : les contrôles exécutés avant toute publication.
- `.github/workflows/publication.yml` : la vérification, la signature de provenance et le déploiement.

## Provenance

L'édition est construite dans un dépôt de recherche qui n'est pas public. Le commit source et l'empreinte de son `edition.json` figurent dans `site/diffusion.json`. Un tiers peut donc vérifier l'intégrité des fichiers servis, mais pas reconstruire l'édition.

À chaque publication, les fichiers servis reçoivent une signature de provenance : elle est signée par l'identité du workflow, via l'instance publique de Sigstore. Elle se vérifie avec `gh attestation verify <fichier> --repo skiredj-prog/tenir-reg-demo`. Cette signature dit d'où viennent les fichiers ; ce n'est pas une attestation de conformité.

## Publication

Une publication se fait toujours en deux temps : le propriétaire lance le workflow depuis `main` en cochant « deploy », puis il approuve le déploiement dans l'environnement `github-pages`. Un push ou une fusion ne publie rien. C'est une approbation du propriétaire, pas une revue indépendante.

## Vérifier une copie

```
(cd site && sha256sum -c sha256sums.txt)
python3 -B -I scripts/verifier_site.py site
```

---

**English.** This repository holds only the restricted public edition of REG Alignment Module, an unofficial prototype with simulated scenarios: nothing here establishes conformance or a real execution. The edition is built in a non-public research repository; `site/diffusion.json` records the source commit and the digest of each file. Publication requires a manual workflow run from `main` and the owner's approval of the `github-pages` deployment (owner approval, not an independent review). Served files carry a Sigstore build-provenance signature, which records where they come from; it is not a conformance attestation.
