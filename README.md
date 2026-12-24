# Lotledger

Local store tool for Ganorabricks. Record what a used LEGO lot cost, import BrickLink and BrickOwl orders, and match those sales back to the lot. Inventory keeps an approved copy of the BrickLink store, including drawer remarks. Minifig Forge reads that copy against the BrickStore catalog on this Mac (`~/Library/Caches/BrickStore/database-v12`).

BrickLink and BrickOwl item prices, including prices on a purchased lot, are kept to three decimal places.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5050

SQLite data lives in `data/lotledger.db`.

## Windows app

`Ganorabricks.exe` is a single file that opens in its own window. It needs Windows 10 or 11 with the Microsoft Edge WebView2 runtime, which is normally already installed.

**Download a build.** On GitHub, open **Actions → Windows app**, pick the latest green run, and download **Ganorabricks-windows** (GitHub sign-in required). Unzip it and run `Ganorabricks.exe`. Builds are not code signed, so SmartScreen may ask you to choose **More info → Run anyway**.

**Or build it on a Windows PC** with 64-bit Python 3.12 from python.org:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows_app.ps1
```

The result is `dist\Ganorabricks.exe`.

The app starts with an empty database at `%LOCALAPPDATA%\Ganorabricks\lotledger.db`. To bring existing data, close the app and copy your `lotledger.db` over that file. The database holds your API keys, so it is never put inside the `.exe`; do not share it or commit it. Errors are written to `app.log` in the same folder.

Minifig Forge looks for the BrickStore catalog (`database-v12`) under `%LOCALAPPDATA%\BrickStore`. If yours is elsewhere, set the `BRICKSTORE_DATABASE` environment variable to its full path.

## Mac app

Build a double-clickable app on this Mac:

```bash
./scripts/build_mac_app.sh
open dist/Ganorabricks.app
```

The app opens its own window and does not use port 5050, so it can run beside `python app.py`.

Its database is `~/Library/Application Support/Ganorabricks/lotledger.db`. The first launch copies the current `data/lotledger.db` there. After that the two files are separate.
