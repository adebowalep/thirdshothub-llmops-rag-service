"""Find which catalog products a piece of generated text is talking about.

A product is recognised by its full name or by a shortened form that belongs to
no other product ("Hyperion", "Nimbus K14", "JOOLA duffel", "ASICS"). A form
shared by two products ("Ben Johns") identifies neither.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from src.catalog.store import Catalog

TOKEN = re.compile(r"[a-z0-9]+(?:[.'’-][a-z0-9]+)*", re.IGNORECASE)

# Too ordinary to identify a product on their own.
_ORDINARY = frozenset(
    """a air all and apparel arm bag backpack ball balls ben butter bread compression cooling
    court cushion dry elongated enhance express fast gen grip head hi indoor johns lead light
    net outdoor paddle paddles performance pickleball pickleballs pocket portable power pro pure
    rally rise roll shoes shoe signature supreme system tape team the thirdshot labs tour up warm
    warrior elite sx 3s 4.5 16mm 14mm cfs cold weather all-court volley zone pick-up pack hopper
    sleeve hoodie visor skort shorts tee sling duffel overgrip engage dura gamma""".split()
)


@dataclass(frozen=True)
class Mention:
    product_id: str
    start: int
    end: int


def normalise(token: str) -> str:
    return token.lower().replace("’", "'").removesuffix("'s")


def _runs(tokens: list[str]):
    for start in range(len(tokens)):
        for end in range(start + 1, len(tokens) + 1):
            yield tuple(tokens[start:end])


@lru_cache(maxsize=4)
def _aliases(version: str, names: tuple[tuple[str, str, str], ...]) -> dict[tuple[str, ...], str]:
    owners: dict[tuple[str, ...], set[str]] = {}
    brands: dict[str, set[str]] = {}
    for product_id, name, brand in names:
        words = [normalise(t) for t in TOKEN.findall(name)]
        brand_words = [normalise(t) for t in TOKEN.findall(brand)]
        found = set(_runs(words))
        if brand_words:
            brands.setdefault(" ".join(brand_words), set()).add(product_id)
            # "JOOLA duffel", "FILA shoes": the brand plus one later word of the name.
            found |= {(*brand_words, w) for w in words if w not in brand_words}
        for alias in found:
            owners.setdefault(alias, set()).add(product_id)

    aliases = {}
    for alias, who in owners.items():
        if len(who) != 1:
            continue
        distinctive = any(w not in _ORDINARY and not w.isdigit() for w in alias)
        if len(alias) == 1:
            if not distinctive or len(alias[0]) < 4:
                continue
        elif not distinctive and len(alias) < 3:
            continue
        aliases[alias] = next(iter(who))
    for brand, who in brands.items():
        words = tuple(brand.split())
        if len(who) == 1 and (len(words) > 1 or brand not in _ORDINARY):
            aliases[words] = next(iter(who))
    return aliases


def find_mentions(text: str, catalog: Catalog) -> list[Mention]:
    """Non-overlapping product mentions, longest match first from the left."""
    names = tuple((p["product_id"], p["name"], p.get("brand", "")) for p in catalog.values())
    aliases = _aliases(catalog.version, names)
    longest = max((len(a) for a in aliases), default=0)
    tokens = [(normalise(m.group()), m.start(), m.end()) for m in TOKEN.finditer(text)]
    found, index = [], 0
    while index < len(tokens):
        for size in range(min(longest, len(tokens) - index), 0, -1):
            window = tokens[index:index + size]
            product_id = aliases.get(tuple(t[0] for t in window))
            # A product name does not run across a line break or a comma.
            if product_id and not re.search(r"[\n,;:|(]", text[window[0][1]:window[-1][2]]):
                found.append(Mention(product_id, window[0][1], window[-1][2]))
                index += size
                break
        else:
            index += 1
    # "Selkirk Vanguard Power Air" may match as two adjacent pieces of one name.
    merged: list[Mention] = []
    for mention in found:
        last = merged[-1] if merged else None
        if last and last.product_id == mention.product_id and not text[last.end:mention.start].strip(" &-"):
            merged[-1] = Mention(last.product_id, last.start, mention.end)
        else:
            merged.append(mention)
    return merged
