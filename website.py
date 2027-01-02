"""Parts shown on the public website: selection, sold checks and publishing."""

from __future__ import annotations

import html
import json
import secrets
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import bricklink
import brickowl
import database as db
import website_photos
import website_repo

CHECK_MINUTES = 30
OWL_ORDER_LIMIT = 50
# This many parts vanishing at once looks like a bad answer, so a person confirms it.
HOLD_COUNT = 5
STORE = "Ganorabricks"

_job_lock = threading.Lock()
_running = ""


class OtherPublisher(ValueError):
    """A different copy of Lotledger published the site last."""


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _folder() -> Path:
    return db.DB_PATH.parent / "website"


def _photo_folder(bl_id: str) -> Path:
    if not bl_id.isdigit():
        raise ValueError("That is not a BrickLink lot number.")
    return _folder() / "photos" / bl_id


def _publisher() -> str:
    """Identifies this copy. Kept outside the database, which people copy around."""
    path = _folder() / "publisher"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(8))
    return path.read_text().strip()


def repo_url() -> str:
    return db.get_setting("website_repo_url") or website_repo.DEFAULT_URL


def _repo() -> website_repo.SiteRepo:
    return website_repo.SiteRepo(_folder() / "repo", repo_url())


def is_ready() -> bool:
    return db.get_setting("website_ready") == "1"


# Selection and photos


def _record(row: dict) -> dict:
    """The public facts about a part. Never add remarks, prices or costs here."""
    bl_id = str(row["bl_inventory_id"])
    item_no = (row.get("item_no") or "").strip()
    # BrickLink sends names with HTML codes such as &#40; in them.
    name = html.unescape(row.get("item_name") or "").strip() or item_no or f"Lot {bl_id}"
    color = (row.get("color_name") or "").strip()
    if color == "(Not Applicable)":
        color = ""
    condition = (row.get("new_or_used") or "").upper()
    return {
        "id": bl_id,
        "item_no": item_no,
        "name": name,
        "title": f"{color} {name}".strip(),
        "color": color,
        "condition": {"N": "New", "U": "Used"}.get(condition, condition),
        "qty": int(row.get("quantity") or 0),
        "description": html.unescape(row.get("description") or "").strip(),
        "image_url": (row.get("image_url") or "").strip(),
        "bricklink_url": f"https://store.bricklink.com/{STORE}?p={STORE}&itemID={quote(bl_id)}#/shop",
        "brickowl_url": "https://ganorabricks.brickowl.com/",
        "photo_page": f"highlights/{bl_id}.html",
    }


def _public_photo(bl_id: str, photo_id: int) -> str:
    return f"assets/parts/highlights/{bl_id}_{photo_id}.jpg"


def parts() -> list[dict]:
    """Every part ever flagged, with its photos and current public record."""
    with db.get_conn() as conn:
        rows = [dict(row) for row in conn.execute("SELECT * FROM website_parts")]
        photos = {}
        for row in conn.execute("SELECT * FROM website_photos ORDER BY position, id"):
            photos.setdefault(row["bl_inventory_id"], []).append(dict(row))
        stock = {
            row["bl_inventory_id"]: dict(row)
            for row in conn.execute(
                "SELECT * FROM store_inventory WHERE bl_inventory_id IN "
                "(SELECT bl_inventory_id FROM website_parts)"
            )
        }
    for row in rows:
        bl_id = row["bl_inventory_id"]
        row["photos"] = photos.get(bl_id, [])
        current = stock.get(bl_id)
        row["in_inventory"] = current is not None
        row["price_milli"] = int((current or {}).get("unit_price_milli") or 0)
        record = _record(current) if current else json.loads(row["snapshot_json"])
        if row["stock_seen"] is not None:
            record["qty"] = max(0, row["stock_seen"] - row["owl_pending"])
        record["photos"] = [_public_photo(bl_id, photo["id"]) for photo in row["photos"]]
        row["record"] = record
    rows.sort(key=lambda row: (-row["price_milli"], row["record"]["title"], row["bl_inventory_id"]))
    return rows


def get_part(bl_id: str) -> dict | None:
    return next((row for row in parts() if row["bl_inventory_id"] == bl_id), None)


def _is_wanted(row: dict) -> bool:
    return bool(row["shown"] and not row["gone_on"] and row["photos"])


def set_shown(bl_id: str, shown: bool) -> None:
    """Flag or unflag a part. Flagging a sold part again puts it back on the list."""
    item = db.get_store_inventory(bl_id)
    with db.get_conn() as conn:
        known = conn.execute(
            "SELECT 1 FROM website_parts WHERE bl_inventory_id = ?", (bl_id,)
        ).fetchone()
        if not known:
            if not item:
                raise ValueError("That part is not in the inventory.")
            conn.execute(
                "INSERT INTO website_parts (bl_inventory_id, snapshot_json, added_at) VALUES (?, ?, ?)",
                (bl_id, json.dumps(_record(item)), _now()),
            )
        conn.execute("UPDATE website_parts SET shown = ? WHERE bl_inventory_id = ?", (int(shown), bl_id))
        if shown:
            conn.execute(
                """
                UPDATE website_parts
                SET gone_on = '', gone_reason = '', stock_seen = NULL, owl_pending = 0
                WHERE bl_inventory_id = ? AND gone_on != ''
                """,
                (bl_id,),
            )


def add_photo(bl_id: str, data: bytes) -> int:
    """Save one photo. The first photo of a new part also flags it."""
    folder = _photo_folder(bl_id)
    web, extension = website_photos.web_copy(data)  # Refuse a bad file before anything is recorded.
    if get_part(bl_id) is None:
        set_shown(bl_id, True)
    with db.get_conn() as conn:
        position = conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 FROM website_photos WHERE bl_inventory_id = ?",
            (bl_id,),
        ).fetchone()[0]
        photo_id = conn.execute(
            "INSERT INTO website_photos (bl_inventory_id, position, added_at) VALUES (?, ?, ?)",
            (bl_id, position, _now()),
        ).lastrowid
        website_photos.save(folder, photo_id, data, web, extension)
    return photo_id


def _photo_row(photo_id: int) -> dict:
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM website_photos WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError("That photo is no longer here.")
    return dict(row)


def photo_path(photo_id: int) -> Path:
    row = _photo_row(photo_id)
    return website_photos.web_path(_photo_folder(row["bl_inventory_id"]), photo_id)


def delete_photo(photo_id: int) -> str:
    row = _photo_row(photo_id)
    with db.get_conn() as conn:
        conn.execute("DELETE FROM website_photos WHERE id = ?", (photo_id,))
    website_photos.delete(_photo_folder(row["bl_inventory_id"]), photo_id)
    return row["bl_inventory_id"]


def move_photo_first(photo_id: int) -> str:
    bl_id = _photo_row(photo_id)["bl_inventory_id"]
    with db.get_conn() as conn:
        conn.execute(
            """
            UPDATE website_photos SET position =
                (SELECT MIN(position) - 1 FROM website_photos WHERE bl_inventory_id = ?)
            WHERE id = ?
            """,
            (bl_id, photo_id),
        )
    return bl_id


# What the website shows compared with the selection


def _published() -> dict:
    return json.loads(db.get_setting("website_published") or "{}")


def _remember_published(items: list) -> None:
    db.set_setting("website_published", json.dumps({str(item["id"]): item for item in items}))


def overview() -> dict:
    published = _published()
    rows = parts()
    wanted = {row["bl_inventory_id"] for row in rows if _is_wanted(row)}
    known = {row["bl_inventory_id"] for row in rows}
    for row in rows:
        bl_id = row["bl_inventory_id"]
        live = published.get(bl_id)
        if bl_id in wanted:
            record = row["record"]
            same = live is not None and all(live.get(key) == value for key, value in record.items())
            row["state"] = "On the website" if same else "Changed" if live else "New"
        elif live is not None:
            row["state"] = "Coming off"
        elif row["gone_on"]:
            row["state"] = "Sold"
        elif row["shown"]:
            row["state"] = "Needs photos"
        else:
            row["state"] = "Hidden"
    pending = sum(row["state"] in {"New", "Changed", "Coming off"} for row in rows)
    pending += sum(bl_id not in known and bool(item.get("photos")) for bl_id, item in published.items())
    held = set(json.loads(db.get_setting("website_held") or "[]"))
    return {
        "ready": is_ready(),
        "current": [row for row in rows if not row["gone_on"] and (row["shown"] or row["state"] == "Coming off")],
        "gone": sorted((row for row in rows if row["gone_on"]), key=lambda row: row["gone_on"], reverse=True),
        "pending": pending,
        "live_count": sum(bool(item.get("photos")) for item in published.values()),
        "held": [row for row in rows if row["bl_inventory_id"] in held and not row["gone_on"]],
        "running": _running,
        "result": json.loads(db.get_setting("website_result") or "null"),
        "checked_at": db.get_setting("website_checked_at"),
        "check_error": db.get_setting("website_check_error"),
        "other_publisher": db.get_setting("website_other_publisher") == "1",
        "repo_url": repo_url(),
    }


# Publishing


def _site_items(repo: website_repo.SiteRepo) -> dict:
    path = repo.docs / "highlights.json"
    payload = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return payload if isinstance(payload, dict) else {}


def _open_site(take_over: bool) -> tuple:
    repo = _repo()
    repo.refresh()
    renderer = repo.renderer()
    payload = _site_items(repo)
    managed = payload.get("managed_by") == "lotledger"
    if managed and payload.get("publisher") != _publisher() and not take_over:
        db.set_setting("website_other_publisher", "1")
        raise OtherPublisher(
            "Another copy of Lotledger published the website last. Nothing was changed, "
            "so the two copies do not overwrite each other."
        )
    return repo, renderer, payload.get("items") or []


def _publish(choose, message: str, take_over: bool = False) -> bool:
    """Rebuild the part pages from choose(repo, items) and push them."""
    for attempt in range(2):
        repo, renderer, items = _open_site(take_over)
        chosen = choose(repo, items)
        renderer.publish(chosen, _publisher())
        try:
            pushed = repo.push(message)
        except website_repo.PushRejected:
            if attempt:
                raise
            continue
        _remember_published(chosen)
        db.set_setting("website_other_publisher", "")
        return pushed
    return False


def publish_selection(take_over: bool = False) -> str:
    """Make the website match the flagged parts."""
    if not is_ready():
        raise ValueError("Bring in the parts already on the website first.")
    warning = ""
    if db.has_bricklink_creds():
        try:
            find_sold()
        except ValueError as exc:
            warning = f" Sales could not be checked first: {exc}"
    wanted = [row for row in parts() if _is_wanted(row)]

    def choose(repo, _items):
        repo.photo_dir.mkdir(parents=True, exist_ok=True)
        for row in wanted:
            bl_id = row["bl_inventory_id"]
            for photo in row["photos"]:
                source = website_photos.web_path(_photo_folder(bl_id), photo["id"])
                if not source.is_file():
                    raise ValueError(
                        f"A photo of {row['record']['title']} is missing from this computer. "
                        "Delete it from the part and add it again."
                    )
                shutil.copyfile(source, repo.docs / _public_photo(bl_id, photo["id"]))
        return [row["record"] for row in wanted]

    count = f"{len(wanted)} part{'' if len(wanted) == 1 else 's'}"
    if not _publish(choose, f"Update part photos from Lotledger ({count})", take_over):
        return f"The website already matches, with {count}.{warning}"
    return f"Sent to GitHub with {count}. The website changes within a few minutes.{warning}"


def remove_gone() -> int:
    """Take sold parts off the website and leave unpublished edits alone."""
    published = _published()
    gone = {row["bl_inventory_id"] for row in parts() if row["gone_on"]} & set(published)
    if not gone:
        return 0

    def choose(_repo, items):
        return [item for item in items if str(item["id"]) not in gone]

    noun = "part" if len(gone) == 1 else "parts"
    _publish(choose, f"Remove {len(gone)} sold {noun}")
    return len(gone)


def bring_in() -> str:
    """Copy the parts and photos already on the website into Lotledger."""
    repo = _repo()
    repo.refresh()
    repo.renderer()
    items = _site_items(repo).get("items") or []
    known = {row["bl_inventory_id"] for row in parts() if row["photos"]}
    brought = 0
    for item in items:
        bl_id = str(item.get("id") or "")
        if not bl_id.isdigit() or bl_id in known or not (item.get("photos") or item.get("pinned")):
            continue
        with db.get_conn() as conn:
            snapshot = {key: value for key, value in item.items() if key not in {"photos", "pinned"}}
            conn.execute(
                "INSERT OR IGNORE INTO website_parts (bl_inventory_id, snapshot_json, added_at) VALUES (?, ?, ?)",
                (bl_id, json.dumps(snapshot), _now()),
            )
        for photo in item.get("photos") or []:
            source = repo.photo_dir / Path(photo).name
            if source.is_file():
                add_photo(bl_id, source.read_bytes())
        brought += 1
    _remember_published(items)
    db.set_setting("website_ready", "1")
    return f"Brought in {brought} part{'' if brought == 1 else 's'} from the website."


# Finding sold parts


def _count_owl_orders() -> None:
    """Note BrickOwl sales that BrickLink's stock may not show yet."""
    key = db.get_setting("brickowl_api_key")
    if not key:
        return
    first_run = not db.get_setting("website_owl_started")
    with db.get_conn() as conn:
        seen = {row[0] for row in conn.execute("SELECT order_number FROM website_owl_orders")}
    for raw in brickowl.list_store_orders(key, OWL_ORDER_LIMIT):
        number = str(brickowl.pick(raw, "order_id") or "")
        if not number or number in seen:
            continue
        lines = []
        # Sales from before the first check are already in BrickLink's stock.
        if not first_run and not db.is_cancelled_status(brickowl.pick(raw, "status")):
            lines = [brickowl.normalize_item(item) for item in brickowl.fetch_order_items(key, number)]
            time.sleep(0.12)
        with db.get_conn() as conn:
            conn.execute("INSERT INTO website_owl_orders (order_number) VALUES (?)", (number,))
            for line in lines:
                conn.execute(
                    """
                    UPDATE website_parts SET owl_pending = owl_pending + ?
                    WHERE bl_inventory_id = ? AND stock_seen IS NOT NULL
                    """,
                    (line["qty"], line["bl_lot_id"]),
                )
    db.set_setting("website_owl_started", "1")


def _bricklink_stock() -> dict:
    """Pieces for sale per lot. Lots in the stockroom count as not for sale."""
    creds = bricklink.creds_from_settings(db.get_setting)
    lots = {}
    for raw in bricklink.list_inventories(creds):
        row = bricklink.snapshot_item(raw)
        if row["bl_inventory_id"]:
            lots[row["bl_inventory_id"]] = (row["quantity"], bool(row["is_stock_room"]))
    if not lots:
        raise ValueError("BrickLink returned no inventory, so sold parts were not checked.")
    return lots


def find_sold(confirmed: bool = False) -> dict:
    """Mark flagged parts that have none left. Does not change the website."""
    warning = ""
    try:
        # Read before the stock, so a sale already taken off BrickLink is not counted twice.
        _count_owl_orders()
    except ValueError as exc:
        warning = str(exc)
    stock = _bricklink_stock()
    now = _now()
    with db.get_conn() as conn:
        rows = [
            dict(row)
            for row in conn.execute("SELECT * FROM website_parts WHERE shown = 1 AND gone_on = ''")
        ]
        gone = {}
        for row in rows:
            bl_id = row["bl_inventory_id"]
            live, in_stockroom = stock.get(bl_id, (0, False))
            before = row["stock_seen"]
            dropped = max(0, before - live) if before is not None else 0
            pending = max(0, row["owl_pending"] - dropped)
            conn.execute(
                "UPDATE website_parts SET stock_seen = ?, owl_pending = ? WHERE bl_inventory_id = ?",
                (live, pending, bl_id),
            )
            if in_stockroom:
                gone[bl_id] = "Moved to the stockroom"
            elif bl_id not in stock:
                gone[bl_id] = "No longer in the BrickLink store"
            elif live <= 0:
                gone[bl_id] = "Sold out on BrickLink"
            elif live - pending <= 0:
                gone[bl_id] = "Sold on BrickOwl"
        hold = not confirmed and len(gone) >= HOLD_COUNT and len(gone) * 2 > len(rows)
        if not hold:
            conn.executemany(
                "UPDATE website_parts SET gone_on = ?, gone_reason = ? WHERE bl_inventory_id = ?",
                [(now, reason, bl_id) for bl_id, reason in gone.items()],
            )
    db.set_setting("website_held", json.dumps(sorted(gone) if hold else []))
    db.set_setting("website_checked_at", now)
    return {"gone": 0 if hold else len(gone), "held": len(gone) if hold else 0, "warning": warning}


def check_sales(confirmed: bool = False) -> str:
    """Find sold parts and take them off the website."""
    found = find_sold(confirmed)
    removed = remove_gone()
    if found["held"]:
        message = f"{found['held']} parts look sold at the same time. Confirm below before they come off."
    elif removed:
        message = f"Took {removed} sold part{'' if removed == 1 else 's'} off the website."
    else:
        message = "Checked sales. No part had to come off the website."
    if found["warning"]:
        message += f" BrickOwl could not be checked: {found['warning']}"
    return message


# Background work


def _run(label: str, work, quiet: bool) -> None:
    """Run one job. The caller holds the job lock."""
    global _running
    _running = label
    try:
        message, ok = work(), True
    except ValueError as exc:
        message, ok = str(exc), False
    except Exception as exc:
        print(f"website job failed: {exc!r}", flush=True)
        message, ok = f"Something went wrong: {exc}", False
    finally:
        _running = ""
        _job_lock.release()
    if quiet:
        db.set_setting("website_check_error", "" if ok else message)
    if not quiet or (ok and message.startswith("Took")):
        db.set_setting("website_result", json.dumps({"ok": ok, "message": message, "at": _now()}))


def start(label: str, work) -> bool:
    """Start a job in the background. False when one is already running."""
    if not _job_lock.acquire(blocking=False):
        return False
    threading.Thread(target=_run, args=(label, work, False), daemon=True).start()
    return True


def _watch() -> None:
    last = 0.0
    while True:
        # Wall-clock time, so a check that came due while the Mac slept runs on waking.
        if time.time() - last >= CHECK_MINUTES * 60:
            if is_ready() and db.has_bricklink_creds() and _job_lock.acquire(blocking=False):
                last = time.time()
                _run("Checking for sold parts…", check_sales, True)
        time.sleep(20)


def start_watching() -> None:
    threading.Thread(target=_watch, daemon=True).start()
