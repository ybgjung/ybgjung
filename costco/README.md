# Costco price adjustment checker

`check.py` compares warehouse purchases with Costco's current
[Warehouse Savings](https://www.costco.com/o/-/warehouse-savings) page and lists
items that dropped in price within 30 days of purchase.

    python3 check.py purchases.json --date YYYY-MM-DD
    python3 check.py --deals

The input format is described at the top of `check.py`. It exits with an error,
rather than reporting no matches, if the page is out of date or can't be parsed.

This repo is public: never commit receipts or purchase data.
