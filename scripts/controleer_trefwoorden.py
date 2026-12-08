"""Controleer het trefwoordenregister vanuit de terminal van VS Code.

Voer vanuit de hoofdmap uit: python scripts/controleer_trefwoorden.py
Gebruik --voorstellen voor kandidaten op basis van koppen en --inventaris voor
een overzicht van pagina's, koppen, ankers en verwijzingen. Het script leest
assets/data/trefwoorden.json en schrijft geen bestanden. Werk dat bestand zelf
bij en laat relaties met `direct` en `aanvullend` verwijzen naar trefwoord-ID's.
"""

import argparse
from collections import Counter, defaultdict
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import unicodedata
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
GEGEVENS = ROOT / "assets/data/trefwoorden.json"
TECHNISCH = {"assets", "node_modules", "vendor", "templates", "scripts"}
UITGESLOTEN = {"zoeken.html", "sjabloon.html", "404.html"}
KOPPEN = set("h1 h2 h3 h4 h5 h6".split())


def normaliseer(tekst):
    accentloos = "".join(c for c in unicodedata.normalize("NFD", tekst.lower())
                         if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", accentloos, re.UNICODE))


class Pagina(HTMLParser):
    def __init__(self, bron):
        super().__init__(convert_charrefs=True)
        self.titel = ""
        self.beschrijving = ""
        self.koppen = []
        self.ankers = Counter()
        self.links = []
        self.tekst = []
        self.in_inhoud = False
        self.onzichtbaar = False
        self.kop = None
        self.feed(bron)
        self.close()

    def handle_starttag(self, tag, attrib):
        attrs = dict(attrib)
        if tag in {"main", "article"}:
            self.in_inhoud = True
        if tag in {"script", "style", "noscript"}:
            self.onzichtbaar = True
        if tag == "meta" and (attrs.get("name") or "").lower() == "description":
            self.beschrijving = attrs.get("content", "")
        anker = attrs.get("id") or (attrs.get("name") if tag == "a" else None)
        if anker:
            self.ankers[anker] += 1
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag in KOPPEN or tag == "title":
            self.kop = (tag, anker, [])

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_inhoud = False
        if tag in {"script", "style", "noscript"}:
            self.onzichtbaar = False
        if self.kop and tag == self.kop[0]:
            niveau, anker, delen = self.kop
            tekst = " ".join("".join(delen).split())
            if tag == "title":
                self.titel = tekst
            elif tekst:
                self.koppen.append((niveau, anker, tekst))
            self.kop = None

    def handle_data(self, tekst):
        if self.kop:
            self.kop[2].append(tekst)
        if self.in_inhoud and not self.onzichtbaar and tekst.strip():
            self.tekst.append(" ".join(tekst.split()))


def inhoudelijk(pad, pagina):
    naam = pad.name.lower()
    return (naam not in UITGESLOTEN and not re.fullmatch(r"google[0-9a-f]+\.html", naam)
            and not re.search(r"[-_ ](?:oud|kopie|sjabloon|backup)(?:[-_ ]\d+)?\.html$", naam)
            and any(niveau == "h1" for niveau, _, _ in pagina.koppen))


def interne_bestemming(href, bron):
    url = urlsplit(href)
    if url.netloc and url.hostname not in {"aldgen.nl", "www.aldgen.nl"}:
        return None
    if url.scheme and url.scheme not in {"http", "https"}:
        return None
    pad = unquote(url.path)
    if pad:
        basis = "" if url.netloc or pad.startswith("/") else posixpath.dirname(bron)
        pad = posixpath.normpath(posixpath.join(basis, pad.lstrip("/")))
        if pad == "." or url.path.endswith("/"):
            pad = posixpath.join("" if pad == "." else pad, "index.html")
    else:
        pad = "index.html" if url.netloc else bron
    return pad, unquote(url.fragment)


def controleer_link(href, bron, bestanden, paginas):
    bestemming = interne_bestemming(href, bron)
    if bestemming is None:
        return None
    pad, anker = bestemming
    if pad not in bestanden:
        return f"bestand ontbreekt of hoofdletters wijken af ({pad})"
    if anker and pad in paginas:
        aantal = paginas[pad].ankers[anker]
        if aantal != 1:
            return f"anker #{anker} ontbreekt" if aantal == 0 else f"anker #{anker} komt {aantal} keer voor"
    return None


def controleer_register(register, bestanden, paginas, artikelen):
    fouten = []
    onderwerpen = register["trefwoorden"]
    ids = {term["id"]: term for term in onderwerpen}
    zoeknamen = {}
    bestemmingen = {}
    dekking = defaultdict(list)
    if len(ids) != len(onderwerpen):
        fouten.append("Dubbele trefwoord-ID's.")
    for term in onderwerpen:
        naam = term["naam"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", term["id"]):
            fouten.append(f"{naam}: ongeldige trefwoord-ID.")
        for variant in [naam, *term.get("synoniemen", [])]:
            sleutel = normaliseer(variant)
            if not sleutel or sleutel in zoeknamen:
                fouten.append(f"{naam}: lege of dubbele zoeknaam '{variant}' ({zoeknamen.get(sleutel, naam)}).")
            zoeknamen[sleutel] = naam
        themas = term["categorieen"]
        if not themas or len(set(themas)) != len(themas) or set(themas) - register["categorieen"].keys():
            fouten.append(f"{naam}: ongeldige of dubbele categorie.")
        href = term["href"]
        doel = interne_bestemming(href, "zoeken.html")
        if not doel or doel[0] not in artikelen or not re.fullmatch(r"[\w/.-]+\.html(?:#[\w.-]+)?", href):
            fouten.append(f"{naam}: bestemming ligt buiten de inhoudelijke HTML-pagina's ({href}).")
        else:
            dekking[doel[0]].append(term)
            fout = controleer_link(href, "zoeken.html", bestanden, paginas)
            if fout:
                fouten.append(f"{naam}: {href} — {fout}.")
            if doel in bestemmingen:
                fouten.append(f"{naam}: dezelfde bestemming als {bestemmingen[doel]} ({href}).")
            bestemmingen[doel] = naam
        relaties = term["direct"] + term["aanvullend"]
        if len(set(relaties)) != len(relaties) or term["id"] in relaties:
            fouten.append(f"{naam}: dubbele relatie of verwijzing naar zichzelf.")
        for relatie in relaties:
            if relatie not in ids:
                fouten.append(f"{naam}: gerelateerd trefwoord '{relatie}' bestaat niet.")
    return fouten, dekking


def toon_voorstellen(artikelen, dekking, zoeknamen):
    print("\nMogelijke aanvullingen op basis van H1- en H2-koppen (handmatig beoordelen):")
    for pad, pagina in sorted(artikelen.items()):
        gebruikte_ankers = {urlsplit(term["href"]).fragment for term in dekking[pad]}
        kandidaten = [(anker, kop) for niveau, anker, kop in pagina.koppen
                      if ((niveau == "h1" and not gebruikte_ankers) or (niveau == "h2" and anker))
                      and (anker or "") not in gebruikte_ankers
                      and normaliseer(re.sub(r"^\d+\.\s*", "", kop)) not in zoeknamen]
        for anker, kop in kandidaten[:5]:
            print(f"- {kop} — {pad}{'#' + anker if anker else ''}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventaris", action="store_true", help="toon per inhoudelijke pagina metadata, koppen, ankers en HTML-verwijzingen")
    parser.add_argument("--voorstellen", action="store_true", help="toon mogelijke trefwoorden bij nieuwe pagina's of bestaande secties")
    parser.add_argument("--site-links", action="store_true", help="controleer ook bestaande interne links in de inhoudelijke pagina's")
    args = parser.parse_args()

    bestanden = {pad.relative_to(ROOT).as_posix() for pad in ROOT.rglob('*') if pad.is_file()
                 and not any(deel.startswith('.') for deel in pad.relative_to(ROOT).parts)}
    paginas = {pad: Pagina((ROOT / pad).read_text(encoding="utf-8-sig"))
               for pad in sorted(bestanden) if pad.lower().endswith(".html")
               and not set(PurePosixPath(pad).parts) & TECHNISCH}
    artikelen = {pad: pagina for pad, pagina in paginas.items()
                 if inhoudelijk(PurePosixPath(pad), pagina)}
    try:
        register = json.loads(GEGEVENS.read_text(encoding="utf-8"))
        fouten, dekking = controleer_register(register, bestanden, paginas, artikelen)
    except (OSError, ValueError, KeyError, TypeError) as fout:
        parser.exit(1, f"Kan het register niet controleren: {fout}\n")

    if args.inventaris:
        for pad, pagina in artikelen.items():
            print(f"\n{pad} | {pagina.titel} | {pagina.beschrijving}")
            print(f"  Woorden in de inhoud: {len(' '.join(pagina.tekst).split())}")
            print("  Koppen: " + " / ".join(f"{niveau} {kop}" for niveau, _, kop in pagina.koppen))
            print("  Ankers: " + ", ".join(pagina.ankers))
            doelen = {doel[0] + ('#' + doel[1] if doel[1] else '') for href in pagina.links
                      if (doel := interne_bestemming(href, pad)) and doel[0].lower().endswith('.html')}
            print("  Interne HTML-verwijzingen: " + ", ".join(sorted(doelen)))

    te_controleren = {"zoeken.html": paginas["zoeken.html"]}
    if args.site_links:
        te_controleren.update(artikelen)
    for pad, pagina in te_controleren.items():
        for href in dict.fromkeys(pagina.links):
            fout = controleer_link(href, pad, bestanden, paginas)
            if fout:
                fouten.append(f"{pad}: {href} — {fout}.")

    ontbrekend = sorted(artikelen.keys() - dekking.keys())
    print(f"{len(register['trefwoorden'])} trefwoorden, {len(dekking)} van {len(artikelen)} inhoudelijke pagina's gedekt, {len(fouten)} fouten.")
    for fout in fouten:
        print(f"FOUT: {fout}")
    for pad in ontbrekend:
        print(f"GEEN TREFWOORD: {pad}")
    if args.voorstellen:
        zoeknamen = {normaliseer(naam) for term in register["trefwoorden"]
                     for naam in [term["naam"], *term.get("synoniemen", [])]}
        toon_voorstellen(artikelen, dekking, zoeknamen)
    return int(bool(fouten or ontbrekend))


if __name__ == "__main__":
    raise SystemExit(main())
