def parse_iso_date(text: str) -> tuple[int, int, int]:
    parts = text.strip().split("-")
    if len(parts) != 3:
        raise ValueError(f"invalid date: {text}")
    return int(parts[0]), int(parts[1]), int(parts[2])
