(() => {
  "use strict";

  const gegevensUrl = new URL("../data/trefwoorden.json", document.currentScript.src);
  const sorteer = new Intl.Collator("nl", { sensitivity: "base" });
  const zoekveld = document.querySelector("#trefwoord-zoekveld");
  const themaveld = document.querySelector("#trefwoord-categorie");
  const lijst = document.querySelector("#trefwoordenlijst");
  const status = document.querySelector("#zoekstatus");
  const resultaat = document.querySelector("#resultaatvenster");
  const hint = document.querySelector("#resultaat-hint");
  const voorkeurDonker = window.matchMedia("(prefers-color-scheme: dark)");

  let trefwoorden = [];
  let perId = new Map();
  let gekozenId = "";

  function volgSysteemthema() {
    document.documentElement.dataset.bsTheme = voorkeurDonker.matches ? "dark" : "light";
  }

  function normaliseer(tekst) {
    return tekst.toLocaleLowerCase("nl").normalize("NFD")
      .replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  }

  function woorden(trefwoord) {
    return [trefwoord.naam, ...(trefwoord.synoniemen ?? [])].map(normaliseer);
  }

  function overeenkomst(zoektekst, delen, { namen, begrippen, relaties }) {
    // Korte afkortingen zoeken vanaf een woordgrens, zodat MS bijvoorbeeld niet bij 'komst' past.
    const deels = (varianten) => varianten.some((variant) => delen.every((deel) =>
      deel.length <= 2 ? variant.split(" ").some((woord) => woord.startsWith(deel)) : variant.includes(deel)
    ));

    if (!zoektekst || namen.includes(zoektekst)) return 0;
    if (begrippen.includes(zoektekst)) return 1;
    if (deels(namen) || deels(begrippen)) return 2;
    if (relaties.includes(zoektekst)) return 3;
    if (zoektekst.length > 2 && deels(relaties)) return 4;
    return Infinity;
  }

  function element(tag, tekst, klasse) {
    const node = document.createElement(tag);
    node.textContent = tekst;
    if (klasse) node.className = klasse;
    return node;
  }

  function markeerKeuze() {
    for (const link of lijst.querySelectorAll("a")) {
      const geselecteerd = link.hash === `#trefwoord=${gekozenId}`;
      link.classList.toggle("active", geselecteerd);
      if (geselecteerd) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    }
  }

  function filterTrefwoorden() {
    const zoektekst = normaliseer(zoekveld.value);
    const delen = zoektekst.split(" ");
    const thema = themaveld.value;
    const gevonden = trefwoorden
      .filter(({ categorieen }) => !thema || categorieen.includes(thema))
      .map((trefwoord) => ({ trefwoord, rang: overeenkomst(zoektekst, delen, trefwoord) }))
      .filter(({ rang }) => Number.isFinite(rang))
      .sort((a, b) => a.rang - b.rang || sorteer.compare(a.trefwoord.naam, b.trefwoord.naam));

    const items = document.createDocumentFragment();
    for (const { trefwoord } of gevonden) {
      const item = element("li", "", "list-group-item border-0 p-0");
      const link = element("a", trefwoord.naam, "list-group-item list-group-item-action rounded");
      link.href = `#trefwoord=${trefwoord.id}`;
      item.append(link);
      items.append(item);
    }
    lijst.replaceChildren(items);
    lijst.hidden = gevonden.length === 0;
    lijst.scrollTop = 0;
    markeerKeuze();
    if (gevonden.length === 0) {
      status.textContent = "Geen trefwoorden gevonden. Probeer een andere zoekterm of kies een ander thema.";
    } else {
      status.textContent = gevonden.length === 1 ? "1 trefwoord gevonden." : `${gevonden.length} trefwoorden gevonden.`;
    }
  }

  function onderwerpLink(trefwoord) {
    const link = element("a", trefwoord.naam);
    link.href = trefwoord.href;
    return link;
  }

  function onderwerpen(titel, ids) {
    const sectie = document.createDocumentFragment();
    if (!ids.length) return sectie;
    sectie.append(element("h4", titel, "h5 mb-2"));
    const links = element("ul", "", "mb-3");
    for (const id of ids) {
      const item = document.createElement("li");
      item.append(onderwerpLink(perId.get(id)));
      links.append(item);
    }
    sectie.append(links);
    return sectie;
  }

  function toonKeuze(focus = false) {
    const id = /^#trefwoord=([a-z0-9-]+)$/.exec(window.location.hash)?.[1];
    const trefwoord = perId.get(id);
    gekozenId = trefwoord?.id ?? "";
    markeerKeuze();
    resultaat.hidden = !trefwoord;
    hint.hidden = Boolean(trefwoord);
    if (!trefwoord) {
      resultaat.replaceChildren();
      hint.textContent = window.location.hash.startsWith("#trefwoord=")
        ? "Dit trefwoord is niet gevonden. Kies een trefwoord uit de lijst."
        : "Kies een trefwoord uit de lijst.";
      return;
    }

    const kop = element("h3", trefwoord.naam, "h5 mb-3");
    kop.tabIndex = -1;
    const hoofdlink = element("p", "", "mb-3");
    hoofdlink.append(onderwerpLink(trefwoord));
    resultaat.replaceChildren(
      kop,
      element("h4", "Hoofdonderwerp", "h5 mb-2"), hoofdlink,
      onderwerpen("Direct gerelateerde onderwerpen", trefwoord.direct),
      onderwerpen("Aanvullende onderwerpen", trefwoord.aanvullend)
    );
    if (focus) {
      kop.focus({ preventScroll: true });
      kop.scrollIntoView({ block: "nearest" });
    }
  }

  async function laadRegister(naOpnieuwProberen = false) {
    status.textContent = "Trefwoorden laden…";
    try {
      const antwoord = await fetch(gegevensUrl);
      if (!antwoord.ok) throw new Error(`HTTP ${antwoord.status}`);
      const gegevens = await antwoord.json();
      const woordenlijst = gegevens.trefwoorden;
      const index = new Map(woordenlijst.map((trefwoord) => [trefwoord.id, trefwoord]));
      const themas = Object.entries(gegevens.categorieen).sort((a, b) => sorteer.compare(a[1], b[1]));

      // Alleen lokale artikelpaden zijn toegestaan. Teksten worden met textContent opgebouwd.
      trefwoorden = woordenlijst.map((trefwoord) => {
        if (!/^(?!.*(?:^|\/)\.\.(?:\/|$))[a-z0-9_/-]+\.html(?:#[a-z0-9_.-]+)?$/i.test(trefwoord.href)
            || trefwoord.href.startsWith("/") || !/^[a-z0-9-]+$/.test(trefwoord.id)) {
          throw new Error(`Ongeldige bestemming voor ${trefwoord.naam}`);
        }
        return {
          ...trefwoord,
          namen: woorden(trefwoord),
          begrippen: (trefwoord.zoekbegrippen ?? []).map(normaliseer),
          relaties: [...trefwoord.direct, ...trefwoord.aanvullend].flatMap((id) => woorden(index.get(id)))
        };
      });
      if (!trefwoorden.length || index.size !== trefwoorden.length) throw new Error("Leeg register of dubbele trefwoorden");
      perId = index;
      for (const [id, naam] of themas) themaveld.add(new Option(naam, id));
      zoekveld.disabled = false;
      themaveld.disabled = false;
      filterTrefwoorden();
      toonKeuze();
      if (naOpnieuwProberen) zoekveld.focus();
    } catch (fout) {
      console.error("Het trefwoordenregister laden is mislukt.", fout);
      status.textContent = "Het trefwoordenregister kon niet worden geladen. ";
      const opnieuw = element("button", "Opnieuw proberen", "btn btn-outline-secondary");
      opnieuw.type = "button";
      opnieuw.addEventListener("click", () => laadRegister(true));
      status.append(opnieuw);
      if (naOpnieuwProberen) opnieuw.focus();
    }
  }

  zoekveld.addEventListener("input", filterTrefwoorden);
  themaveld.addEventListener("change", filterTrefwoorden);
  window.addEventListener("hashchange", () => {
    if (perId.size) toonKeuze(window.location.hash.startsWith("#trefwoord="));
  });
  lijst.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (link?.hash === window.location.hash && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      toonKeuze(true);
    }
  });

  voorkeurDonker.addEventListener("change", volgSysteemthema);
  volgSysteemthema();
  laadRegister();
})();
