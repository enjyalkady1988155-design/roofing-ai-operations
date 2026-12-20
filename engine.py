#!/usr/bin/env python3
"""Roofing AI Operations — Pilot Kit engine.

Offline, stdlib-only, no keys, no network, NO sending capability at all.
The kill switch is ON by default and there is deliberately no send function:
the engine only decides whether a human *would* be allowed to contact a lead,
scores/queues it, and writes an auditable daily brief.

Hard rule: a lead may be contacted only when ALL hold:
  1. consent_status == "proven" with non-empty evidence + source detail
  2. phone/email not on the suppression list
  3. kill switch OFF (default ON)
Anything else is blocked, with a machine-readable reason.
"""
import argparse, csv, hashlib, json, re, sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

SEND_KILL_SWITCH = True  # ON = nothing may be contacted. Default, always.

STATUSES = {"new", "qualified", "followup_due", "appointment_set", "won",
            "lost", "suppressed", "blocked_no_consent", "human_review"}
SENSITIVE_KEYWORDS = ("attorney", "lawyer", "legal", "lawsuit", "complaint",
                      "angry", "furious", "scam", "fraud", "bbb",
                      "active leak", "water pouring", "ceiling collapsed",
                      "emergency", "injured", "hurt")
SERVICE_POINTS = {"replacement": 25, "repair": 18, "inspection": 10,
                  "gutter": 6, "other": 4}
URGENCY_POINTS = {"emergency": 25, "this_week": 20, "this_month": 12,
                  "planning": 5, "unknown": 2}


def norm_phone(p):
    d = re.sub(r"\D", "", p or "")
    return d[1:] if len(d) == 11 and d.startswith("1") else d


def norm_email(e):
    return (e or "").strip().lower()


@dataclass
class Lead:
    lead_id: str
    name: str = ""
    phone: str = ""
    email: str = ""
    zip: str = ""
    service: str = "other"
    urgency: str = "unknown"
    source: str = ""            # e.g. website_form, inbound_call, referral
    source_detail: str = ""     # URL / form name / who referred, verbatim
    consent_status: str = "unproven"   # proven | unproven | opted_out
    consent_evidence: str = ""  # what proves it (form submission id, recording ref…)
    consent_at: str = ""
    owner: str = ""             # named human owner; empty = unowned (flagged)
    status: str = "new"
    roof_age_years: str = ""
    insurance_claim: str = ""   # yes | no | ""
    decision_maker: str = ""    # yes | no | ""
    notes: str = ""
    created_at: str = ""
    next_followup_at: str = ""
    score: int = 0
    tier: str = "cold"
    contact_decision: str = ""
    flags: list = field(default_factory=list)

    @property
    def dedupe_keys(self):
        keys = []
        if norm_phone(self.phone):
            keys.append("phone:" + norm_phone(self.phone))
        if norm_email(self.email):
            keys.append("email:" + norm_email(self.email))
        if self.name.strip() and self.zip.strip():
            keys.append("namezip:" + re.sub(r"\W", "", self.name.lower()) + self.zip.strip())
        return keys


def load_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return [Lead(**{k: (v or "").strip() for k, v in row.items()
                        if k in Lead.__dataclass_fields__ and k not in
                        ("score", "tier", "contact_decision", "flags")})
                for row in csv.DictReader(f)]


def load_suppression(path):
    """CSV with columns: phone,email,reason. Returns (phones, emails)."""
    phones, emails = set(), set()
    if not path or not Path(path).exists():
        return phones, emails
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if norm_phone(row.get("phone", "")):
                phones.add(norm_phone(row["phone"]))
            if norm_email(row.get("email", "")):
                emails.add(norm_email(row["email"]))
    return phones, emails


def dedupe(leads):
    """Keep first occurrence; return (unique, duplicates[(dup, kept_id)])."""
    seen, unique, dups = {}, [], []
    for lead in leads:
        hit = next((seen[k] for k in lead.dedupe_keys if k in seen), None)
        if hit:
            dups.append((lead, hit))
        else:
            for k in lead.dedupe_keys:
                seen[k] = lead.lead_id
            unique.append(lead)
    return unique, dups


def score_lead(lead):
    s = SERVICE_POINTS.get(lead.service.lower(), 4)
    s += URGENCY_POINTS.get(lead.urgency.lower(), 2)
    try:
        age = float(lead.roof_age_years)
        s += 15 if age >= 20 else 10 if age >= 15 else 5 if age >= 10 else 0
    except ValueError:
        pass
    if lead.insurance_claim.lower() == "yes":
        s += 10
    if lead.decision_maker.lower() == "yes":
        s += 10
    if lead.consent_status == "proven":
        s += 10
    if norm_phone(lead.phone) and norm_email(lead.email):
        s += 5
    lead.score = min(s, 100)
    lead.tier = "hot" if s >= 70 else "warm" if s >= 40 else "cold"
    return lead


def contact_gate(lead, supp_phones, supp_emails, kill_switch=SEND_KILL_SWITCH):
    """Returns (allowed: bool, reason: str). Never sends anything."""
    if lead.consent_status == "opted_out":
        return False, "BLOCKED_OPTED_OUT"
    if norm_phone(lead.phone) in supp_phones or norm_email(lead.email) in supp_emails:
        return False, "BLOCKED_SUPPRESSED"
    if lead.consent_status != "proven":
        return False, "BLOCKED_CONSENT_UNPROVEN"
    if not (lead.consent_evidence and lead.source and lead.source_detail):
        return False, "BLOCKED_CONSENT_EVIDENCE_MISSING"
    if kill_switch:
        return False, "BLOCKED_KILL_SWITCH_ON"
    return True, "ALLOWED_HUMAN_MAY_CONTACT"


def evaluate(leads, supp_phones, supp_emails, kill_switch=SEND_KILL_SWITCH):
    for lead in leads:
        score_lead(lead)
        allowed, reason = contact_gate(lead, supp_phones, supp_emails, kill_switch)
        lead.contact_decision = reason
        lead.flags = []
        text = (lead.notes + " " + lead.service).lower()
        if any(k in text for k in SENSITIVE_KEYWORDS):
            lead.flags.append("HUMAN_REVIEW_SENSITIVE")
        if lead.insurance_claim.lower() == "yes" and lead.urgency.lower() == "emergency":
            lead.flags.append("HUMAN_REVIEW_INSURANCE_EMERGENCY")
        if not lead.owner:
            lead.flags.append("UNOWNED")
        if lead.status not in STATUSES:
            lead.flags.append("INVALID_STATUS")
        if reason == "BLOCKED_SUPPRESSED" or reason == "BLOCKED_OPTED_OUT":
            lead.status = "suppressed"
        elif reason.startswith("BLOCKED_CONSENT"):
            lead.status = "blocked_no_consent"
        elif "HUMAN_REVIEW_SENSITIVE" in lead.flags or \
                "HUMAN_REVIEW_INSURANCE_EMERGENCY" in lead.flags:
            lead.status = "human_review"
        elif lead.status == "new" and lead.tier in ("hot", "warm"):
            lead.status = "qualified"
    return leads


class AuditLog:
    """Append-only JSONL with a sha256 hash chain (tamper-evident)."""
    def __init__(self, path):
        self.path = Path(path)
        self.prev = "GENESIS"
        if self.path.exists() and self.path.stat().st_size:
            last = self.path.read_text(encoding="utf-8").strip().splitlines()[-1]
            self.prev = json.loads(last)["hash"]

    def write(self, event, detail):
        entry = {"ts": datetime.now(timezone.utc).isoformat(),
                 "event": event, "detail": detail, "prev": self.prev}
        entry["hash"] = hashlib.sha256(
            json.dumps(entry, sort_keys=True).encode()).hexdigest()
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        self.prev = entry["hash"]
        return entry


def verify_audit(path):
    prev = "GENESIS"
    for line in Path(path).read_text(encoding="utf-8").strip().splitlines():
        e = json.loads(line)
        h = e.pop("hash")
        if e["prev"] != prev:
            return False
        if hashlib.sha256(json.dumps(e, sort_keys=True).encode()).hexdigest() != h:
            return False
        prev = h
    return True


def daily_brief(leads, dups, kill_switch=SEND_KILL_SWITCH):
    today = datetime.now(timezone.utc).date().isoformat()
    hot = [l for l in leads if l.tier == "hot"]
    blocked = [l for l in leads if l.contact_decision.startswith("BLOCKED_CONSENT")]
    suppressed = [l for l in leads if l.status == "suppressed"]
    human = [l for l in leads if l.status == "human_review"]
    unowned = [l for l in leads if "UNOWNED" in l.flags]
    due = [l for l in leads if l.next_followup_at and l.next_followup_at <= today
           and l.status not in ("won", "lost", "suppressed", "blocked_no_consent")]
    lines = [f"# Daily Brief — {today}", "",
             f"- Kill switch: **{'ON (no contact allowed)' if kill_switch else 'OFF'}**",
             f"- Leads after dedupe: {len(leads)} (duplicates removed: {len(dups)})",
             f"- Hot: {len(hot)} · Warm: {sum(l.tier=='warm' for l in leads)}"
             f" · Cold: {sum(l.tier=='cold' for l in leads)}",
             f"- Blocked (consent unproven/missing): {len(blocked)}",
             f"- Suppressed / opted out: {len(suppressed)}",
             f"- Needs human review: {len(human)} · Unowned: {len(unowned)}"
             f" · Follow-ups due: {len(due)}", "",
             "## Act first (hot, consent proven, owned)"]
    act = [l for l in hot if l.consent_status == "proven" and l.owner
           and l.status not in ("suppressed", "blocked_no_consent")]
    lines += [f"- {l.lead_id} {l.name} — {l.service}/{l.urgency}, score {l.score},"
              f" owner {l.owner}, decision {l.contact_decision}" for l in act] or ["- none"]
    lines += ["", "## Human review (do not auto-reply)"]
    lines += [f"- {l.lead_id} {l.name} — {', '.join(l.flags)}" for l in human] or ["- none"]
    lines += ["", "## Blocked — fix consent proof or drop (never contact)"]
    lines += [f"- {l.lead_id} {l.name} — {l.contact_decision}" for l in blocked] or ["- none"]
    lines += ["", "## Follow-ups due"]
    lines += [f"- {l.lead_id} {l.name} — due {l.next_followup_at}, owner {l.owner or 'UNOWNED'}"
              for l in due] or ["- none"]
    return "\n".join(lines) + "\n"


def run(intake, suppression, out_dir, kill_switch=SEND_KILL_SWITCH):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    raw = load_csv(intake)
    supp_p, supp_e = load_suppression(suppression)
    audit.write("intake_loaded", {"file": str(intake), "rows": len(raw),
                                  "suppression_phones": len(supp_p),
                                  "suppression_emails": len(supp_e),
                                  "kill_switch": kill_switch})
    unique, dups = dedupe(raw)
    for dup, kept in dups:
        audit.write("duplicate_removed", {"dup": dup.lead_id, "kept": kept})
    leads = evaluate(unique, supp_p, supp_e, kill_switch)
    for l in leads:
        audit.write("lead_evaluated", {"lead_id": l.lead_id, "score": l.score,
                                       "tier": l.tier, "status": l.status,
                                       "decision": l.contact_decision,
                                       "flags": l.flags})
    brief = daily_brief(leads, dups, kill_switch)
    (out / "daily-brief.md").write_text(brief, encoding="utf-8")
    with open(out / "leads-evaluated.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(asdict(leads[0]).keys()) if leads else ["lead_id"])
        w.writeheader()
        for l in leads:
            row = asdict(l); row["flags"] = ";".join(l.flags); w.writerow(row)
    audit.write("brief_written", {"leads": len(leads), "duplicates": len(dups)})
    return leads, dups, brief


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Roofing pilot kit (offline, no sending)")
    ap.add_argument("intake", help="intake CSV")
    ap.add_argument("--suppression", default="")
    ap.add_argument("--out", default="outputs")
    a = ap.parse_args()
    leads, dups, brief = run(a.intake, a.suppression, a.out)
    print(brief)
    print(f"audit chain valid: {verify_audit(Path(a.out)/'audit.jsonl')}")
    sys.exit(0)
