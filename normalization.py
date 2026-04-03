#!/usr/bin/env python3
"""
normalization.py — Unicode repair layer

Three-stage pipeline:
    1. repair_unicode       ftfy + NFC  (mojibake, ligatures)
    2. fix_inline_diacritics spacing diacritics placed by PDF extractor
                            in wrong position  (L´opez → López)
    3. fix_split_chars      spurious spaces    (Tr äff → Träff)
"""

import re
import unicodedata
import ftfy


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

# Standalone spacing diacritics → their Unicode combining forms
_DIACRITIC_MAP = {
    '\u0060': '\u0300',   # `  grave           (à è ì ò ù)
    '\u00B4': '\u0301',   # ´  acute           (á é í ó ú)
    '\u02C6': '\u0302',   # ˆ  circumflex      (â ê î ô û)
    '\u02DC': '\u0303',   # ˜  tilde           (ã õ ñ)
    '\u00A8': '\u0308',   # ¨  diaeresis       (ä ë ï ö ü)
    '\u02DA': '\u030A',   # ˚  ring above      (å)
    '\u00B8': '\u0327',   # ¸  cedilla         (ç ş)
    '\u02DB': '\u0328',   # ˛  ogonek          (ą ę)
    '\u02D9': '\u0307',   # ˙  dot above       (ż)
    '\u00AF': '\u0304',   # ¯  macron          (ā ē)
    '\u02DD': '\u030B',   # ˝  double acute    (ő ű)
    '\u02C7': '\u030C',   # ˇ  caron           (č š ž ř)
}

# Diacritics that predominantly appear on VOWELS in European academic text.
# For these, when sandwiched between two letters, prefer combining with the
# following letter if it is a vowel.
#
# Rationale:  pdfplumber often places the accent glyph AFTER the preceding
# consonant rather than before/after the correct vowel base.
#   "L´opez" → ´ belongs to o (vowel), not L (consonant)
#   "Tr¨aff" → ¨ belongs to a (vowel), not r (consonant)
#   "Mu¨ller"→ ¨ belongs to u (vowel), u IS the preceding char → keep
_VOWEL_DIACRITICS = frozenset({
    '\u0060',   # grave
    '\u00B4',   # acute
    '\u02C6',   # circumflex
    '\u02DC',   # tilde
    '\u00A8',   # diaeresis
    '\u02DA',   # ring
    '\u00AF',   # macron
    '\u02DD',   # double acute
})

# Lowercase vowels including common precomposed forms
_VOWELS_LOWER = frozenset(
    'aeiou'
    'àáâãäåæ'
    'èéêë'
    'ìíîï'
    'òóôõöø'
    'ùúûü'
    'ýÿœ'
)

# Latin letter range for regex
_LETTER = r'[A-Za-zÀ-ÖØ-öø-ÿ\u0100-\u024F]'


# ─────────────────────────────────────────────────────────────────────────────
# Stage 1: ftfy + NFC
# ─────────────────────────────────────────────────────────────────────────────

def repair_unicode(text: str) -> str:
    """
    ftfy  → fixes mojibake (Ã¤ → ä), ligatures (ﬁ → fi), curly quotes
    NFC   → composes combining chars (a + combining-umlaut → ä)

    Note: NFC does NOT compose SPACING diacritics (U+00B4, U+00A8, etc.)
    with preceding letters. Those are handled in fix_inline_diacritics.
    """
    return unicodedata.normalize('NFC', ftfy.fix_text(text))


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2: inline diacritics
# ─────────────────────────────────────────────────────────────────────────────

def fix_inline_diacritics(text: str) -> str:
    """
    Convert standalone spacing diacritics to their correct precomposed forms.

    PDF extractors sometimes place the accent glyph between the wrong
    character and the correct base character.  The key insight:

        diacritics in the _VOWEL_DIACRITICS set almost always sit on a vowel.

    Sandwiched case  (prev_letter + DIAC + next_letter):
        if next_letter is a vowel → combine with next  ("L´opez" → "López")
        if next_letter is consonant → combine with prev ("Mu¨ller" → "Müller")

    Consonant diacritics (cedilla, caron, etc.):
        always combine with the preceding letter ("c¸" → "ç")
    """
    for standalone, combining in _DIACRITIC_MAP.items():
        sd = re.escape(standalone)

        if standalone in _VOWEL_DIACRITICS:

            # ── sandwiched: letter + DIAC + letter ───────────────────────────
            def _sandwiched(m, c=combining):
                prev_ch = m.group(1)
                next_ch = m.group(2)
                if next_ch.lower() in _VOWELS_LOWER:
                    # diacritic belongs to the following vowel
                    return prev_ch + unicodedata.normalize('NFC', next_ch + c)
                else:
                    # diacritic belongs to the preceding letter
                    return unicodedata.normalize('NFC', prev_ch + c) + next_ch

            text = re.sub(f'({_LETTER}){sd}({_LETTER})', _sandwiched, text)

            # ── isolated before a letter (no preceding letter) ────────────────
            text = re.sub(
                f'{sd}({_LETTER})',
                lambda m, c=combining: unicodedata.normalize('NFC', m.group(1) + c),
                text,
            )

            # ── isolated after a letter (no following letter) ─────────────────
            text = re.sub(
                f'({_LETTER}){sd}',
                lambda m, c=combining: unicodedata.normalize('NFC', m.group(1) + c),
                text,
            )

        else:
            # consonant diacritics: always combine with preceding letter
            text = re.sub(
                f'({_LETTER}){sd}',
                lambda m, c=combining: unicodedata.normalize('NFC', m.group(1) + c),
                text,
            )
            # fallback: bare diacritic before a letter
            text = re.sub(
                f'{sd}({_LETTER})',
                lambda m, c=combining: unicodedata.normalize('NFC', m.group(1) + c),
                text,
            )

    return text


# ─────────────────────────────────────────────────────────────────────────────
# Stage 3: spurious space removal
# ─────────────────────────────────────────────────────────────────────────────

_SPLIT_RE = re.compile(
    r'([A-Za-z]+)'                       # ASCII letter(s) before the space
    r' '                                  # spurious space
    r'([À-ÖØ-öø-ÿ\u0100-\u024F])'       # single non-ASCII letter
    r'([A-Za-zÀ-ÿ\u0100-\u024F]*)'      # rest of word
)


def fix_split_chars(text: str) -> str:
    """
    Remove spurious spaces PDF extraction inserts before accented characters.

        "Tr äff"  → "Träff"
        "M üller" → "Müller"

    Only merges if the non-ASCII character is LOWERCASE, preventing:
        "Søren Ægidius" → wrongly becoming "SørenÆgidius"

    Applied in a loop to handle rare double-splits.
    """
    prev = None
    while prev != text:
        prev = text

        def _replacer(m):
            non_ascii = m.group(2)
            is_lowercase = (
                non_ascii == non_ascii.lower()
                and non_ascii != non_ascii.upper()
            )
            if is_lowercase:
                return m.group(1) + non_ascii + m.group(3)
            return m.group(0)

        text = _SPLIT_RE.sub(_replacer, text)
    return text


# ─────────────────────────────────────────────────────────────────────────────
# Combined pipeline
# ─────────────────────────────────────────────────────────────────────────────

def normalize(text: str) -> str:
    """
    Full pipeline — order matters:
        ftfy/NFC first  → so combining chars are canonical
        inline diacritics second → spacing diacritics still present
        split chars last → accented chars now correct so no false merges
    """
    text = repair_unicode(text)
    text = fix_inline_diacritics(text)
    text = fix_split_chars(text)
    return text


def normalize_all(references: list[str]) -> list[str]:
    return [normalize(ref) for ref in references]


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(
        description='Test Unicode normalization on reference strings.'
    )
    parser.add_argument('--demo',  action='store_true',
                        help='Run built-in test cases')
    parser.add_argument('--pdf',   metavar='FILE',
                        help='Extract and normalize a real PDF')
    parser.add_argument('--debug', metavar='STRING',
                        help='Print codepoints of a string')
    args = parser.parse_args()

    if args.debug:
        for i, ch in enumerate(args.debug):
            print(f'  [{i}] U+{ord(ch):04X}  {ch!r}  {unicodedata.name(ch, "?")}')

    if args.demo:
        test_cases = [
            # ── split space (fix_split_chars) ─────────────────────────────────
            ('Tr äff',
             'Träff',
             'split space, 2 letters before'),
            ('M üller',
             'Müller',
             'split space, 1 letter (was broken)'),
            ('Søren Ægidius',
             'Søren Ægidius',
             'uppercase Æ — must NOT be joined (was broken)'),
            ('Thi Nguyen and Anna M üller',
             'Thi Nguyen and Anna Müller',
             'split in full author string'),

            # ── diacritic in CORRECT position after base letter ───────────────
            ('Mu\u00A8ller',
             'Müller',
             'diaeresis correctly after u'),
            ('Jean-Franc\u00B8ois',
             'Jean-François',
             'cedilla correctly after c'),

            # ── diacritic ONE POSITION EARLY (real PDF extraction bug) ────────
            ('A. L\u00B4opez',
             'A. López',
             'acute after L, belongs on o  (real PDF case)'),
            ('Tr\u00A8aff',
             'Träff',
             'diaeresis after r, belongs on a  (real PDF case)'),
            ('P\u00B4erez',
             'Pérez',
             'acute after P, belongs on e  (real PDF case)'),
            ('Kov\u00B4acs',
             'Kovács',
             'acute after v, belongs on a'),
            ('Gonz\u00B4alez',
             'González',
             'acute after z, belongs on a'),
            ('Universit\u00A8at',
             'Universität',
             'diaeresis after t, belongs on a  (real PDF case)'),

            # ── mojibake (repair_unicode) ──────────────────────────────────────
            ('Ã¤ Ã¼ Ã¶',
             'ä ü ö',
             'classic mojibake'),

            # ── already correct ───────────────────────────────────────────────
            ('Ana López',         'Ana López',          'already correct'),
            ('Jesper Larsson Träff', 'Jesper Larsson Träff', 'already correct'),
        ]

        print(f'\n{"INPUT":<35} {"EXPECTED":<25} {"GOT":<25} {"OK":>3}  NOTE')
        print('─' * 105)
        all_pass = True
        for raw, expected, note in test_cases:
            got = normalize(raw)
            ok  = '✓' if got == expected else '✗'
            if got != expected:
                all_pass = False
            print(f'{raw:<35} {expected:<25} {got:<25} {ok:>3}  {note}')
        print()
        print('All tests passed ✓' if all_pass else 'Some tests FAILED ✗')

    if args.pdf:
        from extraction import extract_references
        raw   = extract_references(args.pdf, verbose=True)
        fixed = normalize_all(raw)
        print(f'\n{len(fixed)} references normalized\n')
        print('─' * 60)
        for i, ref in enumerate(fixed, 1):
            print(f'[{i:>3}] {ref[:200]}')