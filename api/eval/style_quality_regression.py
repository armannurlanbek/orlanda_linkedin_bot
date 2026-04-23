import json
import subprocess
from dataclasses import dataclass


@dataclass
class ShapeScore:
    first_line_standalone: bool
    hashtags_at_end: bool
    no_markdown: bool

    @property
    def total(self) -> int:
        return int(self.first_line_standalone) + int(self.hashtags_at_end) + int(self.no_markdown)


def _run_sql(sql: str) -> str:
    command = [
        "docker",
        "exec",
        "-e",
        "PGPASSWORD=rag_password",
        "roman_rag_postgres",
        "psql",
        "-U",
        "rag_user",
        "-d",
        "rag_db",
        "-At",
        "-c",
        sql,
    ]
    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (result.stdout or "").strip()


def _score(text: str) -> ShapeScore:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    first_line_ok = len(lines) >= 2 and lines[0] != lines[1]
    hashtag_ok = bool(lines and "#" in lines[-1])
    markdown_ok = all(marker not in text for marker in ("**", "__", "## ", "### "))
    return ShapeScore(first_line_standalone=first_line_ok, hashtags_at_end=hashtag_ok, no_markdown=markdown_ok)


def _load_outputs(prompt_version_sql: str, limit: int = 20) -> list[str]:
    query = f"""
    SELECT output_text
    FROM generation_runs
    WHERE mode IN ('draft', 'edit') AND {prompt_version_sql}
    ORDER BY created_at DESC
    LIMIT {limit}
    """
    data = _run_sql(query)
    if not data:
        return []
    return [row for row in data.splitlines() if row.strip()]


def _avg_score(texts: list[str]) -> float:
    if not texts:
        return 0.0
    total = sum(_score(text).total for text in texts)
    return round(total / (len(texts) * 3), 3)


def main() -> None:
    baseline = _load_outputs("prompt_version <> 'style-engine-v1'")
    style_engine = _load_outputs("prompt_version = 'style-engine-v1'")

    baseline_score = _avg_score(baseline)
    style_score = _avg_score(style_engine)
    improvement = round(style_score - baseline_score, 3)

    report = {
        "baseline_samples": len(baseline),
        "style_engine_samples": len(style_engine),
        "baseline_shape_score": baseline_score,
        "style_engine_shape_score": style_score,
        "delta": improvement,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if style_engine and baseline:
        print("Style engine consistency improved." if improvement >= 0 else "Style engine consistency regressed.")
    else:
        print("Not enough baseline/history samples for strict regression comparison.")


if __name__ == "__main__":
    main()
