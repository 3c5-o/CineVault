export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);

  const corsHeaders = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-API-Key",
    "Content-Type": "application/json; charset=utf-8"
  };

  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: corsHeaders });
  }

  // Optional API Key protection if API_KEY secret is set in Cloudflare Pages
  if (env.API_KEY) {
    const providedKey = request.headers.get("X-API-Key") || url.searchParams.get("key") || "";
    if (providedKey !== env.API_KEY) {
      return new Response(JSON.stringify({ ok: false, error: "Unauthorized" }), {
        status: 401,
        headers: corsHeaders
      });
    }
  }

  const route = url.pathname.replace(/^\/api\/?/, "").replace(/\/+$/, "");

  const fetchAssetJson = async (assetPath) => {
    const assetUrl = new URL(assetPath, url.origin);
    const resp = await env.ASSETS.fetch(new Request(assetUrl.toString()));
    if (!resp.ok) return null;
    return await resp.json();
  };

  try {
    // 1. GET /api/stats -> returns movie/series/total counts and sections
    if (route === "" || route === "stats" || route === "sections") {
      const meta = await fetchAssetJson("/data/meta.json");
      return new Response(JSON.stringify({ ok: true, ...(meta || {}) }), {
        headers: { ...corsHeaders, "Cache-Control": "public, max-age=300" }
      });
    }

    // 2. GET /api/items?type=all|movie|series&category=...&q=...&page=1&limit=30
    if (route === "items" || route === "search") {
      const catalog = (await fetchAssetJson("/data/catalog.json")) || [];
      const type = (url.searchParams.get("type") || "all").toLowerCase();
      const category = (url.searchParams.get("category") || "").trim();
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      const page = Math.max(1, parseInt(url.searchParams.get("page") || "1", 10));
      const limit = Math.min(100, Math.max(1, parseInt(url.searchParams.get("limit") || "30", 10)));

      let filtered = catalog;

      if (type === "movie" || type === "series") {
        filtered = filtered.filter((item) => item.type === type);
      } else if (type === "category" && category) {
        filtered = filtered.filter((item) => item.category === category);
      }

      if (q) {
        filtered = filtered.filter(
          (item) =>
            (item.title && item.title.toLowerCase().includes(q)) ||
            (item.year && item.year.includes(q)) ||
            (item.category && item.category.toLowerCase().includes(q))
        );
      }

      const total = filtered.length;
      const start = (page - 1) * limit;
      const paged = filtered.slice(start, start + limit);

      return new Response(
        JSON.stringify({
          ok: true,
          total,
          page,
          limit,
          hasMore: start + limit < total,
          items: paged
        }),
        { headers: { ...corsHeaders, "Cache-Control": "public, max-age=300" } }
      );
    }

    // 3. GET /api/details?id=mv_xxxx
    if (route === "details") {
      const id = (url.searchParams.get("id") || "").replace(/[^a-zA-Z0-9_-]/g, "");
      if (!id) {
        return new Response(JSON.stringify({ ok: false, error: "Missing id" }), {
          status: 400,
          headers: corsHeaders
        });
      }
      const doc = await fetchAssetJson(`/data/items/${id}.json`);
      if (!doc) {
        return new Response(JSON.stringify({ ok: false, error: "Not found" }), {
          status: 404,
          headers: corsHeaders
        });
      }
      return new Response(JSON.stringify({ ok: true, item: doc }), {
        headers: { ...corsHeaders, "Cache-Control": "public, max-age=600" }
      });
    }

    return new Response(JSON.stringify({ ok: false, error: "Endpoint not found" }), {
      status: 404,
      headers: corsHeaders
    });
  } catch (err) {
    return new Response(JSON.stringify({ ok: false, error: "Internal Server Error" }), {
      status: 500,
      headers: corsHeaders
    });
  }
}
