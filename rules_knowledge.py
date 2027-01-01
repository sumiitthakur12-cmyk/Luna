from __future__ import annotations

import re
from pathlib import Path
from collections import Counter

# =====================================
# RULES FILE LOCATION
# =====================================

RULES_PATH = Path(__file__).resolve().parent / "grand_rp_rules.txt"

_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_RULE_RE = re.compile(r"\b\d+(?:\.\d+){1,3}\b")

_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "been",
    "being", "but", "by", "can", "could", "did", "do",
    "does", "for", "from", "had", "has", "have", "he",
    "her", "here", "him", "his", "how", "i", "if", "in",
    "into", "is", "it", "its", "me", "my", "of", "on",
    "or", "our", "she", "should", "so", "that", "the",
    "their", "them", "there", "they", "this", "to", "was",
    "we", "were", "what", "when", "where", "which", "who",
    "why", "will", "with", "would", "you", "your",
    "someone", "somebody", "player", "players", "person",
    "people",
}

_NORMALIZE = {
    "shooting": "shoot",
    "shootout": "shoot",
    "shot": "shoot",
    "kidnapped": "kidnap",
    "kidnapping": "kidnap",
    "kidnapper": "kidnap",
    "kidnappers": "kidnap",
    "kidnappings": "kidnap",
    "robbery": "rob",
    "robberies": "rob",
    "robber": "rob",
    "robbers": "rob",
    "stealing": "steal",
    "stolen": "steal",
    "steals": "steal",
    "attacking": "attack",
    "attacked": "attack",
    "attacker": "attack",
    "defending": "defend",
    "defended": "defend",
}


# =====================================
# TEXT PROCESSING
# =====================================

def _tokens(value: str) -> list[str]:
    tokens = []

    for token in _TOKEN_RE.findall(value):
        token = token.lower()

        if token in _STOP or token.isdigit():
            continue

        tokens.append(_NORMALIZE.get(token, token))

    return tokens


def _is_heading(paragraph: str) -> bool:
    first = paragraph.splitlines()[0].strip()

    if len(first) >= 115:
        return False

    if first.startswith((
        "Note:",
        "NOTE:",
        "Exception:",
        "Clarification:",
        "Explanation:",
        "EXPLANATION",
    )):
        return False

    if re.match(r"^(?:\d+(?:\.\d+)*\.?(?:\s|$)|\|)", first):
        return False

    if re.match(r"^[IVX]+\.", first):
        return True

    letters = [c for c in first if c.isalpha()]

    return bool(letters) and (
        first.isupper() or first.istitle()
    )


# =====================================
# LOAD RULES
# =====================================

def _load_chunks() -> list[dict[str, str]]:

    if not RULES_PATH.exists():
        print("WARNING: grand_rp_rules.txt not found.")
        return []

    raw = RULES_PATH.read_text(
        encoding="utf-8",
        errors="replace"
    )

    paragraphs = [
        p.strip()
        for p in re.split(r"\n\s*\n", raw)
        if p.strip()
    ]

    chunks = []

    heading = "Grand RP Mobile Server Rules 2026"
    current = ""

    def flush():

        nonlocal current

        if not current:
            return

        body = f"Section: {heading}\n{current.strip()}"

        if len(body) <= 2200:

            chunks.append({
                "text": body,
                "heading": heading
            })

        else:

            lines = current.splitlines()
            part = ""

            for line in lines:

                if part and len(part) + len(line) + 1 > 1800:

                    chunks.append({
                        "text": f"Section: {heading}\n{part}",
                        "heading": heading
                    })

                    part = ""

                part += ("\n" if part else "") + line

            if part:

                chunks.append({
                    "text": f"Section: {heading}\n{part}",
                    "heading": heading
                })

        current = ""

    for paragraph in paragraphs:

        first = paragraph.splitlines()[0].strip()

        is_rule = bool(
            re.match(r"^\d+(?:\.\d+)*\.?(?:\s|$)", first)
        )

        if _is_heading(paragraph):

            flush()
            heading = first

        elif is_rule:

            flush()
            current = paragraph

        elif current:

            # Keep notes, exceptions and punishments
            # attached to their numbered rule.
            current += "\n\n" + paragraph

        else:

            current = paragraph

    flush()

    return chunks


_CHUNKS = _load_chunks()


# =====================================
# RULE RETRIEVAL
# =====================================

def retrieve_rules(question: str, limit: int = 7) -> str:

    query_tokens = _tokens(question)

    if not query_tokens or not _CHUNKS:
        return ""

    query_set = set(query_tokens)
    qlow_all = question.lower()

    # Expand common situation wording.
    if "bank" in query_set and any(
        t in query_set
        for t in {"shoot", "fire", "kill", "attack"}
    ):
        query_set.update({
            "green",
            "zone",
            "damage",
            "killing"
        })

    if "kidnap" in query_set:

        query_set.update({
            "hostage",
            "ransom",
            "victim",
            "rob"
        })

    explicit_rules = set(
        _RULE_RE.findall(question)
    )

    if "kidnap" in query_set or "rob" in query_set:
        limit = max(limit, 12)

    scored = []

    for index, chunk in enumerate(_CHUNKS):

        body = chunk["text"]

        body_tokens = _tokens(body)
        counts = Counter(body_tokens)
        unique = set(body_tokens)

        overlap = query_set & unique

        if not overlap and not explicit_rules:
            continue

        score = sum(
            1.0 + min(counts[t], 3) * 0.12
            for t in overlap
        )

        score /= max(
            1.0,
            len(query_set) ** 0.55
        )

        rule_lines = "\n".join(
            body.splitlines()[1:]
        )

        for rule in explicit_rules:

            if re.search(
                rf"(?m)^\s*{re.escape(rule)}(?:\s|$)",
                rule_lines
            ):
                score += 12.0

            elif re.search(
                rf"(?<!\d){re.escape(rule)}(?!\d)",
                body
            ):
                score += 0.75

        qlow = question.lower()
        blow = body.lower()

        if "bank" in query_set and any(
            t in query_set
            for t in {"shoot", "fire", "kill", "attack"}
        ):

            if "green zone" in blow or "green zones" in blow:
                score += 2.5

            if "bank" in blow and (
                "infrastructure and public locations" in blow
                or "banks" in blow
            ):
                score += 4.0

        phrases = (
            "green zone",
            "business war",
            "main warehouse",
            "military base",
            "government organization",
            "organized crime",
            "robbery",
            "kidnapping",
            "family event",
            "state wave",
            "battle for the van",
        )

        for phrase in phrases:

            if phrase in qlow and phrase in blow:
                score += 1.25

        if score > 0:
            scored.append((score, index, body))

    if not scored:
        return ""

    scored.sort(
        key=lambda item: (-item[0], item[1])
    )

    # Explicit rule-number searches.
    if explicit_rules and not query_set:

        exact = [
            item
            for item in scored
            if any(
                re.search(
                    rf"(?m)^\s*{re.escape(rule)}(?:\s|$)",
                    "\n".join(item[2].splitlines()[1:])
                )
                for rule in explicit_rules
            )
        ]

        best = exact[:max(limit, 8)]

    else:

        best = scored[:limit]

    if not best or best[0][0] < 0.55:
        return ""

    return "\n\n---\n\n".join(
        item[2] for item in best
    )