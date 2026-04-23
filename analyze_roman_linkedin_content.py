import argparse
import csv
import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from openai import OpenAI
from dotenv import load_dotenv
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import normalize
from sklearn.feature_extraction.text import TfidfVectorizer


DEFAULT_INPUT = "roman_linkedin_posts_json.json"
DEFAULT_OUT_DIR = "content_analysis_output"
DEFAULT_EXCLUDE_POST_TYPES = {"repost"}


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        if isinstance(value, bool):
            return int(value)
        return int(value)
    except Exception:
        return default


def _get(d: dict, *path: str, default: Any = None) -> Any:
    cur: Any = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def _parse_dt(post: dict) -> datetime | None:
    s = _get(post, "posted_at", "date")
    if isinstance(s, str) and s.strip():
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(s.strip(), fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
    ts = _get(post, "posted_at", "timestamp")
    ts_i = _safe_int(ts, default=0)
    if ts_i > 0:
        if ts_i > 10_000_000_000:
            ts_i = ts_i / 1000.0
        return datetime.fromtimestamp(ts_i, tz=timezone.utc)
    return None


def _month_key(dt: datetime | None) -> str:
    if not dt:
        return "unknown"
    return f"{dt.year:04d}-{dt.month:02d}"


def _text_preview(text: str, limit: int = 320) -> str:
    t = (text or "").replace("\r\n", "\n").replace("\n", " ").strip()
    if len(t) <= limit:
        return t
    return t[: limit - 1].rstrip() + "…"


def _sha256_str(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _extract_json_object(s: str) -> dict[str, Any]:
    s = (s or "").strip()
    if not s:
        raise ValueError("Empty model response")
    if s.startswith("{") and s.endswith("}"):
        return json.loads(s)
    m = re.search(r"\{[\s\S]*\}", s)
    if not m:
        raise ValueError("No JSON object found in model response")
    return json.loads(m.group(0))


@dataclass(frozen=True)
class ContentDoc:
    idx: int
    full_urn: str
    activity_urn: str
    posted_at_iso: str
    month: str
    post_type: str
    media_type: str
    url: str
    engagement: int
    reactions: int
    comments: int
    reposts: int
    text: str

    @property
    def cache_key(self) -> str:
        basis = "\n".join(
            [
                self.full_urn,
                self.activity_urn,
                self.posted_at_iso,
                self.post_type,
                self.media_type,
                self.url,
                self.text,
            ]
        )
        return _sha256_str(basis)


def _load_posts(path: Path) -> list[dict]:
    posts = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(posts, list):
        raise SystemExit("Input JSON must be a top-level array of posts.")
    return [p for p in posts if isinstance(p, dict)]


def _to_docs(posts: list[dict]) -> list[ContentDoc]:
    docs: list[ContentDoc] = []
    for i, p in enumerate(posts):
        text = p.get("text") if isinstance(p.get("text"), str) else ""
        if not text.strip():
            continue
        dt = _parse_dt(p)
        posted_at_iso = dt.isoformat() if dt else ""
        stats = p.get("stats") if isinstance(p.get("stats"), dict) else {}
        media = p.get("media") if isinstance(p.get("media"), dict) else {}
        urn = p.get("urn") if isinstance(p.get("urn"), dict) else {}

        reactions = _safe_int(stats.get("total_reactions"))
        comments = _safe_int(stats.get("comments"))
        reposts = _safe_int(stats.get("reposts"))
        engagement = reactions + comments + reposts

        docs.append(
            ContentDoc(
                idx=i,
                full_urn=str(p.get("full_urn") or ""),
                activity_urn=str(urn.get("activity_urn") or ""),
                posted_at_iso=posted_at_iso,
                month=_month_key(dt),
                post_type=str(p.get("post_type") or "unknown"),
                media_type=str(media.get("type") or "unknown"),
                url=str(p.get("url") or ""),
                engagement=engagement,
                reactions=reactions,
                comments=comments,
                reposts=reposts,
                text=text,
            )
        )
    return docs


def _filter_docs(
    docs: list[ContentDoc],
    exclude_post_types: set[str],
    start: datetime | None,
    end: datetime | None,
) -> list[ContentDoc]:
    exclude = {t.strip().lower() for t in exclude_post_types if t and t.strip()}

    out: list[ContentDoc] = []
    for d in docs:
        if exclude and (d.post_type or "").strip().lower() in exclude:
            continue
        if (start or end) and d.posted_at_iso:
            try:
                dt = datetime.fromisoformat(d.posted_at_iso)
            except ValueError:
                dt = None
            if dt:
                if start and dt < start:
                    continue
                if end and dt > end:
                    continue
        out.append(d)
    return out


def _parse_date_arg(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    raise SystemExit(f"Invalid date: {s}. Use YYYY-MM-DD (or YYYY-MM-DD HH:MM:SS).")


def _get_openai_key_optional(cli_key: str | None) -> str | None:
    if cli_key and cli_key.strip():
        return cli_key.strip()
    env_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if env_key:
        return env_key
    return None


def _batched(it: list[Any], batch_size: int) -> Iterable[list[Any]]:
    for i in range(0, len(it), max(1, batch_size)):
        yield it[i : i + max(1, batch_size)]


def _load_embedding_cache(path: Path) -> dict[str, list[float]]:
    if not path.is_file():
        return {}
    cache: dict[str, list[float]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        k = obj.get("k")
        v = obj.get("v")
        if isinstance(k, str) and isinstance(v, list):
            cache[k] = [float(x) for x in v]
    return cache


def _append_embedding_cache(path: Path, items: list[tuple[str, list[float]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for k, v in items:
            f.write(json.dumps({"k": k, "v": v}, ensure_ascii=False) + "\n")


def embed_docs(
    client: OpenAI,
    docs: list[ContentDoc],
    *,
    model: str,
    cache_path: Path,
    batch_size: int,
) -> np.ndarray:
    cache = _load_embedding_cache(cache_path)
    vectors: list[list[float] | None] = [None] * len(docs)

    missing: list[tuple[int, str, str]] = []
    for i, d in enumerate(docs):
        ck = d.cache_key
        if ck in cache:
            vectors[i] = cache[ck]
        else:
            missing.append((i, ck, d.text))

    for batch in _batched(missing, batch_size=batch_size):
        inputs = [t for (_, _, t) in batch]
        resp = client.embeddings.create(model=model, input=inputs)
        new_items: list[tuple[str, list[float]]] = []
        for (i, ck, _), item in zip(batch, resp.data, strict=True):
            vec = [float(x) for x in item.embedding]
            vectors[i] = vec
            new_items.append((ck, vec))
        _append_embedding_cache(cache_path, new_items)

    if any(v is None for v in vectors):
        raise RuntimeError("Embedding cache/requests failed; missing vectors remain.")

    mat = np.array([v for v in vectors if v is not None], dtype=np.float32)
    return mat


def tfidf_embed_docs(docs: list[ContentDoc]) -> tuple[np.ndarray, TfidfVectorizer]:
    texts = [d.text for d in docs]
    vec = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 2),
        token_pattern=r"(?u)\b\w+\b",
        min_df=2,
        max_features=80_000,
    )
    X = vec.fit_transform(texts)
    return X.astype(np.float32).toarray(), vec


def _theme_keywords_from_tfidf_centroid(
    vec: TfidfVectorizer, centroid: np.ndarray, *, top_n: int
) -> list[str]:
    feats = vec.get_feature_names_out()
    idxs = np.argsort(centroid)[::-1][: max(1, int(top_n))]
    kws: list[str] = []
    for i in idxs.tolist():
        s = str(feats[int(i)]).strip()
        if s and s not in kws:
            kws.append(s)
    return kws


def pick_k(emb: np.ndarray, k_min: int, k_max: int, seed: int) -> int:
    n = int(emb.shape[0])
    if n < 3:
        return 1
    k_max = min(k_max, n - 1)
    k_min = min(max(2, k_min), k_max)

    X = normalize(emb, norm="l2")
    best_k = k_min
    best_score = -1.0
    for k in range(k_min, k_max + 1):
        km = KMeans(n_clusters=k, n_init="auto", random_state=seed)
        labels = km.fit_predict(X)
        try:
            score = float(silhouette_score(X, labels, metric="cosine"))
        except Exception:
            score = -1.0
        if score > best_score:
            best_k = k
            best_score = score
    return best_k


def cluster_embeddings(emb: np.ndarray, *, k: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    if k <= 1 or emb.shape[0] < 2:
        labels = np.zeros((emb.shape[0],), dtype=np.int32)
        centers = np.mean(emb, axis=0, keepdims=True)
        return labels, centers
    X = normalize(emb, norm="l2")
    km = KMeans(n_clusters=k, n_init="auto", random_state=seed)
    labels = km.fit_predict(X).astype(np.int32)
    centers = km.cluster_centers_.astype(np.float32)
    return labels, centers


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _top_representatives(
    docs: list[ContentDoc],
    emb: np.ndarray,
    labels: np.ndarray,
    centers: np.ndarray,
    *,
    cluster_id: int,
    top_n: int,
) -> list[int]:
    idxs = [i for i, lab in enumerate(labels.tolist()) if int(lab) == int(cluster_id)]
    if not idxs:
        return []
    c = centers[int(cluster_id)]

    scored: list[tuple[float, int]] = []
    for i in idxs:
        sim = _cosine_sim(emb[i], c)
        score = (0.7 * sim) + (0.3 * math.log1p(max(0, docs[i].engagement)))
        scored.append((score, i))
    scored.sort(reverse=True)
    return [i for _, i in scored[: max(1, top_n)]]


def llm_name_theme(
    client: OpenAI,
    *,
    model: str,
    theme_id: int,
    excerpts: list[dict[str, Any]],
    language: str,
) -> dict[str, Any]:
    prompt = (
        "You are analyzing LinkedIn posts to identify and describe themes.\n"
        f"Return a single JSON object in {language} with keys:\n"
        '- "theme_id" (int)\n'
        '- "name" (short theme name)\n'
        '- "description" (2-4 sentences)\n'
        '- "key_ideas" (array of 4-8 bullet-like strings)\n'
        '- "keywords" (array of 8-20 strings)\n'
        '- "entities" (array of notable entities/places/organizations if present)\n'
        '- "audience" (who this theme is written for)\n'
        '- "typical_structure" (1-2 sentences about how posts are structured)\n'
        "Do not include markdown. Do not include any keys other than the ones listed.\n\n"
        "Here are representative post excerpts for the theme:\n"
        + json.dumps({"theme_id": theme_id, "excerpts": excerpts}, ensure_ascii=False)
    )

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You are a precise JSON-only assistant."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )
    content = (resp.choices[0].message.content or "").strip()
    return _extract_json_object(content)


def llm_write_report(
    client: OpenAI,
    *,
    model: str,
    language: str,
    report_payload: dict[str, Any],
) -> str:
    prompt = (
        "Write a concise but insightful English Markdown report summarizing what Roman writes about on LinkedIn.\n"
        "The input JSON contains themes, stats, and representative excerpts.\n"
        "Requirements:\n"
        "- Use Markdown headings and bullet lists\n"
        "- Start with an Executive Summary\n"
        "- Rank themes by volume and by engagement\n"
        "- For each theme: description, key ideas, recurring entities/places, and 3-7 representative excerpts with date + URL\n"
        "- Include a short section on writing style patterns and typical calls-to-action\n"
        '- Include "What performs well" (compare higher engagement themes/posts vs baseline)\n'
        "Do not invent facts not present in the payload.\n\n"
        f"Language: {language}\n\n"
        "Payload:\n"
        + json.dumps(report_payload, ensure_ascii=False)
    )

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You write high-quality Markdown reports."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )
    return (resp.choices[0].message.content or "").strip() + "\n"


def write_post_theme_map(
    docs: list[ContentDoc],
    theme_names: dict[int, str],
    per_post_themes: list[list[tuple[int, float]]],
    out_path: Path,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "idx",
                "posted_at_iso",
                "month",
                "post_type",
                "media_type",
                "engagement",
                "reactions",
                "comments",
                "reposts",
                "url",
                "theme_ids",
                "theme_names",
                "theme_scores",
                "text_preview",
            ],
        )
        w.writeheader()
        for d, assigns in zip(docs, per_post_themes, strict=True):
            ids = [tid for tid, _ in assigns]
            scores = [float(s) for _, s in assigns]
            names = [theme_names.get(tid, f"Theme {tid}") for tid in ids]
            w.writerow(
                {
                    "idx": d.idx,
                    "posted_at_iso": d.posted_at_iso,
                    "month": d.month,
                    "post_type": d.post_type,
                    "media_type": d.media_type,
                    "engagement": d.engagement,
                    "reactions": d.reactions,
                    "comments": d.comments,
                    "reposts": d.reposts,
                    "url": d.url,
                    "theme_ids": ";".join(str(x) for x in ids),
                    "theme_names": ";".join(names),
                    "theme_scores": ";".join(f"{x:.4f}" for x in scores),
                    "text_preview": _text_preview(d.text, limit=240),
                }
            )


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Analyze Roman LinkedIn posts content (themes/ideas) using OpenAI embeddings + LLM synthesis."
    )
    ap.add_argument("--input", default=DEFAULT_INPUT, help=f"Path to JSON file (default: {DEFAULT_INPUT})")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help=f"Output directory (default: {DEFAULT_OUT_DIR})")
    ap.add_argument("--include-reposts", action="store_true", help="Include reposts (default: excluded)")
    ap.add_argument("--exclude-post-type", action="append", default=[], help="Exclude post_type (repeatable)")
    ap.add_argument("--start", default=None, help="Start date UTC (YYYY-MM-DD)")
    ap.add_argument("--end", default=None, help="End date UTC (YYYY-MM-DD)")
    ap.add_argument("--max-posts", type=int, default=0, help="Limit posts for quick iteration (0=all)")
    ap.add_argument("--k", type=int, default=0, help="Number of themes (0=auto)")
    ap.add_argument("--k-min", type=int, default=6, help="Auto-k min (default: 6)")
    ap.add_argument("--k-max", type=int, default=18, help="Auto-k max (default: 18)")
    ap.add_argument("--embed-model", default="text-embedding-3-small", help="Embedding model")
    ap.add_argument("--synth-model", default="gpt-4o-mini", help="LLM model for naming themes + report")
    ap.add_argument("--api-key", default=None, help="OpenAI API key (optional; otherwise uses OPENAI_API_KEY env var)")
    ap.add_argument("--offline", action="store_true", help="Run without OpenAI (TF-IDF + deterministic theme names)")
    ap.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    ap.add_argument("--embed-batch", type=int, default=64, help="Embedding batch size (default: 64)")
    ap.add_argument("--theme-excerpts", type=int, default=10, help="Representative excerpts per theme (default: 10)")
    args = ap.parse_args()

    load_dotenv(dotenv_path=(Path(__file__).resolve().parent / ".env"), override=False)
    api_key = _get_openai_key_optional(args.api_key)
    client: OpenAI | None = None
    if not args.offline:
        if not api_key:
            raise SystemExit("Missing OpenAI API key. Create .env or pass --api-key, or run with --offline.")
        client = OpenAI(api_key=api_key)

    in_path = Path(args.input)
    if not in_path.is_file():
        in_path = (Path(__file__).resolve().parent / args.input).resolve()
    if not in_path.is_file():
        raise SystemExit(f"Input file not found: {args.input}")

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = (Path(__file__).resolve().parent / out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    posts = _load_posts(in_path)
    docs_all = _to_docs(posts)

    exclude_post_types: set[str] = set(args.exclude_post_type or [])
    if not args.include_reposts:
        exclude_post_types |= set(DEFAULT_EXCLUDE_POST_TYPES)

    start = _parse_date_arg(args.start)
    end = _parse_date_arg(args.end)
    docs = _filter_docs(docs_all, exclude_post_types=exclude_post_types, start=start, end=end)

    if args.max_posts and args.max_posts > 0:
        docs = sorted(docs, key=lambda d: d.posted_at_iso or "", reverse=True)[: int(args.max_posts)]

    if not docs:
        raise SystemExit("No posts left after filtering.")

    tfidf_vec: TfidfVectorizer | None = None
    if args.offline:
        emb, tfidf_vec = tfidf_embed_docs(docs)
        cache_path = None
    else:
        cache_path = out_dir / "embeddings_cache.jsonl"
        emb = embed_docs(
            client,  # type: ignore[arg-type]
            docs,
            model=str(args.embed_model),
            cache_path=cache_path,
            batch_size=max(1, int(args.embed_batch)),
        )

    k = int(args.k)
    if k <= 0:
        k = pick_k(emb, k_min=int(args.k_min), k_max=int(args.k_max), seed=int(args.seed))
    labels, centers = cluster_embeddings(emb, k=k, seed=int(args.seed))

    X = normalize(emb, norm="l2")
    centers_n = centers.astype(np.float32)
    if centers_n.shape[0] > 1:
        centers_n = normalize(centers_n, norm="l2")

    per_post_themes: list[list[tuple[int, float]]] = []
    for i in range(X.shape[0]):
        sims = []
        for tid in range(int(centers_n.shape[0])):
            sims.append((tid, float(np.dot(X[i], centers_n[tid]))))
        sims.sort(key=lambda t: t[1], reverse=True)
        per_post_themes.append(sims[:3])

    theme_ids = sorted({int(x) for x in labels.tolist()})
    theme_summaries: list[dict[str, Any]] = []
    theme_names: dict[int, str] = {}

    for tid in theme_ids:
        rep_idxs = _top_representatives(
            docs, emb, labels, centers_n, cluster_id=tid, top_n=max(5, int(args.theme_excerpts))
        )
        excerpts = [
            {
                "posted_at_iso": docs[i].posted_at_iso,
                "url": docs[i].url,
                "engagement": docs[i].engagement,
                "media_type": docs[i].media_type,
                "text_excerpt": _text_preview(docs[i].text, limit=380),
            }
            for i in rep_idxs
        ]

        if args.offline:
            name_kws: list[str] = []
            if tfidf_vec is not None and centers_n.shape[0] > 0:
                name_kws = _theme_keywords_from_tfidf_centroid(tfidf_vec, centers_n[int(tid)], top_n=10)
            name = " / ".join(name_kws[:3]) if name_kws else f"Theme {tid}"
            theme_json = {
                "theme_id": int(tid),
                "name": name,
                "description": "Offline theme summary (enable OpenAI mode for richer descriptions).",
                "key_ideas": [],
                "keywords": name_kws,
                "entities": [],
                "audience": "",
                "typical_structure": "",
            }
            theme_summaries.append(theme_json)
            theme_names[int(tid)] = name
        else:
            theme_json = llm_name_theme(
                client,  # type: ignore[arg-type]
                model=str(args.synth_model),
                theme_id=int(tid),
                excerpts=excerpts,
                language="English",
            )
            theme_json["theme_id"] = int(tid)
            theme_summaries.append(theme_json)
            if isinstance(theme_json.get("name"), str) and theme_json["name"].strip():
                theme_names[int(tid)] = theme_json["name"].strip()

    by_theme: dict[int, dict[str, Any]] = {int(t): {"count": 0, "engagement_sum": 0} for t in theme_ids}
    for d, assigns in zip(docs, per_post_themes, strict=True):
        for tid, _score in assigns[:1]:
            by_theme[int(tid)]["count"] += 1
            by_theme[int(tid)]["engagement_sum"] += int(d.engagement)

    for tid, v in by_theme.items():
        cnt = int(v["count"])
        total = int(v["engagement_sum"])
        v["engagement_avg"] = (total / cnt) if cnt else 0.0
        v["name"] = theme_names.get(int(tid), f"Theme {tid}")

    themes_sorted_by_volume = sorted(by_theme.items(), key=lambda kv: kv[1]["count"], reverse=True)
    themes_sorted_by_eng = sorted(by_theme.items(), key=lambda kv: kv[1]["engagement_avg"], reverse=True)

    report_payload = {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "input_file": str(in_path),
        "posts_total_in_file": len(posts),
        "docs_with_text": len(docs_all),
        "docs_analyzed": len(docs),
        "excluded_post_types": sorted({t for t in exclude_post_types if t}),
        "date_range": {"start": args.start, "end": args.end},
        "mode": "offline" if args.offline else "openai",
        "models": {"embedding": (None if args.offline else str(args.embed_model)), "synthesis": (None if args.offline else str(args.synth_model))},
        "clustering": {"k": int(k), "seed": int(args.seed)},
        "themes_stats": {
            "by_theme": by_theme,
            "ranked_by_volume": [{"theme_id": int(t), **v} for t, v in themes_sorted_by_volume],
            "ranked_by_engagement_avg": [{"theme_id": int(t), **v} for t, v in themes_sorted_by_eng],
        },
        "themes": theme_summaries,
    }

    (out_dir / "themes.json").write_text(json.dumps(report_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    write_post_theme_map(docs, theme_names=theme_names, per_post_themes=per_post_themes, out_path=out_dir / "post_theme_map.csv")

    if args.offline:
        lines: list[str] = []
        lines.append("# Roman LinkedIn Posts — Content Themes (Offline)")
        lines.append("")
        lines.append(f"- Generated at (UTC): `{report_payload['generated_at']}`")
        lines.append(f"- Posts analyzed: **{report_payload['docs_analyzed']}**")
        lines.append(f"- Mode: **offline** (use OpenAI mode for richer theme descriptions)")
        lines.append("")
        lines.append("## Themes (ranked by volume)")
        lines.append("")
        for row in report_payload["themes_stats"]["ranked_by_volume"]:
            lines.append(
                f"- **{row['name']}** — posts={row['count']}, engagement_avg={row['engagement_avg']:.2f}"
            )
        lines.append("")
        lines.append("## Theme details")
        lines.append("")
        for t in theme_summaries:
            tid = int(t["theme_id"])
            stats = by_theme.get(tid, {})
            lines.append(f"### {t.get('name','Theme')}")
            lines.append("")
            lines.append(f"- theme_id: `{tid}`")
            lines.append(f"- posts: **{int(stats.get('count',0))}**")
            lines.append(f"- engagement_avg: **{float(stats.get('engagement_avg',0.0)):.2f}**")
            kws = t.get("keywords") if isinstance(t.get("keywords"), list) else []
            if kws:
                lines.append(f"- keywords: `{', '.join(str(x) for x in kws[:20])}`")
            lines.append("")
            rep_idxs = _top_representatives(docs, emb, labels, centers_n, cluster_id=tid, top_n=6)
            for i in rep_idxs:
                lines.append(f"- `{docs[i].posted_at_iso}` — `{docs[i].url}`")
                lines.append(f"  - { _text_preview(docs[i].text, limit=260) }")
            lines.append("")
        report_md = "\n".join(lines).rstrip() + "\n"
    else:
        report_md = llm_write_report(
            client,  # type: ignore[arg-type]
            model=str(args.synth_model),
            language="English",
            report_payload=report_payload,
        )
    (out_dir / "themes_report.md").write_text(report_md, encoding="utf-8")

    print(f"Wrote: {out_dir / 'themes.json'}")
    print(f"Wrote: {out_dir / 'post_theme_map.csv'}")
    print(f"Wrote: {out_dir / 'themes_report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

