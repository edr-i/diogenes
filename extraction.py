import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple
import ftfy
import pdfplumber

# Extract all text
def extract_full_text(pdf_path: str) -> str:
    pages_text = []

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            text = page.extract_text(x_tolerance=2, y_tolerance=3)
            if text:
                pages_text.append(text)
            else:
                print(f"[warning] page {page_num}: no text extracted", file=sys.stderr)

    return "\n".join(pages_text)

# Unicode repair
def repair_unicode(text: str) -> str:
    return ftfy.fix_text(text)

# Locate the beginning and end of a references section
_REF_START_PATTERNS = [
    r"^references$",
    r"^bibliography$",
    r"^references\s+and\s+notes$",
    r"^\d+[\.\s]+references$",         
    r"^literaturverzeichnis$",          
    r"^bibliographie$",                 
]

_REF_END_PATTERNS = [
    r"^appendix",
    r"^acknowledgment",                 
    r"^acknowledgement",              
    r"^about the author",
    r"^author biograph",
    r"^index$",
    r"^glossary$",
    r"^notes$",
]


def _matches_any(line: str, patterns: List[str]) -> bool:
    stripped = line.strip()
    return any(re.match(p, stripped, re.IGNORECASE) for p in patterns)


def find_references_section(lines: List[str]) -> Tuple[Optional[int], Optional[int]]:
    start: Optional[int] = None

    for i, line in enumerate(lines):
        if start is None:
            if _matches_any(line, _REF_START_PATTERNS):
                start = i + 1 
        else:
            if _matches_any(line, _REF_END_PATTERNS):
                return start, i

    if start is None:
        return None, None

    return start, len(lines)


# 4. Clean the raw references block
def _clean_refs_block(text: str) -> str:
    cleaned = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^\d{1,4}$", stripped): # standalone page number
            continue
        cleaned.append(line)

    return "\n".join(cleaned)

    
# 5. Split into individual references
def _strip_ref_marker(text: str) -> str:
    """
    Remove leading citation markers from a reference string.

    Handles:
        [1] Author…       → Author…
        [12] Author…      → Author…
        1. Author…        → Author…
        12. Author…       → Author…
    """
    # [N] style  (IEEE, ACM)
    text = re.sub(r"^\s*\[\d+\]\s*", "", text)
    # N. style   (SIAM, Springer)
    text = re.sub(r"^\s*\d+\.\s+",   "", text)
    return text

def _collapse(parts: List[str]) -> List[str]:
    result = []
    for p in parts:
        p = _strip_ref_marker(p)
        collapsed = " ".join(p.split())
        if collapsed:
            result.append(collapsed)
    return result

def split_references(refs_text: str) -> List[str]:
    text = _clean_refs_block(refs_text)
    # Strategy 1: [N] 
    if re.search(r"^\s*\[\d+\]", text, re.MULTILINE):
        parts = re.split(r"\n(?=\s*\[\d+\])", text)
        result = _collapse(parts)
        if len(result) > 1:
            return result

    # Strategy 2: N. 
    if re.search(r"^\s*\d+\.\s+\S", text, re.MULTILINE):
        parts = re.split(r"\n(?=\s*\d+\.\s+\S)", text)
        result = _collapse(parts)
        if len(result) > 1:
            return result

    # Strategy 3: blank lines
    parts = re.split(r"\n\s*\n", text)
    result = _collapse(parts)
    if len(result) > 1:
        return result

    return _collapse([text])


# 6. Main pipeline
def extract_references(pdf_path: str, verbose: bool = False) -> List[str]:
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    # Step 1: raw text
    if verbose:
        print(f"[1/4] Extracting text from {path.name} …", file=sys.stderr)
    raw_text = extract_full_text(str(path))

    # Step 2: Unicode repair
    if verbose:
        print("[2/4] Repairing Unicode …", file=sys.stderr)
    fixed_text = repair_unicode(raw_text)

    # Step 3: locate section
    lines = fixed_text.splitlines()

    if verbose:
        print("[3/4] Locating references section …", file=sys.stderr)

    start, end = find_references_section(lines)

    if start is None:
        print(
            "[warn] Could not find a 'References' or 'Bibliography' heading.",
            file=sys.stderr,
        )
        return []

    if verbose:
        print(
            f"       Section: lines {start}–{end} "
            f"({end - start} lines)",
            file=sys.stderr,
        )

    refs_block = "\n".join(lines[start:end])

    # Step 4: split
    if verbose:
        print("[4/4] Splitting into individual references …", file=sys.stderr)

    references = split_references(refs_block)

    if verbose:
        print(f"       → {len(references)} references found.", file=sys.stderr)

    return references




if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract and display references from a compiled PDF."
    )
    parser.add_argument("pdf", help="Path to the PDF file")
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Print progress to stderr"
    )
    parser.add_argument(
        "--raw", action="store_true",
        help="Also print the raw extracted block before splitting"
    )
    args = parser.parse_args()

    if args.raw:
        raw = extract_full_text(args.pdf)
        fixed = repair_unicode(raw)
        lines = fixed.splitlines()
        s, e = find_references_section(lines)
        if s is not None:
            print("=== RAW REFERENCES BLOCK ===")
            print("\n".join(lines[s:e]))
            print("=" * 40 + "\n")

    refs = extract_references(args.pdf, verbose=args.verbose)

    print(f"\nExtracted {len(refs)} references")
    print("─" * 60)
    for i, ref in enumerate(refs, start=1):
        print(f"[{i}] {ref}")