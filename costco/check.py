#!/usr/bin/env python3
"""Match Costco warehouse purchases against the current Warehouse Savings page.

  check.py purchases.json [--date YYYY-MM-DD] [--html saved.html]
  check.py --deals            # just dump the parsed deals as JSON

purchases.json is a list of objects:
  {"date": "2026-12-20", "item": "1234567", "name": "...", "qty": 1,
   "unit_price": 19.99, "unit_discount": 0, "status": ""}
unit_price is the price before instant savings; unit_discount is the savings
per unit already taken on the receipt. Keep purchase data out of this repo.
"""
import argparse, datetime as dt, html, json, re, subprocess, sys

URL = "https://www.costco.com/o/-/warehouse-savings"
BADGE = re.compile(r"^(Warehouse|Online|Online[- ]Only|Warehouse[- ]Only|In-Warehouse.*)$", re.I)
STOP = {"select", "women", "womens", "mens", "with", "and", "pack", "variety", "count",
        "signature", "size", "sizes", "available"}


def text_lines(page):
    page = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", page)
    page = html.unescape(re.sub(r"<[^>]+>", "\n", page))
    return [l.strip(" \t\u200b\xa0") for l in page.splitlines() if l.strip(" \t\u200b\xa0")]


def money(text):
    m = re.search(r"\$\s*(\d+(?:\s*,\s*\d{3})*(?:\s*\.\s*\d\d)?)", text)
    return float(re.sub(r"[\s,]", "", m[1])) if m else None


def parse(page):
    lines = text_lines(page)
    valid = None
    for l in lines:
        m = re.search(r"Valid\s+(\d+/\d+/\d+)\s*-\s*(\d+/\d+/\d+)", l)
        if m:
            valid = [dt.datetime.strptime(x, "%m/%d/%y").date() for x in m.groups()]
            break
    # A deal starts at a name line followed by an availability badge.
    starts = [i for i in range(len(lines) - 1)
              if BADGE.match(lines[i + 1]) and not BADGE.match(lines[i]) and lines[i] != "&"]
    deals = []
    for n, i in enumerate(starts):
        block = lines[i + 1: starts[n + 1] if n + 1 < len(starts) else i + 40]
        if "Buy Online" in block:  # drop the next section's heading
            block = block[:block.index("Buy Online") + 1]
        j = 0
        while j < len(block) and (BADGE.match(block[j]) or block[j] == "&"):
            j += 1
        badge, body = " ".join(block[:j]), " ".join(block[j:])
        items = []
        for l in block[j:]:
            if re.match(r"(?i)items?\b", l):
                items += re.findall(r"\b\d{4,8}\b", l)
        after = re.search(r"(\$[\d\s,.]+?)\s*After\s*(\$[\d,.\s]+?)\s*OFF", body, re.I)
        save = re.search(r"Save\s*(?:up to\s*)?(\$[\d\s,.]+)(-\s*\$)?", body, re.I)
        # Some deals show only a price, with no "$ off".
        plain = None if after or save else re.search(r"(\$\s*[\d\s,]+\.\s*\d\d)(?!\s*-)\s*(?:Buy Online|$)", body)
        limit = re.search(r"Limit\s+(\d+)", body)
        deals.append({
            "name": lines[i], "badge": badge, "items": items,
            "online_only": "warehouse" not in badge.lower(),
            "sale_price": money(after[1]) if after else money(plain[1]) if plain else None,
            "varies": bool(save and save[2]),
            "off": money(after[2]) if after else money(save[1]) if save else None,
            "limit": int(limit[1]) if limit else None, "text": body[:400]})
    return valid, deals


def words(s):
    return {w for w in re.findall(r"[a-z]{4,}", s.lower().replace("'", "").replace("\u2019", ""))} - STOP


def check(purchases, valid, deals, today):
    out = []
    for p in purchases:
        if str(p.get("status", "")).strip().lower() in ("claimed", "returned", "ignore", "denied"):
            continue
        end = dt.date.fromisoformat(p["date"]) + dt.timedelta(days=30)
        if today > end:
            continue
        item, qty = str(p["item"]).strip(), int(p.get("qty", 1))
        paid = float(p["unit_price"]) - float(p.get("unit_discount") or 0)
        for d in deals:
            exact = item in d["items"]
            # "Item numbers vary" deals can only be matched loosely by name.
            loose = not d["items"] and len(words(p["name"]) & words(d["name"])) >= 1
            if d["online_only"] or not (exact or loose):
                continue
            refund = (d["off"] or 0) - float(p.get("unit_discount") or 0)
            if d["sale_price"] is not None:
                refund = paid - d["sale_price"]
            if refund < 0.01:
                continue
            units = min(qty, d["limit"] or qty)
            out.append({"match": "exact item number" if exact else "POSSIBLE - name only, verify",
                        "purchase": p, "deal": d["name"], "deal_text": d["text"],
                        "refund_per_unit": round(refund, 2), "units": units,
                        "refund_total": round(refund * units, 2),
                        "claim_by": str(min(end, valid[1])), "purchase_window_ends": str(end)})
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("purchases", nargs="?")
    a.add_argument("--date"), a.add_argument("--html"), a.add_argument("--deals", action="store_true")
    a = a.parse_args()
    today = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    page = open(a.html, errors="replace").read() if a.html else subprocess.run(
        ["curl", "-sSfL", "-m", "40", "--compressed", URL], check=True, capture_output=True, text=True).stdout
    valid, deals = parse(page)
    # Fail loudly: a changed page must never look like "no deals this week".
    if not valid or len(deals) < 40 or sum(bool(d["items"]) for d in deals) < len(deals) / 2:
        sys.exit(f"PARSE FAILED: valid={valid} deals={len(deals)}; page layout may have changed")
    if not valid[0] <= today <= valid[1]:
        sys.exit(f"STALE PAGE: savings valid {valid[0]} to {valid[1]}, today is {today}")
    if a.deals:
        return print(json.dumps(deals, indent=1))
    if not a.purchases:
        sys.exit("need purchases.json")
    print(json.dumps({"savings_valid": [str(v) for v in valid], "deals_checked": len(deals),
                      "deals_without_item_numbers": [
                          {k: d[k] for k in ("name", "off", "varies", "sale_price", "limit", "text")}
                          for d in deals if not d["items"] and not d["online_only"]],
                      "matches": check(json.load(open(a.purchases)), valid, deals, today)}, indent=1))


if __name__ == "__main__":
    main()
