"""Past mistake: usable live search results were Wikipedia only."""
import json
from urllib.parse import quote


def search(q, get):
    lang = "en"
    u = f"https://{lang}.wikipedia.org/w/api.php?action=query&list=search&format=json&srsearch={quote(q)}"
    blob = get(u)
    o = json.loads(blob)
    return [{"title": x["title"], "url": f"https://{lang}.wikipedia.org/wiki/{x['title']}"} for x in o["query"]["search"]]
