"""Website publishing against a throwaway repository. No network."""

import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import app as lotledger
import brickowl
import bricklink
import database as db
import website
import website_photos
import website_repo

# Stands in for scripts/build_highlights.py in the website repository.
BUILDER = '''
import json
from pathlib import Path
PUBLISH_VERSION = 1
DOCS = Path(__file__).resolve().parents[1] / "docs"
def publish(lots, publisher):
    (DOCS / "highlights.json").write_text(json.dumps(
        {"managed_by": "lotledger", "publisher": publisher, "items": lots}))
    used = {Path(p).name for lot in lots for p in lot["photos"]}
    for path in (DOCS / "assets/parts/highlights").iterdir():
        if path.name not in used:
            path.unlink()
'''


def photo(color="red", size=(2400, 1200), gps=True, orientation=None) -> bytes:
    image = Image.new("RGB", size, color)
    exif = Image.Exif()
    if gps:
        exif.get_ifd(0x8825)[2] = (40.0, 1.0, 2.0)
    if orientation:
        exif[274] = orientation
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    return out.getvalue()


def git(*args, cwd):
    return subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


def lot(bl_id, quantity=1, stockroom=False):
    return {
        "inventory_id": int(bl_id), "quantity": quantity, "is_stock_room": stockroom,
        "item": {"no": "3001", "name": f"Brick {bl_id}", "type": "PART"},
        "color_name": "Red", "new_or_used": "U", "unit_price": "12.50", "remarks": "Closet 4",
    }


class WebsiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.use_copy("one")
        self.remote = self.root / "site.git"
        work = self.work = self.root / "work"
        (work / "scripts").mkdir(parents=True)
        (work / "docs/highlights").mkdir(parents=True)
        (work / "docs/assets/parts/highlights").mkdir(parents=True)
        (work / "scripts/build_highlights.py").write_text(BUILDER)
        (work / "docs/part-highlights.html").write_text("list")
        (work / "docs/highlights/x.html").write_text("x")
        (work / "docs/assets/parts/highlights/11_1.jpeg").write_bytes(photo())
        (work / "docs/highlights.json").write_text(json.dumps({"items": [
            {"id": "11", "title": "Red Brick 11", "qty": 1, "photos": ["assets/parts/highlights/11_1.jpeg"]},
            {"id": "12", "title": "No photos", "qty": 1, "photos": []},
        ]}))
        git("init", "-q", "-b", "main", cwd=work)
        git("add", "-A", cwd=work)
        git("commit", "-qm", "start", cwd=work)
        git("clone", "-q", "--bare", str(work), str(self.remote), cwd=self.root)
        git("remote", "add", "origin", str(self.remote), cwd=work)
        self.stock = [lot("11"), lot("12"), lot("13", 5), lot("99")]
        self.owl_orders, self.owl_items = [], {}
        for target, name, value in (
            (bricklink, "list_inventories", lambda creds: self.stock),
            (brickowl, "list_store_orders", lambda key, limit: self.owl_orders),
            (brickowl, "fetch_order_items", lambda key, number: self.owl_items[number]),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.client = lotledger.app.test_client()
        self.setup_copy()

    def use_copy(self, name):
        patch = mock.patch.object(db, "DB_PATH", self.root / name / "lotledger.db")
        patch.start()
        self.addCleanup(patch.stop)

    def setup_copy(self):
        db.init_db()
        db.set_setting("website_repo_url", str(self.remote))
        db.set_setting("brickowl_api_key", "k")
        for key in bricklink.CRED_KEYS:
            db.set_setting(key, "x")
        db.replace_store_inventory([bricklink.snapshot_item(raw) for raw in self.stock])

    def site(self):
        return json.loads(git("show", "main:docs/highlights.json", cwd=self.remote))

    def site_ids(self):
        return [item["id"] for item in self.site()["items"]]

    def site_files(self):
        return git("ls-tree", "-r", "--name-only", "main", "docs/assets", cwd=self.remote).split()

    def ready(self, *extra):
        website.bring_in()
        for bl_id in extra:
            website.add_photo(bl_id, photo())
        website.publish_selection()

    def test_photos_are_shrunk_turned_upright_and_stripped(self):
        web, extension = website_photos.web_copy(photo(orientation=6))
        image = Image.open(io.BytesIO(web))
        self.assertEqual((image.size, extension), ((800, 1600), ".jpg"))
        self.assertFalse(image.getexif())
        with self.assertRaises(ValueError):
            website_photos.web_copy(b"not a photo")

    def test_titles_are_plain_text_without_a_missing_color(self):
        raw = lot("50")
        raw["item"]["name"], raw["color_name"] = "Torso &#40;Web&#41;", "(Not Applicable)"
        self.assertEqual(website._record(bricklink.snapshot_item(raw))["title"], "Torso (Web)")

    def test_bring_in_and_update(self):
        website.bring_in()
        website.add_photo("13", photo("blue"))
        self.assertEqual(self.site_ids(), ["11", "12"])
        website.publish_selection()
        self.assertEqual(self.site_ids(), ["11", "13"])
        self.assertEqual(self.site_files(), [
            "docs/assets/parts/highlights/11_1.jpg", "docs/assets/parts/highlights/13_2.jpg"])
        text = json.dumps(self.site())
        self.assertNotIn("Closet", text)
        self.assertNotIn("12.5", text)
        self.assertEqual(website.overview()["pending"], 0)
        before = git("rev-parse", "main", cwd=self.remote)
        self.assertIn("already matches", website.publish_selection())
        self.assertEqual(git("rev-parse", "main", cwd=self.remote), before)

    def test_sold_part_comes_off_without_publishing_other_edits(self):
        self.ready("13")
        website.add_photo("99", photo())
        self.stock = [lot("13", 5), lot("99")]
        self.assertIn("Took 1 sold part off", website.check_sales())
        self.assertEqual(self.site_ids(), ["13"])
        site = website.overview()
        self.assertEqual([row["state"] for row in site["gone"]], ["Sold"])
        self.assertEqual(site["pending"], 1)
        self.assertTrue(website.photo_path(1).is_file())
        website.set_shown("11", True)
        self.assertEqual(website.get_part("11")["gone_on"], "")

    def test_partial_sale_stays_and_stockroom_comes_off(self):
        self.ready("13")
        self.stock = [lot("11", 1, True), lot("13", 2)]
        website.check_sales()
        self.assertEqual(self.site_ids(), ["13"])
        self.assertEqual(website.get_part("13")["record"]["qty"], 2)

    def test_brickowl_sale_counts_once(self):
        self.ready("13")
        self.owl_orders = [{"order_id": "7", "status": "Paid"}, {"order_id": "8", "status": "Cancelled"}]
        self.owl_items = {"7": [{"bl_lot_id": "13", "ordered_quantity": "3"}, {"bl_lot_id": "11", "ordered_quantity": "1"}]}
        website.check_sales()
        self.assertEqual(self.site_ids(), ["13"])
        self.assertEqual(website.get_part("11")["gone_reason"], "Sold on BrickOwl")
        self.assertEqual(website.get_part("13")["record"]["qty"], 2)
        self.stock = [lot("13", 2)]  # BrickLink catches up with the same sale.
        website.check_sales()
        self.assertEqual(website.get_part("13")["record"]["qty"], 2)
        self.assertEqual(self.site_ids(), ["13"])

    def test_many_missing_parts_wait_for_a_person(self):
        extra = [str(n) for n in range(20, 26)]
        self.stock += [lot(bl_id) for bl_id in extra]
        db.replace_store_inventory([bricklink.snapshot_item(raw) for raw in self.stock])
        self.ready(*extra)
        self.stock = [lot("99")]
        self.assertIn("7 parts look sold", website.check_sales())
        self.assertEqual(len(self.site_ids()), 7)
        self.assertEqual(len(website.overview()["held"]), 7)
        website.check_sales(confirmed=True)
        self.assertEqual(self.site_ids(), [])

    def test_empty_or_failed_bricklink_answer_removes_nothing(self):
        self.ready()
        self.stock = []
        with self.assertRaises(ValueError):
            website.check_sales()
        self.assertEqual(website.get_part("11")["gone_on"], "")
        self.assertEqual(self.site_ids(), ["11"])

    def test_failed_push_is_retried_at_the_next_check(self):
        self.ready()
        self.stock = [lot("99")]
        with mock.patch.object(website_repo.SiteRepo, "push", side_effect=ValueError("offline")):
            with self.assertRaises(ValueError):
                website.check_sales()
        self.assertEqual(self.site_ids(), ["11"])
        website.check_sales()
        self.assertEqual(self.site_ids(), [])

    def test_update_keeps_edits_pushed_from_elsewhere_during_it(self):
        website.bring_in()
        real, done = website_repo.SiteRepo.push, []

        def push(repo, message):
            if not done:
                done.append(1)
                (self.work / "docs/other.html").write_text("edited by hand")
                git("add", "-A", cwd=self.work)
                git("commit", "-qm", "edit", cwd=self.work)
                git("push", "-q", "origin", "main", cwd=self.work)
            return real(repo, message)

        with mock.patch.object(website_repo.SiteRepo, "push", push):
            website.publish_selection()
        self.assertEqual(self.site_ids(), ["11"])
        self.assertEqual(git("show", "main:docs/other.html", cwd=self.remote), "edited by hand")

    def test_second_copy_does_not_overwrite_the_first(self):
        self.ready("13")
        self.use_copy("two")
        self.setup_copy()
        website.bring_in()
        website.set_shown("13", False)
        with self.assertRaises(website.OtherPublisher):
            website.publish_selection()
        self.assertEqual(self.site_ids(), ["11", "13"])
        self.assertTrue(website.overview()["other_publisher"])
        website.publish_selection(take_over=True)
        self.assertEqual(self.site_ids(), ["11"])

    def test_old_website_builder_is_refused(self):
        (self.work / "scripts/build_highlights.py").write_text("X = 1\n")
        git("commit", "-qam", "old", cwd=self.work)
        git("push", "-q", "origin", "main", cwd=self.work)
        with self.assertRaisesRegex(ValueError, "matching page builder"):
            website.bring_in()

    def test_pages(self):
        for url in ("/website", "/inventory/11", "/inventory"):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post("/website/parts/13/shown", data={"shown": "1"})
        self.assertEqual(website.get_part("13")["shown"], 1)
        bad = self.client.post(
            "/website/parts/13/photos", data={"photos": (io.BytesIO(b"no"), "a.jpg")},
            headers={"X-Requested-With": "fetch"})
        self.assertEqual(bad.status_code, 400)
        for color in ("red", "blue"):
            good = self.client.post(
                "/website/parts/13/photos", data={"photos": (io.BytesIO(photo(color)), "a.jpg")},
                headers={"X-Requested-With": "fetch"})
            self.assertEqual(good.status_code, 200)
        first, second = [row["id"] for row in website.get_part("13")["photos"]]
        self.client.post(f"/website/photos/{second}/first")
        self.assertEqual([row["id"] for row in website.get_part("13")["photos"]], [second, first])
        self.assertEqual(self.client.get(f"/website/photos/{first}.jpg").status_code, 200)
        self.client.post(f"/website/photos/{first}/delete")
        self.assertEqual(self.client.get(f"/website/photos/{first}.jpg").status_code, 404)
        self.assertEqual(len(website.get_part("13")["photos"]), 1)
        self.assertEqual(self.client.get("/website").status_code, 200)
        db.replace_store_inventory([bricklink.snapshot_item(lot("99"))])
        self.assertEqual(self.client.get("/website/parts/13").status_code, 200)


if __name__ == "__main__":
    unittest.main()
