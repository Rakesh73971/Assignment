# Autonomous Insurance Claims Processing Agent

Lightweight FNOL (First Notice of Loss) processor for the Synapx assessment.
It extracts claim fields from TXT or PDF files, validates mandatory fields, applies
routing rules, and returns the requested JSON payload.

## Features

- Extracts policy, incident, party, asset, estimate, claim type, and attachment fields.
- Flags missing mandatory fields.
- Flags inconsistent estimate values.
- Detects investigation keywords such as `fraud`, `inconsistent`, and `staged`.
- Routes claims to Fast-track, Manual review, Investigation Flag, or Specialist Queue.
- Provides short reasoning for the routing decision.

## Routing Priority

1. Investigation Flag when suspicious wording appears in the description.
2. Manual review when mandatory fields are missing.
3. Manual review when extracted values are inconsistent.
4. Specialist Queue when claim type is injury.
5. Fast-track when estimated damage is below 25,000.
6. Manual review for high-value claims that need adjuster attention.

## Project Structure

```text
fnol_agent/
  agent.py      Core extraction, validation, and routing logic
  cli.py        Command-line interface
samples/
  fast_track.txt
  injury_claim.txt
  manual_review_missing.txt
  suspicious_claim.txt
output/
  acord_pdf_result.json
  assessment_brief_result.json
requirements.txt
```

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

The app can process TXT files without dependencies. `pypdf` is only needed for
PDF input.

## Provided PDF Verification

Both PDFs in the project root were scanned with the CLI:

```bash
python -m fnol_agent.cli "Assessment_Brief_Synapx.pdf" --pretty
python -m fnol_agent.cli "ACORD-Automobile-Loss-Notice-12.05.16.pdf" --pretty
```

The assessment brief is not a claim document, and the ACORD file is a blank
loss-notice template. The agent therefore avoids extracting label text as claim
data, reports mandatory claim fields as missing, and routes both to
`Manual review`. Saved verification outputs are available in `output/`.

## Run

Process one document:

```bash
python -m fnol_agent.cli samples/fast_track.txt
```

Process every file in a folder:

```bash
python -m fnol_agent.cli samples --pretty
```

Save output:

```bash
python -m fnol_agent.cli samples --pretty --output output.json
```

## Example Output

```json
{
  "extractedFields": {
    "policyNumber": "POL-10045",
    "policyholderName": "Aarav Mehta",
    "effectiveDates": "2026-01-01 to 2026-12-31",
    "incidentDate": "2026-04-10",
    "incidentTime": "09:35",
    "incidentLocation": "MG Road, Bengaluru",
    "description": "Minor rear bumper damage after a low-speed collision.",
    "claimant": "Aarav Mehta",
    "thirdParties": "None reported",
    "contactDetails": "aarav@example.com, +91-90000-10045",
    "assetType": "Vehicle",
    "assetId": "KA01AB1234",
    "estimatedDamage": 18500,
    "claimType": "vehicle",
    "attachments": "photos, repair estimate",
    "initialEstimate": 18500
  },
  "missingFields": [],
  "inconsistentFields": [],
  "recommendedRoute": "Fast-track",
  "reasoning": "Estimated damage 18500 is below 25000 and all mandatory fields are present."
}
```

## Approach

The solution uses deterministic extraction rules so the behavior is transparent
and easy to evaluate. It normalizes common FNOL label variants, parses currency
values, checks mandatory and inconsistent fields, then applies routing rules in
a clear priority order. This keeps the agent lightweight while still matching
the requested insurance workflow.
