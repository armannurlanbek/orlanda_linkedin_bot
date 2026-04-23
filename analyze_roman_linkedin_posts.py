import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


DEFAULT_INPUT = "roman_linkedin_posts_json.json"
DEFAULT_OUT_DIR = "analysis_output"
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
    # Prefer explicit string date if present.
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
        # LinkedIn timestamps here look like ms since epoch.
        if ts_i > 10_000_000_000:
            ts_i = ts_i / 1000.0
        return datetime.fromtimestamp(ts_i, tz=timezone.utc)
    return None


def _month_key(dt: datetime | None) -> str:
    if not dt:
        return "unknown"
    return f"{dt.year:04d}-{dt.month:02d}"


def _text_preview(text: str, limit: int = 140) -> str:
    t = (text or "").replace("\r\n", "\n").replace("\n", " ").strip()
    if len(t) <= limit:
        return t
    return t[: limit - 1].rstrip() + "…"


@dataclass(frozen=True)
class FlatPost:
    idx: int
    full_urn: str
    activity_urn: str
    posted_at_iso: str
    month: str
    post_type: str
    media_type: str
    url: str
    text_len: int
    total_reactions: int
    comments: int
    reposts: int
    like: int
    love: int
    support: int
    insight: int
    celebrate: int
    funny: int

    @property
    def engagement(self) -> int:
        # Simple engagement score: total reactions + comments + reposts
        return self.total_reactions + self.comments + self.reposts


def flatten_posts(posts: list[dict]) -> list[FlatPost]:
    out: list[FlatPost] = []
    for i, p in enumerate(posts):
        dt = _parse_dt(p)
        posted_at_iso = dt.isoformat() if dt else ""

        stats = p.get("stats") if isinstance(p.get("stats"), dict) else {}
        media = p.get("media") if isinstance(p.get("media"), dict) else {}
        urn = p.get("urn") if isinstance(p.get("urn"), dict) else {}

        text = p.get("text") if isinstance(p.get("text"), str) else ""

        out.append(
            FlatPost(
                idx=i,
                full_urn=str(p.get("full_urn") or ""),
                activity_urn=str(urn.get("activity_urn") or ""),
                posted_at_iso=posted_at_iso,
                month=_month_key(dt),
                post_type=str(p.get("post_type") or "unknown"),
                media_type=str(media.get("type") or "unknown"),
                url=str(p.get("url") or ""),
                text_len=len(text),
                total_reactions=_safe_int(stats.get("total_reactions")),
                comments=_safe_int(stats.get("comments")),
                reposts=_safe_int(stats.get("reposts")),
                like=_safe_int(stats.get("like")),
                love=_safe_int(stats.get("love")),
                support=_safe_int(stats.get("support")),
                insight=_safe_int(stats.get("insight")),
                celebrate=_safe_int(stats.get("celebrate")),
                funny=_safe_int(stats.get("funny")),
            )
        )
    return out


def _mean(values: Iterable[int]) -> float:
    vals = list(values)
    if not vals:
        return 0.0
    return sum(vals) / len(vals)


def _median(values: list[int]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2 == 1:
        return float(s[mid])
    return (s[mid - 1] + s[mid]) / 2.0


def compute_report(posts_raw: list[dict], flat: list[FlatPost], top_n: int) -> dict[str, Any]:
    engagement = [p.engagement for p in flat]
    reactions = [p.total_reactions for p in flat]
    comments = [p.comments for p in flat]
    reposts = [p.reposts for p in flat]

    by_month: dict[str, dict[str, Any]] = defaultdict(lambda: {"count": 0, "engagement_sum": 0})
    by_post_type: dict[str, dict[str, Any]] = defaultdict(lambda: {"count": 0, "engagement_sum": 0})
    by_media_type: dict[str, dict[str, Any]] = defaultdict(lambda: {"count": 0, "engagement_sum": 0})

    reaction_mix_total = Counter()

    for p in flat:
        by_month[p.month]["count"] += 1
        by_month[p.month]["engagement_sum"] += p.engagement

        by_post_type[p.post_type]["count"] += 1
        by_post_type[p.post_type]["engagement_sum"] += p.engagement

        by_media_type[p.media_type]["count"] += 1
        by_media_type[p.media_type]["engagement_sum"] += p.engagement

        reaction_mix_total.update(
            {
                "like": p.like,
                "love": p.love,
                "support": p.support,
                "insight": p.insight,
                "celebrate": p.celebrate,
                "funny": p.funny,
            }
        )

    def finalize_groups(groups: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for k, v in groups.items():
            cnt = v["count"]
            total = v["engagement_sum"]
            out[k] = {
                "count": cnt,
                "engagement_sum": total,
                "engagement_avg": (total / cnt) if cnt else 0.0,
            }
        return dict(sorted(out.items(), key=lambda kv: (kv[0] == "unknown", kv[0])))

    top_by_engagement = sorted(flat, key=lambda p: (p.engagement, p.total_reactions, p.comments, p.reposts), reverse=True)[
        : max(1, top_n)
    ]
    top_by_reactions = sorted(flat, key=lambda p: (p.total_reactions, p.comments, p.reposts), reverse=True)[: max(1, top_n)]
    top_by_comments = sorted(flat, key=lambda p: (p.comments, p.total_reactions, p.reposts), reverse=True)[: max(1, top_n)]

    def to_top_entry(p: FlatPost) -> dict[str, Any]:
        raw_text = posts_raw[p.idx].get("text") if isinstance(posts_raw[p.idx].get("text"), str) else ""
        return {
            "posted_at": p.posted_at_iso,
            "month": p.month,
            "post_type": p.post_type,
            "media_type": p.media_type,
            "engagement": p.engagement,
            "total_reactions": p.total_reactions,
            "comments": p.comments,
            "reposts": p.reposts,
            "url": p.url,
            "text_preview": _text_preview(raw_text, limit=220),
            "full_urn": p.full_urn,
        }

    return {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "input_posts": len(flat),
        "overall": {
            "engagement_sum": sum(engagement),
            "engagement_avg": _mean(engagement),
            "engagement_median": _median(engagement),
            "reactions_sum": sum(reactions),
            "reactions_avg": _mean(reactions),
            "comments_sum": sum(comments),
            "comments_avg": _mean(comments),
            "reposts_sum": sum(reposts),
            "reposts_avg": _mean(reposts),
            "engagement_p90": float(sorted(engagement)[max(0, math.ceil(0.9 * len(engagement)) - 1)]) if engagement else 0.0,
        },
        "reaction_mix_total": dict(reaction_mix_total),
        "by_month": finalize_groups(by_month),
        "by_post_type": finalize_groups(by_post_type),
        "by_media_type": finalize_groups(by_media_type),
        "top_posts": {
            "by_engagement": [to_top_entry(p) for p in top_by_engagement],
            "by_reactions": [to_top_entry(p) for p in top_by_reactions],
            "by_comments": [to_top_entry(p) for p in top_by_comments],
        },
    }


def filter_posts(flat: list[FlatPost], exclude_post_types: set[str]) -> list[FlatPost]:
    if not exclude_post_types:
        return flat
    exclude = {t.strip().lower() for t in exclude_post_types if t and t.strip()}
    if not exclude:
        return flat
    return [p for p in flat if (p.post_type or "").strip().lower() not in exclude]


def _sorted_months(month_keys: Iterable[str]) -> list[str]:
    # Months are in YYYY-MM format; keep "unknown" at the end.
    keys = set(month_keys)
    known = sorted([k for k in keys if k != "unknown"])
    if "unknown" in keys:
        known.append("unknown")
    return known


def write_monthly_graphs(report: dict[str, Any], out_dir: Path) -> list[Path]:
    """
    Writes PNG charts if matplotlib is available.
    Returns the list of written paths (may be empty if matplotlib isn't installed).
    """
    try:
        import matplotlib.pyplot as plt  # type: ignore
    except Exception:
        return []

    out_dir.mkdir(parents=True, exist_ok=True)

    by_month = report.get("by_month", {}) or {}
    months = _sorted_months(by_month.keys())
    counts = [int(by_month[m]["count"]) for m in months]
    engagement_sum = [int(by_month[m]["engagement_sum"]) for m in months]
    engagement_avg = [float(by_month[m]["engagement_avg"]) for m in months]

    written: list[Path] = []

    # Chart 1: posts count vs engagement sum
    fig, ax1 = plt.subplots(figsize=(12, 5))
    x = list(range(len(months)))
    ax1.bar(x, counts, alpha=0.6, color="#4e79a7", label="Posts (count)")
    ax1.set_ylabel("Posts (count)")
    ax1.set_xlabel("Month")
    ax1.set_xticks(x)
    ax1.set_xticklabels(months, rotation=45, ha="right")

    ax2 = ax1.twinx()
    ax2.plot(x, engagement_sum, color="#f28e2b", linewidth=2.0, marker="o", label="Engagement (sum)")
    ax2.set_ylabel("Engagement (sum)")

    fig.suptitle("Monthly: Posts count vs Engagement sum")
    fig.tight_layout()
    p1 = out_dir / "monthly_posts_vs_engagement_sum.png"
    fig.savefig(p1, dpi=160)
    plt.close(fig)
    written.append(p1)

    # Chart 2: posts count vs engagement average
    fig, ax1 = plt.subplots(figsize=(12, 5))
    ax1.bar(x, counts, alpha=0.6, color="#4e79a7", label="Posts (count)")
    ax1.set_ylabel("Posts (count)")
    ax1.set_xlabel("Month")
    ax1.set_xticks(x)
    ax1.set_xticklabels(months, rotation=45, ha="right")

    ax2 = ax1.twinx()
    ax2.plot(x, engagement_avg, color="#59a14f", linewidth=2.0, marker="o", label="Engagement (avg)")
    ax2.set_ylabel("Engagement (avg per post)")

    fig.suptitle("Monthly: Posts count vs Engagement average")
    fig.tight_layout()
    p2 = out_dir / "monthly_posts_vs_engagement_avg.png"
    fig.savefig(p2, dpi=160)
    plt.close(fig)
    written.append(p2)

    return written


def write_flat_csv(flat: list[FlatPost], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "idx",
        "posted_at_iso",
        "month",
        "post_type",
        "media_type",
        "text_len",
        "total_reactions",
        "comments",
        "reposts",
        "engagement",
        "like",
        "love",
        "support",
        "insight",
        "celebrate",
        "funny",
        "url",
        "full_urn",
        "activity_urn",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for p in flat:
            w.writerow(
                {
                    "idx": p.idx,
                    "posted_at_iso": p.posted_at_iso,
                    "month": p.month,
                    "post_type": p.post_type,
                    "media_type": p.media_type,
                    "text_len": p.text_len,
                    "total_reactions": p.total_reactions,
                    "comments": p.comments,
                    "reposts": p.reposts,
                    "engagement": p.engagement,
                    "like": p.like,
                    "love": p.love,
                    "support": p.support,
                    "insight": p.insight,
                    "celebrate": p.celebrate,
                    "funny": p.funny,
                    "url": p.url,
                    "full_urn": p.full_urn,
                    "activity_urn": p.activity_urn,
                }
            )


def write_markdown(report: dict[str, Any], out_path: Path, top_n: int) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    overall = report["overall"]

    def fmt_f(x: float) -> str:
        return f"{x:.2f}"

    lines: list[str] = []
    lines.append("# Roman LinkedIn Posts — Stats Analysis")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{report['generated_at']}`")
    lines.append(f"- Posts analyzed: **{report['input_posts']}**")
    excluded = report.get("excluded_post_types", [])
    if excluded:
        lines.append(f"- Excluded post types: `{', '.join(excluded)}`")
    lines.append("")
    lines.append("## Overall")
    lines.append("")
    lines.append(f"- Engagement (reactions+comments+reposts) sum: **{overall['engagement_sum']}**")
    lines.append(f"- Engagement avg / median / p90: **{fmt_f(overall['engagement_avg'])}** / **{fmt_f(overall['engagement_median'])}** / **{fmt_f(overall['engagement_p90'])}**")
    lines.append(f"- Reactions sum / avg: **{overall['reactions_sum']}** / **{fmt_f(overall['reactions_avg'])}**")
    lines.append(f"- Comments sum / avg: **{overall['comments_sum']}** / **{fmt_f(overall['comments_avg'])}**")
    lines.append(f"- Reposts sum / avg: **{overall['reposts_sum']}** / **{fmt_f(overall['reposts_avg'])}**")
    lines.append("")

    lines.append("## Reaction mix (total)")
    lines.append("")
    mix = report.get("reaction_mix_total", {})
    for k in ["like", "love", "support", "insight", "celebrate", "funny"]:
        lines.append(f"- {k}: **{mix.get(k, 0)}**")
    lines.append("")

    def table_section(title: str, rows: dict[str, dict[str, Any]]) -> None:
        lines.append(f"## {title}")
        lines.append("")
        lines.append("| Group | Posts | Engagement sum | Engagement avg |")
        lines.append("|---|---:|---:|---:|")
        for k, v in rows.items():
            lines.append(f"| {k} | {v['count']} | {v['engagement_sum']} | {fmt_f(v['engagement_avg'])} |")
        lines.append("")

    table_section("By month", report["by_month"])
    table_section("By post type", report["by_post_type"])
    table_section("By media type", report["by_media_type"])

    def top_section(title: str, posts: list[dict[str, Any]]) -> None:
        lines.append(f"## Top {top_n} {title}")
        lines.append("")
        for i, p in enumerate(posts, 1):
            lines.append(f"### {i}. Engagement={p['engagement']} (R={p['total_reactions']}, C={p['comments']}, RP={p['reposts']})")
            lines.append(f"- Date (UTC): `{p['posted_at']}`")
            lines.append(f"- Type: `{p['post_type']}` | Media: `{p['media_type']}` | Month: `{p['month']}`")
            if p.get("url"):
                lines.append(f"- URL: `{p['url']}`")
            lines.append(f"- Preview: {p.get('text_preview','')}")
            lines.append("")

    top = report["top_posts"]
    top_section("posts by engagement", top["by_engagement"])
    top_section("posts by reactions", top["by_reactions"])
    top_section("posts by comments", top["by_comments"])

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Analyze LinkedIn posts JSON exported by scraper (computes engagement stats and breakdowns)."
    )
    ap.add_argument(
        "--input",
        default=DEFAULT_INPUT,
        help=f"Path to JSON file (default: {DEFAULT_INPUT})",
    )
    ap.add_argument(
        "--out-dir",
        default=DEFAULT_OUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUT_DIR})",
    )
    ap.add_argument("--top", type=int, default=10, help="Number of top posts to include (default: 10)")
    ap.add_argument(
        "--exclude-post-type",
        action="append",
        default=[],
        help="Exclude posts with this post_type from analysis (can be repeated). Default: exclude 'repost'.",
    )
    ap.add_argument(
        "--include-reposts",
        action="store_true",
        help="Include reposts in analysis (overrides the default exclusion).",
    )
    args = ap.parse_args()

    in_path = Path(args.input)
    if not in_path.is_file():
        # If run from repo root, allow passing just filename and resolve relative to script.
        in_path = (Path(__file__).resolve().parent / args.input).resolve()
    if not in_path.is_file():
        raise SystemExit(f"Input file not found: {args.input}")

    posts = json.loads(in_path.read_text(encoding="utf-8"))
    if not isinstance(posts, list):
        raise SystemExit("Input JSON must be a top-level array of posts.")
    posts = [p for p in posts if isinstance(p, dict)]

    flat_all = flatten_posts(posts)

    exclude_post_types: set[str] = set(args.exclude_post_type or [])
    if not args.include_reposts:
        exclude_post_types |= set(DEFAULT_EXCLUDE_POST_TYPES)

    flat = filter_posts(flat_all, exclude_post_types=exclude_post_types)
    report = compute_report(posts, flat, top_n=max(1, int(args.top)))
    report["excluded_post_types"] = sorted({t for t in exclude_post_types if t})
    report["input_posts_all"] = len(flat_all)

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = (Path(__file__).resolve().parent / out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Export full flat CSV (all posts) + analysis CSV (filtered)
    write_flat_csv(flat_all, out_dir / "posts_flat_all.csv")
    write_flat_csv(flat, out_dir / "posts_flat_analyzed.csv")
    (out_dir / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(report, out_dir / "report.md", top_n=max(1, int(args.top)))
    chart_paths = write_monthly_graphs(report, out_dir)

    # Console summary (high-signal)
    overall = report["overall"]
    excl = report.get("excluded_post_types", [])
    if excl:
        print(f"Excluded post types: {', '.join(excl)}")
    print(f"Posts analyzed: {report['input_posts']} (all posts in file: {report.get('input_posts_all', report['input_posts'])})")
    print(f"Engagement sum/avg/median: {overall['engagement_sum']} / {overall['engagement_avg']:.2f} / {overall['engagement_median']:.2f}")
    print(f"Reactions avg: {overall['reactions_avg']:.2f} | Comments avg: {overall['comments_avg']:.2f} | Reposts avg: {overall['reposts_avg']:.2f}")
    print(f"Wrote: {out_dir / 'posts_flat_all.csv'}")
    print(f"Wrote: {out_dir / 'posts_flat_analyzed.csv'}")
    print(f"Wrote: {out_dir / 'summary.json'}")
    print(f"Wrote: {out_dir / 'report.md'}")
    for p in chart_paths:
        print(f"Wrote: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

