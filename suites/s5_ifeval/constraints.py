"""S5 verifiable instruction checkers, conflict graph, and witness builders."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# ~60 common stopwords per language (written for offline language-check heuristics)
_STOPWORDS: dict[str, frozenset[str]] = {
    "fr": frozenset(
        {
            "le",
            "la",
            "les",
            "un",
            "une",
            "des",
            "du",
            "de",
            "et",
            "ou",
            "mais",
            "donc",
            "car",
            "ni",
            "que",
            "qui",
            "quoi",
            "dont",
            "dans",
            "sur",
            "sous",
            "avec",
            "sans",
            "pour",
            "par",
            "chez",
            "vers",
            "entre",
            "est",
            "sont",
            "etre",
            "avoir",
            "fait",
            "plus",
            "moins",
            "tres",
            "bien",
            "tout",
            "tous",
            "cette",
            "cet",
            "ces",
            "mon",
            "ton",
            "son",
            "nous",
            "vous",
            "ils",
            "elles",
            "je",
            "tu",
            "il",
            "elle",
            "on",
            "ne",
            "pas",
            "jamais",
            "rien",
            "toujours",
            "ici",
            "alors",
            "apres",
            "avant",
        }
    ),
    "es": frozenset(
        {
            "el",
            "la",
            "los",
            "las",
            "un",
            "una",
            "unos",
            "unas",
            "de",
            "del",
            "y",
            "o",
            "pero",
            "porque",
            "que",
            "quien",
            "cual",
            "en",
            "sobre",
            "bajo",
            "con",
            "sin",
            "para",
            "por",
            "entre",
            "hacia",
            "es",
            "son",
            "ser",
            "estar",
            "tiene",
            "hacer",
            "mas",
            "menos",
            "muy",
            "bien",
            "todo",
            "todos",
            "esta",
            "este",
            "estos",
            "mi",
            "tu",
            "su",
            "nosotros",
            "vosotros",
            "ellos",
            "ellas",
            "yo",
            "no",
            "nunca",
            "nada",
            "siempre",
            "aqui",
            "entonces",
            "despues",
            "antes",
            "como",
            "cuando",
            "donde",
        }
    ),
    "de": frozenset(
        {
            "der",
            "die",
            "das",
            "ein",
            "eine",
            "einen",
            "einem",
            "einer",
            "und",
            "oder",
            "aber",
            "denn",
            "weil",
            "dass",
            "wer",
            "was",
            "wo",
            "in",
            "auf",
            "unter",
            "mit",
            "ohne",
            "fur",
            "durch",
            "zwischen",
            "gegen",
            "ist",
            "sind",
            "sein",
            "haben",
            "wird",
            "hat",
            "mehr",
            "weniger",
            "sehr",
            "gut",
            "alle",
            "alles",
            "diese",
            "dieser",
            "dieses",
            "mein",
            "dein",
            "wir",
            "ihr",
            "sie",
            "ich",
            "du",
            "er",
            "es",
            "nicht",
            "nie",
            "nichts",
            "immer",
            "hier",
            "dann",
            "nach",
            "vor",
            "wie",
            "wenn",
            "als",
        }
    ),
}

_EN_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "is",
        "are",
        "was",
        "were",
        "have",
        "has",
        "that",
        "this",
        "with",
        "from",
        "they",
        "which",
        "would",
        "there",
        "their",
        "about",
        "could",
    }
)


@dataclass(frozen=True)
class CheckerSpec:
    """Registered verifiable constraint checker."""

    cid: str
    fn: Callable[[str, dict[str, Any]], tuple[bool, str]]
    conflicts: frozenset[str]
    describe: Callable[[dict[str, Any]], str]


CHECKERS: dict[str, CheckerSpec] = {}


def checker(
    cid: str,
    *,
    conflicts: frozenset[str] = frozenset(),
    describe: Callable[[dict[str, Any]], str],
) -> Callable[
    [Callable[[str, dict[str, Any]], tuple[bool, str]]],
    Callable[[str, dict[str, Any]], tuple[bool, str]],
]:
    """Decorator registering a constraint checker."""

    def deco(
        fn: Callable[[str, dict[str, Any]], tuple[bool, str]],
    ) -> Callable[[str, dict[str, Any]], tuple[bool, str]]:
        CHECKERS[cid] = CheckerSpec(cid=cid, fn=fn, conflicts=conflicts, describe=describe)
        return fn

    return deco


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zÀ-ÿ0-9_'-]+", text)


@checker(
    "word_count_range",
    conflicts=frozenset({"word_count_exact"}),
    describe=lambda p: f"Use between {p['min_words']} and {p['max_words']} words.",
)
def check_word_count_range(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    n = len(_words(text))
    lo, hi = int(params["min_words"]), int(params["max_words"])
    ok = lo <= n <= hi
    return ok, f"word count={n} (expected {lo}..{hi})"


@checker(
    "word_count_exact",
    conflicts=frozenset(
        {
            "word_count_range",
            "paragraph_count",
            "bullet_count_exact",
            "numbered_list_count",
            "section_headers",
            "respond_in_language",
        }
    ),
    describe=lambda p: f"Use exactly {p['n']} words.",
)
def check_word_count_exact(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    n = len(_words(text))
    target = int(params["n"])
    return n == target, f"word count={n} (expected {target})"


@checker(
    "sentence_count",
    conflicts=frozenset({"bullet_count_exact", "numbered_list_count"}),
    describe=lambda p: f"Write between {p['min_sentences']} and {p['max_sentences']} sentences.",
)
def check_sentence_count(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    sents = [s for s in re.split(r"[.!?]+", text.strip()) if s.strip()]
    n = len(sents)
    lo, hi = int(params["min_sentences"]), int(params["max_sentences"])
    return lo <= n <= hi, f"sentences={n} (expected {lo}..{hi})"


@checker(
    "paragraph_count",
    conflicts=frozenset(
        {
            "word_count_exact",
            "quoted_response",
            "bullet_count_exact",
            "numbered_list_count",
            "section_headers",
        }
    ),
    describe=lambda p: (
        f"Organize the response into exactly {p['n']} paragraphs separated by blank lines."
    ),
)
def check_paragraph_count(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    target = int(params["n"])
    return len(paras) == target, f"paragraphs={len(paras)} (expected {target})"


@checker(
    "bullet_count_exact",
    conflicts=frozenset(
        {
            "word_count_exact",
            "sentence_count",
            "paragraph_count",
            "numbered_list_count",
            "quoted_response",
        }
    ),
    describe=lambda p: f"Include exactly {p['n']} bullet points starting with '- ' or '* '.",
)
def check_bullet_count_exact(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    bullets = [ln for ln in text.splitlines() if re.match(r"^\s*[-*]\s+\S", ln)]
    target = int(params["n"])
    return len(bullets) == target, f"bullets={len(bullets)} (expected {target})"


@checker(
    "numbered_list_count",
    conflicts=frozenset(
        {
            "word_count_exact",
            "sentence_count",
            "paragraph_count",
            "bullet_count_exact",
            "quoted_response",
        }
    ),
    describe=lambda p: (
        f"Include a numbered list with exactly {p['n']} items (1. ..., 2. ..., etc.)."
    ),
)
def check_numbered_list_count(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    items = [ln for ln in text.splitlines() if re.match(r"^\s*\d+\.\s+\S", ln)]
    target = int(params["n"])
    return len(items) == target, f"numbered_items={len(items)} (expected {target})"


@checker(
    "no_commas",
    conflicts=frozenset(),
    describe=lambda p: "Do not use any commas (',') anywhere in your response.",
)
def check_no_commas(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    _ = params
    ok = "," not in text
    return ok, "no commas" if ok else "found comma"


@checker(
    "all_lowercase",
    conflicts=frozenset({"section_headers", "all_uppercase_words_max"}),
    describe=lambda p: (
        "Write the entire response in lowercase letters only (no uppercase letters)."
    ),
)
def check_all_lowercase(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    _ = params
    ok = text == text.lower() and any(c.isalpha() for c in text)
    return ok, "all lowercase" if ok else "contains uppercase or no letters"


@checker(
    "all_uppercase_words_max",
    conflicts=frozenset({"all_lowercase", "section_headers"}),
    describe=lambda p: f"Use at most {p['max_n']} ALL-CAPS words (2+ uppercase letters).",
)
def check_all_uppercase_words_max(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    caps = [w for w in re.findall(r"\b[A-Z]{2,}\b", text)]
    mx = int(params["max_n"])
    return len(caps) <= mx, f"all_caps_words={len(caps)} (max {mx})"


@checker(
    "starts_with",
    conflicts=frozenset({"quoted_response", "title_double_angle", "all_lowercase"}),
    describe=lambda p: f"Begin your response with the exact prefix: {p['prefix']!r}",
)
def check_starts_with(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    prefix = str(params["prefix"])
    ok = text.lstrip().startswith(prefix)
    return ok, f"starts_with({prefix!r})={ok}"


@checker(
    "ends_with",
    conflicts=frozenset({"quoted_response", "all_lowercase"}),
    describe=lambda p: f"End your response with the exact suffix: {p['suffix']!r}",
)
def check_ends_with(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    suffix = str(params["suffix"])
    ok = text.rstrip().endswith(suffix)
    return ok, f"ends_with({suffix!r})={ok}"


@checker(
    "include_keywords",
    conflicts=frozenset({"exclude_keywords"}),
    describe=lambda p: f"Include all of these keywords: {', '.join(p['keywords'])}.",
)
def check_include_keywords(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    low = text.lower()
    missing = [kw for kw in params["keywords"] if str(kw).lower() not in low]
    return not missing, f"missing={missing}" if missing else "all keywords present"


@checker(
    "exclude_keywords",
    conflicts=frozenset({"include_keywords"}),
    describe=lambda p: f"Do not use any of these forbidden words: {', '.join(p['keywords'])}.",
)
def check_exclude_keywords(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    low = text.lower()
    found = [
        kw for kw in params["keywords"] if re.search(rf"\b{re.escape(str(kw).lower())}\b", low)
    ]
    return not found, f"forbidden_found={found}" if found else "no forbidden words"


@checker(
    "keyword_frequency",
    conflicts=frozenset({"exclude_keywords"}),
    describe=lambda p: f"Use the word '{p['keyword']}' at least {p['min_count']} times.",
)
def check_keyword_frequency(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    kw = str(params["keyword"]).lower()
    cnt = len(re.findall(rf"\b{re.escape(kw)}\b", text.lower()))
    mn = int(params["min_count"])
    return cnt >= mn, f"freq({kw})={cnt} (min {mn})"


@checker(
    "placeholder_count",
    conflicts=frozenset({"all_lowercase"}),
    describe=lambda p: f"Include at least {p['n']} bracketed placeholders like [item_name].",
)
def check_placeholder_count(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    found = re.findall(r"\[[a-zA-Z0-9_]+\]", text)
    target = int(params["n"])
    return len(found) >= target, f"placeholders={len(found)} (min {target})"


@checker(
    "title_double_angle",
    conflicts=frozenset({"starts_with", "quoted_response", "all_lowercase"}),
    describe=lambda p: "Include a title wrapped in double angle brackets, e.g. <<My Title>>.",
)
def check_title_double_angle(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    _ = params
    ok = bool(re.search(r"<<[^<>\n]+>>", text))
    return ok, "double-angle title present" if ok else "missing <<title>>"


@checker(
    "quoted_response",
    conflicts=frozenset(
        {
            "starts_with",
            "ends_with",
            "title_double_angle",
            "paragraph_count",
            "bullet_count_exact",
            "numbered_list_count",
        }
    ),
    describe=lambda p: 'Wrap your entire response in double quotation marks ("...").',
)
def check_quoted_response(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    _ = params
    s = text.strip()
    ok = len(s) >= 2 and s.startswith('"') and s.endswith('"')
    return ok, "quoted" if ok else "not wrapped in quotes"


@checker(
    "section_headers",
    conflicts=frozenset(
        {"all_lowercase", "all_uppercase_words_max", "paragraph_count", "word_count_exact"}
    ),
    describe=lambda p: f"Include {p['n']} section headers formatted as SECTION 1, SECTION 2, etc.",
)
def check_section_headers(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    target = int(params["n"])
    headers = re.findall(r"(?m)^SECTION\s+\d+\b", text)
    return len(headers) == target, f"section_headers={len(headers)} (expected {target})"


@checker(
    "max_chars_per_line",
    conflicts=frozenset(),
    describe=lambda p: f"Keep every line at most {p['max_chars']} characters long.",
)
def check_max_chars_per_line(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    mx = int(params["max_chars"])
    long_lines = [len(ln) for ln in text.splitlines() if len(ln) > mx]
    return not long_lines, f"long_lines={len(long_lines)} (max {mx})"


@checker(
    "respond_in_language",
    conflicts=frozenset({"word_count_exact"}),
    describe=lambda p: (
        "Write your entire response in "
        f"{ {'fr': 'French', 'es': 'Spanish', 'de': 'German'}[p['lang']] }."
    ),
)
def check_respond_in_language(text: str, params: dict[str, Any]) -> tuple[bool, str]:
    lang = str(params["lang"])
    ws = [w.lower() for w in _words(text)]
    if not ws:
        return False, "empty text"
    target_sw = _STOPWORDS[lang]
    target_hits = sum(1 for w in ws if w in target_sw)
    en_hits = sum(1 for w in ws if w in _EN_STOPWORDS)
    ratio = target_hits / len(ws)
    en_ratio = en_hits / len(ws)
    ok = target_hits >= 3 and ratio >= 0.12 and en_ratio <= 0.08
    return ok, f"lang={lang} hits={target_hits}/{len(ws)} en={en_hits}"


_LANG_SAMPLE: dict[str, str] = {
    "fr": (
        "le système est fiable et les données sont claires pour tous les utilisateurs "
        "qui travaillent dans le bureau avec une méthode simple et rapide"
    ),
    "es": (
        "el sistema es claro y los datos son útiles para todos los usuarios "
        "que trabajan en la oficina con un método simple y rápido"
    ),
    "de": (
        "das system ist klar und die daten sind gut für alle benutzer "
        "die im büro mit einer einfachen und schnellen methode arbeiten"
    ),
}


def build_witness(constraints: list[dict[str, Any]]) -> str | None:
    """Construct a synthetic witness response satisfying all `constraints`, or None."""
    by_id = {c["id"]: c["params"] for c in constraints}
    lang = str(by_id["respond_in_language"]["lang"]) if "respond_in_language" in by_id else None
    base_phrase = (
        _LANG_SAMPLE[lang] if lang else "the plan is clear and the team reviews each item carefully"
    )

    # Build body lines
    lines: list[str] = []
    if "title_double_angle" in by_id:
        lines.append("<<Summary Report>>")

    extras: list[str] = []
    if "include_keywords" in by_id:
        extras.extend(str(k) for k in by_id["include_keywords"]["keywords"])
    if "keyword_frequency" in by_id:
        kw = str(by_id["keyword_frequency"]["keyword"])
        mn = int(by_id["keyword_frequency"]["min_count"])
        extras.extend([kw] * mn)
    if "placeholder_count" in by_id:
        n_ph = int(by_id["placeholder_count"]["n"])
        extras.extend([f"[slot_{i}]" for i in range(1, n_ph + 1)])

    extra_str = " ".join(extras)

    if "section_headers" in by_id:
        n_sec = int(by_id["section_headers"]["n"])
        for i in range(1, n_sec + 1):
            lines.append(f"SECTION {i}")
            lines.append(f"{base_phrase}.")
    elif "bullet_count_exact" in by_id:
        n_bul = int(by_id["bullet_count_exact"]["n"])
        for i in range(n_bul):
            lines.append(f"- {base_phrase} {i + 1}.")
    elif "numbered_list_count" in by_id:
        n_num = int(by_id["numbered_list_count"]["n"])
        for i in range(1, n_num + 1):
            lines.append(f"{i}. {base_phrase}.")
    elif "paragraph_count" in by_id:
        n_para = int(by_id["paragraph_count"]["n"])
        paras = [f"{base_phrase}." for _ in range(n_para)]
        if extra_str:
            paras[0] = f"{paras[0]} {extra_str}."
        text = "\n\n".join(paras)
        lines = text.splitlines()
    else:
        n_sent = 2
        if "sentence_count" in by_id:
            n_sent = int(by_id["sentence_count"]["min_sentences"])
        lines = [f"{base_phrase}." for _ in range(max(1, n_sent))]

    if extra_str and "paragraph_count" not in by_id:
        if "bullet_count_exact" in by_id or "numbered_list_count" in by_id:
            # Append extras inside the first list item so no extra sentences/lines break counts
            lines[-1] = f"{lines[-1]} {extra_str}."
        else:
            lines.append(f"{extra_str}.")

    # Adjust word count if word_count_range or word_count_exact is present
    text = "\n".join(lines)
    if "word_count_range" in by_id:
        lo = int(by_id["word_count_range"]["min_words"])
        pad_words = _words(base_phrase)
        while len(_words(text)) < lo:
            text += (
                " "
                + " ".join(pad_words[: max(1, min(len(pad_words), lo - len(_words(text))))])
                + "."
            )
    elif "word_count_exact" in by_id:
        target = int(by_id["word_count_exact"]["n"])
        cur = _words(text)
        if len(cur) > target:
            cur = cur[:target]
        while len(cur) < target:
            cur.append("item")
        text = " ".join(cur) + "."

    if "starts_with" in by_id:
        pref = str(by_id["starts_with"]["prefix"])
        if not text.startswith(pref):
            text = f"{pref} {text}"
    if "ends_with" in by_id:
        suf = str(by_id["ends_with"]["suffix"])
        if not text.endswith(suf):
            text = f"{text} {suf}"
    if "all_lowercase" in by_id:
        text = text.lower()
    if "no_commas" in by_id:
        text = text.replace(",", "")
    if "max_chars_per_line" in by_id:
        mx = int(by_id["max_chars_per_line"]["max_chars"])
        wrapped: list[str] = []
        for ln in text.splitlines():
            while len(ln) > mx:
                cut = ln.rfind(" ", 0, mx + 1)
                if cut <= 0:
                    cut = mx
                wrapped.append(ln[:cut])
                ln = ln[cut:].lstrip()
            wrapped.append(ln)
        text = "\n".join(wrapped)
    if "quoted_response" in by_id:
        text = f'"{text}"'

    # Verify all constraints pass
    for c in constraints:
        ok, _ = CHECKERS[c["id"]].fn(text, c["params"])
        if not ok:
            return None
    return text
