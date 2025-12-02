# views/about.py
import os
import sys
import threading
import requests
import time
import subprocess
from flask import Blueprint, render_template, jsonify, current_app
from services.updater import update_store

about_blueprint = Blueprint('about', __name__)

@about_blueprint.route('/')
def about():
    return render_template('about.html', title='About')

@about_blueprint.route("/api/update_available")
def update_available():
    data = update_store.read()
    # if no update yet, just return the current version
    return jsonify(data or {
        "version": current_app.config["VERSION"],
        "download_url": "",
        "notes": []
    })
    



@about_blueprint.route('/api/perform_update', methods=['POST'])
def perform_update_route():
    """
    When called, spawn a background thread that:
      1) Downloads the new .exe from update_store.read()["download_url"].
      2) Writes a small .bat updater that waits for this process to exit,
         then replaces the old exe with the new one, and relaunches.
      3) Exits the current Python process so update can proceed.
    """
    thread = threading.Thread(target=_perform_update, daemon=True)
    thread.start()
    return jsonify({"status": "updating"}), 202


def _perform_update():
    data = update_store.read() or {}
    download_url = data.get("download_url", "")
    if not download_url:
        print("[Updater] No download_url found—aborting update.")
        return

    # 1) Determine paths
    old_exe_path = os.path.abspath(sys.executable)
    folder        = os.path.dirname(old_exe_path)
    base_name     = os.path.basename(old_exe_path)
    name_no_ext, ext = os.path.splitext(base_name)

    new_exe_name = f"{name_no_ext}_new{ext}"       # e.g. "EMD_Trader_v2_new.exe"
    new_exe_path = os.path.join(folder, new_exe_name)

    try:
        # 2) Download the new EXE with headers to avoid 406
        headers = {
            "Accept": "*/*",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) " +
                          "AppleWebKit/537.36 (KHTML, like Gecko) " +
                          "Chrome/114.0.0.0 Safari/537.36"
        }
        print(f"[Updater] Downloading update from: {download_url}")
        resp = requests.get(download_url, headers=headers, stream=True, timeout=30)
        print(f"[Updater] HTTP status: {resp.status_code}, Content-Type: {resp.headers.get('Content-Type')}")
        resp.raise_for_status()

        total_bytes = 0
        with open(new_exe_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    total_bytes += len(chunk)
        print(f"[Updater] Wrote {total_bytes} bytes to {new_exe_path}")

    except Exception as e:
        print(f"[Updater] Error downloading update: {e}")
        return

    # 3) Write the batch script to wait for the old EXE, replace, and restart
    updater_bat_name = f"update_and_restart_{name_no_ext}.bat"
    updater_bat_path = os.path.join(folder, updater_bat_name)

    bat_contents = f"""@echo off
    REM ── Change to the directory where this .bat lives ──
    cd /d "%~dp0"

    echo Waiting for the application to exit...
    :loop
    tasklist /FI "IMAGENAME eq {base_name}" | find /I "{base_name}"
    if not errorlevel 1 (
        timeout /T 1 /NOBREAK >nul
        goto loop
    )

    echo Overwriting old exe with new version...
    move /Y "{new_exe_path}" "{old_exe_path}"

    echo Restarting application…
    start "" /D "{folder}" "{old_exe_path}"

    echo Cleaning up updater script…
    del "%~f0"
    """


    try:
        with open(updater_bat_path, "w", encoding="utf-8") as bat:
            bat.write(bat_contents)
        print(f"[Updater] Wrote batch file to {updater_bat_path}")
    except Exception as e:
        print(f"[Updater] Error writing batch file: {e}")
        return

    # 4) Launch the batch file in a separate process, then exit Python immediately
    try:
        print(f"[Updater] Launching updater batch: {updater_bat_path}")
        # Set cwd=folder so that "start" runs in the correct directory
        subprocess.Popen(f'"{updater_bat_path}"', shell=True, cwd=folder)
    except Exception as e:
        print(f"[Updater] Failed to launch batch file: {e}")
    finally:
        # ── Remove the local update_available.json so that on next launch
        #    the app will fetch from GitHub again, instead of re-using the old file.
        try:
            # We assume update_available.json lives in the current working directory.
            # If you store it elsewhere, adjust the path accordingly.
            local_file = os.path.join(os.getcwd(), "update_available.json")
            if os.path.exists(local_file):
                os.remove(local_file)
                print(f"[Updater] Deleted local {local_file}")
        except Exception as e:
            print(f"[Updater] Could not delete update_available.json: {e}")

        # Finally, exit so the batch script can replace & restart
        os._exit(0)

