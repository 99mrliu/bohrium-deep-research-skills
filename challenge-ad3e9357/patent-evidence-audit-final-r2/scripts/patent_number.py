#!/usr/bin/env python3
"""Conservative patent identifier formatting; never asserts registry existence."""
import argparse
import json
import re
import sys
import unicodedata

ROLES = {"publication", "application", "grant", "priority", "unknown"}


def normalize(raw, role_hint="unknown"):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("patent number must be a nonempty string")
    if role_hint not in ROLES:
        raise ValueError("unsupported role hint")
    original = raw
    value = unicodedata.normalize("NFKC", raw).upper().strip()
    value = re.sub(r"\s+", " ", value)
    compact = re.sub(r"[\s,]", "", value)
    warnings = []
    jurisdiction = None
    kind_code = None
    detected = "unknown"
    normalized = compact

    application = re.fullmatch(r"([A-Z]{2})(\d{2})/(\d{6})(?:/(\d))?", compact)
    publication = re.fullmatch(r"([A-Z]{2})(\d{4})/(\d{6,8})([A-Z]\d?)?", compact)
    modern = re.fullmatch(r"([A-Z]{2})(\d{4})(\d{6,8})([A-Z]\d?)?", compact)
    us_grant = re.fullmatch(r"(US)(\d{6,8})([AB]\d?)?", compact)
    generic = re.fullmatch(r"([A-Z]{2})([A-Z0-9/-]+)", compact)

    if application:
        jurisdiction = application.group(1)
        normalized = "%s%s/%s" % (jurisdiction, application.group(2), application.group(3))
        detected = "application"
        if application.group(4):
            normalized += "/" + application.group(4)
            warnings.append("Application check digit retained but not independently validated.")
    elif publication:
        jurisdiction, year, serial, kind_code = publication.groups()
        normalized = "%s%s/%s%s" % (jurisdiction, year, serial, kind_code or "")
        detected = "publication"
    elif modern:
        jurisdiction, year, serial, kind_code = modern.groups()
        normalized = "%s%s%s%s" % (jurisdiction, year, serial, kind_code or "")
        detected = "publication" if kind_code else "unknown"
        if not kind_code:
            warnings.append("No kind code; publication role requires an external hint.")
    elif us_grant:
        jurisdiction, serial, kind_code = us_grant.groups()
        normalized = "US%s%s" % (serial, kind_code or "")
        detected = "grant" if kind_code and kind_code.startswith("B") else "unknown"
        if not kind_code:
            warnings.append("US serial-like number without kind code; role remains unknown.")
    elif generic:
        jurisdiction = generic.group(1)
        normalized = compact
        warnings.append("Generic normalized form only; number grammar and role are not validated.")
    else:
        warnings.append("Unrecognized number grammar; retained as compact uppercase text.")

    role = role_hint
    if role_hint == "unknown":
        role = detected
    elif detected != "unknown" and detected != role_hint:
        warnings.append("Role hint %s differs from grammar-derived %s; source evidence required." % (role_hint, detected))
        role = "unknown"
    if role_hint == "priority":
        warnings.append("Priority role comes only from the supplied source/hint, not number syntax.")
    warnings.append("Normalization does not establish existence, ownership, family membership, or legal status.")
    return {
        "raw": original, "normalized": normalized, "role": role,
        "jurisdiction": jurisdiction, "kind_code": kind_code,
        "existence_verified": False, "warnings": warnings,
    }


def self_test():
    cases = [
        ("US 2024/0123456 A1", "unknown", "publication", "US2024/0123456A1"),
        ("US20240123456A1", "publication", "publication", "US20240123456A1"),
        ("US 12/345,678", "unknown", "application", "US12/345678"),
        ("US 7654321 B2", "unknown", "grant", "US7654321B2"),
        ("US 7654321", "unknown", "unknown", "US7654321"),
        ("WO 2024/123456 A1", "grant", "unknown", "WO2024/123456A1"),
    ]
    for raw, hint, role, expected in cases:
        actual = normalize(raw, hint)
        assert actual["role"] == role, (raw, actual)
        assert actual["normalized"] == expected, (raw, actual)
        assert actual["existence_verified"] is False
    print("PASS: 6 synthetic number-format checks; no registry existence asserted.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", nargs="?")
    parser.add_argument("--role", choices=sorted(ROLES), default="unknown")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if not args.number:
        parser.error("number is required unless --self-test is used")
    try:
        print(json.dumps(normalize(args.number, args.role), ensure_ascii=False, indent=2))
        return 0
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
