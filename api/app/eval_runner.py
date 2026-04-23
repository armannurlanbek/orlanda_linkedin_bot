import argparse
import json
from pathlib import Path
from statistics import mean
from typing import Any


def _heuristic_score(generated: str, reference: str) -> dict[str, float]:
    generated_words = generated.split()
    reference_words = reference.split()
    length_ratio = min(len(generated_words), len(reference_words)) / max(
        1, max(len(generated_words), len(reference_words))
    )
    generated_has_hook = 1.0 if generated.strip().split("\n")[0].strip() else 0.0
    generated_has_cta = 1.0 if "?" in generated or "👇" in generated else 0.0
    return {
        "length_ratio": round(length_ratio, 4),
        "hook_present": generated_has_hook,
        "cta_present": generated_has_cta,
        "composite": round((length_ratio + generated_has_hook + generated_has_cta) / 3.0, 4),
    }


def run_eval(dataset_path: Path, output_path: Path) -> None:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    if not isinstance(dataset, list):
        raise ValueError("Dataset must be a JSON array.")

    rows: list[dict[str, Any]] = []
    for item in dataset:
        reference = str(item.get("reference_post", ""))
        generated = str(item.get("generated_post", ""))
        metrics = _heuristic_score(generated=generated, reference=reference)
        rows.append({"id": item.get("id"), "metrics": metrics})

    summary = {
        "items": len(rows),
        "avg_composite": round(mean([row["metrics"]["composite"] for row in rows]), 4) if rows else 0.0,
        "rows": rows,
    }
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run lightweight heuristic eval over generated posts.")
    parser.add_argument("--dataset", required=True, help="Path to JSON file with references and generations.")
    parser.add_argument("--output", default="eval_results.json", help="Path for eval output JSON.")
    args = parser.parse_args()

    run_eval(dataset_path=Path(args.dataset), output_path=Path(args.output))
    print(f"Wrote eval results to {args.output}")


if __name__ == "__main__":
    main()
