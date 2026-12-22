"""One-command offline demo: three fictional leads, three verdicts."""
import json

from .lead_check import check_lead

TEMPLATE = ("Dear Sir/Madam, I came across your website and I was impressed by "
            "your portfolio. We have a budget of $3,000 per month. Kindly send "
            "your proposal, pricing and agreement. We will pay in advance, "
            "prompt payment guaranteed. Awaiting your positive response.")

DEMO_LEADS = [
    ("Specific local enquiry (offline ceiling applies)", {
        "name": "Amelia Hart", "role": "Owner", "business": "Hart Homeware Ltd",
        "email": "amelia@harthomeware.example.co.uk", "phone": "07123456789",
        "website": "https://harthomeware.example.co.uk",
        "message": "We run a homeware shop in Stafford and our checkout keeps "
                   "losing mobile customers. Happy to talk this week after 10. "
                   "Budget around £1,500 to start.", "budget": "£1,500"}, []),
    ("Vague senior-title enquiry", {
        "name": "Victor Lane", "role": "Director of Marketing",
        "business": "Lane Media Group", "email": "victorlane88@yahoo.com",
        "message": "We are looking for marketing help for our group. Please "
                   "send details of your services and pricing."}, []),
    ("Template duplicate asking for a proposal pack", {
        "name": "Helen Carter", "role": "Director of Marketing",
        "business": "Carter Diamond Studio", "email": "helen.carter@outlook.com",
        "message": TEMPLATE, "budget": "$3,000 per month"},
     [{"label": "previous copied-message lead", "message": TEMPLATE}]),
]


def run_demo(as_json=False):
    results = []
    for label, lead, history in DEMO_LEADS:
        result = check_lead(lead, history, offline=True)
        result["demo_label"] = label
        results.append(result)
    if as_json:
        print(json.dumps(results, indent=2))
    else:
        print("Lead Verification Gate demo (offline, fictional leads)")
        print("Offline ceiling: best possible verdict is "
              "plausible-unverified-live. Genuine needs live checks plus "
              "sender binding.\n")
        for r in results:
            print(f"{r['demo_label']}\n  verdict: {r['verdict']}  "
                  f"score: {r['risk_score']}  confidence: {r['confidence']}")
            for item in r["evidence"][:3]:
                line = item.get("evidence", item) if isinstance(item, dict) else item
                print(f"  - {line}")
            print(f"  next: {r['next_cheapest_step']}\n")
        print("Try your own lead: lead-gate --input lead.json")
        print("Or serve it:       lead-gate serve --port 8790")
    return 0
