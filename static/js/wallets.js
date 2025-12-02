// static/js/wallets.js

document.addEventListener("DOMContentLoaded", () => {
  // Element references
  const fundingStatusBtn       = document.getElementById("funding-wallet-status");
  const tradingListContainer   = document.getElementById("trading-wallet-list");
  const deleteFundingBtn       = document.getElementById("delete-funding-wallet-btn");
  const deleteTradingBtn       = document.getElementById("delete-trading-wallet-btn");
  const showFundingMnemBtn     = document.getElementById("show-funding-wallet-mnemonic-btn");
  const showTradingMnemBtn     = document.getElementById("show-trading-wallet-mnemonic-btn");
  const showQrBtn              = document.getElementById("show-mnemonic-qr-btn");
  const qrImg                  = document.getElementById("mnemonic-qr-img");
  // Legacy config/key backup elements removed; keystore backup replaces them
    // === Funding Wallet “Save” handler ===
  const fundingMnemonicInput   = document.getElementById("funding-wallet-mnemonic-input");
  const saveFundingWalletBtn   = document.getElementById("save-funding-wallet-btn");
  const fundingModal           = document.getElementById("funding-wallet-modal");
   // — Restore an existing wallet from mnemonic —
  const saveTradingWalletBtn   = document.getElementById("save-trading-wallet-btn");
  const tradingMnemonicInput   = document.getElementById("trading-wallet-mnemonic-input");
  const restoreTradingModal    = document.getElementById("restore-trading-wallet-modal");
  // Keystore OOBE elements
  const keystoreStatus         = document.getElementById("keystore-status");
  const setupKeyringBtn        = document.getElementById("setup-keyring-btn");
  const unlockPassInput        = document.getElementById("unlock-passphrase-input");
  const unlockKeystoreBtn      = document.getElementById("unlock-keystore-btn");
  const statusKeystore         = document.getElementById("status-keystore");
  const statusDiagnostics      = document.getElementById("status-diagnostics");
  // PIN & replace mnemonic elements
  const currentPinInput        = document.getElementById("current-pin-input");
  const newPinInput            = document.getElementById("new-pin-input");
  const confirmPinInput        = document.getElementById("confirm-pin-input");
  const submitPinBtn           = document.getElementById("submit-pin-btn");
  const pinHelp                = document.getElementById("pin-help");
  const replaceTradingBtn      = document.getElementById("replace-trading-wallet-mnemonic-btn");
  const statusFunding          = document.getElementById("status-funding");
  const statusTrading          = document.getElementById("status-trading");
  const statusAutotrade        = document.getElementById("status-autotrade");
  const revealModal            = document.getElementById("reveal-mnemonic-modal");
  const revealText             = document.getElementById("reveal-mnemonic-text");
  const revealTimer            = document.getElementById("reveal-timer");
  const copyMnemonicBtn        = document.getElementById("copy-mnemonic-btn");
  const keystoreBackupBtn      = document.getElementById("keystore-backup-btn");
  const keystoreRestoreBtn     = document.getElementById("keystore-restore-btn");
  const keystoreRestoreInput   = document.getElementById("keystore-restore-input");
  const readinessBtn           = document.getElementById("readiness-test-btn");
  const readinessResult        = document.getElementById("readiness-result");
  const chkKeystore            = document.getElementById("chk-keystore");
  const chkFunding             = document.getElementById("chk-funding");
  const chkIndexer             = document.getElementById("chk-indexer");

  let keystoreUnlocked = false;
  let hideTimerHandle = null;
  
  saveFundingWalletBtn.addEventListener("click", () => {
    const mnemonic = fundingMnemonicInput.value.trim();
    if (!mnemonic) {
      return alert("Please enter your funding wallet mnemonic.");
    }

    fetch("/configuration/set_funding_wallet", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mnemonic })
    })
    .then(async res => {
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Failed to set funding wallet");
      }
      alert(data.message || "Funding wallet set!");
      // close modal
      fundingModal.classList.remove("is-active");
      // reload button/text
      loadWallets();
	   window.refreshFundingInfo();
    })
    .catch(err => {
      console.error("Error setting funding wallet:", err);
      alert(err.message || "An unexpected error occurred.");
    });
  });

  saveTradingWalletBtn.addEventListener("click", () => {
    const walletName = nameInput.value.trim();
    const mnemonic   = tradingMnemonicInput.value.trim();
    if (!walletName)   return alert("Please enter a wallet name before restoring.");
    if (!mnemonic)     return alert("Please enter a mnemonic to restore.");
    
    fetch("/configuration/add_trading_wallet", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: walletName, is_new_wallet: false, mnemonic })
    })
    .then(async res => {
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to restore wallet");
      alert(data.message || `Restored wallet at ${data.address}`);
      tradingMnemonicInput.value = "";
      nameInput.value            = "";
      restoreTradingModal.classList.remove("is-active");
      loadWallets();
    })
    .catch(err => {
      console.error("Error restoring trading wallet:", err);
      alert(err.message || "Error restoring wallet");
    });
  });

  // 1) Load and render wallets
  function loadWallets() {
    fetch("/configuration/list_wallets")
      .then(r => r.json())
      .then(data => {
        // Funding wallet
        const fw = data.funding_wallet?.Funding || {};
        if (fw.address) {
          fundingStatusBtn.textContent      = `Funding Wallet Address: ${fw.address}`;
          deleteFundingBtn.disabled         = false;
          if (statusFunding) statusFunding.textContent = "Funding: Set";
        } else {
          fundingStatusBtn.textContent      = "No funding wallet set.";
          deleteFundingBtn.disabled         = true;
          if (statusFunding) statusFunding.textContent = "Funding: Not Set";
        }

        // Trading wallets
        tradingListContainer.innerHTML = "";
        let tradingCount = 0;
        Object.entries(data.trading_wallets || {}).forEach(([name, w]) => {
          const div = document.createElement("div");
          div.innerHTML = `
            <input type="radio"
                   name="selected-trading-wallet"
                   id="wallet-${name}"
                   value="${name}"
                   data-address="${w.address}">
            <label for="wallet-${name}">${name} (${w.address})</label>
          `;
          tradingListContainer.appendChild(div);
          tradingCount++;
        });

        if (statusTrading) statusTrading.textContent = `Trading: ${tradingCount}`;
        if (statusAutotrade) statusAutotrade.textContent = (keystoreUnlocked && fw.address) ? "Autotrade: Ready" : "Autotrade: Not Ready";
        // Update checklist partials we can infer
        if (chkFunding) chkFunding.textContent = fw.address ? "✔ Funding wallet set" : "• Funding wallet set";

        bindTradingWalletEvents();
      })
      .catch(err => console.error("Error loading wallets:", err));
  }
  // ---------- Keystore OOBE ----------
  function updateKeystoreStatus(msg) {
    if (keystoreStatus) keystoreStatus.textContent = msg;
    if (statusKeystore) statusKeystore.textContent = msg.startsWith("Keystore unlocked") ? "Keystore: Unlocked" : "Keystore: Locked";
  }

  async function tryAutoUnlock() {
    try {
      const res = await fetch("/configuration/unlock_keystore", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({}) });
      const data = await res.json();
      if (res.ok) {
        updateKeystoreStatus(`Keystore unlocked (mode: ${data.mode}).`);
        keystoreUnlocked = true;
      } else {
        updateKeystoreStatus(data.error || "Keystore locked. Choose an unlock method.");
        keystoreUnlocked = false;
      }
      // also fetch diagnostics
      try {
        const dr = await fetch('/configuration/keystore_diagnostics');
        const dd = await dr.json();
        if (dr.ok) {
          const envText = `Env: ${dd.keyring_available ? 'Keyring' : 'No Keyring'} · ${dd.cryptography_available ? 'Crypto' : 'No Crypto'}`;
          if (statusDiagnostics) statusDiagnostics.textContent = envText;
          // PIN UI state
          if (submitPinBtn) {
            if (dd.has_pin) {
              submitPinBtn.textContent = 'Change PIN';
              if (currentPinInput) currentPinInput.style.display = 'block';
              if (pinHelp) pinHelp.textContent = 'Change your mnemonic reveal PIN (4–8 digits).';
            } else {
              submitPinBtn.textContent = 'Set PIN';
              if (currentPinInput) currentPinInput.style.display = 'none';
              if (pinHelp) pinHelp.textContent = 'Set a PIN (4–8 digits) to protect mnemonic reveal.';
            }
          }
          // Disable auto-unlock button if already unlocked via keyring
          if (dd.unlocked && dd.mode === 'keyring' && setupKeyringBtn) {
            setupKeyringBtn.disabled = true;
            setupKeyringBtn.title = 'Already using keyring auto-unlock';
          }
        } else {
          if (statusDiagnostics) statusDiagnostics.textContent = 'Env: Unknown';
        }
      } catch (_) {
        if (statusDiagnostics) statusDiagnostics.textContent = 'Env: Unknown';
      }
    } catch (e) {
      updateKeystoreStatus("Keystore locked. Choose an unlock method.");
      keystoreUnlocked = false;
      if (statusDiagnostics) statusDiagnostics.textContent = 'Env: Unknown';
    }
  }

  setupKeyringBtn?.addEventListener("click", async () => {
    try {
      const res = await fetch("/configuration/setup_keyring", { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to setup keyring");
      updateKeystoreStatus("Keyring master key created. Auto‑unlock enabled.");
      await tryAutoUnlock();
    } catch (e) {
      alert((e.message || "Failed to setup keyring") + "\nTip: Install 'cryptography' and 'keyring', or use passphrase mode.");
      unlockPassInput?.focus();
    }
  });

  unlockKeystoreBtn?.addEventListener("click", async () => {
    const pw = (unlockPassInput?.value || "").trim();
    if (!pw) return alert("Enter a passphrase to unlock.");
    try {
      const res = await fetch("/configuration/unlock_keystore", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ passphrase: pw }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to unlock");
      updateKeystoreStatus(`Keystore unlocked (mode: ${data.mode}).`);
      unlockPassInput.value = "";
      keystoreUnlocked = true;
      loadWallets();
      if (chkKeystore) chkKeystore.textContent = "✔ Keystore unlocked";
    } catch (e) {
      alert(e.message || "Failed to unlock keystore");
    }
  });

  function openReveal(text) {
    if (!revealModal || !revealText || !revealTimer) return alert(text);
    revealText.value = text;
    revealModal.classList.add("is-active");
    let sec = 15;
    revealTimer.textContent = `Hidden in: ${sec}s`;
    if (hideTimerHandle) clearInterval(hideTimerHandle);
    hideTimerHandle = setInterval(() => {
      sec -= 1;
      revealTimer.textContent = `Hidden in: ${sec}s`;
      if (sec <= 0) {
        clearInterval(hideTimerHandle);
        revealText.value = "";
        revealTimer.textContent = "Hidden.";
      }
    }, 1000);
  }

  copyMnemonicBtn?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(revealText.value || "");
      alert("Copied");
    } catch (e) {
      alert("Copy failed");
    }
  });

  // Keystore backup/restore
  keystoreBackupBtn?.addEventListener("click", () => {
    window.location.href = "/configuration/download_keystore";
  });

  keystoreRestoreBtn?.addEventListener("click", () => keystoreRestoreInput?.click());
  keystoreRestoreInput?.addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return alert("No file selected.");
    const fd = new FormData(); fd.append("file", file);
    try {
      const res = await fetch("/configuration/upload_keystore", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to restore keystore");
      alert(data.message || "Keystore restored.");
      loadWallets();
    } catch (err) {
      alert(err.message || "Restore failed");
    }
  });

  readinessBtn?.addEventListener("click", async () => {
    try {
      const res = await fetch("/configuration/readiness_check");
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || "Readiness check failed");
      const k = d.keystore_unlocked, f = d.funding_set, p = d.price_indexer_ok;
      keystoreUnlocked = !!k;
      if (statusAutotrade) statusAutotrade.textContent = (k && f) ? "Autotrade: Ready" : "Autotrade: Not Ready";
      if (chkKeystore) chkKeystore.textContent = k ? "✔ Keystore unlocked" : "• Keystore unlocked";
      if (chkFunding)  chkFunding.textContent  = f ? "✔ Funding wallet set" : "• Funding wallet set";
      if (chkIndexer)  chkIndexer.textContent  = p ? "✔ Price indexer reachable" : `• Price indexer reachable${d.indexer_error ? ' — ' + d.indexer_error : ''}`;
      if (readinessResult) readinessResult.textContent = d.ready ? "Ready: Autotrade can run headlessly." : "Not ready: see checklist above.";
    } catch (e) {
      alert(e.message || "Readiness check failed");
    }
  });
// 🚦 Enforce name before restoring a wallet
const nameInput = document.getElementById("trading-wallet-name-input");
const proceedBtn = document.getElementById("proceed-trading-wallet-action");

  proceedBtn.addEventListener("click", () => {
    const name = nameInput.value.trim();
    if (!name) {
      return alert("Please enter a wallet name before proceeding.");
    }
    const action = document.querySelector('input[name="trading-wallet-action"]:checked').value;
    if (action === "restore") {
      document.getElementById("restore-trading-wallet-modal").classList.add("is-active");
    } else {
      // — Create a brand‐new trading wallet —
      fetch("/configuration/add_trading_wallet", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, is_new_wallet: true })
      })
      .then(async res => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Failed to create wallet");
        alert(data.message || `Created wallet at ${data.address}`);
        nameInput.value = "";
        loadWallets();
      })
      .catch(err => {
        console.error("Error creating trading wallet:", err);
        alert(err.message || "Error creating wallet");
      });
    }
  });


  // 2) When a trading wallet is selected, enable the related buttons
  function bindTradingWalletEvents() {
    document
      .querySelectorAll('input[name="selected-trading-wallet"]')
      .forEach(radio => {
        radio.addEventListener("change", () => {
          deleteTradingBtn.disabled     = false;
          showTradingMnemBtn.disabled   = false;
          showQrBtn.disabled            = false;
          const renameTradingBtn = document.getElementById("rename-trading-wallet-btn");
          if (renameTradingBtn) renameTradingBtn.disabled = false;
          if (replaceTradingBtn) replaceTradingBtn.disabled = true; // will enable only on placeholder error
        });
      });
  }

  // Legacy config/key backup handlers removed; using keystore backup/restore instead

  // 7) Delete Funding Wallet
  deleteFundingBtn?.addEventListener("click", () => {
    if (!confirm("Are you sure you want to delete the funding wallet?")) return;
    fetch("/configuration/delete_wallet", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ name: "", type: "funding" })
    })
      .then(r => r.json())
      .then(d => {
        alert(d.message || d.error);
        loadWallets();
      })
      .catch(err => console.error("Error deleting funding wallet:", err));
  });

  // 8) Show Funding Wallet Mnemonic
  showFundingMnemBtn?.addEventListener("click", () => {
    const pin = prompt("Enter PIN (4-8 digits) to view mnemonic. Ensure no one can see your screen.");
    if (!pin) return;
    fetch(`/configuration/get_funding_wallet_mnemonic?pin=${encodeURIComponent(pin)}`)
      .then(r => r.json())
      .then(d => { if (d.mnemonic) openReveal(d.mnemonic); else alert(d.error || "Error"); })
      .catch(err => console.error("Error fetching funding mnemonic:", err));
  });

  // 9) Show Trading Wallet Mnemonic
  showTradingMnemBtn?.addEventListener("click", () => {
    const sel = document.querySelector('input[name="selected-trading-wallet"]:checked');
    if (!sel) return alert("Please select a trading wallet.");
    const pin = prompt("Enter PIN (4-8 digits) to view mnemonic. Ensure no one can see your screen.");
    if (!pin) return;
    fetch("/configuration/get_trading_wallet_mnemonic", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ name: sel.value, pin })
    })
      .then(r => r.json())
      .then(d => { if (d.mnemonic) { openReveal(d.mnemonic); } else { alert(d.error || "Error"); if (/placeholder/i.test(d.error || '')) { if (replaceTradingBtn) replaceTradingBtn.disabled = false; } } })
      .catch(err => console.error("Error fetching trading mnemonic:", err));
  });

  // 12) Rename Trading Wallet
  const renameTradingBtn = document.getElementById("rename-trading-wallet-btn");
  renameTradingBtn?.addEventListener("click", () => {
    const sel = document.querySelector('input[name="selected-trading-wallet"]:checked');
    if (!sel) return alert("Please select a trading wallet.");
    const newName = prompt(`Enter new name for '${sel.value}':`);
    if (!newName) return;
    fetch("/configuration/rename_trading_wallet", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ old_name: sel.value, new_name: newName.trim() })
    })
      .then(r => r.json())
      .then(d => { alert(d.message || d.error); if (d.message) loadWallets(); })
      .catch(err => alert(err.message || "Rename failed"));
  });

  // 10) Delete Trading Wallet (with pre-check)
  deleteTradingBtn?.addEventListener("click", () => {
    const sel = document.querySelector('input[name="selected-trading-wallet"]:checked');
    if (!sel) return alert("Please select a wallet.");
    const addr = sel.dataset.address;
    fetch("/configuration/check_wallet_assets", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ address: addr })
    })
      .then(r => r.json())
      .then(d => {
        if (d.warning && !confirm(d.warning + "\nDo you still want to proceed?")) return;
        return fetch("/configuration/delete_wallet", {
          method: "POST",
          headers: {"Content-Type":"application/json"},
          body: JSON.stringify({ name: sel.value, type: "trading" })
        });
      })
      .then(resp => resp?.json())
      .then(d => {
        if (d) {
          alert(d.message || d.error);
          loadWallets();
        }
      })
      .catch(err => console.error("Error deleting trading wallet:", err));
  });

  // 11) Show Mnemonic QR Code
  showQrBtn?.addEventListener("click", async () => {
    const sel = document.querySelector('input[name="selected-trading-wallet"]:checked');
    if (!sel) return alert("Please select a trading wallet first.");
    try {
      const res  = await fetch("/configuration/generate_mnemonic_qr", {
        method: "POST",
        headers: {"Content-Type":"application/json"},
        body: JSON.stringify({ name: sel.value })
      });
      const data = await res.json();
      if (!data.qr_url) {
        return alert(data.error || "Failed to generate QR.");
      }
      qrImg.src = data.qr_url;
      document.getElementById("mnemonic-qr-modal").classList.add("is-active");
    } catch (err) {
      console.error("Error generating QR:", err);
      alert("Error generating QR code");
    }
  });

  // Finally, load wallets on page load
  tryAutoUnlock();
  loadWallets();
  // Set / Change PIN handler
  submitPinBtn?.addEventListener('click', async () => {
    const currentPin = (currentPinInput?.value || '').trim();
    const newPin = (newPinInput?.value || '').trim();
    const confirmPin = (confirmPinInput?.value || '').trim();
    if (!/^\d{4,8}$/.test(newPin) || !/^\d{4,8}$/.test(confirmPin)) return alert('PIN must be 4–8 digits.');
    if (newPin !== confirmPin) return alert('New PIN and confirmation do not match.');
    const payload = { new_pin: newPin, confirm_pin: confirmPin };
    if (currentPinInput && currentPinInput.style.display !== 'none') payload.current_pin = currentPin;
    try {
      const res = await fetch('/configuration/set_keystore_pin', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || 'Failed to update PIN');
      alert(d.message || 'PIN updated');
      currentPinInput.value = '';
      newPinInput.value = '';
      confirmPinInput.value = '';
      tryAutoUnlock(); // refresh diagnostics (has_pin)
    } catch (e) {
      alert(e.message || 'PIN update failed');
    }
  });

  // Replace trading wallet mnemonic
  replaceTradingBtn?.addEventListener('click', async () => {
    const sel = document.querySelector('input[name="selected-trading-wallet"]:checked');
    if (!sel) return alert('Select a trading wallet first.');
    const pin = prompt('Enter PIN to authorize mnemonic replacement:');
    if (!pin) return;
    const phrase = prompt('Enter the correct mnemonic (will overwrite placeholder):');
    if (!phrase) return;
    try {
      const res = await fetch('/configuration/replace_wallet_mnemonic', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ wallet_type:'trading', name: sel.value, mnemonic: phrase, pin }) });
      const d = await res.json();
      if (!res.ok) throw new Error(d.error || 'Failed to replace mnemonic');
      alert(d.message || 'Mnemonic replaced');
    } catch (e) {
      alert(e.message || 'Replace failed');
    }
  });
});
