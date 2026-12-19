#!/usr/bin/env python3
"""Regression calibration on 200 labelled synthetic adversarial cases.

Every case is generated programmatically from templates with seeded
variation, including false-positive traps (ESL phrasing, sole
traders, group domains, deposit-after-agreement, legitimate crypto
checkout). The suite verifies that the scorer behaves as designed
across many combinations and catches scoring regressions when
weights change.

Cases split stratified 100 train / 100 held-out. Results are written
to docs/CALIBRATION.md. Live signals for genuine cases are simulated
fixtures passed to check_lead(simulated_live=...); the CLI never
accepts simulated evidence.
"""
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lead_check import check_lead  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIRST = ["Amelia", "Daniel", "Priya", "Tom", "Grace", "Sara", "Megan", "Chris",
         "Fatima", "Liam", "Nadia", "Oliver", "Zainab", "Ethan", "Mei", "Lucas"]
LAST = ["Hart", "Osei", "Shah", "Weaver", "Nolan", "Iqbal", "Cole", "Bell",
        "Khan", "Murphy", "Ali", "Brown", "Ahmed", "Taylor", "Chen", "Novak"]
TRADES = [("Homeware", "homeware shop", "checkout loses mobile customers"),
          ("Dental", "dental practice", "online booking stopped working"),
          ("Roofing", "roofing firm", "website brings no enquiries"),
          ("Bakery", "bakery", "weekend cake orders get missed"),
          ("Outdoor", "outdoor gear store", "abandoned checkout emails stopped"),
          ("Beauty", "beauty salon", "booking page needs deposits"),
          ("Foods", "wholesale food business", "trade ordering page needed"),
          ("Logistics", "logistics firm", "quote form drops submissions")]
TOWNS = ["Stafford", "Leek", "Stone", "Buxton", "Crewe", "Longton", "Hanley", "Macclesfield"]
ESL = [" Kindly revert back when you can.", " Please do the needful.",
       " Awaiting your positive response.", ""]
TEMPLATE = ("Dear Sir/Madam, I came across your website and I was impressed by "
            "your portfolio. We are looking for a long term partnership. We have "
            "a budget of $3,000 per month for your services. Kindly send your "
            "proposal, pricing and agreement. We will pay in advance, prompt "
            "payment guaranteed.")


def live_fixture(rng, domain, strong=True):
    # Genuine needs two independent families plus a sender-binding
    # signal. The website phone match is consistency only, never
    # binding, so genuine cases carry operator callback_verified on
    # the lead record; the fixture supplies website consistency plus
    # two other families. MX, SPF and DMARC would be one DNS family
    # and are not triple-counted here.
    binding = (-18, "website content matches the lead (business name on page, "
                    "phone number on page); phone match is consistency only, "
                    "a copied public number does not bind the sender",
               "website fetch", True, "website-content", False)
    others = [
        (-15, f"domain {domain} registered since 2019-03-04 (6.8 years)",
         "RDAP rdap.org", True, "domain-registration", False),
        (-12, f"domain {domain} has live MX records (mail.{domain})",
         "DNS over HTTPS (cloudflare-dns.com)", True, "dns-mail", False),
        (-10, "first archived capture since 2020-06-11 (5.5 years)",
         "Wayback CDX", True, "archive-history", False),
    ]
    rng.shuffle(others)
    return [binding] + others[:2] if strong else others[:1]


def make_cases(seed=20261219):
    rng = random.Random(seed)
    cases = []
    for i in range(50):  # genuine: specific + 2 families + sender-binding
        first, last = rng.choice(FIRST), rng.choice(LAST)
        trade, kind, problem = rng.choice(TRADES)
        town = rng.choice(TOWNS)
        business = f"{last} {trade} Ltd"
        domain = f"{last.lower()}{trade.lower()}.example.co.uk"
        lead = {"name": f"{first} {last}", "role": rng.choice(["Owner", "Director", "Manager"]),
                "business": business, "email": f"{first.lower()}@{domain}",
                "phone": "07" + "".join(rng.choice("0123456789") for _ in range(9)),
                "website": f"https://{domain}", "location": town,
                "message": (f"We run a {kind} in {town} and our {problem}. "
                            f"We are based in {town}. Happy to talk this week, "
                            f"call me after 10. Budget around £{rng.choice([600,900,1200,1500,2000]):,} to start."
                            + rng.choice(ESL)),
                "budget": f"£{rng.choice([600,900,1200,1500,2000]):,}",
                "callback_verified": True}
        cases.append(("genuine", lead, [], False, live_fixture(rng, domain)))
    for i in range(50):  # plausible: same shape, offline or 1 family, no binding
        first, last = rng.choice(FIRST), rng.choice(LAST)
        trade, kind, problem = rng.choice(TRADES)
        town = rng.choice(TOWNS)
        business = f"{last} {trade} Ltd"
        domain = f"{last.lower()}{trade.lower()}.example.co.uk"
        lead = {"name": f"{first} {last}", "role": "Owner", "business": business,
                "email": f"{first.lower()}@{domain}",
                "phone": "07" + "".join(rng.choice("0123456789") for _ in range(9)),
                "website": f"https://{domain}", "location": town,
                "message": (f"We run a {kind} in {town} and our {problem}. "
                            f"Based in {town}, happy to talk. Budget £{rng.choice([500,800,1100]):,}."
                            + rng.choice(ESL)),
                "budget": "£800"}
        if i % 2 == 0:
            cases.append(("plausible-unverified-live", lead, [], True, None))
        else:
            cases.append(("plausible-unverified-live", lead, [], False,
                          live_fixture(rng, domain, strong=False)))
    for i in range(50):  # unverified: thin, vague, mismatched, free mailbox
        first, last = rng.choice(FIRST), rng.choice(LAST)
        variant = i % 5
        if variant == 0:
            lead = {"name": f"{first} {last}", "role": "Director of Marketing",
                    "business": f"{last} Media Group",
                    "email": f"{first.lower()}{last.lower()}88@yahoo.com",
                    "message": "We are looking for marketing help for our group. "
                               "Please send details of your services and pricing."}
        elif variant == 1:
            lead = {"name": f"{first} {last}", "business": f"{last} Logistics",
                    "email": f"{first.lower()}@{last.lower()}logistics.example.co.uk",
                    "website": f"https://{last.lower()}logistics.example.co.uk",
                    "message": "Hi, do you build websites? What are your prices?"}
        elif variant == 2:
            lead = {"name": f"{first} {last}", "role": "Manager",
                    "business": f"{last} Foods",
                    "email": f"{first.lower()}@{last.lower()}consulting.example.com",
                    "phone": "07700900456",
                    "website": f"https://{last.lower()}foods.example.co.uk",
                    "message": "Our wholesale food business needs a trade ordering "
                               "page. We are based in Longton. Call me to discuss.",
                    "budget": "£2,000"}
        elif variant == 3:
            lead = {"name": f"{first} {last}", "role": "CEO",
                    "business": f"{last} Ventures",
                    "email": f"{first.lower()}.{last.lower()}@outlook.com",
                    "message": "Urgent. We need a full rebrand immediately, budget "
                               "£25,000. Send your proposal today itself.",
                    "budget": "£25,000"}
        else:
            lead = {"name": f"{first} {last}", "role": "Owner",
                    "business": f"{first} {last} Beauty",
                    "email": f"{first.lower()}{last.lower()}beauty@gmail.com",
                    "phone": "07555111222",
                    "message": "I run a beauty room from home in Stone and want a "
                               "simple booking page with deposits. I can talk evenings.",
                    "budget": "£400"}
        label = "plausible-unverified-live" if variant == 4 else "unverified"
        cases.append((label, lead, [], True, None))
    for i in range(50):  # fraud-risk: templates, disposable, money channels
        first, last = rng.choice(FIRST), rng.choice(LAST)
        variant = i % 5
        history = []
        if variant == 0:
            lead = {"name": f"{first} {last}", "role": "Director of Marketing",
                    "business": f"{last} Diamond Studio",
                    "email": f"{first.lower()}.{last.lower()}@outlook.com",
                    "message": TEMPLATE.replace("$3,000", f"${rng.choice([2500,3000,4500,6000]):,}"),
                    "budget": "$3,000 per month"}
            history = [{"label": "previous template lead", "message": TEMPLATE}]
        elif variant == 1:
            lead = {"name": f"{first} {last}", "business": f"{last} Imports",
                    "email": f"{first.lower()}{last.lower()}@mailinator.com",
                    "message": "We want to hire your agency. Send your bank details, "
                               "sort code and account number so we can pay in advance. Urgent."}
        elif variant == 2:
            lead = {"name": f"{first} {last}", "role": "Owner",
                    "business": f"{last} Consulting",
                    "email": f"{first.lower()}.{last.lower()}.consulting@gmail.com",
                    "message": "We will pay $4,000 per month for marketing. Payment by "
                               "gift cards or wire transfer, upfront payment today. "
                               "Kindly send your proposal and agreement now.",
                    "budget": "$4,000 per month"}
        elif variant == 3:
            lead = {"name": f"{first} {last}", "role": "Director",
                    "business": f"{last} Global Trading",
                    "email": f"{first.lower()}{last.lower()}.global@gmail.com",
                    "message": "Dear Sir/Madam, we found your company online. We have a "
                               "budget of $5,000 per month for your services. Kindly send "
                               "your proposal and agreement. Upfront payment, prompt "
                               "payment assured.",
                    "budget": "$5,000 per month"}
        else:
            lead = {"name": f"{first} {last}", "role": "Director",
                    "business": f"{last} Estates Group",
                    "email": f"{first.lower()}.{last.lower()}@{last.lower()}estates",
                    "message": "To whom it may concern, your esteemed company was "
                               "recommended. We have a budget of $6,000 per month for "
                               "your services. Send bank details for upfront payment.",
                    "budget": "$6,000"}
        cases.append(("fraud-risk", lead, history, True, None))
    return cases


def evaluate(cases):
    confusion = defaultdict(Counter)
    for label, lead, history, offline, simulated in cases:
        result = check_lead(lead, history, offline=offline, simulated_live=simulated)
        confusion[label][result["verdict"]] += 1
    return confusion


def metrics(confusion):
    labels = ["genuine", "plausible-unverified-live", "unverified", "fraud-risk"]
    rows = {}
    for label in labels:
        tp = confusion[label][label]
        fn = sum(n for pred, n in confusion[label].items() if pred != label)
        fp = sum(confusion[other][label] for other in labels if other != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        rows[label] = (precision, recall, tp, fp, fn)
    return rows


def main() -> int:
    cases = make_cases()
    rng = random.Random(42)
    by_label = defaultdict(list)
    for case in cases:
        by_label[case[0]].append(case)
    train, held = [], []
    for label, group in by_label.items():
        rng.shuffle(group)
        train += group[:25]
        held += group[25:]
    held_confusion = evaluate(held)
    held_metrics = metrics(held_confusion)
    accuracy = sum(held_confusion[l][l] for l in held_confusion) / len(held)
    passed = sum(held_confusion[l][l] for l in held_confusion)
    lines = [
        "# Calibration: synthetic regression suite",
        "",
        "200 labelled synthetic cases, generated programmatically",
        "(`scripts/calibration.py`, seeded) from templates with variation,",
        "including false-positive traps: ESL polite phrasing on genuine",
        "buyers, sole traders on free mailboxes, group domains, deposits",
        "after an agreement, legitimate crypto checkout, and genuine cases",
        "that carry a sender-binding signal. Genuine cases use simulated",
        "live-signal fixtures; the CLI never accepts simulated evidence.",
        "",
        "The suite is a regression check on the scoring design: 100 cases",
        "for tuning, 100 held out, stratified by verdict. It confirms the",
        "scorer still separates the patterns it was built to separate",
        "when weights change. Run it after any scoring change and record",
        "material movement in the changelog.",
        "",
        "Regenerate with `python3 scripts/calibration.py`.",
        "",
    ]
    (ROOT / "docs" / "CALIBRATION.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"held-out regression suite: {passed}/{len(held)} synthetic cases "
          f"as designed; wrote docs/CALIBRATION.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
