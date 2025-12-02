// ───── load current trading status ─────
function loadTradingStatus() {
  fetch('/autotrade/get_trading_status')
    .then(response => response.json())
    .then(data => {
      console.log("Trading status loaded:", data);
      for (const [wallet, status] of Object.entries(data)) {
        const toggleElement = document.getElementById(`toggle-${wallet}`);
        if (toggleElement) {
          toggleElement.checked = status;
        }
      }
    });
}

async function getAssetDecimals(assetId) {
  try {
    const response = await fetch(`/autotrade/get_asset_decimals/${assetId}`);
    const data = await response.json();
    return data.decimals !== undefined ? data.decimals : 0;
  } catch (error) {
    console.error("Error fetching asset decimals:", error);
    return 0;
  }
}

// ───── 1) fetch & render wallet balances/values ─────
async function updateWalletBalances() {
  try {
    console.log("Refreshing wallet balances…");
    const resp = await fetch('/autotrade/get_wallet_balances');
    const data = await resp.json();

    for (const [wallet, info] of Object.entries(data)) {
      const balEl = document.getElementById(`balance-${wallet}`);
      const valEl = document.getElementById(`total-value-${wallet}`);

      if (balEl) {
        let txt = `USDC: ${info.usdc.toFixed(6)}`;
        if (info.active_asset in info.assets_held) {
          const b = info.assets_held[info.active_asset].balance;
          txt += ` | ${info.active_asset}: ${b.toFixed(6)}`;
        }
        balEl.textContent = txt;
      }

      if (valEl) {
        valEl.textContent = `Total Value: ${info.total_value.toFixed(2)} USDC`;
      }
    }
  } catch (e) {
    console.error("Error refreshing balances:", e);
  }
}

// ───── 2) on load + every 15 minutes ─────
document.addEventListener('DOMContentLoaded', () => {
  updateWalletBalances();
  setInterval(updateWalletBalances, 15 * 60 * 1000); // every 15 minutes
});

// ───── 3) refresh when a new trade arrives ─────
let lastTradeCount = 0;
async function loadTransactionHistory() {
  const resp = await fetch('/autotrade/get_trade_history');
  const txs = await resp.json();
  if (txs.length !== lastTradeCount) {
    lastTradeCount = txs.length;
    updateWalletBalances();
  }
}
// ensure there is a periodic call (if not already elsewhere):
setInterval(loadTransactionHistory, 10000);

// ───── toggle trading switch handling ─────
document.addEventListener('DOMContentLoaded', function () {
  console.log("DOM fully loaded, initializing price updates…");
  loadTradingStatus();

  document.getElementById('walletSelect').addEventListener('change', function() {
    const selectedWallet = this.value;
    if (selectedWallet) {
      fetch(`/autotrade/get_wallet_config?wallet=${selectedWallet}`)
        .then(response => response.json())
        .then(data => {
          if (data.asset) {
            document.getElementById('assetSelect').value = data.asset;
            document.getElementById('buyPrice').value = data.buy_price;
            document.getElementById('sellPrice').value = data.sell_price;
            const parsedSlippage = Number.parseFloat(data.slippage_pct);
            document.getElementById('slippagePct').value = Number.isFinite(parsedSlippage)
              ? parsedSlippage.toFixed(2)
              : '0.10';
            document.getElementById('removeConfigBtn').style.display = 'block';
          } else {
            document.getElementById('assetSelect').value = "";
            document.getElementById('buyPrice').value = "";
            document.getElementById('sellPrice').value = "";
            document.getElementById('slippagePct').value = '0.10';
            document.getElementById('removeConfigBtn').style.display = 'none';
          }
        });
    }
  });

  document.getElementById('autoTradeForm').addEventListener('submit', function(event) {
    if (event.submitter && event.submitter.id === 'removeConfigBtn') {
      return; // let removeConfigBtn handler handle it
    }
    event.preventDefault();

    const wallet = document.getElementById('walletSelect').value;
    const asset = document.getElementById('assetSelect').value;
    const buyPrice = document.getElementById('buyPrice').value;
    const sellPrice = document.getElementById('sellPrice').value;
    const tradeMode = document.getElementById('tradeMode').checked ? "accumulation" : "profit";
    const slippageInput = document.getElementById('slippagePct');
    const slippagePct = slippageInput.value.trim();

    const parsedSlippage = Number.parseFloat(slippagePct);
    if (!Number.isFinite(parsedSlippage) || parsedSlippage <= 0 || parsedSlippage > 10) {
      alert("Enter a slippage value between 0.01 and 10.00");
      slippageInput.focus();
      return;
    }

    if (!wallet || !asset || buyPrice === "" || sellPrice === "") {
      alert("Please fill all fields before saving.");
      return;
    }

    const formData = {
      wallet: wallet,
      asset: asset,
      buy_price: buyPrice,
      sell_price: sellPrice,
      trade_mode: tradeMode,
      slippage_pct: slippagePct
    };

    fetch('/autotrade/save_autotrade_config', {
      method: 'POST',
      body: JSON.stringify(formData),
      headers: { 'Content-Type': 'application/json' }
    }).then(async response => {
      const result = await response.json();
      if (!response.ok) {
        // If ALGO-too-low error, show the modal
        if (result.error && result.error.includes("Insufficient ALGO balance")) {
          document.getElementById("insufficientAlgoModal").classList.add("is-active");
        } else {
          alert(result.error || "Error saving configuration");
        }
      } else {
        alert(result.message);
        location.reload();
      }
    });
  });

  document.getElementById('removeConfigBtn').addEventListener('click', function(event) {
    event.preventDefault();
    const selectedWallet = document.getElementById('walletSelect').value;
    if (selectedWallet) {
      if (confirm(`Are you sure you want to remove the trading configuration for ${selectedWallet}?`)) {
        fetch('/autotrade/remove_autotrade_config', {
          method: 'POST',
          body: JSON.stringify({ wallet: selectedWallet }),
          headers: { 'Content-Type': 'application/json' }
        })
        .then(response => response.json())
        .then(result => {
          alert(result.message);
          document.getElementById('assetSelect').value = "";
          document.getElementById('buyPrice').value = "";
          document.getElementById('sellPrice').value = "";
          document.getElementById('removeConfigBtn').style.display = 'none';
          location.reload();
        });
      }
    }
  });

  document.querySelectorAll('input[type="checkbox"]').forEach(toggle => {
    toggle.addEventListener('change', function () {
      const wallet = this.dataset.wallet;
      const active = this.checked;

      fetch('/autotrade/toggle_trading', {
        method: 'POST',
        body: JSON.stringify({ wallet, active }),
        headers: { 'Content-Type': 'application/json' }
      })
      .then(response => response.json())
      .then(result => {
        if (result.error) {
          alert(result.error);
          this.checked = !active; // revert toggle
        } else {
          console.log(result.message);
        }
      })
      .catch(error => {
        console.error("Error toggling trading:", error);
        alert("An error occurred while toggling trading.");
        this.checked = !active;
      });
    });
  });

  function updateAssetPrices() {
    console.log("Fetching asset prices…");
    fetch('/autotrade/get_asset_prices')
      .then(response => {
        if (!response.ok) throw new Error('Network response was not ok');
        return response.json();
      })
      .then(data => {
        console.log("Fetched Prices:", data);
        for (const [asset, price] of Object.entries(data)) {
          const assetId = `quote-${asset.toLowerCase()}`;
          const priceElement = document.getElementById(assetId);
          if (!priceElement) {
            console.warn(`Element with ID ${assetId} not found.`);
            continue;
          }

          const numericPrice = Number(price);
          if (!Number.isFinite(numericPrice)) {
            console.warn(`Skipping price update for ${assetId}; value is not numeric:`, price);
            continue;
          }
          priceElement.innerText = `${numericPrice.toFixed(6)} USDC`;
          console.log(`Updated ${assetId} to ${numericPrice.toFixed(6)} USDC`);
        }
      })
      .catch(error => console.error("Error fetching prices:", error));
  }

  updateAssetPrices();             // initial call
  setInterval(updateAssetPrices, 30000); // every 30 seconds
});

// ───── load and render full transaction history ─────
async function loadTransactionHistory() {
  const container = document.getElementById('transactionHistory');
  if (!container) return;

  // remember scroll state
  const wasAtBottom =
    container.scrollHeight - container.scrollTop <= container.clientHeight + 5;
  const prevScrollTop    = container.scrollTop;
  const prevScrollHeight = container.scrollHeight;

  let history = [];
  try {
    const resp = await fetch('/autotrade/get_trade_history');
    history = await resp.json();
  } catch (err) {
    console.error("Error loading transactions:", err);
    container.innerHTML = "<p>Error loading transactions.</p>";
    return;
  }

  container.innerHTML = '';
  if (history.length === 0) {
    container.innerHTML = "<p>No transactions yet.</p>";
  } else {
    history.forEach(tx => {
      const p = document.createElement('p');
      p.className = 'transaction-item';
      // show timestamp + description
      const ts = new Date(tx.timestamp).toLocaleString(undefined, {
        year: 'numeric', month: 'short', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit',
        hour12: true, timeZoneName: 'short'
      });
      p.innerHTML = `<strong>${ts}</strong><br>${tx.description}`;
      // clicking opens the modal
      p.onclick = () => openTransactionModal(tx.tx_id);
      container.appendChild(p);
    });
  }

  // restore scroll (jump only if was already at bottom)
  if (wasAtBottom) {
    container.scrollTop = container.scrollHeight;
  } else {
    container.scrollTop = prevScrollTop + (container.scrollHeight - prevScrollHeight);
  }
}
setInterval(loadTransactionHistory, 10000);
document.addEventListener('DOMContentLoaded', loadTransactionHistory);

function openTransactionModal(txId) {
  document.getElementById("transactionDetails").innerText = txId;
  document.getElementById("explorerLink").href =
    `https://explorer.perawallet.app/tx/${txId}/`;
  document.getElementById("transactionModal").classList.add("is-active");
}

function closeTransactionModal() {
  document.getElementById("transactionModal").classList.remove("is-active");
}

// ───── “View in Vestige” button handler ─────
document.querySelectorAll('.view-vestige').forEach(btn => {
  btn.addEventListener('click', function(event) {
    event.preventDefault();
    const assetId = this.getAttribute('data-asset-id');
    if (!assetId) return;

    // Build Vestige URL (append ?noCookie=true)
    let vestigeUrl = `https://vestige.fi/asset/${assetId}`;
    vestigeUrl += vestigeUrl.includes('?') ? '&noCookie=true' : '?noCookie=true';

    const frame = document.getElementById('vestigeFrame');
    if (frame) {
      frame.src = vestigeUrl;
    }
    document.getElementById('vestigeModal').classList.add('is-active');
  });
});

// ───── clicking ticker/icon to load chart + update calculators ─────
document.addEventListener("DOMContentLoaded", function () {
  const chartLinks = document.querySelectorAll(".chart-link");
  chartLinks.forEach(link => {
    link.addEventListener("click", function(event) {
      event.preventDefault();
      const assetId = this.getAttribute("data-asset-id");
      const chartId = this.getAttribute("data-chart-id");

      // Build Vestige widget URL with noCookie=true
      let chartUrl;
      if (chartId) {
        chartUrl = `https://vestige.fi/widget/${chartId}`;
      } else {
        chartUrl = `https://vestige.fi/widget/${assetId}/chart`;
      }
      chartUrl += chartUrl.includes('?') ? '&noCookie=true' : '?noCookie=true';

      const chartIframe = document.getElementById("assetChart");
      if (chartIframe) {
        chartIframe.src = chartUrl;
      }

      // Also update the calculators
      const assetKey = this.getAttribute('data-asset-key');
      if (assetKey) selectAsset(assetKey);
    });
  });
});

// ───── dropdown “New Bot” & “Edit Bot” boilerplate (no changes needed) ─────
function buildCalcHtml(selectedAsset=null) {
  const options = SUPPORTED_ASSETS.map(a =>
    `<option value="${a.id}" ${a.id==selectedAsset?'selected':''}>
       ${a.name} (${a.quote.toFixed(6)} USDC)
     </option>`
  ).join('');
  return `
    <h2>💡 Price Calculator</h2>
    <form id="calcForm">
      <label>Asset
        <select name="asset">${options}</select>
      </label>
      <label>Buy % Below
        <input name="buyPct" value="1" />
      </label>
      <label>Sell % Above
        <input name="sellPct" value="1" />
      </label>
      <label>What-If Slider: <span id="whatIfVal">0</span>%</label>
      <input type="range" name="whatIf" id="whatIf" min="-10" max="+10" value="0" />
      <button type="submit">Calculate</button>
    </form>
  `;
}

function bindCalcForm() {
  const form = document.getElementById('calcForm');
  form.whatIf.addEventListener('input', e => {
    document.getElementById('whatIfVal').textContent = e.target.value;
  });
  form.addEventListener('submit', e => {
    e.preventDefault();
    const { asset, buyPct, sellPct, whatIf } = Object.fromEntries(new FormData(form));
    // Insert your computation/display logic here
  });
}

function bindBotForm(wallet=null) {
  const form = document.getElementById('botForm');
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const data = new FormData(form);
    const url  = wallet ? `/autotrade/update/${wallet}` : `/autotrade/create`;
    await fetch(url, {
      method: 'POST',
      body: JSON.stringify(Object.fromEntries(data)),
      headers: { 'Content-Type': 'application/json' }
    });
    closeModal();
    window.location.reload();
  });
}

document.getElementById('btnNewBot')?.addEventListener('click', () => {
  const formHtml = `
    <h2>➕ Create New Bot</h2>
    <form id="botForm">
      <!-- your form fields for wallet, asset, buy, sell -->
      <button type="submit">Save</button>
    </form>
  `;
  openModal(formHtml);
  bindBotForm();
});

document.querySelectorAll('.btn-edit-bot').forEach(btn => {
  btn.addEventListener('click', e => {
    const card     = e.currentTarget.closest('.bot-card');
    const wallet   = card.dataset.wallet;
    const settings = AUTO_TRADE_SETTINGS[wallet];

    const formHtml = `
      <h2>✏️ Edit Bot: ${wallet}</h2>
      <form id="botForm">
        <label>Buy % Below
          <input name="buy"  value="${settings.buy}" />
        </label>
        <label>Sell % Above
          <input name="sell" value="${settings.sell}" />
        </label>
        <button type="submit">Update</button>
      </form>
    `;
    openModal(formHtml);
    bindBotForm(wallet);
  });
});

// ───── price/calculator helpers ─────
function formatVolume(val) {
  return Number(val).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

function formatChange(val) {
  const rounded = val.toFixed(2);
  const color = val >= 0 ? "green" : "red";
  return `<span style="color:${color}">${rounded}%</span>`;
}

function updateCalculator() {
  const buyPct  = parseFloat(document.getElementById("buyPercent").value) || 0;
  const sellPct = parseFloat(document.getElementById("sellPercent").value) || 0;
  const buyPrice  = currentPrice * (1 - buyPct  / 100);
  const sellPrice = currentPrice * (1 + sellPct / 100);

  const calcOut = document.getElementById("calcOutput");
  calcOut.innerHTML = `
    Current Price: $${currentPrice.toFixed(6)} <br>
    Buy Price:    $${buyPrice.toFixed(6)} ( ${buyPct}% below )<br>
    Sell Price:   $${sellPrice.toFixed(6)} ( ${sellPct}% above )
  `;
}

function updateSlider() {
  const pctChange = parseInt(document.getElementById("changeSlider").value, 10) || 0;
  document.getElementById("sliderLabel").textContent = ` ${pctChange}%`;

  const hypothetical = currentPrice * (1 + pctChange / 100);
  document.getElementById("sliderOutput").innerHTML = `
    Current Price: $${currentPrice.toFixed(6)}<br>
    If price changes by ${pctChange}%, it becomes: $${hypothetical.toFixed(6)}
  `;
}

// ───── binding asset selection to calculators ─────
let currentPrice = 0;
function selectAsset(assetKey) {
  const quoteEl = document.getElementById(`quote-${assetKey.toLowerCase()}`);
  if (!quoteEl) return;

  const price = parseFloat(quoteEl.textContent.replace(/\s*USDC$/, ''));
  if (isNaN(price)) return;

  currentPrice = price;
  document.getElementById('chartHeader').textContent = `${assetKey} $${price.toFixed(6)}`;
  document.getElementById('chartStats').textContent = '';

  updateCalculator();
  updateSlider();
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.asset-selector').forEach(el => {
    el.addEventListener('click', e => {
      e.preventDefault();
      selectAsset(el.getAttribute('data-asset-key'));
    });
  });
  const first = Object.keys(SUPPORTED_ASSETS)[0];
  if (first) selectAsset(first);
});

// ───── modal close helper ─────
document.querySelectorAll('[data-close]').forEach(btn => {
  btn.addEventListener('click', () => {
    const id = btn.getAttribute('data-close');
    document.getElementById(id).classList.remove('is-active');
  });
});

// ───── link inputs to calculators ─────
document.getElementById("buyPercent").addEventListener("input", updateCalculator);
document.getElementById("sellPercent").addEventListener("input", updateCalculator);
document.getElementById("changeSlider").addEventListener("input", updateSlider);
