/* Côté dynamique : les actions de la page de détail (générer, valider). La page se lit sans ce script. */
(function () {
  "use strict";

  var meta = document.querySelector('meta[name="csrf-token"]');
  var jeton = meta ? meta.getAttribute("content") : "";

  function appeler(url, corps) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-CSRFToken": jeton
      },
      body: JSON.stringify(corps || {})
    }).then(function (reponse) {
      return reponse.json().catch(function () {
        return { ok: false, message: "Réponse inattendue du serveur." };
      }).then(function (donnees) {
        donnees.statut_http = reponse.status;
        return donnees;
      });
    }).catch(function () {
      return { ok: false, message: "Le serveur ne répond pas. Relancez l'interface puis rechargez la page." };
    });
  }

  function vider(noeud) {
    while (noeud.firstChild) { noeud.removeChild(noeud.firstChild); }
  }

  function creer(balise, classe, texte) {
    var element = document.createElement(balise);
    if (classe) { element.className = classe; }
    if (texte !== undefined) { element.textContent = texte; }
    return element;
  }

  // Détail technique (déjà masqué par le serveur) dans un bloc repliable ; texte seul, jamais de HTML.
  function ajouterDetail(zone, donnees) {
    if (!donnees || !donnees.detail) { return; }
    var details = document.createElement("details");
    details.appendChild(creer("summary", "", "Voir le détail"));
    details.appendChild(creer("pre", "", String(donnees.detail)));
    zone.appendChild(details);
  }

  function afficherMessage(texte, erreur, lignes, donnees) {
    var zone = document.getElementById("message");
    if (!zone) { return; }
    vider(zone);
    zone.className = "message" + (erreur ? " message-erreur" : "");
    zone.appendChild(creer("span", "", texte));
    if (lignes && lignes.length) {
      var liste = creer("ul");
      lignes.forEach(function (ligne) { liste.appendChild(creer("li", "", ligne)); });
      zone.appendChild(liste);
    }
    ajouterDetail(zone, donnees);
    zone.hidden = false;
  }

  function mettreEnAttente(bouton, actif) {
    if (actif) {
      bouton.dataset.libelle = bouton.textContent;
      bouton.textContent = bouton.dataset.attente || "En cours…";
      bouton.classList.add("attente");
      bouton.setAttribute("aria-busy", "true");
      bouton.disabled = true;
    } else {
      if (bouton.dataset.libelle) { bouton.textContent = bouton.dataset.libelle; }
      bouton.classList.remove("attente");
      bouton.removeAttribute("aria-busy");
      bouton.disabled = false;
    }
  }

  function afficherApercu(numero) {
    var section = document.getElementById("apercu");
    var cadre = document.getElementById("cadre-pdf");
    if (!section || !cadre) { return; }
    vider(cadre);
    var actions = document.getElementById("actions");
    if (actions && actions.getAttribute("data-mode-reel") === "1") {  // pas d'aperçu intégré : le lien suffit
      section.hidden = false;
      return;
    }
    var iframe = document.createElement("iframe");
    iframe.setAttribute("src", "/factures/" + encodeURIComponent(numero) + "/pdf?v=" + Date.now());  // mode fictif seulement
    iframe.setAttribute("title", "Aperçu du PDF Factur-X de la facture " + numero);
    cadre.appendChild(iframe);
    section.hidden = false;
  }

  function masquerValidation() {
    var zone = document.getElementById("resultat-validation");
    if (zone) { zone.hidden = true; }
  }

  function bloc(classe, titre, elements, ouvert) {
    var details = creer("details", classe);
    if (ouvert) { details.open = true; }
    details.appendChild(creer("summary", "", titre + " (" + elements.length + ")"));
    if (elements.length) {
      var liste = creer("ul");
      elements.forEach(function (element) {
        var item = creer("li");
        if (element.regle) { item.appendChild(creer("span", "regle", element.regle + " : ")); }
        item.appendChild(document.createTextNode(element.message || ""));
        liste.appendChild(item);
      });
      details.appendChild(liste);
    } else {
      details.appendChild(creer("p", "aide", "Rien à signaler."));
    }
    return details;
  }

  function afficherValidation(donnees) {
    var zone = document.getElementById("resultat-validation");
    var bandeau = document.getElementById("bandeau-validation");
    var blocs = document.getElementById("blocs-validation");
    if (!zone || !bandeau || !blocs) { return; }
    var valide = donnees.statut === "valid";
    bandeau.className = "bandeau" + (valide ? "" : " bandeau-erreur");
    bandeau.textContent = valide
      ? "Valide selon Mustang (EN 16931, règles françaises, PDF/A-3)"
      : "Non valide selon Mustang";
    vider(blocs);
    blocs.appendChild(bloc("bloc-erreurs", "Erreurs", donnees.erreurs || [], !valide));
    blocs.appendChild(bloc("bloc-avertissements", "Avertissements", donnees.avertissements || [], false));
    blocs.appendChild(bloc("bloc-notices", "Notices", donnees.notices || [], false));
    zone.hidden = false;
  }

  function generer(bouton, numero) {
    mettreEnAttente(bouton, true);
    masquerValidation();
    var reelGen = document.getElementById("actions").getAttribute("data-mode-reel") === "1";
    appeler(bouton.dataset.url, { vendeur_prive: reelGen }).then(function (donnees) {
      mettreEnAttente(bouton, false);
      if (donnees.ok) {
        afficherMessage("Facture générée le " + donnees.genere_le + " : " + donnees.xml + " et " + donnees.pdf + ".", false);
        afficherApercu(numero);
        var valider = document.querySelector('[data-action="valider"]');
        if (valider) { valider.disabled = false; valider.removeAttribute("title"); }
        var importerBouton = document.querySelector('[data-action="importer"]');
        if (importerBouton) { importerBouton.disabled = false; importerBouton.removeAttribute("title"); }
      } else {
        var lignes = (donnees.anomalies || []).map(function (a) { return a.texte; });
        afficherMessage(donnees.message || "La génération a échoué.", true, lignes);
      }
    });
  }

  function validerFacture(bouton) {
    bouton.dataset.attente = bouton.dataset.attente || "Validation en cours…";
    mettreEnAttente(bouton, true);
    masquerValidation();
    var reelValider = document.getElementById("actions").getAttribute("data-mode-reel") === "1";
    appeler(bouton.dataset.url, { vendeur_prive: reelValider }).then(function (donnees) {
      mettreEnAttente(bouton, false);
      if (donnees.statut) {
        afficherMessage("Validation terminée.", false);
        afficherValidation(donnees);
      } else {
        afficherMessage(donnees.message || "La validation a échoué.", true);
      }
    });
  }

  function importer(bouton, numero, confirmer) {
    mettreEnAttente(bouton, true);
    var reel = document.getElementById("actions").getAttribute("data-mode-reel") === "1";
    appeler(bouton.dataset.url, { vendeur_prive: reel, confirmer_doublon: confirmer }).then(function (donnees) {
      mettreEnAttente(bouton, false);
      if (donnees.statut_http === 409 && donnees.doublon) {
        if (window.confirm(donnees.message + " Importer quand même ?")) { importer(bouton, numero, true); }
        return;
      }
      if (donnees.ok && donnees.state === "error") {
        afficherMessage("B2Brouter a reçu la facture mais l'a mise en erreur" +
          (donnees.error_message ? " : " + donnees.error_message : "."), true);
      } else if (donnees.ok) {
        afficherMessage("Facture importée dans le bac à sable : identifiant " + donnees.id + ", état " + donnees.state + ".", false);
      } else {
        var lignes = (donnees.anomalies || []).map(function (a) { return a.texte; });
        afficherMessage(donnees.message || "L'import a échoué.", true, lignes, donnees);
        return;
      }
      var rafraichir = document.querySelector('[data-action="rafraichir"]');
      if (rafraichir && donnees.id !== undefined && donnees.id !== null) {
        rafraichir.dataset.id = String(donnees.id);
        rafraichir.disabled = false;
        rafraichir.removeAttribute("title");
      }
    });
  }

  function statut(bouton, zoneId) {
    mettreEnAttente(bouton, true);
    appeler(bouton.dataset.url, { id: bouton.dataset.id }).then(function (donnees) {
      mettreEnAttente(bouton, false);
      if (donnees.ok) {
        var ligne = bouton.closest ? bouton.closest("tr[data-historique]") : null;
        if (ligne) {
          var cellule = ligne.querySelector(".etat-import");
          if (cellule) { cellule.textContent = donnees.state; }
        }
        montrer(zoneId, "État de la facture " + donnees.id + " : " + donnees.state + ".", false);
      } else {
        montrer(zoneId, donnees.message || "La lecture du statut a échoué.", true, donnees);
      }
    });
  }

  function montrer(zoneId, texte, erreur, donnees) {
    var zone = document.getElementById(zoneId);
    if (!zone) { afficherMessage(texte, erreur, null, donnees); return; }
    zone.className = "message" + (erreur ? " message-erreur" : "");
    vider(zone);
    zone.appendChild(creer("span", "", texte));
    ajouterDetail(zone, donnees);
    zone.hidden = false;
  }

  function tester(bouton) {
    mettreEnAttente(bouton, true);
    appeler(bouton.dataset.url, {}).then(function (donnees) {
      mettreEnAttente(bouton, false);
      montrer("resultat-connexion", donnees.message || "Pas de réponse.", !donnees.ok);
    });
  }

  document.addEventListener("click", function (evenement) {
    var bouton = evenement.target.closest ? evenement.target.closest("button[data-action]") : null;
    if (!bouton || bouton.disabled) { return; }
    var zone = document.getElementById("actions");
    var numero = zone ? zone.getAttribute("data-facture") : "";
    var action = bouton.dataset.action;
    if (action === "generer") { generer(bouton, numero); }
    if (action === "valider") { validerFacture(bouton); }
    if (action === "importer") { importer(bouton, numero, false); }
    if (action === "rafraichir") { statut(bouton, "message"); }
    if (action === "statut") { statut(bouton, "resultat-statut"); }
    if (action === "ping") { tester(bouton); }
  });

  document.addEventListener("change", function (evenement) {
    var case_ = evenement.target;
    if (!case_.matches || !case_.matches("input[data-case-vendeur-reel]")) { return; }
    var actif = case_.checked;
    appeler(case_.dataset.url, { actif: actif }).then(function (donnees) {
      if (donnees.ok) { window.location.reload(); return; }
      case_.checked = false;
      var zone = document.getElementById("message-mode");
      if (!zone) { return; }
      vider(zone);
      zone.appendChild(creer("span", "", (donnees.message || "Le mode n'a pas pu être changé.") + " "));
      if (donnees.lien) {
        var lien = creer("a", "", "Ouvrir la page Mon vendeur");
        lien.setAttribute("href", donnees.lien);
        zone.appendChild(lien);
      }
      zone.hidden = false;
    });
  });
})();
