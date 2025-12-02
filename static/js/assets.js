// static/js/assets.js

// --- FETCH HELPERS ---
function fetchWalletAssets(address) {
  if (!address) return Promise.resolve({ algo: { total: 0, available: 0 }, assets: [] });
  return fetch(`/wallet/wallet-assets/${address}`)
    .then(res => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    });
}

function fetchFundingWalletAssets() {
  return fetch('/manage_assets/funding-wallet-assets')
    .then(res => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    });
}

// --- RENDERING FUNCTIONS ---

function renderFundingTable(data) {
  const totalElem = document.getElementById('funding-total-algo');
  const availableElem = document.getElementById('funding-available-algo');
  const tableBody = document.querySelector('#funding-assets-table tbody');
  if (totalElem) totalElem.textContent = data.algo.total.toFixed(6);
  if (availableElem) availableElem.textContent = data.algo.available.toFixed(6);
  if (tableBody) {
    tableBody.innerHTML = '';
    data.assets.forEach(asset => {
      const balance = (asset.amount / Math.pow(10, asset.decimals)).toFixed(asset.decimals);
      const row = document.createElement('tr');
      row.innerHTML = `<td>${asset.name} (${asset.id})</td><td>${balance}</td>`;
      tableBody.appendChild(row);
    });
  }
}

function renderTradingTable(data) {
  const tableBody = document.querySelector('#trading-assets-table tbody');
  const totalElem = document.getElementById('trading-total-algo');
  const availableElem = document.getElementById('trading-available-algo');
  if (tableBody) tableBody.innerHTML = '';
  if (totalElem) totalElem.textContent = data.algo.total.toFixed(6);
  if (availableElem) availableElem.textContent = data.algo.available.toFixed(6);
  data.assets.forEach(asset => {
    const balance = (asset.amount / (10 ** asset.decimals)).toFixed(asset.decimals);
    const row = document.createElement('tr');
    row.innerHTML = `<td>${asset.name} (${asset.id})</td><td>${balance}</td>`;
    tableBody.appendChild(row);
  });
}

function renderOptOutDropdown(data) {
  const dd = document.getElementById('opt-out-asset-dropdown');
  const btn = document.getElementById('opt-out-btn');
  if (!dd || !btn) return;

  // reset
  dd.innerHTML = '<option value="" disabled selected>— select an asset —</option>';
  btn.disabled = true;

  // find all zero-balance assets
  const zeros = data.assets.filter(a => a.amount === 0);
  zeros.forEach(a => {
    const opt = document.createElement('option');
    opt.value = a.id;
    opt.textContent = `${a.name} (${a.id})`;
    dd.appendChild(opt);
  });

  // enable if we have at least one
  if (zeros.length) btn.disabled = false;
}


function renderTransferDropdown(data) {
  const dd = document.getElementById('asset-dropdown');
  if (!dd) return;
  dd.innerHTML = '<option value="0">ALGO</option>';
  data.assets.forEach(a => {
    const opt = document.createElement('option');
    opt.value = a.id;
    opt.textContent = `${a.name} (${a.id})`;
    dd.appendChild(opt);
  });
}

function renderTransactionLog(entries) {
  const tableBody = document.getElementById('transaction-log-table-body');
  if (!tableBody) return;
  tableBody.innerHTML = '';
  entries.forEach(e => {
    const row = document.createElement('tr');
    row.innerHTML =
      `<td>${new Date(e.timestamp).toLocaleString()}</td>` +
      `<td>${e.type}</td>` +
      `<td>${e.sender} → ${e.receiver}</td>` +
      `<td>${e.asset}</td>` +
      `<td>${e.amount}</td>` +
      `<td><a href="https://explorer.perawallet.app/tx/${e.tx_id}" target="_blank">${e.tx_id.slice(0,8)}…</a></td>`;
    tableBody.appendChild(row);
  });
}

// --- DROPDOWN HELPERS ---
function populateDropdown(id, wallets) {
  const dd = document.getElementById(id);
  if (!dd) return;
  dd.innerHTML = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Select Wallet';
  placeholder.disabled = true;
  placeholder.selected = true;
  dd.appendChild(placeholder);
  wallets.forEach(w => {
    const opt = document.createElement('option');
    opt.value = w.address;
    opt.textContent = w.name || w.address;
    dd.appendChild(opt);
  });
}

// --- INITIAL SETUP ---
document.addEventListener('DOMContentLoaded', () => {
  fetch('/wallet/wallets')
    .then(r => r.json())
    .then(data => {
      const wallets = data.wallets || [];
      populateDropdown('trading-wallet-dropdown', wallets);
      populateDropdown('from-wallet-dropdown', wallets);
      populateDropdown('to-wallet-dropdown', wallets);
      if (wallets.length) {
        onWalletChange(wallets[0].address);
        onTransferWalletChange(wallets[0].address);
      }
	  // Wire up the 25%/50%/75%/MAX buttons
document.querySelectorAll('.percentage-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    const pct = parseFloat(btn.dataset.percentage);   // 0.25, 0.5, etc.
    const fromAddr = document.getElementById('from-wallet-dropdown').value;
    const assetId  = document.getElementById('asset-dropdown').value;

    // Re-fetch that wallet’s balances…
    fetchWalletAssets(fromAddr)
      .then(data => {
        // Figure out the “available” for this asset
        let bal = data.algo.available;              // ALGO case
        if (assetId !== '0') {
          const a = data.assets.find(x => String(x.id) === assetId);
          bal = a ? a.amount / (10 ** a.decimals) : 0;
        }
        // Compute the pct share and set the input
        const amount = bal * pct;
        document.getElementById('transfer-amount').value = amount;
      })
      .catch(console.error);
  });
});

    })
    .catch(console.error);

  fetchFundingWalletAssets().then(renderFundingTable).catch(console.error);
  loadTransactionLog();
  setInterval(loadTransactionLog, 10000);
});

// --- CHANGE HANDLERS ---
document.getElementById('trading-wallet-dropdown')?.addEventListener('change', e => onWalletChange(e.target.value));
document.getElementById('from-wallet-dropdown')?.addEventListener('change', e => onTransferWalletChange(e.target.value));
document.getElementById('asset-dropdown')?.addEventListener('change', () => updateTransferBalance(document.getElementById('from-wallet-dropdown').value));

// --- ON CHANGE FUNCTIONS ---
function onWalletChange(address) {
  if (!address) return;
  fetchWalletAssets(address)
    .then(data => {
      renderTradingTable(data);
      renderOptOutDropdown(data);
    })
    .catch(console.error);
}

function onTransferWalletChange(address) {
  if (!address) return;
  fetchWalletAssets(address)
    .then(data => {
      renderTransferDropdown(data);
      updateTransferBalance(address);
    })
    .catch(console.error);
}

function updateTransferBalance(address) {
  if (!address) return;
  fetchWalletAssets(address)
    .then(data => {
      const sel = document.getElementById('asset-dropdown').value;
      let bal = data.algo.available;
      if (sel !== '0') {
        const a = data.assets.find(x => String(x.id) === sel);
        bal = a ? a.amount / (10 ** a.decimals) : 0;
      }
      const disp = document.getElementById('assetBalanceDisplay');
      if (disp) disp.textContent = `Balance: ${bal.toFixed(6)}`;
    })
    .catch(console.error);
}

// --- TRANSFER / MODAL HANDLERS ---
document.getElementById('transfer-btn')?.addEventListener('click', () => {
	// show spinner & disable button
  const spinner = document.getElementById('spinner');
  spinner.style.display = 'block';
  const transferBtn = document.getElementById('transfer-btn');
  transferBtn.disabled = true;
  const fromAddr = document.getElementById('from-wallet-dropdown').value;
  const toAddr = document.getElementById('to-wallet-dropdown').value;
  const assetId = document.getElementById('asset-dropdown').value;
  const amount = document.getElementById('transfer-amount').value;
  fetch('/manage_assets/transfer_asset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      fromAddress: fromAddr,
      toAddress:   toAddr,
      assetId,
      amount
    })
  })
    .then(r => r.json())
    .then(res => {
      if (res.error) {
        alert(res.error);
        return;
      }
      document.getElementById('transaction-confirmation-message').textContent =
       `Transfer TX: ${res.txID}`;
      document.getElementById('transactionConfirmationModal').classList.add('is-active');
      onTransferWalletChange(fromAddr);
	  loadTransactionLog();  // refresh the log immediately
    })
	.catch(console.error)
    .finally(() => {
      // hide spinner & re-enable button
      spinner.style.display = 'none';
      transferBtn.disabled = false;
     });
    
});

// --- OPT-OUT HANDLER ---
document.getElementById('send-to-funding-btn')?.addEventListener('click', () => {
    // show spinner & disable button
  const spinner = document.getElementById('spinner');
  spinner.style.display = 'block';
  const optOutBtn = document.getElementById('send-to-funding-btn');
  optOutBtn.disabled = true;
  const walletAddr = document.getElementById('trading-wallet-dropdown').value;
  const assetId = document.getElementById('opt-out-asset-dropdown').value;
  fetch('/manage_assets/opt_out_asset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ walletAddress: walletAddr, assetId, confirm:true })
  })
    .then(r => r.json())
    .then(res => {
      if (res.error) return alert(res.error);
      document.getElementById('optOutModal').classList.remove('is-active');
      document.getElementById('transaction-confirmation-message').textContent = `Opt-out TX: ${res.txID}`;
      document.getElementById('transactionConfirmationModal').classList.add('is-active');
      onWalletChange(walletAddr);
      loadTransactionLog();
    })
    .catch(console.error)
    .finally(() => {
      // hide spinner & re-enable button
      spinner.style.display = 'none';
      optOutBtn.disabled = false;
     });
});

// --- SHOW ADDRESS QR HANDLER ---
document.getElementById('show-address-qr-btn')?.addEventListener('click', () => {
  const address = document.getElementById('trading-wallet-dropdown').value;
  if (!address) {
    return alert('Please select a trading wallet first.');
  }
  fetch('/manage_assets/generate_address_qr', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ address })
  })
    .then(r => r.json())
    .then(data => {
      if (data.error) {
        return alert(data.error);
      }
      document.getElementById('address-qr-img').src = data.qr_url;
      document.getElementById('addressQrModal').classList.add('is-active');
    })
    .catch(err => {
      console.error('QR generation error:', err);
      alert('Failed to generate QR code.');
    });
});

function loadTransactionLog() {
  fetch('/manage_assets/transaction-log')
    .then(r => r.json())
    .then(entries => {
      // newest first:
      renderTransactionLog(entries.slice().reverse());
     })
    .catch(console.error);
}
