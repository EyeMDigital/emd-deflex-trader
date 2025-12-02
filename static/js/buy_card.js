document.addEventListener("DOMContentLoaded", function () {
  // … your existing bindings for asset-selector, chart-link, etc. …

  // ─── “Buy CARD” button → open modal ──────────────────────────────────────────
  const btnBuyCard = document.getElementById("btnBuyCard");
  if (btnBuyCard) {
    btnBuyCard.addEventListener("click", () => {
      // Reset fields each time the modal opens:
      document.getElementById("cardAmount").value = "";
      document.getElementById("cardQuoteValue").textContent = "–";
      document.getElementById("cardQuoteAsset").textContent = "";
      document.getElementById("btnConfirmBuyCard").disabled = true;
      // Open the modal
      const modal = document.getElementById("buyCardModal");
      if (modal) modal.classList.add("is-active");
    });
  }

  // ─── “Get Quote” click  ───────────────────────────────────────────────────
  const btnGetCardQuote = document.getElementById("btnGetCardQuote");
  if (btnGetCardQuote) {
    btnGetCardQuote.addEventListener("click", async () => {
      const amount = parseFloat(document.getElementById("cardAmount").value);
      if (!amount || amount <= 0) {
        alert("Please enter a valid CARD amount.");
        return;
      }

      // Determine payAsset (ALGO or USDC)
      const payAsset = document.querySelector('input[name="payAsset"]:checked').value;

      // Disable both buttons while fetching
      btnGetCardQuote.disabled = true;
      document.getElementById("btnConfirmBuyCard").disabled = true;

      try {
        // Call the backend to get a fixed-output quote
        const res = await fetch(`/purchase_card/quote?pay_asset=${payAsset}&card_amount=${amount}`);
        if (!res.ok) throw new Error(`Quote request failed: ${res.statusText}`);

        const data = await res.json();
        // data should contain { cost: <number>, costAsset: "ALGO" or "USDC" }
        document.getElementById("cardQuoteValue").textContent = data.cost.toFixed(6);
        document.getElementById("cardQuoteAsset").textContent = data.costAsset;

        // Enable “Confirm Purchase” now that we have a quote
        document.getElementById("btnConfirmBuyCard").disabled = false;
      } catch (err) {
        console.error(err);
        alert("Failed to fetch quote. See console for details.");
      } finally {
        btnGetCardQuote.disabled = false;
      }
    });
  }

  // ─── “Confirm Purchase” click  ─────────────────────────────────────────────
  const btnConfirmBuyCard = document.getElementById("btnConfirmBuyCard");
  if (btnConfirmBuyCard) {
    btnConfirmBuyCard.addEventListener("click", async () => {
      const amount = parseFloat(document.getElementById("cardAmount").value);
      const payAsset = document.querySelector('input[name="payAsset"]:checked').value;

      // Disable buttons while executing
      btnConfirmBuyCard.disabled = true;
      document.getElementById("btnGetCardQuote").disabled = true;

      try {
        // POST to backend to execute the fixed-output swap
        const payload = { pay_asset: payAsset, card_amount: amount };
        const res = await fetch("/purchase_card/execute", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (!res.ok) throw new Error(`Purchase failed: ${res.statusText}`);

        const result = await res.json();
        // result might be { txId: "...", actualCost: <number>, costAsset: "ALGO" }

        // Show success message inside the modal
        const quoteDiv = document.getElementById("cardQuote");
        quoteDiv.innerHTML = `
          <span style="color:green; font-weight:bold;">
            Purchase successful! TxID: ${result.txId}
          </span>
        `;
        // Optionally display actual cost or updated balances:
        // e.g. quoteDiv.innerHTML += `<br>Cost: ${result.actualCost.toFixed(6)} ${result.costAsset}`;

        // Refresh the “Funding Wallet → CARD Balance” in the header
        refreshFundingWalletCardBalance();
      } catch (err) {
        console.error(err);
        alert("Purchase failed. Check console for details.");
        // Re-enable “Confirm” so the user can retry
        btnConfirmBuyCard.disabled = false;
        document.getElementById("btnGetCardQuote").disabled = false;
      }
    });
  }

  // ─── Helper: refresh CARD balance display after a successful purchase ───
  async function refreshFundingWalletCardBalance() {
    try {
      const res = await fetch("/wallets/funding_balance"); // assume this returns { card_balance: 123.456 }
      if (!res.ok) throw new Error(`Balance fetch failed: ${res.statusText}`);
      const data = await res.json();
      document.getElementById("card-balance-display").textContent = data.card_balance.toFixed(6);
    } catch (err) {
      console.error("Could not refresh CARD balance:", err);
    }
  }

  // … rest of your existing DOMContentLoaded code …
});
