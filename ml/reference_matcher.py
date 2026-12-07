import csv, os, re
from decimal import Decimal as D

def load(name):
    with open(os.path.join("data", name), newline="") as f:
        return list(csv.DictReader(f))

def clean(inv):                                   # INV/1001, inv-1001, INV1001 -> INV1001
    return re.sub(r"[^A-Z0-9]", "", inv.upper())

books, portal, key = load("books.csv"), load("portal.csv"), load("answer_key.csv")

# group portal rows by (vendor, cleaned invoice): the "blocking" idea, so we never compare everything with everything
index = {}
for p in portal:
    index.setdefault((p["vendor"], clean(p["invoice"])), []).append(p)

predicted = {}                                    # books_id -> portal_id
for b in books:
    for p in index.get((b["vendor"], clean(b["invoice"])), []):
        if abs(D(b["amount"]) - D(p["amount"])) <= D("1.00"):      # tolerance
            predicted[b["id"]] = p["id"]
            break

truth = {k["books_id"]: k["portal_id"] for k in key if k["truth"] == "match"}
tp = sum(1 for b, p in predicted.items() if truth.get(b) == p)        # correct matches
precision = tp / len(predicted)                   # of the matches we made, how many were right
recall = tp / len(truth)                          # of the true matches that exist, how many we found
print(f"matches made {len(predicted)}, true matches {len(truth)}, correct {tp}")
print(f"precision {precision:.3f}  recall {recall:.3f}")
