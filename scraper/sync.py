import os
import re
import json
import time
import hashlib
import base64
from datetime import datetime, timezone
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

# Internal upstream connectors (never exposed in public output)
_UPSTREAM_A = base64.b64decode("aHR0cHM6Ly93ZWNpbWEuYmFyL2FwaS5waHA=").decode()
_HEADERS_A = {
    "User-Agent": "okhttp/4.12.0",
    "X-App-Key": "sv_x9k2m7p4q8n3r6t1w5y0z",
    "X-App-Sig": "0de08ec6cd0526dcc699041ed8e6dfb3",
    "X-App-Chk": "cebe2159",
    "X-Device-ID": "3b29c9ef4e872d8a",
    "X-Device-Name": "Samsung SM-S901B",
}

_UPSTREAM_B = base64.b64decode("aHR0cHM6Ly9zaG9mZnJlZS5jYw==").decode()
_KEY_B = "b3ad5e429ee8fc4f4d0654dbd214e851"
_WEB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

# Balanced hourly defaults to keep runs fast, safe, and continuous
MAX_PAGES = int(os.getenv("MAX_PAGES", "5"))
MAX_MOVIES = int(os.getenv("MAX_MOVIES", "70"))
MAX_SERIES = int(os.getenv("MAX_SERIES", "70"))
SYNC_OFFSET = int(os.getenv("SYNC_OFFSET", "0"))

OUT_DIR = os.path.join("public", "data")
ITEMS_DIR = os.path.join(OUT_DIR, "items")
os.makedirs(ITEMS_DIR, exist_ok=True)

session = requests.Session()


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"https?://[^\s]+", "", text)
    text = re.sub(
        r"(?i)(wecima|cima|shoffree|شوف\s*فري|وي\s*سيما|ماي\s*سيما|فاصل|ايجي\s*بست)",
        "",
        text,
    )
    text = re.sub(r"^(مشاهدة وتحميل فيلم|مشاهدة وتحميل مسلسل|فيلم|مسلسل)\s+", "", text).strip()
    text = re.sub(r"\s+(مترجم|مدبلج|اون لاين|كامل|HD|WEB-DL|BluRay)+$", "", text, flags=re.I).strip()
    return re.sub(r"\s{2,}", " ", text)


def make_clean_id(prefix: str, raw_key: str) -> str:
    digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def api_a_get(params: dict):
    try:
        r = session.get(_UPSTREAM_A, params=params, headers=_HEADERS_A, timeout=20)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def resolve_stream_a(real_id: str) -> list:
    data = api_a_get({"action": "stream", "realid": str(real_id)})
    if not isinstance(data, dict):
        return []
    streams = []
    main_url = str(data.get("url") or "").strip()
    ua = str(data.get("user_agent") or "okhttp/4.12.0").strip()
    if main_url.startswith("http"):
        streams.append({
            "label": "سيرفر 1 - FHD",
            "url": main_url,
            "type": "hls" if ".m3u8" in main_url.lower() else "mp4",
            "headers": {"User-Agent": ua},
        })
    dl_list = data.get("download_links_list") or []
    for entry in dl_list:
        if not isinstance(entry, dict):
            continue
        u = str(entry.get("url") or entry.get("link") or "").strip()
        q = clean_text(str(entry.get("quality") or entry.get("label") or "")) or f"سيرفر {len(streams) + 1}"
        if u.startswith("http") and all(s["url"] != u for s in streams):
            streams.append({
                "label": q,
                "url": u,
                "type": "hls" if ".m3u8" in u.lower() else "mp4",
                "headers": {"User-Agent": ua},
            })
    return streams


def load_existing_catalog() -> dict:
    catalog_path = os.path.join(OUT_DIR, "catalog.json")
    existing = {}
    if os.path.exists(catalog_path):
        try:
            with open(catalog_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and item.get("id"):
                            existing[item["id"]] = item
        except Exception:
            pass
    return existing


def count_by_type(catalog: dict, item_type: str) -> int:
    return sum(1 for item in catalog.values() if isinstance(item, dict) and item.get("type") == item_type)


def save_item_detail(detail_doc: dict):
    with open(os.path.join(ITEMS_DIR, f"{detail_doc['id']}.json"), "w", encoding="utf-8") as df:
        json.dump(detail_doc, df, ensure_ascii=False, separators=(",", ":"))


def harvest_upstream_a(catalog: dict, sections_map: dict, added_counts: dict):
    cats = api_a_get({"action": "categories"}) or []
    cat_lookup = {}
    if isinstance(cats, list):
        for c in cats:
            if not isinstance(c, dict):
                continue
            slug = str(c.get("slug") or c.get("id") or "").strip()
            name = clean_text(str(c.get("name") or c.get("title") or ""))
            if slug and name:
                cat_lookup[slug] = name
                sections_map.setdefault(name, {"id": make_clean_id("sec", name), "title": name, "count": 0})

    start_page = max(1, (SYNC_OFFSET // 40) + 1)
    end_page = start_page + MAX_PAGES - 1

    for media_kind in ["movies", "series"]:
        for page in range(start_page, end_page + 1):
            if added_counts["movie"] >= MAX_MOVIES and added_counts["series"] >= MAX_SERIES:
                return

            payload = api_a_get({
                "action": "posts",
                "type": media_kind,
                "page": str(page),
                "per_page": "40",
            })
            if not isinstance(payload, dict):
                break
            posts = payload.get("posts") or []
            if not posts:
                break

            for p in posts:
                if not isinstance(p, dict):
                    continue
                meta = p.get("meta") if isinstance(p.get("meta"), dict) else {}
                s_slug = str(p.get("series_slug") or p.get("serienameslug") or "").strip()
                sn_slug = str(p.get("season_slug") or "").strip()
                is_series = (media_kind == "series") or bool(s_slug or sn_slug or p.get("series_info"))

                kind_key = "series" if is_series else "movie"
                quota_limit = MAX_SERIES if is_series else MAX_MOVIES
                if added_counts[kind_key] >= quota_limit:
                    continue

                raw_title = str(p.get("title") or "")
                title = clean_text(raw_title)
                if not title:
                    continue

                dedup_key = f"series:{s_slug or title.lower()}" if is_series else f"movie:{title.lower()}:{meta.get('year', '')}"
                clean_id = make_clean_id("tv" if is_series else "mv", dedup_key)
                if clean_id in catalog:
                    continue

                poster = str(p.get("thumbnail") or meta.get("poster") or "").strip()
                if not poster and isinstance(p.get("series_info"), dict):
                    poster = str(p["series_info"].get("thumbnail") or "").strip()

                year = str(p.get("release-year") or meta.get("year") or "").strip()
                story = clean_text(str(p.get("story") or meta.get("story") or ""))

                cat_name = "أنمي وكرتون" if any(k in title for k in ["انمي", "أنمي", "كرتون"]) else ("مسلسلات" if is_series else "أفلام")
                post_cats = p.get("categories") or []
                if isinstance(post_cats, list) and post_cats:
                    first_c = post_cats[0]
                    if isinstance(first_c, dict):
                        cn = clean_text(str(first_c.get("name") or ""))
                        if cn:
                            cat_name = cn
                    elif isinstance(first_c, str) and first_c in cat_lookup:
                        cat_name = cat_lookup[first_c]

                seasons_data = []
                streams_data = []

                if is_series:
                    raw_seasons = []
                    if s_slug:
                        s_resp = api_a_get({"action": "seasons", "series_slug": s_slug})
                        if isinstance(s_resp, list):
                            raw_seasons = s_resp
                    if not raw_seasons and sn_slug:
                        raw_seasons = [{"slug": sn_slug, "name": "الموسم 1"}]

                    for s_idx, s_obj in enumerate(raw_seasons[:5]):
                        if not isinstance(s_obj, dict):
                            continue
                        cur_sn_slug = str(s_obj.get("slug") or s_obj.get("season_slug") or "").strip()
                        s_name = clean_text(str(s_obj.get("name") or s_obj.get("title") or "")) or f"الموسم {s_idx + 1}"
                        if not cur_sn_slug:
                            continue

                        ep_payload = api_a_get({
                            "action": "posts",
                            "season_slug": cur_sn_slug,
                            "page": "1",
                            "per_page": "50",
                        })
                        ep_posts = (ep_payload.get("posts") if isinstance(ep_payload, dict) else []) or []
                        episodes_list = []
                        for e_idx, ep in enumerate(ep_posts):
                            if not isinstance(ep, dict):
                                continue
                            ep_meta = ep.get("meta") if isinstance(ep.get("meta"), dict) else {}
                            ep_num_raw = str(ep_meta.get("number") or (e_idx + 1))
                            ep_num = int(ep_num_raw) if ep_num_raw.isdigit() else (e_idx + 1)
                            ep_rid = str(ep.get("realid") or ep.get("id") or "")
                            ep_streams = resolve_stream_a(ep_rid) if ep_rid else []
                            episodes_list.append({
                                "id": make_clean_id("ep", f"{clean_id}:{s_idx}:{ep_num}"),
                                "number": ep_num,
                                "title": f"الحلقة {ep_num}",
                                "streams": ep_streams,
                            })
                        episodes_list.sort(key=lambda x: x["number"])
                        if episodes_list:
                            seasons_data.append({
                                "name": s_name,
                                "episodes": episodes_list,
                            })
                else:
                    rid = str(p.get("realid") or p.get("id") or "")
                    streams_data = resolve_stream_a(rid) if rid else []

                has_playable = bool(streams_data) or any(
                    bool(ep.get("streams")) for sn in seasons_data for ep in sn.get("episodes", [])
                )
                if not has_playable:
                    continue

                item_summary = {
                    "id": clean_id,
                    "title": title,
                    "poster": poster,
                    "year": year,
                    "type": kind_key,
                    "category": cat_name,
                }
                catalog[clean_id] = item_summary
                added_counts[kind_key] += 1

                save_item_detail({
                    **item_summary,
                    "story": story or "لا يوجد وصف متاح لهذا العمل.",
                    "seasons": seasons_data,
                    "streams": streams_data,
                })

                time.sleep(0.06)


def harvest_upstream_b(catalog: dict, added_counts: dict):
    start_page = max(1, (SYNC_OFFSET // 30) + 1)
    end_page = start_page + min(MAX_PAGES, 3) - 1

    for page in range(start_page, end_page + 1):
        if added_counts["movie"] >= MAX_MOVIES:
            break

        url = f"{_UPSTREAM_B}/movies" if page == 1 else f"{_UPSTREAM_B}/movies/page/{page}"
        try:
            r = session.get(url, headers={"User-Agent": _WEB_UA, "Referer": _UPSTREAM_B}, timeout=20)
            if r.status_code != 200:
                break
        except Exception:
            break

        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.select('a[href*="/movie/"]'):
            if added_counts["movie"] >= MAX_MOVIES:
                break

            href = (a.get("href") or "").strip()
            if not href.startswith("http"):
                href = urljoin(_UPSTREAM_B, href)
            img = a.find("img")
            raw_t = (img.get("alt") if img else "") or a.get("title") or a.get_text(" ", strip=True)
            title = clean_text(raw_t)
            if not title or len(title) < 2:
                continue

            year_m = re.search(r"\((\d{4})\)", raw_t)
            year = year_m.group(1) if year_m else ""
            clean_id = make_clean_id("mv", f"movie:{title.lower()}:{year}")
            if clean_id in catalog:
                continue

            poster = ""
            if img:
                poster = (img.get("data-src") or img.get("src") or "").strip()

            try:
                ir = session.get(href, headers={"User-Agent": _WEB_UA, "Referer": _UPSTREAM_B}, timeout=20)
                m_path = re.search(r"/streem/watch/(movie/\d+)", ir.text) or re.search(r"/download/(movie/\d+)", ir.text)
                if not m_path:
                    continue
                watch_path = m_path.group(1)
                src_url = f"{_UPSTREAM_B}/streem/sources/{watch_path}"
                ref_url = f"{_UPSTREAM_B}/streem/watch/{watch_path}"
                streams = []
                for srv in range(1, 4):
                    sr = session.post(
                        src_url,
                        data={"key": _KEY_B, "server": str(srv)},
                        headers={"User-Agent": _WEB_UA, "Referer": ref_url, "X-Requested-With": "XMLHttpRequest"},
                        timeout=15,
                    )
                    if sr.status_code != 200:
                        continue
                    js = sr.json()
                    if str(js.get("server_status", "")).lower() != "online":
                        continue
                    for s_obj in (js.get("sources") or []):
                        f_url = str(s_obj.get("file") or "").strip()
                        lbl = clean_text(str(s_obj.get("label") or "")) or f"سيرفر {len(streams) + 1}"
                        if f_url.startswith("http"):
                            streams.append({
                                "label": lbl,
                                "url": f_url,
                                "type": "hls" if ".m3u8" in f_url.lower() else "mp4",
                                "headers": {"User-Agent": _WEB_UA, "Referer": ref_url},
                            })
                    if streams:
                        break
                if not streams:
                    continue

                story_m = re.search(r'<meta[^>]+(?:property|name)=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']', ir.text, re.I)
                story = clean_text(story_m.group(1)) if story_m else "لا يوجد وصف متاح لهذا العمل."

                item_summary = {
                    "id": clean_id,
                    "title": title,
                    "poster": poster,
                    "year": year,
                    "type": "movie",
                    "category": "أفلام",
                }
                catalog[clean_id] = item_summary
                added_counts["movie"] += 1

                save_item_detail({
                    **item_summary,
                    "story": story,
                    "seasons": [],
                    "streams": streams,
                })
            except Exception:
                continue


def main():
    catalog = load_existing_catalog()
    sections_map = {}
    added_counts = {"movie": 0, "series": 0}

    harvest_upstream_a(catalog, sections_map, added_counts)
    harvest_upstream_b(catalog, added_counts)

    items_list = list(catalog.values())
    movies_count = count_by_type(catalog, "movie")
    series_count = count_by_type(catalog, "series")

    cat_counts = {}
    for x in items_list:
        c = x.get("category") or ("مسلسلات" if x.get("type") == "series" else "أفلام")
        cat_counts[c] = cat_counts.get(c, 0) + 1

    sections = [
        {"id": "all", "title": "الكل", "count": len(items_list), "filterType": "all", "category": ""},
        {"id": "movies", "title": "الأفلام", "count": movies_count, "filterType": "movie", "category": ""},
        {"id": "series", "title": "المسلسلات", "count": series_count, "filterType": "series", "category": ""},
    ]
    for cat_name, cnt in sorted(cat_counts.items(), key=lambda kv: kv[1], reverse=True):
        if cat_name not in ("أفلام", "مسلسلات"):
            sections.append({
                "id": make_clean_id("cat", cat_name),
                "title": cat_name,
                "count": cnt,
                "filterType": "category",
                "category": cat_name,
            })

    meta_summary = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stats": {
            "total": len(items_list),
            "movies": movies_count,
            "series": series_count,
        },
        "sections": sections,
    }

    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as mf:
        json.dump(meta_summary, mf, ensure_ascii=False, separators=(",", ":"))

    with open(os.path.join(OUT_DIR, "catalog.json"), "w", encoding="utf-8") as cf:
        json.dump(items_list, cf, ensure_ascii=False, separators=(",", ":"))

    print(
        f"Sync complete: total={len(items_list)}, movies={movies_count}, series={series_count} "
        f"(added this run: movies={added_counts['movie']}, series={added_counts['series']})"
    )


if __name__ == "__main__":
    main()
