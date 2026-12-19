#!/usr/bin/env python3
"""Labelled benchmark: 16 fictional leads, expected verdict each.

All names, businesses and domains are fictional. Runs offline so the
score is deterministic. Offline scoring cannot reach a live-verified verdict, so strong cases are labelled plausible-unverified-live. Exit 0 only if every case matches its label.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lead_check import check_lead  # noqa: E402

TEMPLATE = (
    "Dear Sir/Madam, I came across your website and I was impressed by "
    "your portfolio. We are looking for a long term partnership. We have "
    "a budget of $3,000 per month for your services. Kindly send your "
    "proposal, pricing and agreement. We will pay in advance, prompt "
    "payment guaranteed. Awaiting your positive response."
)

CASES = [
    ("plausible-unverified-live", "local retailer, company email, specific need, call offered", {
        "name": "Amelia Hart", "role": "Owner", "business": "Hart Homeware Ltd",
        "email": "amelia@harthomeware.example.co.uk", "phone": "07123456789",
        "website": "https://harthomeware.example.co.uk",
        "message": "We run a homeware shop in Stafford and our online store "
                   "checkout keeps losing mobile customers. We are based in "
                   "Stafford town centre. Happy to talk this week, call me "
                   "after 10. Budget around £1,500 to start.",
        "budget": "£1,500"}, []),
    ("plausible-unverified-live", "clinic, matching domain, profile supplied", {
        "name": "Daniel Osei", "role": "Practice Manager",
        "business": "Northgate Dental", "email": "daniel@northgatedental.example.co.uk",
        "phone": "+44 1782 555010", "website": "https://northgatedental.example.co.uk",
        "social_profiles": ["https://profiles.example/northgate-dental"],
        "message": "Our dental practice needs online booking fixed before "
                   "the new hygienist starts. We are in Newcastle-under-Lyme. "
                   "Can we book a call Thursday morning to walk through it?",
        "budget": "£900"}, []),
    ("plausible-unverified-live", "trades firm, plain specific message", {
        "name": "Priya Shah", "role": "Director", "business": "Shah Roofing Ltd",
        "email": "priya@shahroofing.example.co.uk", "phone": "07890123456",
        "website": "https://shahroofing.example.co.uk",
        "message": "We run a roofing firm covering Stoke and Crewe. Our "
                   "website brings no enquiries and the Google listing shows "
                   "old hours. We sell repairs and full re-roofs. Visit us "
                   "or call, whichever suits. Looking at £600 to £1,000.",
        "budget": "£800"}, []),
    ("plausible-unverified-live", "ecommerce seller with order problem detail", {
        "name": "Tom Weaver", "role": "Founder", "business": "Weaver Outdoor",
        "email": "tom@weaveroutdoor.example.com", "phone": "+447700900123",
        "website": "https://weaveroutdoor.example.com",
        "social_profiles": ["https://profiles.example/weaver-outdoor"],
        "message": "We sell walking gear online, about forty orders a week, "
                   "and abandoned checkout emails stopped working last month. "
                   "Based in Buxton. Happy to talk and share screen. "
                   "Budget £1,200 for the fix and setup.",
        "budget": "£1,200"}, []),
    ("plausible-unverified-live", "sole trader, free email, specific but no website", {
        "name": "Grace Nolan", "role": "Owner", "business": "Grace Nolan Beauty",
        "email": "gracenolanbeauty@gmail.com", "phone": "07555111222",
        "message": "I run a beauty room from home in Stone and want a simple "
                   "booking page with deposits. What would that cost and how "
                   "long does it take? I can talk evenings.",
        "budget": "£400"}, []),
    ("unverified", "senior title, free email, vague", {
        "name": "Victor Lane", "role": "Director of Marketing",
        "business": "Lane Media Group", "email": "victorlane88@yahoo.com",
        "message": "We are looking for marketing help for our group. Please "
                   "send details of your services and pricing. Budget to be "
                   "confirmed after review."}, []),
    ("unverified", "domain mismatch, otherwise plausible", {
        "name": "Sara Iqbal", "role": "Manager", "business": "Iqbal Foods",
        "email": "sara@iqbalconsulting.example.com", "phone": "07700900456",
        "website": "https://iqbalfoods.example.co.uk",
        "message": "Our wholesale food business needs a trade ordering page. "
                   "We are based in Longton. Call me to discuss volumes and "
                   "delivery areas before quoting.", "budget": "£2,000"}, []),
    ("unverified", "short vague enquiry, company email only", {
        "name": "Chris Bell", "business": "Bell Logistics",
        "email": "chris@belllogistics.example.co.uk",
        "website": "https://belllogistics.example.co.uk",
        "message": "Hi, do you build websites? What are your prices?"}, []),
    ("unverified", "big budget, free email, no site, urgent", {
        "name": "Marcus Webb", "role": "CEO", "business": "Webb Ventures",
        "email": "marcuswebb.ventures@outlook.com",
        "message": "Urgent. We need a full rebrand and ecommerce build "
                   "immediately, budget £25,000. Send your proposal today "
                   "itself and we decide this week.", "budget": "£25,000"}, []),
    ("fraud-risk", "exact template duplicate of a previous lead", {
        "name": "Helen Carter", "role": "Director of Marketing",
        "business": "Carter Diamond Studio", "email": "helen.carter@outlook.com",
        "message": TEMPLATE, "budget": "$3,000 per month"},
     [{"label": "previous template lead", "message": TEMPLATE}]),
    ("fraud-risk", "template phrases, upfront, no business evidence", {
        "name": "George Miles", "role": "Director", "business": "Miles Global Trading",
        "email": "georgemiles.global@gmail.com",
        "message": "Dear Sir/Madam, we found your company online. We have a "
                   "budget of $5,000 per month for your services. Kindly send "
                   "your proposal and agreement. Upfront payment, prompt "
                   "payment assured. Please revert back urgently.",
        "budget": "$5,000 per month"}, []),
    ("fraud-risk", "disposable email asking for bank details", {
        "name": "Kevin Doyle", "business": "Doyle Imports",
        "email": "kevindoyle@mailinator.com",
        "message": "We want to hire your agency. Send your bank details, sort "
                   "code and account number so we can pay in advance. "
                   "Urgent, within 24 hours."}, []),
    ("fraud-risk", "gift card payment channel", {
        "name": "Anna Reid", "role": "Owner", "business": "Reid Consulting",
        "email": "anna.reid.consulting@gmail.com",
        "message": "We will pay $4,000 per month for marketing. Payment by "
                   "gift cards or wire transfer, upfront payment today. "
                   "Kindly send your proposal and agreement now.",
        "budget": "$4,000 per month"}, []),
    ("fraud-risk", "near duplicate with names and amounts swapped", {
        "name": "Laura Finch", "role": "Head of Marketing",
        "business": "Finch Jewellery House", "email": "laura.finch@icloud.com",
        "message": TEMPLATE.replace("$3,000", "$4,500"),
        "budget": "$4,500 per month"},
     [{"label": "previous template lead", "message": TEMPLATE}]),
    ("fraud-risk", "invalid email, template, bank ask", {
        "name": "Paul Grant", "role": "Director", "business": "Grant Estates Group",
        "email": "paul.grant@grantestates",
        "message": "To whom it may concern, your esteemed company was "
                   "recommended. We have a budget of $6,000 per month for "
                   "your services. Send bank details for upfront payment. "
                   "Awaiting your positive response.", "budget": "$6,000"}, []),
    ("plausible-unverified-live", "returning style enquiry, history present, no match", {
        "name": "Megan Cole", "role": "Owner", "business": "Cole Bakery",
        "email": "megan@colebakery.example.co.uk", "phone": "07987654321",
        "website": "https://colebakery.example.co.uk",
        "message": "Our bakery in Leek takes cake orders by phone and we "
                   "keep missing weekend orders. We sell celebration cakes "
                   "and bread subscriptions. Book a call next week and I "
                   "will show you the order book. Budget about £700.",
        "budget": "£700"},
     [{"label": "previous template lead", "message": TEMPLATE}]),
]


def main() -> int:
    passed = 0
    for expected, label, lead, history in CASES:
        result = check_lead(lead, history, offline=True)
        ok = result["verdict"] == expected
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'} expected={expected:<11} "
              f"got={result['verdict']:<11} score={result['risk_score']:>4}  {label}")
    print(f"benchmark {passed}/{len(CASES)}")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
