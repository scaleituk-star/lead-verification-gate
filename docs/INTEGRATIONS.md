# Integrations: n8n, Make, Zapier, forms and CRMs

Every integration follows one shape:

1. Your form, inbox or CRM sends the lead as JSON to the gate.
2. The gate returns a verdict: `genuine`, `plausible-unverified-live`,
   `unverified` or `fraud-risk`, with evidence and `next_cheapest_step`.
3. Your workflow routes by verdict. It never routes by score alone.

| Verdict | Route |
|---|---|
| `genuine` | Owner queue, confirm scope on a call |
| `plausible-unverified-live` | Verify queue: run live checks or one manual check before pricing |
| `unverified` | One specific question plus a call offer, no pricing pack |
| `fraud-risk` | Log and close, or one verification reply with no pricing or bank details |

A form submission alone can never reach `genuine`. Operator-only fields
(`callback_verified`, `verification_code_returned`, `agreement_signed`,
header data) are stripped from webhook submissions, because a submitter
must never be able to assert their own verification. Genuine needs a
later operator step: callback to a number taken from the business's own
listing (not the lead-supplied number), a returned verification code, or
a trusted-header email from your own mailbox.

## Run the webhook

```bash
pip install .
LEAD_GATE_WEBHOOK_TOKEN=change-me lead-gate serve --port 8790 --history history.jsonl
curl -X POST localhost:8790/lead \
  -H 'Content-Type: application/json' \
  -H 'X-Lead-Gate-Token: change-me' \
  -d '{"business":"Hart Homeware Ltd","email":"amelia@harthomeware.example.co.uk",
       "website":"https://harthomeware.example.co.uk",
       "message":"Our checkout loses mobile customers. Happy to talk."}'
```

`GET /health` returns status and version. Bodies over 256 KB are refused.
Put TLS, authentication and rate limiting in front before exposing the
server beyond your own network. It is a stdlib example server, not a
hardened public service. Only the lead domain and website go to the
public live-check sources, never the message, name or phone.

No server handy? Call the CLI from any workflow that can run a command:
`lead-gate --input lead.json` (exit codes 0 genuine, 4 plausible, 2
unverified, 3 fraud-risk, 1 usage error), or batch a spreadsheet export:
`lead-gate --batch-csv leads.csv --html-report report.html`.

## n8n

Import `examples/n8n-workflow.json`, then set the HTTP Request node URL
to your gate and the token header. Flow: Webhook trigger receives the
form lead, HTTP Request posts it to `/lead`, a Switch node routes on
`verdict` to owner, verify and close branches. Replace the three
example Set nodes with your CRM, email or Slack nodes.

## Make

Import `examples/make-scenario.json` as a starting blueprint, or build
it by hand: Custom webhook trigger, HTTP module POST to `/lead` with
the token header, then a Router with four routes filtered on `verdict`
equal to each value above. Map `evidence` and `next_cheapest_step`
into the CRM note so a human sees why, not just the label.

## Zapier

Zapier has no importable file here, the recipe is five steps:

1. Trigger: your form app (Typeform, Webflow, Gravity Forms, HubSpot).
2. Action: Webhooks by Zapier, POST to `https://your-host/lead`, JSON
   body mapping name, business, email, phone, website, message, budget.
   Add header `X-Lead-Gate-Token`.
3. Action: Paths by Zapier, one path per verdict value.
4. Genuine and plausible paths create the CRM deal or task with
   `evidence` and `next_cheapest_step` in the note.
5. Fraud-risk path logs to a sheet and stops. No auto-reply with
   pricing on any path before verification.

## CSV batch

Export leads with columns `name,role,business,email,phone,website,
message,budget` (see `examples/leads.csv`), then:

```bash
lead-gate --batch-csv leads.csv --history history.jsonl --html-report report.html
```

One verdict JSON per line on stdout, summary counts on stderr, and a
standalone HTML report you can open or share with your team. Add `--offline`
for a no-network run; offline verdicts cap at
`plausible-unverified-live` because offline can never verify a buyer.
