import sys, os, re
from flask import Flask, request, jsonify, Response
from views.autotrade import autotrade_blueprint
from views.manage_assets import manage_assets_blueprint
from views.configuration import config_blueprint
from views.about import about_blueprint
from views.configuration import load_config
from views.autotrade import get_funding_wallet_balance
from views.defi import defi_blueprint
from utils import wallet_blueprint, RESOURCE_PATH, DATA_PATH
import webbrowser
import asyncio
import time
import threading
import requests
import socket
from services.pricing import PriceUpdater
from services.storage import JsonStore
from services.constants import APP_VERSION
import services.updater  
from services.updater import start_update_checker
from services.buy_card import bp as purchase_card_bp


template_folder = os.path.join(RESOURCE_PATH, 'templates')
static_folder   = os.path.join(RESOURCE_PATH, 'static')

app = Flask(
    __name__,
    template_folder=template_folder,
    static_folder=static_folder
)
app.debug = True

app.config["VERSION"] = APP_VERSION

# Register Blueprints
app.register_blueprint(autotrade_blueprint, url_prefix='/autotrade')
app.register_blueprint(manage_assets_blueprint, url_prefix='/manage_assets')
app.register_blueprint(config_blueprint, url_prefix='/configuration')
app.register_blueprint(about_blueprint, url_prefix='/')
app.register_blueprint(wallet_blueprint, url_prefix='/wallet')
app.register_blueprint(purchase_card_bp)
app.register_blueprint(defi_blueprint, url_prefix='/defi')


@app.context_processor
def inject_version():
    return {"VERSION": app.config["VERSION"]}

# Function to Get Local IP Address
def get_local_ip():
    """Returns the local IP address of the machine."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip_address = s.getsockname()[0]
        s.close()
        return ip_address
    except Exception:
        return "Unknown"
        
# Auto-open browser to the UI after server starts
def open_browser():
    # Delay to ensure the server is running
    time.sleep(1)
    # Open the Auto-Trade UI by default; change path as needed
    url = f"http://127.0.0.1:5000/autotrade"
    webbrowser.open_new_tab(url)

# Inject Local IP Address into Templates
@app.context_processor
def inject_local_ip():
    return {"local_ip": get_local_ip()}
    
    
@app.context_processor
def inject_funding_wallet_data():
    from views.autotrade import get_funding_wallet_balance, CARD_ASSET_ID

    config = load_config()
    # ← get the nested dict under "Funding"
    funding = config.get('funding_wallet', {}).get('Funding', {})
    funding_wallet_address = funding.get('address', 'No wallet set')

    # Fetch CARD balance
    card_balance = get_funding_wallet_balance(CARD_ASSET_ID)
    formatted_card_balance = f"{card_balance:.3f}"

    return {
        "funding_wallet_address": funding_wallet_address,
        "funding_wallet_card_balance": card_balance
    }

@app.route('/vestige_chart_proxy/<int:asset_id>')
def vestige_chart_proxy(asset_id):
    """
    1. Fetch Vestige’s /widget/<asset_id>/chart with cookieConsent=true (so no banner).
    2. Remove any <script>…navigator.serviceWorker.register('/sw.js')…</script> so
       the browser never tries to get /sw.js from our server.
    3. Rewrite every root-relative URL (/_next/…, /sw.js, /favicon.ico, etc.) to
       point at https://vestige.fi/… so that the iframe can load Vestige’s JS/CSS/images
       directly from Vestige’s servers (no 404s).
    4. Return the modified HTML to the browser.
    """
    # 1) Fetch the raw chart‐page HTML, telling Vestige we've already consented:
    vestige_url = f"https://vestige.fi/widget/{asset_id}/chart"
    r = requests.get(vestige_url, cookies={"cookieConsent": "true"})

    if r.status_code != 200:
        # If Vestige returned an error (e.g. bad asset_id), just forward it.
        return Response(r.content, status=r.status_code,
                        content_type=r.headers.get("Content-Type", "text/html"))

    html = r.text

    # 2) Delete any <script> block that tries to register a service worker:
    html = re.sub(
        r'<script\b[^>]*>.*?navigator\.serviceWorker\.register.*?</script>',
        '',
        html,
        flags=re.DOTALL | re.IGNORECASE
    )

    # 3a) Rewrite all src="/_next/… or href="/_next/… to https://vestige.fi/_next/…
    html = re.sub(
        r'(["\'])/_next/',
        r'\1https://vestige.fi/_next/',
        html
    )

    # 3b) Rewrite any src="/sw.js" or href="/sw.js" to https://vestige.fi/sw.js
    html = re.sub(
        r'(["\'])/sw\.js(["\'])',
        r'\1https://vestige.fi/sw.js\2',
        html
    )

    # 3c) Rewrite *all other* root-relative src="/something" or href="/something"
    #      (that do not start with _next/) to https://vestige.fi/something
    def replace_root_relative(match):
        quote = match.group(1)
        path  = match.group(2)
        return f'{quote}https://vestige.fi/{path}{quote}'

    html = re.sub(
        # Matches src="/foo" or href="/foo" where "foo" doesn’t start with "_next/"
        r'(["\'])/((?!_next/)[^"\']+)\1',
        replace_root_relative,
        html
    )

    # 4) Return the rewritten HTML
    return Response(html, content_type=r.headers.get("Content-Type", "text/html"))


if __name__ == '__main__':
    start_update_checker()
    # Launch the Flask development server (no automatic webbrowser.open any more)
    app.run(host="0.0.0.0", debug=False, use_reloader=False)


  

