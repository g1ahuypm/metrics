---
name: trendtrack
description: Pull competitor ads from TrendTrack and decompose them into structured creative intelligence (Ad Intelligence Records — AIR v1.2). Use this whenever the user asks to "pull ads for [brand]", "analyze [brand]'s ads", "show me [brand]'s creative DNA", "find every angle [brand] uses", "shot-by-shot breakdown of [brand]'s videos", "competitor intelligence report on [brand]", "what hooks is [brand] running", "what's [brand] scaling", "decompose these ads", "extract proof elements", "competitor ad teardown", or any variant of competitive ad research, brand creative analysis, hook/angle pattern mining, or creative-data-for-downstream-skills. Works across Meta, TikTok and Google ads. Returns a folder with a searchable HTML gallery, color-coded Excel index, and one structured JSON record per ad that other skills can consume.
---

# trendtrack — Ad Intelligence Records

Turn any competitor's ad library into a structured, queryable intelligence dataset, using TrendTrack's data (Meta + TikTok + Google ads, reach, estimated spend, Ad Rank movement, landing pages and video transcripts).

The data comes from the **TrendTrack MCP connector** (`mcp__TrendTrack__*` tools). No API keys, no Gemini key and no Python install are needed for the pull. The decomposition into AIR records is done by Claude itself. A bundled script (`scripts/build_outputs.py`) turns the records into the gallery and the Excel index.

## When to trigger this skill

Any of these:

- "Pull ads for {brand}"
- "Pull competitor ads"
- "Analyze {brand}'s ad library"
- "Give me {brand}'s creative DNA"
- "What hooks is {brand} running right now?"
- "What is {brand} scaling right now?"
- "Show me {brand}'s shot-by-shot video breakdown"
- "Build a competitive intelligence report on {brand}"
- "Find every angle {brand} is testing"
- "Extract proof elements from these ads"
- "Decompose these ads into AIR records"
- "I want 20 AIR records I can feed to the image-gen skill"

Skip if the user wants:

- Generic web search (use web tools).
- Analyzing only the brand's website (use web fetch, or TrendTrack `get_landing_page` for its ad landing pages).
- Their *own* ad performance data (this is for **competitor** intel).

## Inputs to collect

| Input | Default | Notes |
|---|---|---|
| Brand | (required) | Domain (`ovira.com`), brand name, or Facebook page id. |
| Query phrase | none | Searched in ad copy, e.g. `"curb crave"`. |
| Limit | 20 | Ads to decompose. Confirm with the user before going over 50. |
| Platform | `meta` | `meta`, `tiktok`, `google`, or `all`. |
| Media | mixed | `image`, `video`, or mixed. |
| Status | `active` | `active`, `inactive`, `all`. |
| Ranking | `scaling` | `scaling` (7-day reach growth), `reach`, `longest_running`, `newest`, `rank_movers`. |
| Countries | none | Audience countries, e.g. `US`. |
| Output dir | `./trendtrack_output/<brand>_<YYYYMMDD-HHMM>/` | Created in the current working directory. |

If the user only says "pull ads for X", use the defaults and go. Don't ask a stack of questions.

## Pipeline

### Step 0: Credits check

Call `mcp__TrendTrack__check_credits` once. Tell the user the remaining balance if it's under 10% of the quota, or if the planned pull would use more than the remaining balance. For batches over 50 ads, confirm before pulling.

### Step 1: Resolve the brand

Call `mcp__TrendTrack__lookup` with `q=<brand>`. Keep these from the result:

- `shop_id` and `domain`
- `facebook_page_id` (or several, if the brand runs more than one page)
- `brandtracker_id`, if the brand is already tracked in the workspace

If the lookup is ambiguous (several shops), choose the one whose domain matches exactly. If none matches exactly, show the top 3 and ask which one.

### Step 2: Pull the ads

**Meta (default):** call `mcp__TrendTrack__search_ads`, which returns up to 20 rows per page (so page through for larger limits):

```
search_ads(
  query=<domain>, search_in="domain",        # or tracked_pages=[<facebook_page_id>]
  keywords=<query phrase>,                    # only if the user gave one
  status="active",                            # or inactive / all
  media_type="video" | "image",               # only if restricted
  trend_signal="reach_growth_7d",             # ranking=scaling (default)
  # ranking=reach            -> sort_by="reach"
  # ranking=longest_running  -> trend_signal="longest_running"
  # ranking=newest           -> trend_signal="newest"
  # ranking=rank_movers      -> sort_by="rankDelta7d", order="desc"
  ad_countries={"include": ["US"]},           # only if countries were given
  max_ads_per_brand=0, limit=20, page=N
)
```

If the domain search returns nothing, retry with `search_in="brand"` and the brand name, then with `tracked_pages=[facebook_page_id]`.

**If the brand is tracked** (it has a `brandtracker_id`) and the ranking is `scaling` or `rank_movers`, use `mcp__TrendTrack__get_brandtracker_scaling_ads` instead. It returns the exact Ad Rank table from the app (`ad_rank_window` 7d/14d/30d, `media_type`, `status`, `keywords`, `all_facebook_pages=true` for multi-page brands).

**TikTok:** call `mcp__TrendTrack__search_tiktok_library` with `domain=<domain>` (or `handle=`), `type="ad"`, `sort_by="views"` and `limit`. Each returned item costs 1 credit.

**Google:** call `mcp__TrendTrack__search_google_ads_library` with `query=<brand>` (or `website_id=<shop_id>`), `status="active"`, `sort_by="reach"` and `limit`. Each returned ad costs 1 credit.

Deduplicate by `collationId` when it is present. One creative running as many ad ids is one record, and `source.duplicate_count` keeps the count.

### Step 3: Enrich each ad

For each Meta ad, call `mcp__TrendTrack__scan_ad` with `collation_id=<collationId>` if there is one, otherwise `ad_identifier=<ad id>`. Keep from the result:

- the source-labeled opening hook (from a transcript when available)
- copy framing and creative structure
- the landing page URL
- reach signals, estimated spend and lifetime
- the scaling verdict
- media links

Run up to 5 scans in parallel. For video-heavy brands that are tracked, also call `mcp__TrendTrack__get_brandtracker_transcripts` (with `brandtracker_id`, `time_period="last30d"` and `limit=50`). It returns the full transcript text (`structuredContent.data[].fullText`); match it to ads through their media or ad ids.

Optional, when the user asks for funnel context: call `mcp__TrendTrack__get_landing_page(url=…)` once per **unique** landing page (each call costs 2 credits).

### Step 4: Download the media

In `<out>/media/`, download each ad's `mediaUrl` (fall back to `thumbnailUrl` or `imageUrl`) with `curl -sL`, naming each file `<ad_id>.<ext>`. Do this immediately after the pull, because signed CDN URLs expire. For videos, extract one frame every 2 seconds plus a frame at each scene cut, so you can storyboard the video:

```bash
ffmpeg -loglevel error -i media/<ad_id>.mp4 -vf "select='gt(scene,0.35)+not(mod(n\,60))',scale=640:-1" -vsync vfr media/<ad_id>_f%03d.jpg
ffprobe -v error -show_entries format=duration -of csv=p=0 media/<ad_id>.mp4   # -> video_duration_sec_actual
```

### Step 5: Decompose each ad into an AIR v1.2 record

Look at the image (or the video frames) with the Read tool, together with the TrendTrack copy, the scan and the transcript. Then write `<out>/air_records/<ad_id>.json` following `schema/air_v1.2.schema.json`. Run in batches of 5–10 ads; for large pulls, fan out with subagents, giving each one its slice of ads and the schema path.

Rules that make the records trustworthy:

- **The hook is never null.** Take it in this order: TrendTrack ad copy → on-image text overlay → the first video text card → the transcript's opening line from `scan_ad` or the transcript. Record where it came from in `copy.*_source` / `intelligence.hook_source`, using `trendtrack_field`, `visual_overlay`, `video_text_card`, `video_transcript` or `synthesized`.
- Quote copy, overlays and transcripts **verbatim**. Never paraphrase a hook.
- `claims` must be falsifiable statements that actually appear in the ad, not your interpretation.
- Flag `is_dynamic_template_leak=true` whenever `{{product.name}}`-style or `[PRODUCT]` placeholders show up anywhere, and list the evidence.
- `source.metrics` copies TrendTrack's numbers exactly: reach, 7-day reach delta, estimated spend, days running, current Ad Rank, rank delta, duplicate count and scaling verdict. Use `null` for any number TrendTrack doesn't return. Never estimate one.
- Set `extraction_meta.model` to the model doing the decomposition, `pipeline_version` to `"trendtrack-air-1.2"`, and put any partial failures in `extraction_meta.soft_errors`.

The full contract is in `schema/air_v1.2.schema.json`, and a canonical sample record is in `schema/air_v1.2.example.json`.

### Step 6: Build the gallery and the Excel index

```bash
python3 <skill_dir>/scripts/build_outputs.py <out>
```

This writes `<out>/gallery.html` and `<out>/media_index.xlsx` from every record in `<out>/air_records/`. It needs `openpyxl` (`pip install openpyxl` if it's missing). Run it again any time you add or fix records.

### Step 7: Report back

Give the user:

1. The paths to `gallery.html`, `media_index.xlsx` and `air_records/`.
2. A short pattern read: the top 3 angles, the top 3 hook patterns, the dominant proof types, the format mix, and which ads are scaling hardest (with media links).
3. Optionally, offer to save the best ads to a TrendTrack board. Use `list_boards` and then `add_board_item` with `source_type="meta_ad"` and the ad `id` (`facebook_<digits>`). Create a board only if the user asks for one.

## Resuming / re-running

- The pipeline is idempotent: skip any ad whose `air_records/<ad_id>.json` already exists, unless the user says "force" or "redo".
- To retry failures, rerun steps 3–6 only for the records whose `extraction_meta.soft_errors` is non-empty, or for ads that are missing a record.

## What the agent should know to be helpful

1. **Coverage.** TrendTrack indexes Meta ads globally. Its reach and spend figures come from Meta's EU/UK transparency data, so a US-only ad can be active and have `reach=null`. In that case, rank by `longest_running` or Ad Rank instead of reach. `country="US"` / `ad_countries` filters on the countries an ad targets. `main_countries` only works for EU/UK codes.
2. **Spend is an estimate**: EU/UK reach × CPM (default $9). Present it as "est. EU/UK spend", never as total spend.
3. **Ad Rank** (`currentRank`) is the ad's position among its page's ads as Meta's Ad Library orders them (1 = top). A rising rank (`rankDelta7d`) is the strongest "they're scaling this" signal for non-EU brands.
4. **Collations.** One `collationId` can cover dozens of ad ids (the same creative with different copy or placements). Treat it as one creative and record the count.
5. **Credits.** TikTok and Google ads cost 1 credit per returned item, `get_landing_page` costs 2, and product tools cost 4. `lookup` and `check_credits` are cheap. If a call fails with a plan or credit limit, stop, tell the user which limit it is, and don't retry.
6. **Media links.** Whenever you list ads in an answer, include each ad's media link (`mediaUrl`, otherwise `thumbnailUrl`).

## Troubleshooting

| The user sees… | Do this… |
|---|---|
| TrendTrack tools not available | The TrendTrack connector isn't connected in this session. Ask the user to connect it in Claude's connector settings. |
| `lookup` finds nothing | Try the bare brand name, then `search_advertisers(query=<brand>)`, then `search_shops(query=<domain>, match_mode="exact")`. |
| `search_ads` returns 0 ads | The brand may not run Meta ads right now. Retry with `status="all"`, then try TikTok and Google. |
| Every `reach` is null | It's a non-EU advertiser. Rank by `longest_running` or `rankDelta7d`, and say so in the report. |
| Media URL 404 | The signed URL expired. Rerun `scan_ad` for that ad to get a fresh link. |
| Credit / plan limit error | Stop. Report which limit was hit; it resets with the billing period (`usage_get` shows it). |
| `build_outputs.py` says openpyxl missing | `pip install openpyxl`, then rerun it. |
