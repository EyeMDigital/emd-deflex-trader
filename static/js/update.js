// static/js/update.js

(() => {
  const LOCAL = window.LOCAL_VERSION;  
  const API   = "/api/update_available";
  const REMIND_INTERVAL = 24 * 60 * 60 * 1000; // 24 hours in milliseconds

  // Return the dismissed version string (or null if none)
  function getDismissedVersion() {
    return localStorage.getItem("dismissed_update_version");
  }

  // Return the timestamp (in ms) when that version was dismissed (or 0)
  function getDismissedTime() {
    return parseInt(localStorage.getItem("dismissed_update_time"), 10) || 0;
  }

  // Mark a version as dismissed *right now*
  function dismissVersion(v) {
    localStorage.setItem("dismissed_update_version", v);
    localStorage.setItem("dismissed_update_time", Date.now().toString());
  }

  // Helper: clear any stored dismissal for the given version
  function clearDismissal(v) {
    if (getDismissedVersion() === v) {
      localStorage.removeItem("dismissed_update_version");
      localStorage.removeItem("dismissed_update_time");
    }
  }

  // The poll function: fetch remote JSON, compare, and decide if we need to show
  async function poll() {
    try {
      const res = await fetch(API, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const version      = data.version;
      const download_url = data.download_url;
      const notes        = Array.isArray(data.notes) ? data.notes : [];

      // 1) Must be a newer version, otherwise do nothing
      if (!version || version === LOCAL) {
        return;
      }

      // 2) If the user has never dismissed this version, show immediately
      const dismissedVersion = getDismissedVersion();
      const dismissedTime    = getDismissedTime();
      const now = Date.now();

      // Condition A: first time seeing this version
      if (dismissedVersion !== version) {
        showUpdateModal(version, download_url, notes);
        return;
      }

      // Condition B: same version was dismissed before, but 24h have passed
      if (now - dismissedTime >= REMIND_INTERVAL) {
        // Clear the old dismissal and show again
        clearDismissal(version);
        showUpdateModal(version, download_url, notes);
        return;
      }

      // Otherwise (same version, but still within 24h) → do nothing
    }
    catch (err) {
      console.debug("Update check error:", err);
    }
  }

  // showUpdateModal: Builds HTML and wires up “Remind Me Later”
  function showUpdateModal(version, download_url, notes) {
    // Build the notes list as <ul><li>…</li>…</ul>
    let notesHtml = "";
    if (notes.length) {
      notesHtml = "<ul>" + notes.map(n => `<li>${n}</li>`).join("") + "</ul>";
    }

    // Inject into the modal container
    showModal(`
      <h2>New Version ${version} Available</h2>
      <p><a href="${download_url}" target="_blank">Download here</a></p>
      ${notesHtml}
      <button id="dismissUpdate" class="button">Remind Me Later</button>
	  <button id="updateNow" class="button">Update Now</button>
    `);

    // When they click “×” or “Remind Me Later”, record dismissal and close
    const modal       = document.getElementById("updateModal");
    const closeBtn    = modal.querySelector(".modal-close");
    const remindBtn   = document.getElementById("dismissUpdate");
	const updateBtn  = document.getElementById("updateNow");
	
    const handleDismiss = () => {
      dismissVersion(version);
      modal.classList.remove("is-active");
      closeBtn.removeEventListener("click", handleDismiss);
      remindBtn.removeEventListener("click", handleDismiss);
	  updateBtn.removeEventListener("click", handleUpdate);
    };

	 // When they click "Update & Restart", call the backend endpoint
    const handleUpdate = async () => {
    // Disable the button to prevent double-click
      updateBtn.disabled = true;
      updateBtn.textContent = "Updating…";

      try {
        const res = await fetch("/api/perform_update", { method: "POST" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const { status } = await res.json();
        if (status === "updating") {
        // The backend has spawned its update process and will exit.
        // You can optionally show a “Goodbye” message here.
        } else {
          throw new Error("Unexpected response from server");
        }
      } catch (err) {
        console.error("Update failed:", err);
        updateBtn.textContent = "Update Failed. Retry?";
        updateBtn.disabled = false;
      }
    };
    closeBtn.addEventListener("click", handleDismiss);
    remindBtn.addEventListener("click", handleDismiss);
	updateBtn.addEventListener("click", handleUpdate);
  }

  // We want to run one check on load, then every 24h
  document.addEventListener("DOMContentLoaded", poll);
  setInterval(poll, REMIND_INTERVAL);
})();
