from pathlib import Path
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent

PDF_PATH = BASE_DIR / "Grand RP Mobile Server Rules 2026 Fully Updated.pdf"
OUTPUT_PATH = BASE_DIR / "grand_rp_rules.txt"


def main():
    if not PDF_PATH.exists():
        print("ERROR: Grand RP PDF not found.")
        print(f"Expected location: {PDF_PATH}")
        return

    print("Reading Grand RP rules PDF...")

    reader = PdfReader(str(PDF_PATH))
    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append(
            f"\n\n===== PAGE {page_number} =====\n\n{text}"
        )

    complete_text = "".join(pages)

    OUTPUT_PATH.write_text(
        complete_text,
        encoding="utf-8"
    )

    print("Rules knowledge file created successfully!")
    print(f"Pages processed: {len(reader.pages)}")
    print(f"Output: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()