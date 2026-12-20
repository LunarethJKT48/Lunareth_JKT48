import json
import os
import urllib.parse
import urllib.request

from pathlib import Path
from datetime import datetime, timezone, timedelta


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY")
JKT48CONNECT_API_KEY = os.environ.get("JKT48CONNECT_API_KEY")

CHANNEL_ID = "UCaIbbu5Xg3DpHsn_3Zw2m9w"
API_BASE = "https://www.googleapis.com/youtube/v3"
JKT48CONNECT_BASE = "https://api.jkt48connect.app"


def now():
    return datetime.now(timezone.utc).isoformat()


def save_json(file_path, data):
    temp_path = file_path.with_suffix(".tmp")

    temp_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    temp_path.replace(file_path)


def load_json(file_path):
    if not file_path.exists():
        return None

    with file_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Format JSON tidak valid.")

    return data


def prepare_files():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    defaults = {
        "news.json": "Menunggu sumber resmi",
        "schedule.json": "Menunggu sumber resmi",
        "videos.json": "Menunggu sumber resmi",
        "members.json": "Menunggu sumber resmi"
    }

    for filename, status in defaults.items():
        path = DATA_DIR / filename

        if not path.exists():
            save_json(path, {
                "updated_at": None,
                "items": [],
                "source": "Belum terhubung",
                "status": status
            })

            print(f"Berhasil membuat {filename}")

    # File detail manual tidak dibuat ulang jika sudah ada.
    details_path = DATA_DIR / "member_details.json"
    if not details_path.exists():
        save_json(details_path, {
            "updated_at": None,
            "items": {},
            "note": "Data generasi dan team manual. Gunakan member_id sebagai key."
        })
        print("Berhasil membuat member_details.json")


def youtube_request(endpoint, params):
    params["key"] = YOUTUBE_API_KEY

    url = API_BASE + "/" + endpoint + "?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LUNARETH-JKT48/1.0"}
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def jkt48connect_request(endpoint):
    if not JKT48CONNECT_API_KEY:
        raise ValueError("GitHub Secret JKT48CONNECT_API_KEY belum tersedia.")

    url = JKT48CONNECT_BASE + endpoint

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "LUNARETH-JKT48/1.0",
            "X-API-Key": JKT48CONNECT_API_KEY
        }
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def load_manual_member_details():
    path = DATA_DIR / "member_details.json"

    if not path.exists():
        print("member_details.json belum ada; detail manual dikosongkan.")
        return {}

    data = load_json(path)
    if data is None:
        return {}

    items = data.get("items", {})
    if not isinstance(items, dict):
        raise ValueError("Format items pada member_details.json harus berupa object.")

    return items


def update_members():
    path = DATA_DIR / "members.json"

    try:
        response_data = jkt48connect_request("/api/member")

        if not isinstance(response_data, list):
            raise ValueError("Format response member API tidak sesuai.")

        manual_details = load_manual_member_details()

        # Cadangan: pertahankan detail yang sudah ada pada members.json.
        old_data = load_json(path)
        old_items = old_data.get("items", []) if isinstance(old_data, dict) else []
        old_details = {}

        if isinstance(old_items, list):
            for old_member in old_items:
                if isinstance(old_member, dict):
                    old_id = str(old_member.get("member_id", "")).strip()
                    if old_id:
                        old_details[old_id] = old_member

        members = []

        for member in response_data:
            if not isinstance(member, dict):
                continue

            # Halaman Member LUNARETH menampilkan anggota yang masih aktif.
            if member.get("is_graduate") is True:
                continue

            member_id = str(member.get("jkt48_id", "")).strip()
            manual = manual_details.get(member_id, {})
            previous = old_details.get(member_id, {})

            if not isinstance(manual, dict):
                manual = {}

            nicknames = member.get("nicknames") or []
            nickname = nicknames[0] if isinstance(nicknames, list) and nicknames else ""

            # Data manual memiliki prioritas; jika belum diisi, pertahankan
            # data lama bila tersedia, selain itu biarkan kosong.
            generation = manual.get("generation") or previous.get("generation") or ""
            team = manual.get("team") or previous.get("team") or ""

            members.append({
                "member_id": member_id,
                "name": member.get("name", ""),
                "nickname": nickname,
                "nicknames": nicknames if isinstance(nicknames, list) else [],
                "generation": generation,
                "team": team,
                "photo": member.get("img") or member.get("img_alt") or "",
                "profile_url": member.get("url", ""),
                "is_graduate": False
            })

        if not members:
            raise ValueError("API tidak mengembalikan anggota aktif. Data lama dipertahankan.")

        data = {
            "updated_at": now(),
            "checked_at": now(),
            "items": members,
            "source": "JKT48Connect API - /api/member + data/member_details.json",
            "status": "Berhasil diperbarui"
        }

        save_json(path, data)
        print(f"Berhasil memperbarui {len(members)} data member JKT48.")

    except Exception as error:
        print(f"Gagal memperbarui member: {type(error).__name__}")

        try:
            old_data = load_json(path)

            if old_data is None:
                old_data = {
                    "updated_at": None,
                    "items": [],
                    "source": "JKT48Connect API"
                }

            old_data["checked_at"] = now()
            old_data["status"] = "Gagal diperbarui. Data sebelumnya dipertahankan."

            save_json(path, old_data)

        except Exception:
            print("JSON member lama tidak dapat dibaca. File tidak ditimpa.")


def update_videos():
    path = DATA_DIR / "videos.json"

    try:
        if not YOUTUBE_API_KEY:
            raise ValueError("GitHub Secret YOUTUBE_API_KEY belum tersedia.")

        # Cari playlist upload resmi channel JKT48.
        channel_data = youtube_request("channels", {
            "part": "contentDetails",
            "id": CHANNEL_ID
        })

        channels = channel_data.get("items", [])

        if not channels:
            raise ValueError("Channel resmi JKT48 tidak ditemukan.")

        uploads_id = (
            channels[0]["contentDetails"]
            ["relatedPlaylists"]["uploads"]
        )

        # Ambil 10 video terbaru.
        playlist_data = youtube_request("playlistItems", {
            "part": "snippet,contentDetails",
            "playlistId": uploads_id,
            "maxResults": 10
        })

        videos = []

        for item in playlist_data.get("items", []):
            snippet = item.get("snippet", {})
            video_id = item.get("contentDetails", {}).get("videoId")

            if not video_id:
                continue

            thumbnails = snippet.get("thumbnails", {})

            thumbnail = (
                thumbnails.get("high")
                or thumbnails.get("medium")
                or thumbnails.get("default")
                or {}
            )

            videos.append({
                "video_id": video_id,
                "title": snippet.get("title", ""),
                "description": snippet.get("description", "")[:300],
                "thumbnail": thumbnail.get("url", ""),
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "published_at": snippet.get("publishedAt", "")
            })

        if not videos:
            raise ValueError("API tidak mengembalikan video. Data lama dipertahankan.")

        data = {
            "updated_at": now(),
            "checked_at": now(),
            "items": videos,
            "source": "YouTube Data API v3 - JKT48 Official",
            "status": "Berhasil diperbarui"
        }

        save_json(path, data)

        print(f"Berhasil memperbarui {len(videos)} video JKT48.")

    except Exception as error:
        print(f"Gagal memperbarui YouTube: {type(error).__name__}")

        try:
            old_data = load_json(path)

            if old_data is None:
                old_data = {
                    "updated_at": None,
                    "items": [],
                    "source": "YouTube Data API v3",
                }

            old_data["checked_at"] = now()
            old_data["status"] = "Gagal diperbarui. Data sebelumnya dipertahankan."

            save_json(path, old_data)

        except Exception:
            print("JSON lama tidak dapat dibaca. File tidak ditimpa.")



def schedule_api_request(endpoint):
    if not JKT48CONNECT_API_KEY:
        raise ValueError("GitHub Secret JKT48CONNECT_API_KEY belum tersedia.")

    url = JKT48CONNECT_BASE + endpoint

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "LUNARETH-JKT48/1.0",
            "X-API-Key": JKT48CONNECT_API_KEY
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))



def update_schedule():
    path = DATA_DIR / "schedule.json"

    try:
        theater_data = schedule_api_request("theater")
        events_data = schedule_api_request("events")

        if not isinstance(theater_data, list):
            raise ValueError("Format data Theater tidak sesuai.")

        if not isinstance(events_data, list):
            raise ValueError("Format data Events tidak sesuai.")

        # Tanggal hari ini berdasarkan zona waktu Jakarta.
        jakarta_now = datetime.now(
            timezone(timedelta(hours=7))
        )
        today = jakarta_now.date()

        schedules = []

        # Jadwal Theater mendatang.
        for show in theater_data:
            if not isinstance(show, dict):
                continue

            if show.get("is_upcoming") is not True:
                continue

            date_value = str(show.get("date") or "")[:10]

            try:
                show_date = datetime.strptime(
                    date_value, "%Y-%m-%d"
                ).date()
            except ValueError:
                continue

            if show_date < today:
                continue

            schedules.append({
                "category": "theater",
                "title": show.get("title") or show.get("setlist", ""),
                "date": show.get("date", ""),
                "time": show.get("time", ""),
                "venue": show.get("venue", ""),
                "description": show.get("setlist", ""),
                "source_url": ""
            })

        # Jadwal Event dan Konser mendatang.
        for event in events_data:
            if not isinstance(event, dict):
                continue

            date_value = str(event.get("date") or "")[:10]

            try:
                event_date = datetime.strptime(
                    date_value, "%Y-%m-%d"
                ).date()
            except ValueError:
                continue

            if event_date < today:
                continue

            title = event.get("title", "")
            description = event.get("description", "")

            text_value = (
                str(title) + " " + str(description)
            ).lower()

            if "konser" in text_value or "concert" in text_value:
                category = "concert"
            else:
                category = "event"

            schedules.append({
                "category": category,
                "title": title,
                "date": event.get("date", ""),
                "time": event.get("time", ""),
                "venue": event.get("venue", ""),
                "description": description,
                "source_url": event.get("url", "")
            })

        # Urutkan berdasarkan tanggal dan waktu.
        schedules.sort(
            key=lambda item: (
                item.get("date") or "",
                item.get("time") or ""
            )
        )

        data = {
            "updated_at": now(),
            "checked_at": now(),
            "items": schedules,
            "source": "JKT48Connect API - Theater & Events",
            "status": "Berhasil diperbarui"
        }

        save_json(path, data)

        print(
            f"Berhasil memperbarui {len(schedules)} jadwal JKT48."
        )

    except Exception as error:

def update_schedule():
    path = DATA_DIR / "schedule.json"

    try:
        response_data = schedule_api_request("/api/next_schedule")

        if not isinstance(response_data, dict):
            raise ValueError("Format respons jadwal tidak sesuai.")

        theater_data = response_data.get("theater", {})
        other_data = response_data.get("other_schedule", [])

        if not isinstance(theater_data, dict):
            raise ValueError("Format data Theater tidak sesuai.")

        if not isinstance(other_data, list):
            raise ValueError("Format data Event tidak sesuai.")

        jakarta_tz = timezone(timedelta(hours=7))
        today = datetime.now(jakarta_tz).date()

        schedules = []

        def parse_date(value):
            if not value:
                return None

            try:
                parsed = datetime.fromisoformat(
                    str(value).replace("Z", "+00:00")
                )

                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=jakarta_tz)

                return parsed.astimezone(jakarta_tz)

            except (ValueError, TypeError):
                return None

        # Theater mendatang.
        upcoming = theater_data.get("upcoming", [])

        if not isinstance(upcoming, list):
            raise ValueError("Daftar Theater upcoming tidak sesuai.")

        for show in upcoming:
            if not isinstance(show, dict):
                continue

            show_date = parse_date(show.get("date"))

            if not show_date or show_date.date() < today:
                continue

            start_time = parse_date(show.get("start_date"))

            schedules.append({
                "category": "theater",
                "title": show.get("title", ""),
                "date": show_date.date().isoformat(),
                "time": start_time.strftime("%H:%M") if start_time else "",
                "venue": show.get("team", ""),
                "description": show.get("title", ""),
                "source_url": ""
            })

        # Event dan konser mendatang.
        for event in other_data:
            if not isinstance(event, dict):
                continue

            event_date = parse_date(event.get("date"))

            if not event_date or event_date.date() < today:
                continue

            title = event.get("title", "")
            event_category = str(event.get("category", "")).lower()


def update_schedule():
    path = DATA_DIR / "schedule.json"

    try:
        response_data = schedule_api_request("/api/next_schedule")

        if not isinstance(response_data, dict):
            raise ValueError("Format respons jadwal tidak sesuai.")

        theater_data = response_data.get("theater", {})
        other_data = response_data.get("other_schedule", [])

        if not isinstance(theater_data, dict):
            raise ValueError("Format data Theater tidak sesuai.")

        if not isinstance(other_data, list):
            raise ValueError("Format data Event tidak sesuai.")

        jakarta_tz = timezone(timedelta(hours=7))
        today = datetime.now(jakarta_tz).date()

        schedules = []

        def parse_date(value):
            if not value:
                return None

            try:
                parsed = datetime.fromisoformat(
                    str(value).replace("Z", "+00:00")
                )

                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=jakarta_tz)

                return parsed.astimezone(jakarta_tz)

            except (ValueError, TypeError):
                return None

        # Theater mendatang.
        upcoming = theater_data.get("upcoming", [])

        if not isinstance(upcoming, list):
            raise ValueError("Daftar Theater upcoming tidak sesuai.")

        for show in upcoming:
            if not isinstance(show, dict):
                continue

            show_date = parse_date(show.get("date"))

            if not show_date or show_date.date() < today:
                continue

            start_time = parse_date(show.get("start_date"))

            schedules.append({
                "category": "theater",
                "title": show.get("title", ""),
                "date": show_date.date().isoformat(),
                "time": start_time.strftime("%H:%M") if start_time else "",
                "venue": show.get("team", ""),
                "description": show.get("title", ""),
                "source_url": ""
            })

        # Event dan konser mendatang.
        for event in other_data:
            if not isinstance(event, dict):
                continue

            event_date = parse_date(event.get("date"))

            if not event_date or event_date.date() < today:
                continue

            title = event.get("title", "")
            event_category = str(event.get("category", "")).lower()

            text_value = (str(title) + " " + event_category).lower()

            if "konser" in text_value or "concert" in text_value:
                category = "concert"
            else:
                category = "event"

            schedules.append({
                "category": category,

def schedule_api_request(endpoint):
    if not JKT48CONNECT_API_KEY:
        raise ValueError("GitHub Secret JKT48CONNECT_API_KEY belum tersedia.")

    url = JKT48CONNECT_BASE + endpoint

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "LUNARETH-JKT48/1.0",
            "X-API-Key": JKT48CONNECT_API_KEY
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def update_schedule():
    path = DATA_DIR / "schedule.json"

    try:
        response_data = schedule_api_request("/api/next_schedule")

        if not isinstance(response_data, dict):
            raise ValueError("Format respons jadwal tidak sesuai.")

        theater_data = response_data.get("theater", {})
        other_data = response_data.get("other_schedule", [])

        if not isinstance(theater_data, dict):
            raise ValueError("Format data Theater tidak sesuai.")

        if not isinstance(other_data, list):
            raise ValueError("Format data Event tidak sesuai.")

        jakarta_tz = timezone(timedelta(hours=7))
        today = datetime.now(jakarta_tz).date()
        schedules = []

        def parse_date(value):
            if not value:
                return None

            try:
                parsed = datetime.fromisoformat(
                    str(value).replace("Z", "+00:00")
                )

                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=jakarta_tz)

                return parsed.astimezone(jakarta_tz)

            except (ValueError, TypeError):
                return None

        # Theater mendatang.
        upcoming = theater_data.get("upcoming", [])

        if not isinstance(upcoming, list):
            raise ValueError("Daftar Theater upcoming tidak sesuai.")

        for show in upcoming:
            if not isinstance(show, dict):
                continue

            show_date = parse_date(show.get("date"))

            if not show_date or show_date.date() < today:
                continue

            start_time = parse_date(show.get("start_date"))

            schedules.append({
                "category": "theater",
                "title": show.get("title", ""),
                "date": show_date.date().isoformat(),
                "time": start_time.strftime("%H:%M") if start_time else "",
                "venue": show.get("team", ""),
                "description": show.get("title", ""),
                "source_url": ""
            })

        # Event dan konser mendatang.
        for event in other_data:
            if not isinstance(event, dict):
                continue

            event_date = parse_date(event.get("date"))

            if not event_date or event_date.date() < today:
                continue

            title = event.get("title", "")
            event_category = str(event.get("category", "")).lower()

            text_value = (str(title) + " " + event_category).lower()

            if "konser" in text_value or "concert" in text_value:
                category = "concert"
            else:
                category = "event"

            schedules.append({
                "category": category,
                "title": title,
                "date": event_date.date().isoformat(),
                "time": event_date.strftime("%H:%M"),
                "venue": "",
                "description": event_category,
                "source_url": ""
            })

        schedules.sort(
            key=lambda item: (
                item.get("date") or "",
                item.get("time") or ""
            )
        )

        data = {
            "updated_at": now(),
            "checked_at": now(),
            "items": schedules,
            "source": "JKT48Connect API - Next Schedule",
            "status": "Berhasil diperbarui"
        }

        save_json(path, data)

        print(
            f"Berhasil memperbarui {len(schedules)} jadwal JKT48."
        )

    except Exception as error:
        print(
            f"Gagal memperbarui jadwal: {type(error).__name__}"
        )

        try:
            old_data = load_json(path)

            if old_data is None:
                old_data = {
                    "updated_at": None,
                    "items": [],
                    "source": "JKT48Connect API"
                }

            old_data["checked_at"] = now()
            old_data["status"] = (
                "Gagal diperbarui. Data sebelumnya dipertahankan."
            )

            save_json(path, old_data)

        except Exception:
            print("JSON jadwal lama tidak dapat dibaca. File tidak ditimpa.")




def main():
    prepare_files()
    update_videos()
    update_members()
    update_schedule()

    print("Proses LUNARETH selesai.")


if __name__ == "__main__":
    main()
