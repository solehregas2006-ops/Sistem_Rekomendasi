/**
 * main.js — Jelajah Jatim
 * Fungsi utama: live search, favorit toggle AJAX, star rating
 */

// ── Live Search (debounce) ────────────────────────────────────────────────────
(function () {
  const input = document.getElementById("search-live");
  if (!input) return;

  const resultsBox = document.getElementById("search-results");
  let timer = null;

  input.addEventListener("input", function () {
    clearTimeout(timer);
    const q = this.value.trim();
    if (q.length < 2) { resultsBox.innerHTML = ""; resultsBox.classList.add("hidden"); return; }

    timer = setTimeout(async () => {
      const res  = await fetch(`/api/search?q=${encodeURIComponent(q)}&limit=8`);
      const data = await res.json();
      if (!data.length) { resultsBox.innerHTML = ""; resultsBox.classList.add("hidden"); return; }

      resultsBox.innerHTML = data.map(d => `
        <a href="/katalog/${d.id}"
           class="flex items-center px-4 py-2 hover:bg-emerald-50 gap-3 text-sm">
          <span class="bg-emerald-100 text-emerald-700 text-xs font-semibold px-2 py-0.5 rounded-full capitalize">${d.kategori}</span>
          <div>
            <div class="font-medium text-gray-800">${d.nama_wisata}</div>
            <div class="text-xs text-gray-500">${d.kabupaten_kota}</div>
          </div>
        </a>
      `).join("");
      resultsBox.classList.remove("hidden");
    }, 300);
  });

  document.addEventListener("click", (e) => {
    if (!resultsBox.contains(e.target) && e.target !== input) {
      resultsBox.classList.add("hidden");
    }
  });
})();

// Category-page back navigation remains useful when a page is opened directly.
document.addEventListener("click", function (event) {
  const link = event.target.closest("a[data-back-fallback]");
  if (!link) return;
  const referrer = document.referrer;
  const hasSameOriginHistory = window.history.length > 1 && referrer &&
    new URL(referrer, window.location.href).origin === window.location.origin;
  if (hasSameOriginHistory) {
    event.preventDefault();
    window.history.back();
  }
});


// ── Favorit toggle AJAX ───────────────────────────────────────────────────────
document.querySelectorAll(".fav-toggle").forEach(btn => {
  btn.addEventListener("click", async function (e) {
    e.preventDefault();
    const destId = this.dataset.destId;
    const res    = await fetch(`/profil/toggle-favorit/${destId}`, {
      method: "POST",
      headers: { "X-Requested-With": "XMLHttpRequest",
                 "Content-Type": "application/x-www-form-urlencoded",
                 "X-CSRFToken": document.querySelector('meta[name="csrf-token"]')?.content || "" },
    });
    const data = await res.json();
    if (data.status === "added") {
      this.innerHTML = "❤️";
      this.title = "Hapus dari favorit";
    } else {
      this.innerHTML = "🤍";
      this.title = "Tambah ke favorit";
    }
    // Tampilkan toast
    showToast(data.message, data.status === "added" ? "success" : "info");
  });
});


// ── Toast notifikasi ──────────────────────────────────────────────────────────
function showToast(message, type = "info") {
  const colors = {
    success: "bg-green-600",
    info:    "bg-blue-600",
    warning: "bg-yellow-500",
    danger:  "bg-red-600",
  };
  const toast = document.createElement("div");
  toast.className = `fixed bottom-5 right-5 ${colors[type] || colors.info} text-white text-sm px-5 py-3 rounded-xl shadow-xl z-50 transition-all`;
  toast.textContent = message;
  document.body.appendChild(toast);
  setTimeout(() => { toast.style.opacity = "0"; setTimeout(() => toast.remove(), 400); }, 3000);
}


// ── Star rating interactive ───────────────────────────────────────────────────
(function () {
  const form = document.querySelector(".star-rating-form");
  if (!form) return;
  const labels = form.querySelectorAll("label");
  labels.forEach(lbl => {
    lbl.addEventListener("mouseenter", () => {
      const val = parseInt(lbl.dataset.val);
      labels.forEach((l, i) => {
        l.style.color = (5 - i) <= val ? "#f59e0b" : "#d1d5db";
      });
    });
    lbl.addEventListener("mouseleave", () => {
      labels.forEach(l => { l.style.color = ""; });
    });
  });
})();


// ── Konfirmasi hapus ──────────────────────────────────────────────────────────
document.querySelectorAll("[data-confirm]").forEach(el => {
  el.addEventListener("click", function (e) {
    if (!confirm(this.dataset.confirm || "Yakin ingin menghapus?")) {
      e.preventDefault();
    }
  });
});
