"""« Telle info → telle conséquence possible » : une phrase courte, par règles (gratuit, sans IA payante).

Le thème (Fed, inflation, droits de douane, pétrole…) et le sens de l'info (hausse / baisse, ton dur / ton doux,
meilleur / pire que prévu) sont reconnus par mots-clés, en anglais et en français, puis associés à l'effet
habituel sur les marchés. C'est une piste de lecture, pas une prévision : le marché peut réagir autrement,
surtout si l'info était déjà attendue.
"""
import re


def _has(pat, low):
    return re.search(pat, low) is not None


HAWK = (r"hike|raise|raising|hawkish|not in a hurry|no rush|in no hurry|higher for longer|hold(?:s|ing)? (?:rates|steady)|"
        r"keeps? rates|pause|hausse des taux|relève|remonte|maintient|pas press")
DOVE = r"\bcuts?\b|cutting|lower(?:s|ing)? rates|dovish|easing|baisse (?:des|ses) taux|abaisse|assoupl"
HOT = r"hotter|above (?:expectations|estimates|forecast)|accelerat|jumps?|rises?|rose|higher than|surges?|plus fort|accélère|grimpe|dépasse"
COLD = r"cooler|cools?|below (?:expectations|estimates|forecast)|slows?|eases?|falls?|fell|lower than|ralentit|recule|plus faible|baisse"
UP = r"surge|soar|jump|rall(?:y|ies)|climbs?|rises?|rose|gains?|record|higher|bondit|s'envole|grimpe|flambe|hausse"
DOWN = r"plunge|plummet|tumble|sink|slump|falls?|fell|drops?|slides?|lower|crash|chute|plonge|s'effondre|dégringole|recule|baisse"
BEAT = r"beats?|tops?|raises? (?:guidance|outlook|forecast)|record (?:revenue|profit|sales)|above estimates|dépasse les attentes|relève (?:ses|sa) prévision"
MISS = (r"miss(?:es)?|cuts? (?:guidance|outlook|forecast)|profit warning|below estimates|weak(?:er)? (?:guidance|outlook)|layoffs?|"
        r"job cuts|avertissement|abaisse (?:ses|sa) prévision|licenciements")


def consequence(title, theme=None):
    """Conséquence possible d'un titre (texte court en français), ou None si rien de clair."""
    low = (title or "").lower()
    t = theme or ""
    if "Banques centrales" in t:
        if _has(HAWK, low):
            return "taux élevés plus longtemps : pression possible sur la tech et les valeurs de croissance, dollar plus fort"
        if _has(DOVE, low):
            return "baisse des taux : plutôt favorable aux actions (tech, petites valeurs), dollar plus faible"
        return "décision ou discours de banque centrale à venir : volatilité possible sur les indices et le dollar"
    if "Macro" in t:
        jobs = _has(r"jobs|payrolls|nonfarm|unemployment|emploi|chômage", low)
        hot, cold = _has(HOT, low), _has(COLD, low)
        if _has(r"unemployment|jobless|chômage", low):          # chômage qui monte = emploi qui faiblit
            hot, cold = cold, hot
        if hot:
            return ("emploi solide : la Fed peut attendre pour baisser ses taux, pression possible sur les actions" if jobs else
                    "inflation ou croissance plus forte : moins de baisses de taux en vue, pression possible sur les actions")
        if cold:
            return ("emploi en recul : crainte de ralentissement, mais baisses de taux plus probables" if jobs else
                    "inflation ou croissance plus faible : baisses de taux plus probables, plutôt favorable aux actions")
        return "chiffre macro attendu : il peut faire bouger les taux et les indices à sa publication"
    if "Commerce" in t:
        return "tensions commerciales : pression possible sur les exportateurs et les secteurs visés"
    if "Géopolitique" in t:
        if _has(r"ceasefire|peace|deal|truce|cessez-le-feu|accord|paix", low):
            return "détente : soulagement possible sur les actions, baisse du pétrole et de l'or"
        return "tension géopolitique : or et pétrole souvent en hausse, actions sous pression, défense soutenue"
    if "Pétrole" in t:
        if _has(UP, low) or _has(r"output cut|production cut|baisse de (?:la )?production", low):
            return "pétrole plus cher : bon pour les pétrolières (TotalEnergies…), mauvais pour l'aérien et l'inflation"
        if _has(DOWN, low):
            return "pétrole moins cher : pression sur les pétrolières, bon pour l'aérien et pour l'inflation"
        return "mouvement possible sur le pétrole et les valeurs de l'énergie"
    if "Crise" in t:
        return "risque de contagion : pression possible sur les banques et sur l'ensemble du marché"
    if "Dette" in t:
        return "taux d'emprunt du pays en hausse possible : pression sur ses obligations et ses banques"
    if "Fusion" in t:
        return "la cible monte souvent vers le prix proposé ; l'acheteur peut reculer"
    if "Résultats" in t:
        if _has(MISS, low):
            return "déception : baisse probable de l'action, ses concurrents peuvent suivre"
        if _has(BEAT, low):
            return "bonne surprise : hausse probable de l'action, parfois de tout son secteur"
        return "résultats : forte variation possible de l'action à la publication"
    if "Justice" in t:
        return "risque d'amende ou de sanctions : pression possible sur l'action"
    if "Forte baisse" in t:
        return "chute brutale : attendre que ça se stabilise avant d'acheter ; son secteur peut suivre"
    if "Forte hausse" in t:
        return "mouvement déjà fait : prudence avant d'acheter après coup"
    if "Crypto" in t:
        return "volatilité probable sur les valeurs liées aux cryptos (Coinbase, MicroStrategy, mineurs)"
    return None


def for_stock(title, kind):
    """Conséquence pour une actu de valeur (titre + sens détecté) ; règle générique si aucun thème ne colle."""
    from .flash import theme
    c = consequence(title, theme(title))
    if c:
        return c
    if kind == "neg":
        return "mauvaise nouvelle : pression possible sur l'action"
    if kind == "pos":
        return "bonne nouvelle : soutien possible pour l'action"
    return None
