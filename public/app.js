const state = {
  sections: [],
  activeSection: { id: "all", title: "الكل", filterType: "all", category: "" },
  search: "",
  page: 1,
  limit: 30,
  hlsInstance: null
};

const el = {
  statTotal: document.getElementById("statTotal"),
  statMovies: document.getElementById("statMovies"),
  statSeries: document.getElementById("statSeries"),
  sectionsStrip: document.getElementById("sectionsStrip"),
  searchInput: document.getElementById("searchInput"),
  clearSearchBtn: document.getElementById("clearSearchBtn"),
  activeSectionTitle: document.getElementById("activeSectionTitle"),
  resultCountBadge: document.getElementById("resultCountBadge"),
  mediaGrid: document.getElementById("mediaGrid"),
  emptyState: document.getElementById("emptyState"),
  loadMoreBtn: document.getElementById("loadMoreBtn"),
  detailsModal: document.getElementById("detailsModal"),
  modalBackdrop: document.getElementById("modalBackdrop"),
  closeModalBtn: document.getElementById("closeModalBtn"),
  modalBody: document.getElementById("modalBody")
};

function fmtNum(n) {
  return Number(n || 0).toLocaleString("en-US");
}

async function init() {
  try {
    const res = await fetch("/api/stats");
    const data = await res.json();
    if (data.ok && data.stats) {
      el.statTotal.textContent = fmtNum(data.stats.total);
      el.statMovies.textContent = fmtNum(data.stats.movies);
      el.statSeries.textContent = fmtNum(data.stats.series);
    }
    state.sections = data.sections || [];
    renderSections();
  } catch (e) {
    console.error(e);
  }
  await loadItems(false);
}

function renderSections() {
  el.sectionsStrip.innerHTML = "";
  state.sections.forEach((sec) => {
    const btn = document.createElement("button");
    btn.className = "sec-chip" + (sec.id === state.activeSection.id ? " active" : "");
    btn.innerHTML = `${sec.title} <span class="cnt">${fmtNum(sec.count)}</span>`;
    btn.onclick = () => {
      state.activeSection = sec;
      state.page = 1;
      renderSections();
      loadItems(false);
    };
    el.sectionsStrip.appendChild(btn);
  });
}

async function loadItems(append = false) {
  const params = new URLSearchParams({
    type: state.activeSection.filterType || "all",
    category: state.activeSection.category || "",
    q: state.search,
    page: String(state.page),
    limit: String(state.limit)
  });

  const res = await fetch(`/api/items?${params.toString()}`);
  const data = await res.json();
  if (!data.ok) return;

  el.activeSectionTitle.textContent = state.search
    ? `نتائج البحث: "${state.search}"`
    : state.activeSection.title;
  el.resultCountBadge.textContent = `${fmtNum(data.total)} عمل`;

  if (!append) el.mediaGrid.innerHTML = "";

  if (!append && data.items.length === 0) {
    el.emptyState.classList.remove("hidden");
  } else {
    el.emptyState.classList.add("hidden");
  }

  data.items.forEach((item) => {
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `
      <div class="card-poster-wrap">
        <img src="${item.poster || ""}" alt="${item.title}" loading="lazy" />
        <div class="card-overlay"></div>
        <span class="badge-type">${item.type === "series" ? "مسلسل" : "فيلم"}</span>
        ${item.year ? `<span class="badge-year">${item.year}</span>` : ""}
        <h3 class="card-title">${item.title}</h3>
      </div>
    `;
    card.onclick = () => openDetails(item.id);
    el.mediaGrid.appendChild(card);
  });

  if (data.hasMore) {
    el.loadMoreBtn.classList.remove("hidden");
  } else {
    el.loadMoreBtn.classList.add("hidden");
  }
}

async function openDetails(id) {
  el.detailsModal.classList.remove("hidden");
  el.modalBody.innerHTML = `<p style="padding:24px;text-align:center;color:var(--muted)">جاري التحميل...</p>`;

  const res = await fetch(`/api/details?id=${encodeURIComponent(id)}`);
  const data = await res.json();
  if (!data.ok || !data.item) {
    el.modalBody.innerHTML = `<p style="padding:24px;text-align:center">تعذر تحميل التفاصيل.</p>`;
    return;
  }

  const item = data.item;
  const initialStreams =
    item.type === "movie"
      ? item.streams || []
      : item.seasons?.[0]?.episodes?.[0]?.streams || [];

  el.modalBody.innerHTML = `
    <div class="video-box">
      <video id="videoPlayer" controls playsinline></video>
    </div>
    <div class="detail-header">
      <img class="detail-poster" src="${item.poster || ""}" alt="${item.title}" />
      <div class="detail-info">
        <h3>${item.title}</h3>
        <div class="detail-meta">${item.type === "series" ? "مسلسل" : "فيلم"} ${item.year ? "• " + item.year : ""} • ${item.category || ""}</div>
        <p class="detail-story">${item.story || ""}</p>
      </div>
    </div>
    <div id="streamsWrap"></div>
    <div id="seasonsWrap"></div>
  `;

  renderStreams(initialStreams);
  if (item.type === "series" && item.seasons?.length) {
    renderSeasons(item.seasons);
  }
}

function renderStreams(streams) {
  const wrap = document.getElementById("streamsWrap");
  if (!wrap) return;
  if (!streams || streams.length === 0) {
    wrap.innerHTML = `<p class="detail-story">لا تتوفر روابط تشغيل حالياً.</p>`;
    return;
  }

  wrap.innerHTML = `<div class="block-title">سيرفرات التشغيل المتاحة</div><div class="pills-grid" id="streamBtns"></div>`;
  const grid = document.getElementById("streamBtns");
  streams.forEach((s, idx) => {
    const b = document.createElement("button");
    b.className = "action-pill" + (idx === 0 ? " active" : "");
    b.textContent = s.label || `سيرفر ${idx + 1}`;
    b.onclick = () => {
      grid.querySelectorAll(".action-pill").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      playStream(s);
    };
    grid.appendChild(b);
  });

  playStream(streams[0]);
}

function renderSeasons(seasons) {
  const wrap = document.getElementById("seasonsWrap");
  if (!wrap) return;
  wrap.innerHTML = `
    <div class="block-title">المواسم</div>
    <div class="pills-grid" id="seasonBtns"></div>
    <div class="block-title">الحلقات</div>
    <div class="pills-grid" id="episodeBtns"></div>
  `;

  const sGrid = document.getElementById("seasonBtns");
  const renderEps = (episodes) => {
    const eGrid = document.getElementById("episodeBtns");
    eGrid.innerHTML = "";
    episodes.forEach((ep, eIdx) => {
      const eb = document.createElement("button");
      eb.className = "action-pill" + (eIdx === 0 ? " active" : "");
      eb.textContent = ep.title || `الحلقة ${ep.number}`;
      eb.onclick = () => {
        eGrid.querySelectorAll(".action-pill").forEach((x) => x.classList.remove("active"));
        eb.classList.add("active");
        renderStreams(ep.streams || []);
      };
      eGrid.appendChild(eb);
    });
  };

  seasons.forEach((sn, idx) => {
    const sb = document.createElement("button");
    sb.className = "action-pill" + (idx === 0 ? " active" : "");
    sb.textContent = sn.name || `الموسم ${idx + 1}`;
    sb.onclick = () => {
      sGrid.querySelectorAll(".action-pill").forEach((x) => x.classList.remove("active"));
      sb.classList.add("active");
      renderEps(sn.episodes || []);
      if (sn.episodes?.[0]) renderStreams(sn.episodes[0].streams || []);
    };
    sGrid.appendChild(sb);
  });

  renderEps(seasons[0].episodes || []);
}

function playStream(stream) {
  const video = document.getElementById("videoPlayer");
  if (!video || !stream?.url) return;

  if (state.hlsInstance) {
    state.hlsInstance.destroy();
    state.hlsInstance = null;
  }

  if (stream.type === "hls" && window.Hls && Hls.isSupported()) {
    const hls = new Hls();
    hls.loadSource(stream.url);
    hls.attachMedia(video);
    hls.on(Hls.Events.MANIFEST_PARSED, () => video.play().catch(() => {}));
    state.hlsInstance = hls;
  } else {
    video.src = stream.url;
    video.play().catch(() => {});
  }
}

function closeModal() {
  if (state.hlsInstance) {
    state.hlsInstance.destroy();
    state.hlsInstance = null;
  }
  const video = document.getElementById("videoPlayer");
  if (video) {
    video.pause();
    video.src = "";
  }
  el.detailsModal.classList.add("hidden");
}

let searchTimer = null;
el.searchInput.addEventListener("input", (e) => {
  const val = e.target.value.trim();
  el.clearSearchBtn.classList.toggle("hidden", !val);
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    state.search = val;
    state.page = 1;
    loadItems(false);
  }, 260);
});

el.clearSearchBtn.addEventListener("click", () => {
  el.searchInput.value = "";
  el.clearSearchBtn.classList.add("hidden");
  state.search = "";
  state.page = 1;
  loadItems(false);
});

el.loadMoreBtn.addEventListener("click", () => {
  state.page += 1;
  loadItems(true);
});

el.closeModalBtn.addEventListener("click", closeModal);
el.modalBackdrop.addEventListener("click", closeModal);

init();
