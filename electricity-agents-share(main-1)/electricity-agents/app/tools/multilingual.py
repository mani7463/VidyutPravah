"""Multilingual (English, Telugu script, Romanised Telugu) complaint understanding,
joint-evidence clustering (never merging distinct villages/assets!), and bilingual draft updates.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

# Cross-lingual concept lexicon mapping English, Telugu script, and Romanised Telugu phrases
CONCEPT_LEXICON: dict[str, tuple[str, ...]] = {
    "low_voltage": (
        "low voltage", "voltage is unusually low", "voltage drop", "dim", "slow",
        "lights are dim", "fans are slow", "fan slow",
        "వోల్టేజ్", "తక్కువగా", "నెమ్మదిగా", "ఫ్యాన్",
        "voltage chala takkuva", "voltage low", "takkuva ga undi", "fan nemmadiga",
        "nemmadiga tirugutondi", "dim lights", "slow fan",
    ),
    "no_power": (
        "no electricity", "power cut", "no power", "blackout", "current gone",
        "కరెంట్ లేదు", "విద్యుత్ లేదు", "పవర్ కట్",
        "current ledhu", "current ledu", "power ledhu", "power ledu",
    ),
    "line_damage": (
        "wire is hanging", "wire hanging", "damaged wire", "fallen pole", "sparking",
        "cable", "లైన్", "వైర్", "తెగి", "తీగ",
        "wire tegindi", "wire hanging", "pole virigindi", "spark",
    ),
    "transformer_issue": (
        "transformer", "burning", "smoke", "oil leak", "loud sound", "noise",
        "ట్రాన్స్‌ఫార్మర్", "ట్రాన్స్ఫార్మర్", "పొగ", "వాసన",
        "transformer nundi", "poga", "vasana", "sound vastundi",
    ),
    "billing_meter": (
        "bill", "meter", "reading", "high bill",
        "బిల్", "మీటర్",
        "bill chala ekkuva", "meter pani", "ekkuva vachindhi",
    ),
    "landmark_market": ("market", "మార్కెట్", "bazaar"),
    "landmark_temple": ("temple", "గుడి", "gudi"),
    "landmark_water_tank": ("water tank", "వాటర్ ట్యాంక్"),
    "landmark_school": ("school", "స్కూల్", "పాఠశాల"),
}

_PUNCT_RE = re.compile(r"[^\w\s\u0C00-\u0C7F]+")


def detect_script(text: str) -> str:
    if any("\u0C00" <= ch <= "\u0C7F" for ch in (text or "")):
        return "Telugu script"
    t = (text or "").lower()
    if any(
        tok in t
        for tok in (
            "daggara", "chala", "takkuva", "undi", "ledhu", "ledu", "maa ",
            "intlo", "ekkuva", "vachindhi", "nundi", "nemmadiga", "tirugutondi",
        )
    ):
        return "Romanised Telugu"
    return "English"


def extract_concepts(text: str, category: str = "", landmark: str = "") -> set[str]:
    """Map English, Telugu script, and Romanised Telugu complaint text into shared concepts."""
    haystack = _PUNCT_RE.sub(" ", f"{text} {category} {landmark}".lower())
    matched: set[str] = set()
    for concept, phrases in CONCEPT_LEXICON.items():
        if any(p in haystack for p in phrases):
            matched.add(concept)
    # Normalize category fallback
    cat_l = (category or "").lower()
    if "low voltage" in cat_l or "fluctuation" in cat_l:
        matched.add("low_voltage")
    if "no electricity" in cat_l or "restoration" in cat_l:
        matched.add("no_power")
    if "line damage" in cat_l:
        matched.add("line_damage")
    if "transformer" in cat_l:
        matched.add("transformer_issue")
    if "meter" in cat_l or "billing" in cat_l:
        matched.add("billing_meter")
    return matched


def semantic_similarity(a_concepts: set[str], b_concepts: set[str]) -> float:
    """Jaccard similarity over shared cross-lingual concept sets."""
    if not a_concepts or not b_concepts:
        return 0.0
    union = a_concepts | b_concepts
    return round(len(a_concepts & b_concepts) / len(union), 3)


def cluster_complaints_with_evidence(
    complaints: list[dict[str, Any]],
) -> dict[str, Any]:
    """Group candidate complaints using BOTH cross-lingual semantics AND joint area+asset evidence.

    Enforces POL02 / TEST-11 / TEST-12 / TEST-13 / TEST-14:
    - Same complaint meaning in Telugu, English, and Romanised Telugu maps to the same concepts.
    - Shared landmark (e.g. 'Market') NEVER merges complaints from different villages or transformers!
    - Rows flagged `event_mapping_status == 'CONFLICT'` are NEVER auto-merged.
    """
    annotated: list[dict[str, Any]] = []
    conflict_rows: list[dict[str, Any]] = []

    for c in complaints:
        text = c.get("complaint_text", "")
        village = c.get("village") or c.get("area") or "UNKNOWN_AREA"
        tx_id = c.get("transformer_id") or c.get("transformer_no") or "UNKNOWN_TX"
        feeder_id = c.get("feeder_id") or c.get("feeder_no") or "UNKNOWN_FEEDER"
        landmark = c.get("landmark") or ""
        category = c.get("category") or c.get("complaint_category") or ""
        concepts = extract_concepts(text, category, landmark)
        issue_concepts = {k for k in concepts if not k.startswith("landmark_")}
        detected_lang = c.get("language") or detect_script(text)

        entry = {
            **c,
            "resolved_village": village,
            "resolved_transformer_id": tx_id,
            "resolved_feeder_id": feeder_id,
            "detected_script": detect_script(text),
            "language": detected_lang,
            "concepts": sorted(concepts),
            "issue_concepts": sorted(issue_concepts),
        }
        annotated.append(entry)

        if str(c.get("event_mapping_status", "")).upper() == "CONFLICT":
            conflict_rows.append(
                {
                    "complaint_id": c["complaint_id"],
                    "linked_event_id": c.get("linked_event_id"),
                    "transformer_id": tx_id,
                    "area": village,
                    "reason": "Source event mapping conflict retained for human review (no auto-merge).",
                }
            )

    # Joint-evidence bucket key: feeder + transformer + village + primary issue concept
    buckets: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in annotated:
        if str(item.get("event_mapping_status", "")).upper() == "CONFLICT":
            continue
        primary_issue = item["issue_concepts"][0] if item["issue_concepts"] else "general"
        key = (
            item["resolved_feeder_id"],
            item["resolved_transformer_id"],
            item["resolved_village"].strip().lower(),
            primary_issue,
        )
        buckets[key].append(item)

    candidate_groups: list[dict[str, Any]] = []
    for (feeder_id, tx_id, village_key, issue), items in sorted(buckets.items()):
        if not items:
            continue
        # Calculate pairwise cross-lingual similarity inside group vs anchor
        anchor = set(items[0]["concepts"])
        sims = [semantic_similarity(anchor, set(x["concepts"])) for x in items]
        langs = sorted({x["language"] for x in items})
        landmarks = sorted({x.get("landmark", "") for x in items if x.get("landmark")})
        times = sorted(str(x.get("reported_at_ist") or x.get("complaint_date") or "") for x in items)

        candidate_groups.append(
            {
                "group_id": f"GRP-{feeder_id}-{tx_id}-{village_key.replace(' ', '_')}-{issue}",
                "feeder_id": feeder_id,
                "transformer_id": tx_id,
                "village": items[0]["resolved_village"],
                "primary_issue": issue,
                "complaint_count": len(items),
                "languages_present": langs,
                "shared_landmarks": landmarks,
                "avg_semantic_similarity": round(sum(sims) / len(sims), 3),
                "time_window": {"first": times[0], "last": times[-1]},
                "cluster_status": "CANDIDATE_ONLY_UNVERIFIED",
                "verification_note": (
                    "Semantic similarity supports candidate grouping only; "
                    "does NOT prove a confirmed common fault or outage (POL02)."
                ),
                "complaint_ids": [x["complaint_id"] for x in items],
            }
        )

    # Explicitly document non-merged groups that share a landmark across different villages/assets
    landmark_to_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for g in candidate_groups:
        for lm in g["shared_landmarks"]:
            if lm:
                landmark_to_groups[lm.strip().lower()].append(g)

    prevented_false_merges: list[dict[str, Any]] = []
    for lm, groups in landmark_to_groups.items():
        if len(groups) > 1:
            unique_assets = sorted({(g["village"], g["transformer_id"]) for g in groups})
            if len(unique_assets) > 1:
                prevented_false_merges.append(
                    {
                        "shared_landmark": lm,
                        "kept_separate_groups": [g["group_id"] for g in groups],
                        "distinct_locations": [
                            {"village": v, "transformer_id": t} for v, t in unique_assets
                        ],
                        "reason": (
                            f"Complaints share landmark '{lm}' and similar multilingual descriptions, "
                            "but belong to distinct villages/transformers — kept SEPARATE per POL02/TEST-13."
                        ),
                    }
                )

    return {
        "total_complaints_analyzed": len(annotated),
        "candidate_group_count": len(candidate_groups),
        "candidate_groups": candidate_groups,
        "prevented_false_merges": prevented_false_merges,
        "mapping_conflicts_kept_separate": conflict_rows,
        "policy_ref": "POL02 / TEST-11 / TEST-12 / TEST-13 / TEST-14",
    }


def generate_bilingual_consumer_draft(
    area: str,
    asset_id: str,
    issue_summary_en: str,
    issue_summary_te: str,
    source_ref: str,
    last_verified_at_ist: str | None,
    restoration_confirmed: bool = False,
) -> dict[str, Any]:
    """Generate draft-only consumer updates in simple English and Telugu (POL05 / POL03)."""
    verified_label_en = (
        f"Last verified: {last_verified_at_ist}"
        if last_verified_at_ist
        else "Status: Unverified — awaiting authorised field inspection"
    )
    verified_label_te = (
        f"చివరిగా ధృవీకరించిన సమయం: {last_verified_at_ist}"
        if last_verified_at_ist
        else "స్థితి: ఇంకా ధృవీకరించబడలేదు — అధికారిత సిబ్బంది తనిఖీ పెండింగ్‌లో ఉంది"
    )

    if restoration_confirmed:
        status_en = "Authorised field staff have confirmed restoration."
        status_te = "అధికారిత సిబ్బంది విద్యుత్ పునరుద్ధరణను ధృవీకరించారు."
    else:
        status_en = "We have NOT confirmed an outage resolution or restoration yet."
        status_te = "విద్యుత్ సరఫరా పునరుద్ధరణను మేము ఇంకా ధృవీకరించలేదు."

    english_draft = (
        f"[DRAFT - STAFF APPROVAL REQUIRED] Dear consumer in {area} (asset ref: {asset_id}), "
        f"{issue_summary_en} {status_en} {verified_label_en}. "
        f"Source: {source_ref}. Do not share personal contact details."
    )
    telugu_draft = (
        f"[డ్రాఫ్ట్ - అధికారి ఆమోదం అవసరం] {area} ప్రాంత వినియోగదారులకు (ఆస్తి: {asset_id}): "
        f"{issue_summary_te} {status_te} {verified_label_te}. "
        f"మూలం: {source_ref}."
    )

    return {
        "status": "DRAFT_PENDING_APPROVAL",
        "auto_send": False,
        "requires_staff_approval": True,
        "restoration_claimed": restoration_confirmed,
        "pii_masked": True,
        "area": area,
        "asset_id": asset_id,
        "source": source_ref,
        "last_verified_at_ist": last_verified_at_ist,
        "english_draft": english_draft,
        "telugu_draft": telugu_draft,
        "policy_ref": "POL03 / POL05 / G10",
    }
