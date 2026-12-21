import csv, os, random
# Create the data folder if it does not already exist.
os.makedirs("data", exist_ok=True)
random.seed(42)                                   # same seed = same files every run
# Simulate differences in how suppliers may format invoice numbers.
def noisy_invoice(inv):                           # how the other side might write the same invoice
    return random.choice([inv, inv.replace("-", "/"), inv.lower(), inv.replace("INV-", "INV")])
# Store internal records, supplier records, and expected matching results.
books, portal, key = [], [], []
# Generate 200 synthetic internal transactions and their supplier-side records.
for i in range(1, 201):
    vendor = f"VND-{random.randint(101, 130)}"
    inv = f"INV-{1000 + i}"
    amount = round(random.uniform(500, 90000), 2)
    day = random.randint(1, 28)
    books.append([i, vendor, inv, f"2026-10-{day:02d}", amount])
    roll = random.random()
    if roll < 0.08:                               # 8%: supplier never reported it
        key.append([i, "", "missing_on_portal"]); continue
    pid = 10000 + i
    p_amount = amount + random.choice([0, 0, 0, 0.4, -0.6]) if roll > 0.5 else amount
    portal.append([pid, vendor, noisy_invoice(inv), f"2026-10-{min(28, day + random.choice([0, 0, 1])):02d}", round(p_amount, 2)])
    key.append([i, pid, "match"])
# Write the generated records and expected results into separate CSV files.
for name, rows, head in [("books.csv", books, ["id", "vendor", "invoice", "date", "amount"]),
                         ("portal.csv", portal, ["id", "vendor", "invoice", "date", "amount"]),
                         ("answer_key.csv", key, ["books_id", "portal_id", "truth"])]:
    with open(os.path.join("data", name), "w", newline="") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)
print(len(books), "book rows,", len(portal), "portal rows,", sum(1 for k in key if k[2] != "match"), "missing")
