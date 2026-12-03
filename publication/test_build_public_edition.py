"""Tests de l'édition publique restreinte.

Hors de tests/ : ce dossier n'entre ni dans l'empreinte des sources de la recette
signée ni dans les kits de package_demo.py. Lancer depuis la racine du dépôt :

  python -m unittest publication.test_build_public_edition -v
"""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from publication import build_public_edition as edition

ROOT = Path(__file__).resolve().parent.parent
LABEL = "1234567890abcdef1234567890abcdef12345678"  # commit fictif : simple étiquette pour les sources en dossier


def _head():
    try:
        done = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


HEAD = _head()


class DirectoryCase(unittest.TestCase):
    """Sources copiées dans un dossier temporaire, modifiables sans toucher au dépôt."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="edition-test-"))
        self.addCleanup(shutil.rmtree, self.temp)
        self.sources = self.temp / "sources"
        for name in (*edition.PAGES, *edition.PROOFS, *edition.REPOSITORY_DOCUMENTS, edition.EDITION_GUIDE):
            target = self.sources / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        self.source = edition.DirectorySource(self.sources)

    def render(self):
        return edition.render_edition(self.source, LABEL)

    def edit_source(self, name, old, new):
        path = self.sources / name
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, f"préparation du test : {old!r} dans {name}")
        path.write_text(text.replace(old, new), encoding="utf-8", newline="")


class Rendering(DirectoryCase):
    def test_only_pages_proofs_and_provenance_are_served(self):
        contents = self.render()
        self.assertEqual(set(contents), set(edition.SERVED))
        self.assertEqual(len(contents), 12)
        self.assertFalse(any(name.startswith("references/") or name.endswith(".md") for name in contents))

    def test_proofs_are_byte_identical_and_signed_pages_keep_their_receipt_link(self):
        contents = self.render()
        for proof in edition.PROOFS:
            self.assertEqual(contents[proof], (self.sources / proof).read_bytes(), proof)
        receipt = json.loads((self.sources / "output/receipt.json").read_text(encoding="utf-8"))["payload"]["files"]
        listed = {entry["path"]: entry for entry in json.loads(contents["edition.json"])["files"]}
        for page in ("output/configurator.html", "output/report.html"):
            self.assertTrue(listed[page]["signed_in_receipt"])
            self.assertEqual(listed[page]["source_sha256"], receipt[page[len("output/"):]])
            self.assertNotEqual(listed[page]["sha256"], listed[page]["source_sha256"])
        self.assertFalse(listed["index.html"]["signed_in_receipt"])
        self.assertFalse(listed["output/receipt.json"]["signed_in_receipt"])

    def test_pages_carry_noindex_banner_and_closed_links(self):
        contents = self.render()
        own = f"https://github.com/{edition.REPOSITORY}/blob/{LABEL}/"
        for page in edition.PAGES:
            text = contents[page].decode("utf-8")
            head, body = text.split("</head>", 1)
            self.assertEqual(head.count(edition.ROBOTS), 1, page)
            self.assertEqual(body.count(edition.BANNER_GUARD), 1, page)
            self.assertIn(f"Provenance (commit {LABEL[:7]})", body)
            self.assertNotIn('href="references/', text)
            self.assertNotIn('href="../references/', text)
            self.assertNotIn("PRODUCT.md", text)
            for document in edition.REPOSITORY_DOCUMENTS:
                self.assertNotIn(f'href="{document}"', text)
                self.assertNotIn(f'href="../{document}"', text)
        index = contents["index.html"].decode("utf-8")
        self.assertEqual(index.count(own + "DIAGNOSTIC_ATELIER.md"), 2)
        self.assertEqual(index.count(own + "README.md"), 1)
        self.assertIn("Ces pièces sources ne sont pas servies par cette édition restreinte.", index)
        report = contents["output/report.html"].decode("utf-8")
        self.assertIn("Provenance des pièces originales : non publiée dans cette édition", report)

    def test_banner_follows_the_skip_link(self):
        for page, text in self.render().items():
            if page in edition.PAGES:
                text = text.decode("utf-8")
                body = text.index("<body>")
                self.assertLess(body, text.index('class="skip'), page)
                self.assertLess(text.index('class="skip'), text.index(edition.BANNER_GUARD), page)

    def test_rendering_is_deterministic(self):
        self.assertEqual(self.render(), self.render())

    def test_provenance_files_describe_every_served_file(self):
        contents = self.render()
        sums = contents["sha256sums.txt"].decode("utf-8").splitlines()
        self.assertEqual([line.split("  ", 1)[1] for line in sums], sorted(set(contents) - {"sha256sums.txt"}))
        record = json.loads(contents["edition.json"])
        self.assertEqual(record["source_commit"], LABEL)
        self.assertEqual(record["schema"], edition.SCHEMA)
        self.assertIn("python verify.py output --public-key output/evidence.public.pem", record["notice"])


class FailClosed(DirectoryCase):
    def assertRefused(self, contents, fragment=None):
        with self.assertRaises(edition.EditionError) as caught:
            edition.check_contents(contents, self.source, LABEL)
        if fragment:
            self.assertIn(fragment, str(caught.exception))
        return str(caught.exception)

    def test_extra_or_missing_file_is_refused(self):
        contents = self.render()
        self.assertRefused({**contents, "references/manifest.json": b"{}"}, "en trop")
        reduced = dict(contents)
        del reduced["output/evidence.json"]
        self.assertRefused(reduced, "manquants")

    def test_proof_that_no_longer_matches_the_receipt_is_refused(self):
        path = self.sources / "output/evidence.json"
        path.write_bytes(path.read_bytes().replace(b'"', b"'", 1))
        with self.assertRaisesRegex(edition.EditionError, "reçu signé"):
            self.render()

    def test_served_proof_that_differs_from_the_repository_is_refused(self):
        contents = self.render()
        contents["output/verification.json"] = contents["output/verification.json"] + b" "
        self.assertRefused(contents, "diffère du fichier du dépôt")

    def test_page_without_banner_or_noindex_is_refused(self):
        contents = self.render()
        for page in edition.PAGES:
            without_robots = dict(contents)
            without_robots[page] = contents[page].replace(edition.ROBOTS.encode(), b"")
            self.assertRefused(without_robots, "noindex")
            without_banner = dict(contents)
            without_banner[page] = contents[page].replace(edition.BANNER_GUARD.encode(), b"")
            self.assertRefused(without_banner, "bandeau")

    def test_link_out_of_the_edition_is_refused(self):
        contents = self.render()
        for link, fragment in (('references/manifest.json', "non servi"), ('ALIGNMENT.md', "non servi"),
                               ('../index.html', "hors de l'édition"), ('https://example.org/', "hors de github.com"),
                               ('http://github.com/', "hors de github.com"), ('javascript:alert(1)', "hors de github.com"),
                               (f'https://github.com/{edition.REPOSITORY}/blob/{LABEL}/references/manifest.json', "pas autorisé")):
            altered = dict(contents)
            altered["index.html"] = contents["index.html"].replace(b"</footer>", f'<a href="{link}">x</a></footer>'.encode(), 1)
            self.assertRefused(altered, fragment)

    def test_local_path_is_refused_without_echoing_it(self):
        contents = self.render()
        for synthetic in ("C:\\\\Users\\\\exemple\\\\Documents", "C:/Users/exemple/x", "/home/exemple/x",
                          "/Users/exemple/x", "OneDrive", "file:///tmp/x"):
            altered = dict(contents)
            altered["output/report.html"] = contents["output/report.html"].replace(b"</body>", synthetic.encode() + b"</body>", 1)
            message = self.assertRefused(altered)
            self.assertNotIn("exemple", message)

    def test_unexpected_source_page_change_is_refused(self):
        self.edit_source("index.html", 'href="README.md"', 'href="ALIGNMENT.md"')
        with self.assertRaisesRegex(edition.EditionError, "documents du dépôt inattendus"):
            self.render()

    def test_new_unpublished_link_in_a_source_page_is_refused(self):
        self.edit_source("index.html", "</footer>", '<a href="ALIGNMENT.md">x</a></footer>')
        with self.assertRaisesRegex(edition.EditionError, "non servi"):
            self.render()

    def test_source_without_skip_link_is_refused(self):
        self.edit_source("index.html", 'class="skip"', 'class="jump"')
        with self.assertRaisesRegex(edition.EditionError, "évitement"):
            self.render()

    def test_signed_page_changed_in_the_sources_is_refused(self):
        for page in ("output/configurator.html", "output/report.html"):
            with self.subTest(page=page):
                self.edit_source(page, "</footer>", "<p>x</p></footer>")
                with self.assertRaisesRegex(edition.EditionError, "reçu signé"):
                    self.render()
                self.edit_source(page, "<p>x</p></footer>", "</footer>")

    def test_source_already_marked_is_refused(self):
        self.edit_source("index.html", '<meta charset="utf-8">', '<meta charset="utf-8">' + edition.ROBOTS)
        with self.assertRaisesRegex(edition.EditionError, "porte déjà"):
            self.render()

    def test_link_target_missing_at_the_commit_is_refused(self):
        for name in ("README.md", edition.EDITION_GUIDE):
            with self.subTest(name=name):
                moved = self.sources / name
                kept = moved.read_bytes()
                moved.unlink()
                with self.assertRaisesRegex(edition.EditionError, "absent"):
                    self.render()
                moved.write_bytes(kept)

    def test_commit_must_be_a_full_sha(self):
        for commit in ("ed9d9aa", LABEL.upper(), LABEL + "0", "", None):
            with self.assertRaises(edition.EditionError):
                edition.render_edition(self.source, commit)

    def test_output_directory_must_be_absent_or_empty(self):
        contents = self.render()
        out = self.temp / "out"
        out.mkdir()
        (out / "stale.html").write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(edition.EditionError, "pas vide"):
            edition.write_edition(contents, out)


@unittest.skipUnless(HEAD and edition.COMMIT.fullmatch(HEAD), "git et un commit HEAD sont nécessaires")
class AtCommit(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="edition-head-"))
        self.addCleanup(shutil.rmtree, self.temp)

    def test_cli_builds_then_checks_and_detects_a_modified_file(self):
        out = self.temp / "edition"
        self.assertEqual(edition.main(["--out", str(out), "--commit", HEAD]), 0)
        self.assertEqual(edition.main(["--check", str(out), "--commit", HEAD]), 0)
        page = out / "index.html"
        page.write_bytes(page.read_bytes().replace(b"</body>", b"<p>ajout</p></body>", 1))
        self.assertEqual(edition.main(["--check", str(out), "--commit", HEAD]), 1)

    def test_sources_are_read_at_the_commit_not_in_the_working_tree(self):
        source = edition.GitSource(ROOT, HEAD)
        for name in (*edition.PAGES, *edition.PROOFS):
            committed = subprocess.run(["git", "-C", str(ROOT), "cat-file", "blob", f"{HEAD}:{name}"],
                                       capture_output=True, check=True).stdout
            self.assertEqual(source.read(name), committed)

    def test_unknown_commit_fails_closed(self):
        with self.assertRaisesRegex(edition.EditionError, "inconnu"):
            edition.GitSource(ROOT, "f" * 40).read("index.html")

    @unittest.skipUnless(importlib.util.find_spec("cryptography") and importlib.util.find_spec("rfc8785"),
                         "verify.py demande les dépendances de requirements.txt")
    def test_signed_dossier_of_the_commit_still_verifies(self):
        from verify import verify_directory
        source = edition.GitSource(ROOT, HEAD)
        dossier = self.temp / "dossier"
        dossier.mkdir()
        for name in sorted(edition.SIGNED | {"receipt.json"}):
            (dossier / name).write_bytes(source.read("output/" + name))
        result = verify_directory(dossier, dossier / "evidence.public.pem")
        self.assertIs(result["valid"], True, result)
        self.assertIs(result["go_local"], True, result)
        self.assertIs(result["production"], False, result)


if __name__ == "__main__":
    unittest.main()
