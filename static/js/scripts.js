console.log("JavaScript is working!");

(function() {
  const saved = localStorage.getItem('theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
})();


document.addEventListener("DOMContentLoaded", () => {
  const themeToggle = document.getElementById("theme-toggle");

  themeToggle.addEventListener("click", () => {
    const htmlEl = document.documentElement;
    const oldTheme = htmlEl.getAttribute("data-theme") || "light";
    const newTheme = oldTheme === "light" ? "dark" : "light";

    htmlEl.setAttribute("data-theme", newTheme);
    try { localStorage.setItem('theme', newTheme); } catch(e) {}

    fetch("/save-theme", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme: newTheme }),
    }).catch((err) => console.error("Failed to save theme:", err));
  });
});


document.addEventListener('click', e => {
  // Open a modal
  if (e.target.matches('[data-open]')) {
    const modalId = e.target.getAttribute('data-open');
    document.getElementById(modalId)?.classList.add('is-active');
  }

  // Close a modal
  if (e.target.matches('[data-close]')) {
    const modalId = e.target.getAttribute('data-close');
    document.getElementById(modalId)?.classList.remove('is-active');
  }
});

// static/js/scripts.js

const TOKENS_PER_BOT = 10;

function refreshFundingInfo() {
  // 1) Update the wallet address
  fetch("/configuration/get_funding_wallet")
    .then(r => r.json())
    .then(data => {
      document.getElementById("wallet-display")
              .textContent = data.address || "No funding wallet set.";
    })
    .catch(console.error);

  // 2) Update the CARD balance and max bots
  fetch("/autotrade/get_funding_wallet_balance")
    .then(r => r.json())
    .then(data => {
      const balance = parseFloat(data.balance) || 0;
      document.getElementById("card-balance-display")
              .textContent = balance.toFixed(3);
      document.getElementById("max-bots-display")
              .textContent = Math.floor(balance / TOKENS_PER_BOT);
    })
    .catch(console.error);
}
window.refreshFundingInfo = refreshFundingInfo;

// Kick it off on page-load
document.addEventListener("DOMContentLoaded", refreshFundingInfo);

/**
 * showModal: Injects HTML into #updateModalContent and shows the modal.
 *
 * @param {string} contentHTML  Arbitrary HTML to display inside the dialog.
 */
function showModal(contentHTML) {
  // 1) Locate the modal container by ID
  const modal = document.getElementById("updateModal");
  if (!modal) {
    console.error("showModal: No element with id='updateModal' found.");
    return;
  }

  // 2) Find the content placeholder and set its innerHTML
  const holder = modal.querySelector("#updateModalContent");
  if (!holder) {
    console.error("showModal: No element with id='updateModalContent' inside modal.");
    return;
  }
  holder.innerHTML = contentHTML;

  // 3) Add the .is-active class to display the overlay
  modal.classList.add("is-active");
}
// Close any modal if a button with data-close="modalId" is clicked
document.addEventListener("click", e => {
  if (e.target.matches('[data-close]')) {
    const modalId = e.target.getAttribute('data-close');
    const m = document.getElementById(modalId);
    if (m) m.classList.remove('is-active');
  }
});


