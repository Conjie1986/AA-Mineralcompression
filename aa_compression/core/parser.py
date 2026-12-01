"""Turn whatever the user pastes into {item name: quantity}.

Handles the formats people actually paste:
  * EVE industry window "copy" (tab separated, may have a header row)
  * multibuy / inventory style "Tritanium 1000", "Tritanium x1000", "Tritanium\t1,000"
  * "1000 Tritanium" / "1000x Tritanium"
  * thousands separators with commas, dots or spaces
"""

import re
from collections import OrderedDict

_NUM = r"\d[\d,.\s']*"
_TRAILING = re.compile(rf"^(?P<name>.+?)\s*[x×*]?\s*(?P<qty>{_NUM})$", re.IGNORECASE)
_LEADING = re.compile(rf"^(?P<qty>{_NUM})\s*[x×*]?\s+(?P<name>.+)$", re.IGNORECASE)
_HEADER_WORDS = {"item", "name", "type", "required", "quantity", "qty"}


def _to_int(text):
    """'1,234,567' / '1.234.567' / '1 234 567' -> 1234567. Decimals are rounded up."""
    text = text.strip().replace(" ", " ").replace("'", "").replace(" ", "")
    if not text:
        return None
    # A single dot/comma followed by 1-2 digits is a decimal part ("12.5").
    m = re.fullmatch(r"(\d[\d,.]*?)[.,](\d{1,2})", text)
    if m and not re.search(r"[.,]\d{3}$", text):
        whole = re.sub(r"[.,]", "", m.group(1))
        return int(whole) + (1 if int(m.group(2)) > 0 else 0)
    digits = re.sub(r"[.,]", "", text)
    return int(digits) if digits.isdigit() else None


def _parse_tabbed(line):
    cells = [c.strip() for c in line.split("\t")]
    cells = [c for c in cells if c]
    if not cells:
        return None
    if cells[0].lower() in _HEADER_WORDS:
        return None
    name = cells[0]
    for cell in cells[1:]:
        qty = _to_int(cell.lstrip("xX×"))
        if qty is not None:
            return name, qty
    # "1000\tTritanium"
    qty = _to_int(cells[0])
    if qty is not None and len(cells) > 1:
        return cells[1], qty
    return None


def _parse_plain(line):
    for pattern in (_TRAILING, _LEADING):
        m = pattern.match(line)
        if m:
            qty = _to_int(m.group("qty"))
            name = m.group("name").strip(" :-\t")
            if qty is not None and name and not name.isdigit():
                return name, qty
    return None


def parse_items(text):
    """Return (OrderedDict name -> qty, list of lines we could not read)."""
    items = OrderedDict()
    bad = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        parsed = _parse_tabbed(line) if "\t" in line else _parse_plain(line)
        if parsed is None:
            if line.split()[0].lower() not in _HEADER_WORDS:
                bad.append(line)
            continue
        name, qty = parsed
        name = " ".join(name.split())
        if qty <= 0:
            continue
        # merge duplicates case-insensitively, keep first spelling
        key = next((k for k in items if k.lower() == name.lower()), name)
        items[key] = items.get(key, 0) + qty
    return items, bad
