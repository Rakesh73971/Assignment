from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


FIELD_PATTERNS = {
    "policyNumber": [r"policy\s*(?:number|no\.?|#)\s*[:\-]\s*(.+)"],
    "policyholderName": [r"policyholder\s*(?:name)?\s*[:\-]\s*(.+)", r"insured\s*(?:name)?\s*[:\-]\s*(.+)"],
    "effectiveDates": [r"effective\s*dates?\s*[:\-]\s*(.+)", r"policy\s*period\s*[:\-]\s*(.+)"],
    "incidentDate": [r"incident\s*date\s*[:\-]\s*(.+)", r"date\s*of\s*loss\s*[:\-]\s*(.+)"],
    "incidentTime": [r"incident\s*time\s*[:\-]\s*(.+)", r"time\s*of\s*loss\s*[:\-]\s*(.+)"],
    "incidentLocation": [r"incident\s*location\s*[:\-]\s*(.+)", r"location\s*[:\-]\s*(.+)"],
    "description": [r"description\s*[:\-]\s*(.+)", r"loss\s*description\s*[:\-]\s*(.+)"],
    "claimant": [r"claimant\s*[:\-]\s*(.+)"],
    "thirdParties": [r"third\s*part(?:y|ies)\s*[:\-]\s*(.+)"],
    "contactDetails": [r"contact\s*(?:details|info|information)?\s*[:\-]\s*(.+)"],
    "assetType": [r"asset\s*type\s*[:\-]\s*(.+)", r"vehicle\s*type\s*[:\-]\s*(.+)"],
    "assetId": [r"asset\s*(?:id|identifier)\s*[:\-]\s*(.+)", r"vehicle\s*(?:id|registration|reg\.?)\s*[:\-]\s*(.+)"],
    "estimatedDamage": [r"estimated\s*damage\s*[:\-]\s*(.+)", r"damage\s*estimate\s*[:\-]\s*(.+)"],
    "claimType": [r"claim\s*type\s*[:\-]\s*(.+)"],
    "attachments": [r"attachments?\s*[:\-]\s*(.+)"],
    "initialEstimate": [r"initial\s*estimate\s*[:\-]\s*(.+)"],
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
    normalized_text = normalize_text(text)
    fields: dict[str, Any] = {}

    for field, patterns in FIELD_PATTERNS.items():
        value = first_match(normalized_text, patterns)
        if value:
            fields[field] = coerce_field(field, value)

    return fields


def normalize_text(text: str) -> str:
    cleaned_lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = re.sub(r"\s+", " ", line).strip()
        if stripped:
            cleaned_lines.append(stripped)
    return "\n".join(cleaned_lines)


def first_match(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            return clean_value(match.group(1))
    return None


def clean_value(value: str) -> str:
    return value.strip().strip(" .;")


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
