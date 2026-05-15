from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


FIELD_LABELS = {
    "policyNumber": ("policy number", "policy no", "policy #"),
    "policyholderName": ("policyholder name", "policyholder", "insured name"),
    "effectiveDates": ("effective dates", "effective date", "policy period"),
    "incidentDate": ("incident date", "date of loss", "date"),
    "incidentTime": ("incident time", "time of loss", "time"),
    "incidentLocation": ("incident location", "location of loss", "location"),
    "description": ("description", "loss description", "description of accident"),
    "claimant": ("claimant",),
    "thirdParties": ("third parties", "third party"),
    "contactDetails": ("contact details", "contact info", "contact information"),
    "assetType": ("asset type", "vehicle type", "type"),
    "assetId": ("asset id", "asset identifier", "vehicle id", "vehicle registration", "vin", "v.i.n."),
    "estimatedDamage": ("estimated damage", "damage estimate", "estimate amount"),
    "claimType": ("claim type", "line of business"),
    "attachments": ("attachments", "attachment"),
    "initialEstimate": ("initial estimate",),
}

LABEL_WORDS = {
    "agency",
    "carrier",
    "claimant",
    "contact",
    "description",
    "effective",
    "estimate",
    "insured",
    "location",
    "policy",
    "remarks",
    "vehicle",
}

MANDATORY_FIELDS = [
    "policyNumber",
    "policyholderName",
    "effectiveDates",
    "incidentDate",
    "incidentTime",
    "incidentLocation",
    "description",
    "claimant",
    "contactDetails",
    "assetType",
    "assetId",
    "estimatedDamage",
    "claimType",
    "attachments",
    "initialEstimate",
]

SUSPICIOUS_WORDS = ("fraud", "inconsistent", "staged")
DAMAGE_THRESHOLD = 25_000


def process_path(path: str | Path) -> dict[str, Any]:
    input_path = Path(path)
    text = read_document(input_path)
    return process_document_text(text)


def read_document(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8")
    if suffix == ".pdf":
        return read_pdf(path)
    raise ValueError(f"Unsupported file type: {path.suffix}. Use TXT or PDF.")


def read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("PDF support requires pypdf. Run: pip install -r requirements.txt") from exc

    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def process_document_text(text: str) -> dict[str, Any]:
    extracted = extract_fields(text)
    missing = find_missing_fields(extracted)
    inconsistent = find_inconsistent_fields(extracted)
    route, reasoning = route_claim(extracted, missing, inconsistent)
    return {
        "extractedFields": extracted,
        "missingFields": missing,
        "inconsistentFields": inconsistent,
        "recommendedRoute": route,
        "reasoning": reasoning,
    }


def extract_fields(text: str) -> dict[str, Any]:
    lines = normalize_lines(text)
    fields: dict[str, Any] = {}

    for line in lines:
        parsed = parse_field_line(line)
        if not parsed:
            continue
        field, value = parsed
        if field not in fields and is_credible_value(field, value):
            fields[field] = coerce_field(field, value)

    return fields


def normalize_lines(text: str) -> list[str]:
    cleaned_lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = re.sub(r"\s+", " ", line).strip()
        if stripped:
            cleaned_lines.append(stripped)
    return cleaned_lines


def parse_field_line(line: str) -> tuple[str, str] | None:
    if ":" not in line:
        return None
    label, value = line.split(":", 1)
    normalized_label = normalize_label(label)
    for field, labels in FIELD_LABELS.items():
        if normalized_label in labels:
            return field, clean_value(value)
    return None


def normalize_label(label: str) -> str:
    label = label.strip().lower()
    label = re.sub(r"^[\-*•\s]+", "", label)
    label = re.sub(r"\s*\([^)]*\)", "", label)
    label = re.sub(r"[^a-z0-9.# ]+", " ", label)
    return re.sub(r"\s+", " ", label).strip()


def clean_value(value: str) -> str:
    return value.strip().strip(" .;")


def is_credible_value(field: str, value: str) -> bool:
    if not value:
        return False

    lowered = value.lower()
    if len(value) > 220:
        return False
    if sum(1 for word in LABEL_WORDS if word in lowered) >= 2:
        return False
    if field in {"estimatedDamage", "initialEstimate"}:
        return parse_money(value) is not None
    if field in {"incidentDate", "incidentTime"} and not re.search(r"\d", value):
        return False
    return True


def coerce_field(field: str, value: str) -> Any:
    if field in {"estimatedDamage", "initialEstimate"}:
        parsed = parse_money(value)
        return parsed if parsed is not None else value
    return value


def parse_money(value: str) -> int | None:
    match = re.search(r"(\d[\d,]*(?:\.\d+)?)", value)
    if not match:
        return None
    return int(float(match.group(1).replace(",", "")))


def find_missing_fields(fields: dict[str, Any]) -> list[str]:
    missing = []
    for field in MANDATORY_FIELDS:
        value = fields.get(field)
        if value is None or value == "":
            missing.append(field)
    return missing


def find_inconsistent_fields(fields: dict[str, Any]) -> list[str]:
    inconsistent = []
    estimated_damage = numeric_value(fields.get("estimatedDamage"))
    initial_estimate = numeric_value(fields.get("initialEstimate"))
    if estimated_damage is not None and initial_estimate is not None and estimated_damage != initial_estimate:
        inconsistent.append("estimatedDamage/initialEstimate")
    return inconsistent


def route_claim(fields: dict[str, Any], missing: list[str], inconsistent: list[str]) -> tuple[str, str]:
    description = str(fields.get("description", "")).lower()
    suspicious_hits = [word for word in SUSPICIOUS_WORDS if word in description]
    if suspicious_hits:
        return (
            "Investigation Flag",
            f"Description contains investigation keyword(s): {', '.join(suspicious_hits)}.",
        )

    if missing:
        return (
            "Manual review",
            f"Mandatory field(s) missing: {', '.join(missing)}.",
        )

    if inconsistent:
        return (
            "Manual review",
            f"Inconsistent field(s) found: {', '.join(inconsistent)}.",
        )

    claim_type = str(fields.get("claimType", "")).lower()
    if "injury" in claim_type:
        return "Specialist Queue", "Claim type is injury, requiring specialist handling."

    estimated_damage = numeric_value(fields.get("estimatedDamage"))
    if estimated_damage is not None and estimated_damage < DAMAGE_THRESHOLD:
        return (
            "Fast-track",
            f"Estimated damage {estimated_damage} is below {DAMAGE_THRESHOLD} and all mandatory fields are present.",
        )

    if estimated_damage is not None:
        return (
            "Manual review",
            f"Estimated damage {estimated_damage} is at or above {DAMAGE_THRESHOLD}, requiring adjuster review.",
        )

    return "Manual review", "Estimated damage could not be parsed confidently."


def numeric_value(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        return parse_money(value)
    return None


def dumps_result(result: dict[str, Any], pretty: bool = False) -> str:
    if pretty:
        return json.dumps(result, indent=2, ensure_ascii=False)
    return json.dumps(result, separators=(",", ":"), ensure_ascii=False)
