from extraction    import extract_references
from normalization import normalize_all

def run_pdf_pipeline(pdf_path: str, verbose: bool):
    raw   = extract_references(pdf_path, verbose=verbose)
    fixed = normalize_all(raw)

    print(f"\n{len(fixed)} references extracted and normalized\n")
    print("─" * 60)
    for i, ref in enumerate(fixed, 1):
        print(f"[{i:>3}] {ref[:200]}")