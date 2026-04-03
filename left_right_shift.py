#!/usr/bin/env python3
"""
normalization.py — Unicode repair layer

Four-stage pipeline:
    1. repair_unicode             — ftfy + NFC: mojibake, ligatures
    2. fix_inline_diacritics      — standalone diacritics next to letters
                                    u¨ → ü,  L´o → López  (not Ĺopez)
    3. shift_misplaced_diacritics — precomposed wrong-letter chars from PDF
                                    Ĺopez → López,  Tr̈aff → Träff
    4. fix_split_chars            — spurious spaces: M üller → Müller
"""

import re
import unicodedata
import ftfy


# ─────────────────────────────────────────────────────────────────────────────
# 1. ftfy + NFC
# ─────────────────────────────────────────────────────────────────────────────

def repair_unicode(text: str) -> str:
    return unicodedata.normalize("NFC", ftfy.fix_text(text))


# ─────────────────────────────────────────────────────────────────────────────
# 2. Inline diacritics  (standalone chars like U+00B4 ´  or  U+00A8 ¨)
# ─────────────────────────────────────────────────────────────────────────────

_VOWEL_RE     = r'[AEIOUaeiou]'
_CONSONANT_RE = r'[BCDFGHJKLMNPQRSTVWXYZbcdfghjklmnpqrstvwxyz]'
_LETTER_RE    = r'[A-Za-zÀ-ÖØ-öø-ÿ\u0100-\u024F]'

# ── Group A — context-sensitive (acute, grave, diaeresis, circumflex) ────────
#
#   These marks commonly appear BETWEEN two letters in PDFs ("L´opez")
#   and may belong to either side depending on context:
#
#   Rule A1: VOWEL + mark          → combine with the vowel  (left wins)
#            u¨  → ü,   e´ → é
#
#   Rule A2: CONSONANT + mark + VOWEL → combine with the vowel  (right wins)
#            L´o → Ló,  r¨a → rä
#
#   The original code had a single Pattern 1 (any letter + mark → left) which
#   caused "L´opez" → "Ĺopez" because L grabbed the ´ before o could.
#   Splitting into A1 (vowel only) + A2 (consonant+…+vowel) fixes this.

_GROUP_A = {
    '\u00B4': '\u0301',   # ´  ACUTE ACCENT
    '\u0060': '\u0300',   # `  GRAVE ACCENT
    '\u00A8': '\u0308',   # ¨  DIAERESIS
    '\u02C6': '\u0302',   # ˆ  CIRCUMFLEX
}

# ── Group B — always combine with the LEFT letter ────────────────────────────
#
#   Cedilla, caron, ogonek, tilde etc. always sit on the preceding consonant:
#   ç (c + cedilla),  ñ (n + tilde),  š (s + caron),  ą (a + ogonek) …
#   There is no ambiguity — left letter always wins.

_GROUP_B = {
    '\u00B8': '\u0327',   # ¸  CEDILLA          → ç, ş, ţ
    '\u02C7': '\u030C',   # ˇ  CARON            → š, č, ž, ř
    '\u02DB': '\u0328',   # ˛  OGONEK           → ą, ę
    '\u02DC': '\u0303',   # ˜  TILDE            → ñ, ã, õ
    '\u00AF': '\u0304',   # ¯  MACRON           → ā, ō, ū
    '\u02DA': '\u030A',   # ˚  RING ABOVE       → å
    '\u02D9': '\u0307',   # ˙  DOT ABOVE        → ż, ġ
    '\u02DD': '\u030B',   # ˝  DOUBLE ACUTE     → ő, ű
}


def fix_inline_diacritics(text: str) -> str:
    """
    Fix standalone diacritic characters placed adjacent to base letters.

    Group A — acute, grave, diaeresis, circumflex (context-sensitive):
        A1: VOWEL + diacritic → combine with the LEFT vowel
            u¨ → ü,  e´ → é,  a` → à
        A2: CONSONANT + diacritic + VOWEL → combine with the RIGHT vowel
            L´o → Ló,   r¨a → rä   ← this was the bug: old code did L→Ĺ

    Group B — cedilla, caron, ogonek, tilde (always LEFT):
        c¸ → ç,  n˜ → ñ,  s˘ → š
    """
    # ── Group A ──────────────────────────────────────────────────────────────
    for standalone, combining in _GROUP_A.items():
        sd = re.escape(standalone)

        # A1: vowel on the left — diacritic belongs to it
        text = re.sub(
            f'({_VOWEL_RE}){sd}',
            lambda m, c=combining: unicodedata.normalize('NFC', m.group(1) + c),
            text,
        )
        # A2: consonant on left, vowel on right — diacritic belongs to the right
        text = re.sub(
            f'({_CONSONANT_RE}){sd}({_VOWEL_RE})',
            lambda m, c=combining: (
                m.group(1) + unicodedata.normalize('NFC', m.group(2) + c)
            ),
            text,
        )

    # ── Group B ──────────────────────────────────────────────────────────────
    for standalone, combining in _GROUP_B.items():
        sd = re.escape(standalone)
        text = re.sub(
            f'({_LETTER_RE}){sd}',
            lambda m, c=combining: unicodedata.normalize('NFC', m.group(1) + c),
            text,
        )

    return text


# ─────────────────────────────────────────────────────────────────────────────
# 3. Shift misplaced diacritics  (precomposed wrong-letter chars from PDF)
# ─────────────────────────────────────────────────────────────────────────────

# Only acute and diaeresis are shifted — these are the two marks that
# PDF extraction commonly attaches to the wrong (preceding) letter.
# Cedilla, caron, tilde etc. on consonants are intentional and are never moved.
_SHIFT_MARKS = {'\u0301', '\u0308'}          # combining acute, combining diaeresis
_VOWELS      = frozenset('aeiouAEIOU')
_CONSONANTS  = frozenset('bcdfghjklmnpqrstvwxyzBCDFGHJKLMNPQRSTVWXYZ')


def shift_misplaced_diacritics(text: str) -> str:
    """
    Fix diacritics that pdfplumber attached to the PRECEDING letter instead of
    the correct one.

    Root cause: in some LaTeX-compiled PDFs the ToUnicode CMap places the
    accent glyph at the x-position between two letters; pdfplumber assigns it
    to whichever character it is grouped with at the glyph level, which is
    often the one to the LEFT of where it visually sits.

    This function works in NFD (combining marks are explicit) and applies:

        consonant  +  (acute | diaeresis)  +  vowel
        →  consonant  +  accented_vowel

    Examples (all from the real test PDF):
        Ĺopez      NFD: L + ́ + o…   →  López
        Tr̈aff      NFD: Tr + ̈ + a…   →  Träff
        Kov́acs     NFD: Kov + ́ + a…  →  Kovács
        Ṕerez      NFD: P + ́ + e…    →  Pérez
        Universiẗat NFD: …t + ̈ + a…  →  Universität
        Gonźalez   NFD: …z + ́ + a…   →  González
    """
    nfd = unicodedata.normalize('NFD', text)
    result = []
    i = 0
    while i < len(nfd):
        ch = nfd[i]
        if (
            ch in _CONSONANTS
            and i + 1 < len(nfd) and nfd[i + 1] in _SHIFT_MARKS
            and i + 2 < len(nfd) and nfd[i + 2] in _VOWELS
        ):
            mark  = nfd[i + 1]
            vowel = nfd[i + 2]
            # keep the consonant unaccented, give the mark to the vowel
            result.append(ch)
            result.append(unicodedata.normalize('NFC', vowel + mark))
            i += 3
        else:
            result.append(ch)
            i += 1

    return unicodedata.normalize('NFC', ''.join(result))


# ─────────────────────────────────────────────────────────────────────────────
# 4. Spurious space removal  ("M üller" → "Müller")
# ─────────────────────────────────────────────────────────────────────────────

_SPLIT_RE = re.compile(
    r'([A-Za-z]+)'
    r' '
    r'([À-ÖØ-öø-ÿ\u0100-\u024F])'
    r'([A-Za-zÀ-ÿ\u0100-\u024F]*)'
)


def fix_split_chars(text: str) -> str:
    """
    Remove spurious spaces around accented characters.
    Only merges when the non-ASCII char is lowercase — prevents
    "Søren Ægidius" becoming "SørenÆgidius".
    """
    prev = None
    while prev != text:
        prev = text

        def _replacer(m):
            ch = m.group(2)
            is_lower = ch == ch.lower() and ch != ch.upper()
            return (m.group(1) + ch + m.group(3)) if is_lower else m.group(0)

        text = _SPLIT_RE.sub(_replacer, text)
    return text


# ─────────────────────────────────────────────────────────────────────────────
# 5. Combined pipeline
# ─────────────────────────────────────────────────────────────────────────────

def normalize(text: str) -> str:
    """
    Full four-stage pipeline. Order matters:
        ftfy/NFC first   — encoding must be clean before pattern matching
        inline diacritics — handles standalone diacritic characters (U+00B4 etc.)
        shift misplaced  — handles precomposed wrong-letter chars (Ĺ, r̈, ẗ …)
        split spaces     — handles spurious spaces (M üller)
    """
    text = repair_unicode(text)
    text = fix_inline_diacritics(text)
    text = shift_misplaced_diacritics(text)
    text = fix_split_chars(text)
    return text


def normalize_all(references: list[str]) -> list[str]:
    return [normalize(ref) for ref in references]


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Test Unicode normalization on reference strings."
    )
    parser.add_argument("--demo",  action="store_true", help="Run built-in test cases")
    parser.add_argument("--pdf",   metavar="FILE",      help="Normalize a real PDF")
    parser.add_argument("--debug", metavar="STRING",
                        help="Print codepoints of a string (diagnose unknown chars)")
    args = parser.parse_args()

    if args.debug:
        s = args.debug
        print(f"String: {s!r}")
        for idx, ch in enumerate(s):
            print(f"  [{idx}] U+{ord(ch):04X}  {ch!r}  {unicodedata.name(ch, '?')}")

    if args.demo:
        test_cases = [
            # ── spurious space ───────────────────────────────────────────────
            ("Tr äff",
             "Träff",             "split space, 2 letters"),
            ("M üller",
             "Müller",            "split space, 1 letter"),
            ("Søren Ægidius",
             "Søren Ægidius",     "uppercase Æ — must NOT join"),
            # ── standalone diacritics, Group A ──────────────────────────────
            ("A. L\u00B4opez",
             "A. López",          "acute between consonant+vowel → right (was broken)"),
            ("Mu\u00A8ller",
             "Müller",            "diaeresis after vowel → left"),
            # ── standalone diacritics, Group B ──────────────────────────────
            ("Jean-Franc\u00B8ois",
             "Jean-François",     "cedilla always left"),
            # ── mojibake ────────────────────────────────────────────────────
            ("A\u00c3\u00a4 \u00c3\u00bc \u00c3\u00b6",
             "Aä ü ö",            "classic mojibake"),
            # ── precomposed wrong letter — new stage ────────────────────────
            ("\u0139opez",
             "López",             "Ĺ → L, acute shifts right to o"),
            ("Tr\u0308aff",
             "Träff",             "r̈ → r, diaeresis shifts right to a"),
            ("Kov\u0301acs",
             "Kovács",            "v́ → v, acute shifts right to a"),
            ("\u1E54erez",
             "Pérez",             "Ṕ → P, acute shifts right to e"),
            ("Universi\u1E97at",
             "Universität",       "ẗ → t, diaeresis shifts right to a"),
            # ── already correct ─────────────────────────────────────────────
            ("Ana López",
             "Ana López",         "already correct NFC"),
            ("Jesper Larsson Träff",
             "Jesper Larsson Träff", "already correct NFC"),
        ]

        print(f"\n{'INPUT':<35} {'EXPECTED':<25} {'GOT':<25} {'OK':>3}  NOTE")
        print("─" * 108)
        all_pass = True
        for raw, expected, note in test_cases:
            got = normalize(raw)
            ok  = "✓" if got == expected else "✗"
            if got != expected:
                all_pass = False
            print(f"{raw:<35} {expected:<25} {got:<25} {ok:>3}  {note}")
        print()
        print("All tests passed ✓" if all_pass else "Some tests FAILED ✗")

    if args.pdf:
        from extraction import extract_references
        raw   = extract_references(args.pdf, verbose=True)
        fixed = normalize_all(raw)
        print(f"\n{len(fixed)} references normalized\n" + "─" * 60)
        for i, ref in enumerate(fixed, 1):
            print(f"[{i:>3}] {ref[:200]}")