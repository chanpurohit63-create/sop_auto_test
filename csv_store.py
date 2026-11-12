import csv
from pathlib import Path


def store_history_csv(path: Path, headers: list[str], records: list[dict[str, str]]) -> None:
    if not headers:
        raise ValueError("Cannot save history CSV without column headers.")
    if not records:
        raise ValueError("Cannot save history CSV because no trade rows were generated.")

    with path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)

    print(f"Saved {len(records)} history rows to {path}.")


def write_status(path: Path, content: str) -> None:
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    print(f"Saved run status to {path}.")
