"""Réseaux sociaux, gratuitement : les chaînes Telegram publiques qui recopient en direct les comptes X les plus rapides.

L'API de X (Twitter) et celle de Grok (xAI) sont payantes (≈ 0,005 $ par post lu dans les deux cas, en décembre 2026).
On passe donc par l'aperçu web public des chaînes Telegram (https://t.me/s/<chaine>) : gratuit, sans compte, sans clé.
  • WalterBloomberg : recopie @DeItaone (Walter Bloomberg), le compte X de dépêches marché le plus suivi
  • financialjuice  : recopie @financialjuice (dépêches macro, banques centrales, géopolitique)

Les titres passent ensuite par le même filtre que les autres flux du flash (score d'importance, doublons…).

Réglages (config.json) : "flash": {"telegram": ["WalterBloomberg", "financialjuice"], "bonus_telegram": 1}
("telegram": [] pour couper ; n'importe quelle chaîne publique dont l'aperçu t.me/s/<nom> s'affiche fonctionne.)
"""
import re
import html
import datetime as dt

import requests

CHANNELS = ["WalterBloomberg", "financialjuice"]
UA = {"User-Agent": "Mozilla/5.0 (compatible; bourse-bot)"}
_POST = re.compile(r'data-post="([\w]+/\d+)"')
_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
_TIME = re.compile(r'<time[^>]*datetime="([^"]+)"')


def _plain(fragment):
    text = re.sub(r"<br\s*/?>", " ", fragment)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_telegram(page, channel, bonus=0, now=None):
    """Messages d'un aperçu t.me/s/<chaine> -> [{title, src, url, ts, bonus}] (du plus ancien au plus récent)."""
    out = []
    starts = [m.start() for m in _POST.finditer(page)]
    for i, pos in enumerate(starts):
        block = page[pos: starts[i + 1] if i + 1 < len(starts) else len(page)]
        post = _POST.match(block, 0).group(1)
        tm, tx = _TIME.search(block), _TEXT.search(block)
        if not tx:
            continue                                      # photo / vidéo sans texte
        text = _plain(tx.group(1))
        text = re.sub(r"\s*[-–]?\s*\(?@\w+\)?\s*$", "", text)        # signature « (@WalterBloomberg) » en fin de message
        if len(text) < 12:
            continue
        try:
            ts = dt.datetime.fromisoformat(tm.group(1)).timestamp() if tm else None
        except ValueError:
            ts = None
        out.append({"title": text[:400], "src": f"{channel} (Telegram)", "url": f"https://t.me/{post}",
                    "ts": ts or (now.timestamp() if now else dt.datetime.now(dt.timezone.utc).timestamp()),
                    "bonus": bonus})
    return out


def fetch_telegram(channel, now, bonus=0, timeout=6):
    try:
        r = requests.get(f"https://t.me/s/{channel}", headers=UA, timeout=timeout)
        r.raise_for_status()
        return parse_telegram(r.text, channel, bonus, now)
    except requests.RequestException as e:
        print(f"Telegram {channel} indisponible ({type(e).__name__})")
        return []
