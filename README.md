# Assistant Bourse (Trade Republic) — notifications Telegram

Le bot ne passe **aucun ordre** : il t'informe, tu agis dans ton application.

## Ce que tu reçois
Tous les récapitulatifs ont **la même structure, dans le même ordre**, en un seul message :

`🌍 Marché` (S&P 500, Nasdaq, CAC 40, VIX, ambiance : combien de tes valeurs montent ou baissent) → `💼 Tes positions` → `⚡ Gros changements` (gros mouvements, changements de tendance, stop touché, séance inhabituelle) → `📰 Actus à retenir` (6 titres au plus, une seule fois chacun : positions et mauvaises nouvelles d'abord) → `📈 Tendances de fond` (regroupées : haussière / repli / baissière) → `⏰ À surveiller`.

- **Synthèse d'ouverture (≈ 15h45, après l'ouverture de Wall Street)** : cette structure, au cours en direct. Pas de setups swing : leur entrée se fait « à l'ouverture », déjà passée.
- **Synthèse de clôture (≈ 22h25)** : la même structure sur la séance terminée, puis un second message « 📋 Détail du soir » (nouveaux setups validés pour demain, bilans de semaine et de mois).
- **En séance (toutes les 10 min)** : un seul message « 🚨 Alertes », seulement si gros mouvement, mouvement brutal en 1 h, actualité sensible, ou événement sur une de tes positions (stop touché…).
- **`/synthese` à tout moment** : la même synthèse à l'instant (marché ouvert : cours en direct ; fermé : dernière séance). Elle ne « consomme » aucune actualité : les prochaines alertes ne sont pas modifiées.
- Réglages (`config.json`) : `"synthese": {"seuil_gros_mouvement": 0.6}` (part du seuil d'alerte journalier au-delà de laquelle un mouvement compte comme « gros » ; 0,6 = 3 % pour une grande valeur).
- Le briefing « matin » de 8h existe toujours mais est désactivé : `"briefings": {"matin": ["07:40", "10:00"]}` pour le réactiver. Les autres fenêtres : `"ouverture": ["15:40", "18:30"]`, `"soir": ["22:20", "23:50"]`.

## Flash : toutes les grosses infos, le plus vite possible
- Le bot surveille en continu **18 flux publics gratuits, sans clé, interrogés en parallèle** : Google News (dépêches Reuters, Bloomberg, AP, AFP… en anglais et en français, souvent la source la plus rapide), Yahoo Finance, CNBC (US et monde), MarketWatch, Bloomberg, WSJ (marchés et monde), Financial Times, Seeking Alpha, BBC, Les Echos, BFM, Réserve fédérale, BCE (+ Finnhub si `FINNHUB_KEY`, clé gratuite). Un flux en panne ou bloqué est simplement ignoré. et envoie **immédiatement** tout ce qui compte pour le marché : banques centrales, taux, inflation, droits de douane, guerre, pétrole, faillites, krach / envolée, fusions de plusieurs milliards, grands noms…
- **Pas de filtre sur tes valeurs** : chaque titre reçoit un score d'importance (mots-clés, montants, % de mouvement, grands noms). Tes valeurs et positions *ajoutent* des points (💼 = une de tes positions), elles ne servent jamais à exclure. Les titres du genre « 5 actions à acheter » sont écartés.
- Une même histoire n'est envoyée qu'une fois, même sous plusieurs titres ou sources. 5 infos au plus par message, le reste est résumé en une ligne.
- Les grosses infos envoyées en flash reviennent aussi dans « 📰 Actus à retenir » des synthèses (sous l'étiquette « Marché »), une seule fois.
- Fenêtre : 7h-23h30 (Paris), jours ouvrés. Réglages : `"flash": {"seuil": 4, "fenetre": ["07:00", "23:30"], "max_par_message": 5, "week_end": false, "actif": true}` (seuil plus bas = plus d'infos ; plus haut = seulement les plus grosses). Ajouter une source : `"flux_en_plus": [{"nom": "...", "url": "...", "bonus": 0}]` (`"flux"` remplace toute la liste).
- Chaque info tient sur trois lignes : une pastille d'importance (🔴 majeure, 🟠 importante, 🟡 à noter) et le titre complet en français ; puis **« → conséquence possible »** (ex. Fed pas pressée de baisser ses taux → taux élevés plus longtemps, pression sur la tech ; déduite par règles, gratuitement, et seulement quand un vrai événement est reconnu : rachat annoncé, droits de douane imposés, nouvelles sanctions, résultats meilleurs ou pires que prévu… sinon la ligne est omise ; c’est une piste, pas une prévision) ; puis, en petit, **pourquoi elle compte** (🏦 banques centrales / taux, 🌐 droits de douane, ⚔️ géopolitique, 📉 forte baisse…), si elle touche une de tes valeurs (💼 position, 👀 suivie), la source et l'heure de publication (heure de Paris).
- Les avant-papiers (« La Fed va-t-elle… ? », « ce que les investisseurs doivent savoir »), les articles d'analyse ou d'opinion (« Tesla Stock: … », « the case for… ») et les sites d'opinion (Motley Fool, Zacks, Simply Wall St…) sont écartés.
- Vitesse : en boucle permanente (`python run.py daemon`), les flux sont relus **toutes les 30 s** (`"intervalle_s": 30`) avec des requêtes conditionnelles (un flux inchangé répond instantanément, sans rien retélécharger).

## 📡 Cours en direct (gratuit)
- **`/cours`** : tes positions puis ta watchlist au cours du moment, avec la variation du jour, l'état de la place (🟢 ouverte / ⚪ fermée), l'âge du cours et sa source. `/cours nvidia meta` : seulement ces valeurs.
- Sources, toutes gratuites : **flux temps réel Yahoo** (WebSocket, sans clé, en boucle permanente), **Finnhub** pour les actions US si `FINNHUB_KEY` (clé gratuite, temps réel), sinon le dernier cours **Yahoo**. Certaines places européennes peuvent avoir jusqu'à 15 min de retard chez Yahoo : l'âge du cours est toujours affiché.
- En boucle permanente (`python run.py daemon`), le bot s'abonne au flux temps réel de toutes tes valeurs et vérifie **toutes les minutes** stops, objectifs et gros mouvements du jour au cours en direct (sans attendre le passage de 5 min). Une alerte déjà envoyée n'est pas répétée.
- Réglages : `"cours": {"actif": true, "intervalle_s": 60, "flux_temps_reel": true}`.

## 🐦 Les news de X, gratuitement
- L'API de X et celle de Grok (xAI) sont **payantes** (≈ 0,005 $ par post lu, plus les jetons pour Grok). Le bot passe donc par les **chaînes Telegram publiques qui recopient en direct les comptes X les plus rapides**, lues sans compte ni clé :
  - `WalterBloomberg` = @DeItaone (Walter Bloomberg), le compte de dépêches marché le plus suivi sur X ;
  - `financialjuice` = @financialjuice (macro, banques centrales, géopolitique).
- Leurs messages passent par le même filtre que le flash (score d'importance, doublons, traduction) et sont relus à chaque passage (30 s en boucle permanente).
- Réglages : `"flash": {"telegram": ["WalterBloomberg", "financialjuice"], "bonus_telegram": 1}`. Toute chaîne publique dont la page `https://t.me/s/<nom>` s'affiche fonctionne ; `"telegram": []` pour couper.

## 🔥 Les modes du moment (lundi, mercredi, vendredi ≈ 8h30, et `/modes` à tout moment)
Un récap des **thèmes qui montent** (quantique, IA, nucléaire, spatial, défense, crypto…), de leurs **leaders** et de **pourquoi ils montent** :
- 16 thèmes suivis, chacun un panier d'actions (ex. Quantique : IonQ, Rigetti, D-Wave, Quantum Computing Inc, Arqit). Pour chaque thème : variation médiane sur 5 j, 1 mois et 3 mois, nombre de valeurs en hausse, afflux de volume. Les thèmes « 🔥 en feu » / « 📈 haussiers » sont détaillés, du plus fort au moins fort ; 🆕 = absent du récap précédent.
- **Pourquoi** : les actus des 7 derniers jours (recherche Google News sur le thème + actus Yahoo des leaders) sont classées par moteur : contrats, soutien public, résultats, analystes, partenariats, avancée technologique, rachats, levées de fonds (dilution), spéculation… avec les 3 titres les plus parlants (traduits, avec lien).
- ⚠️ si la mode est très spéculative (déjà +40 % en 1 mois, volatilité > 80 %/an, levées de fonds dans l'actu).
- Aussi : les thèmes qui **refroidissent** (prises de bénéfices), ceux **à la traîne**, et un **radar** des plus fortes hausses US de la veille hors thèmes suivis, pour repérer une nouvelle mode.
- Réglages : `"modes": {"actif": true, "jours": ["lundi", "mercredi", "vendredi"], "fenetre": ["08:30", "15:00"], "top": 4}`. Ajouter un thème : `"themes_en_plus": [{"nom": "Batteries", "emoji": "🔋", "requete": "battery stocks", "mots": ["battery"], "valeurs": {"QS": "QuantumScape", "EOSE": "Eos Energy"}}]` (`"themes"` remplace toute la liste).



## Réactivité
- **Sur GitHub Actions** : cron toutes les 5 min (le minimum de GitHub, avec 5 à 20 min de retard possible). Pour du vrai quasi-temps réel, lance plutôt **`python run.py daemon`** sur un Raspberry Pi, un petit VPS ou un vieux PC : flash chaque minute, alertes de cours toutes les 5 min, commandes Telegram en quelques secondes (long polling). Variables d'environnement : `TG_TOKEN`, `TG_CHAT`, `FINNHUB_KEY` ; l'état est gardé dans `state.json` (pense à `git pull` avant de relancer). Ne lance pas le daemon et le cron GitHub en même temps.
- **Réponse aux commandes en ≈ 30 s (optionnel)** : sans webhook, le bot ne lit tes messages qu'à chaque passage du cron. Avec le webhook, chaque message déclenche aussitôt un passage `commands`.
  1. Crée un Worker Cloudflare (gratuit) avec `worker/telegram-webhook.js` et ses 4 variables (`TG_CHAT`, `WEBHOOK_SECRET`, `GH_REPO`, `GH_TOKEN` ; jeton GitHub limité à ce dépôt, permission *Contents: Read and write*).
  2. Branche Telegram dessus : `https://api.telegram.org/bot<TG_TOKEN>/setWebhook?url=<url du worker>&secret_token=<WEBHOOK_SECRET>`.
  3. Quand un webhook est actif, Telegram interdit `getUpdates` : les messages passent uniquement par le Worker (pour revenir en arrière : `deleteWebhook`).
  Limite : si tu envoies plusieurs commandes en quelques secondes, GitHub ne garde qu'un passage en attente ; renvoie la dernière si elle reste sans réponse.
- **Horaires exacts (optionnel)** : appelle `POST /repos/<toi>/bourse/actions/workflows/bot.yml/dispatches` (`{"ref":"main"}`) depuis cron-job.org à 15h45 et 22h25 (heure de Paris) : bien plus ponctuel que le cron GitHub.

## Actualités : moins de bruit
- Un article n'est gardé que s'il cite la valeur (nom, alias ou ticker) : « Spotify relevé, Alibaba lancé… » n'est plus classé sous Microsoft. Désactivable : `"actus": {"filtrer_pertinence": false}`.
- La même histoire sous deux titres ou deux sources (ex. Amazon / Decart) n'est envoyée qu'une fois.
- Les titres sont traduits en parallèle. Fréquence des actus en séance : `"alertes": {"actus_toutes_les_min": 10}` (mettre 30 pour l'ancien rythme).

## Trois façons de suivre une position (`/achat nvidia …`)
| Mot-clé | Horizon | Ce que fait le bot |
|---|---|---|
| *(rien)* ou `pullback` / `breakout` / `capitulation` | **swing**, 2 jours à 1 semaine | stop, objectif et délai calculés ; t'alerte quand stop/objectif touché, quand remonter le stop, à l'approche du délai |
| `tendance` | **2-3 mois et plus** | stop suiveur « chandelier » (plus haut de clôture − k × ATR) qui ne fait que monter ; tu gardes tant que la tendance tient ; alerte si la clôture passe sous le stop |
| `long` | très long terme | suivi sans stop : alerte si −X % depuis l'achat ou depuis le sommet |

Écris ton achat **sans prix** (`/achat nvidia`) : le bot prend le cours Yahoo, dans la même devise que ses calculs. Si tu donnes un prix très différent du cours Yahoo (euros au lieu de dollars), il le signale et utilise le cours Yahoo.

## Notifications en français
Tout le texte envoyé est en français. Les titres d'actualité (souvent en anglais chez Yahoo/Finnhub) sont traduits automatiquement ; si la traduction est indisponible, le titre d'origine est conservé. Pour la couper : `"traduire_actus": false` dans `config.json`.

## « Attention X demain » et bilans semaine / mois
- **Matin** : section « À surveiller (7 jours) » ; **soir** : « Attention : à surveiller sous 48 h ». On y trouve les résultats (ex. « D-Wave : résultats demain »), les détachements de dividende (le cours baisse d'autant) et tes propres événements.
- Les résultats et dividendes concernent aussi les valeurs de l'`univers` (Apple, Tesla, LVMH…), même sans position ni watchlist. Pour limiter aux valeurs de la watchlist : `"alertes_univers": false`.
- **Soir** : « Séance inhabituelle » si une valeur a un volume ≥ 3 × la normale ou un gap à l'ouverture.
- **Dernière séance de la semaine (vendredi) et du mois** : bilan des variations de toutes tes valeurs (🔥 / ⚠️ au-delà d'un seuil), plus hauts/bas sur 12 mois, changements de tendance de la période. Seuils : `recap` dans `config.json`.
- **Tes événements** (levée de blocage SpaceX, réunion de la Fed…) : ajoute-les dans `config.json`, par exemple
  `"evenements": [{"ticker": "SPCX", "date": "2026-11-05", "texte": "résultats prévus"}, {"date": "2026-12-16", "texte": "réunion de la Fed"}]`
  (`ticker` facultatif). Les dates de résultats et de dividendes viennent de Yahoo, parfois incomplètes ou approximatives.
- Limite : les jours fériés ne sont pas gérés, donc si le vendredi est férié le bilan de semaine saute.

## Commandes
`/synthese` · `/cours` (`/cours nvidia`) · `/modes` · `/tendances` · `/idees` (`/idees tout`) · `/avis nvidia` · `/achat nvidia [prix] [quantité] [tendance|pullback|breakout|capitulation|long]` · `/stop nvidia 138,5` · `/vente nvidia [prix]` · `/statut` · `/bilan` · `/aide`

## Tendance de fond
États : 🟢 haussière (au-dessus des moyennes 50 et 200 j) · 🟡 repli dans la tendance · 🔴 baissière (sous la moyenne 200 j) · ⚪ trop récente pour juger (moins de 200 séances, ex. SpaceX).
Un changement n'est signalé que s'il est confirmé par 2 clôtures. C'est un filtre de risque, pas une prévision.

## Mise en route
1. Dépôt GitHub **privé** avec tous ces fichiers. GitHub n'exécute le bot que si `bot.yml` est dans `.github/workflows/` (dossier caché, souvent ignoré par le glisser-déposer). Le dossier visible **`workflows/`** contient la même copie : envoie-le avec le reste, puis dans GitHub ouvre `workflows/bot.yml` → ✏️ → dans le nom du fichier, remplace `workflows/bot.yml` par `.github/workflows/bot.yml` → *Commit*. (Si `.github/workflows/bot.yml` existe déjà dans ton dépôt, rien à faire.)
2. Secrets : `TG_TOKEN`, `TG_CHAT` (et `FINNHUB_KEY` en option). Settings → Actions → General → *Read and write permissions*.
3. Onglet Actions → *bot* → *Run workflow* : d'abord **test**, puis **backtest** (quelques minutes), puis **matin**.
4. Ensuite tout est automatique (modes disponibles : `test`, `ouverture`, `soir`, `modes`, `watch`, `commands`, `backtest`). En cas de souci, regarde les logs de l'exécution dans l'onglet Actions.

## Backtests (mode `backtest`)
- **Swing** : chaque setup est « validé » seulement s'il bat une entrée sans signal, après frais, de façon régulière. Le dernier backtest n'en a validé aucun : le bot masque donc les idées non validées (`/idees tout` pour les voir, ou `"montrer_non_valides": true` dans `config.json`).
- **Tendance** : compare 3 règles à « garder » (rendement par an, baisse maximale, temps investi, par catégorie). Il dit si la règle limite les chutes et à quel prix. Lis le message reçu avant de t'y fier.
- Limites : valeurs choisies avec le recul (biais de survie), période surtout haussière, passé ≠ futur.

## 🤖 Bot de trading intraday (simulation et paper trading, aucun ordre réel)
Un second module, `bourse/intraday/`, compare plusieurs stratégies intraday sur l'historique, puis les fait jouer chaque soir en **paper trading** (capital virtuel). Il ne passe **jamais** d'ordre réel : rien dans le code ne parle à un courtier.

**Ce qu'il fait**
1. **Détection du régime du jour** : tendance haussière, tendance baissière, journée qui oscille ou marché calme, à partir de l'ATR journalier, de l'écart-type des rendements 5 min (comparé à sa médiane sur 20 jours), de l'ADX intrajournalier et de la pente de la VWAP.
2. **Stratégies comparées**, toutes sur SPY et QQQ par défaut :
   - cassure du range d'ouverture (30 premières minutes, stop de l'autre côté, objectif 2 R) ;
   - croisement EMA 9/21 (stop 1,5 ATR, sortie au croisement inverse) ;
   - retour à la moyenne Bollinger/RSI autour de la VWAP (objectif : retour à la VWAP) ;
   - **adaptative** : attend 60 min, détecte le régime avec les seules barres déjà connues, puis suit la tendance, joue le retour à la moyenne ou ne fait rien si le marché est calme ;
   - **copy-trading** (voir plus bas) ;
   - référence : **buy & hold** de l'indice.
3. **Gestion du risque commune** : 0,5 % du capital risqué par trade (taille = risque / distance au stop), stop-loss obligatoire, perte max de 2 % par jour (tout est fermé, plus de trade ce jour-là), tout est clôturé 5 min avant la fin de séance, frais (1 $/ordre) et glissement (2 pb par exécution) inclus. Décision à la clôture d'une barre, exécution à l'ouverture de la suivante ; si stop et objectif sont touchés dans la même barre, on compte le stop.
4. **Tableau de bord** (`intraday/tableau_de_bord.html`, un seul fichier à ouvrir dans le navigateur) : comparatif côte à côte (rendement, rendement annualisé, drawdown max, Sharpe, % de trades gagnants, nombre de trades, profit factor), courbes de capital et de drawdown, détail par régime de marché, effet du retard en copy-trading, derniers trades avec leur raison, en backtest et en paper trading.

**Lancer**
- `python run.py intraday-demo --dry` : tout le circuit sur des données **synthétiques**, hors ligne, pour voir le tableau de bord (`intraday/tableau_de_bord_demo.html`). Ces chiffres ne disent rien du vrai marché.
- `python run.py intraday-backtest` : backtest sur 2 ans + copy-trading, résumé Telegram, tableau de bord.
- `python run.py intraday-paper` : après la clôture US, joue la séance du jour et met à jour `intraday/paper.json`. Lancé automatiquement chaque soir de semaine par `.github/workflows/intraday.yml` (onglet Actions → *intraday* → *Run workflow* pour choisir un autre mode). Le tableau de bord est aussi joint au run (Artifacts).
- `python run.py intraday-seance` : pendant la séance, les positions virtuelles ouvertes à l'instant.

**Données** : sans clé, Yahoo ne donne que 60 jours en 5 min ; pour 2 ans, le backtest passe donc en barres de **60 min** (le tableau de bord l'indique). Pour 2 ans en 5 min, crée un compte gratuit [Alpaca](https://alpaca.markets) (données IEX) et ajoute les secrets `ALPACA_KEY` et `ALPACA_SECRET` : il est utilisé automatiquement. Le paper trading utilise toujours des barres de 5 min. On peut aussi déposer ses fichiers dans `intraday/donnees/<SYMBOLE>.csv` avec `"intraday": {"donnees": {"source": "csv"}}`.

**Copy-trading** : chaque source est simulée deux fois, « avec retard » (achat à l'ouverture qui suit la publication, ce qui est réellement faisable) et « sans retard » (le lendemain de l'opération, théorique). L'écart = ce que coûte le retard. Une ligne ne dépasse pas 10 % du capital, stop de −15 % par ligne, durée max 120 jours pour une transaction copiée. Portefeuilles quotidiens (ce n'est pas de l'intraday).
- **Fonds (déclarations 13F de la SEC)** : Berkshire Hathaway, Pershing Square, Scion par défaut (`"copie": {"fonds_13f": [{"nom": "...", "cik": "..."}]}`). Publiés jusqu'à 45 jours après la fin du trimestre. La SEC exige un contact : renseigne `"intraday": {"copie": {"sec_user_agent": "Prénom Nom ton@email"}}`, sinon cette source est ignorée. CUSIP → ticker via OpenFIGI (gratuit ; secret `OPENFIGI_KEY` facultatif pour aller plus vite).
- **Élus US (STOCK Act)** : pas de source officielle gratuite en JSON (les anciens fichiers House/Senate Stock Watcher ne sont plus accessibles). Donne un fichier ou une URL au format `transaction_date, disclosure_date, ticker, type, representative` : `"elus": {"fichier": "intraday/elus.csv", "qui": ["Pelosi"]}` (`qui` vide = tous les élus ensemble).
- **Traders eToro et autres** : l'API eToro demande une clé ; copie à la main les opérations d'un portefeuille public dans `intraday/portefeuilles/<nom>.csv` (modèle : `modele.csv.exemple`), un fichier par trader.

**Stratégies à la semaine** (barres journalières, positions gardées quelques nuits, même gestion du risque) : elles reprennent les setups swing de l'app (`bourse/setups.py` : repli en tendance haussière, cassure 20 jours avec volume, rebond après chute brutale) et ajoutent l'**élan de la semaine** (achat le lundi si la semaine précédente a monté et que le cours est au-dessus de sa moyenne 50 j, revente le vendredi). Le backtest les compare à l'intraday sur la même période, puis sur 10 ans. En paper trading, elles sont rejouées chaque soir depuis la date de départ. Variantes testées en plus : élan et rebond à 2 % de risque, et élan et rebond avec **levier 2** (position de 2 fois le capital, intérêts d'emprunt de 6 %/an comptés chaque nuit). `"hebdo": {"actif": false}` pour les couper.

**Variantes et test d'un mois** : en plus des 4 stratégies, 5 variantes sont simulées chaque jour (cassure 15 min et 60 min, EMA 20/50, retour à la moyenne avec stop large, adaptative sans vente à découvert). Ajoute les tiennes dans `"intraday": {"variantes": [...]}` (voir `reglages.py`). Le paper trading démarre à la séance `"paper": {"debut": "AAAA-MM-JJ"}` (il rattrape les séances manquées tant qu'elles datent de moins de 59 jours) et envoie un **bilan classé** au bout de `"bilan_apres_seances": 21` séances (≈ 1 mois). Avec un petit capital (1 000), les fractions d'action sont utilisées et les frais fixes pèsent lourd : 1 $ par ordre = 0,2 % par aller-retour.

**Réglages** : clé `"intraday"` de `config.json` (symboles, capital, risque, régime, stratégies, copie). Toutes les valeurs par défaut sont dans `bourse/intraday/reglages.py`.

**Limites** : le passé ne garantit rien ; le glissement réel peut être plus fort que 2 pb à l'ouverture ou lors des news ; la vente à découvert est simulée sans coût d'emprunt ; les régimes sont des règles simples, à vérifier sur le tableau de bord avant de s'y fier.

## Tests
`python -m unittest discover -s tests` (données synthétiques, aucun accès réseau).

## SpaceX
Cotée au Nasdaq sous **SPCX** depuis le 12 juin 2026 : historique court, donc pas de moyenne 200 j avant ~200 séances (le bot l'indique). Classée « pari » (seuils larges). Points de vigilance : résultats prévus début novembre (date non confirmée), levées de blocage échelonnées des actionnaires d'avant l'IPO (à vérifier), volatilité forte.
