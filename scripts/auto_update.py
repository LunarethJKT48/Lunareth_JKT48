
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

DATA_FILES = {
    "news.json": {
        "items": [],
        "source": "Belum terhubung",
        "status": "Menunggu sumber resmi"
    },
    "schedule.json": {
        "items": [],
        "source": "Belum terhubung",
        "status": "Menunggu sumber resmi"
    },
    "videos.json": {
        "items": [],
        "source": "Belum terhubung",
        "status": "Menunggu sumber resmi"
    },
    "members.json": {
        "items": [],
        "source": "Belum terhubung",
        "status": "Menunggu sumber resmi"
    }
}


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    for filename, content in DATA_FILES.items():
        file_path = DATA_DIR / filename

        # Jangan menimpa data yang sudah ada.
        if file_path.exists():
            print(f"Melewati {filename}: file sudah ada.")
            continue

        data = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **content
        }

        file_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        print(f"Berhasil membuat data/{filename}")

    print("Persiapan data LUNARETH selesai.")


if __name__ == "__main__":
    main()
