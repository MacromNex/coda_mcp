#!/usr/bin/env python3
"""Run CODA prediction for multiple input files and record every artifact."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.coda_model_inference import run_coda_inference
from scripts.lib.path_utils import validate_output_directory


def run_batch_prediction(
    input_files: list[str],
    model_path: str,
    output_dir: str,
    batch_size: int = 128,
    result_json: str | None = None,
) -> Dict[str, Any]:
    if not input_files:
        return {"status": "error", "message": "input_files must not be empty"}
    try:
        destination = validate_output_directory(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}

    files = []
    for index, value in enumerate(input_files):
        source = Path(value)
        output = destination / f"{index:03d}-{source.stem}-predictions.csv"
        result = run_coda_inference(
            model_path=model_path,
            input_file=source,
            output_file=output,
            config={"batch_size": batch_size},
        )
        if result["status"] != "success":
            return {
                "status": "error",
                "message": f"Prediction failed for {source}: {result.get('message')}",
                "completed_files": files,
            }
        files.append(
            {
                "input_file": str(source),
                "predictions": str(output),
                "statistics": result["statistics"],
            }
        )

    payload = {
        "status": "success",
        "message": f"Predicted {len(files)} input files",
        "files": files,
        "artifacts": [item["predictions"] for item in files],
    }
    if result_json:
        target = Path(result_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2) + "\n")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-files-json", required=True)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--result-json")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    files = json.loads(args.input_files_json)
    result = run_batch_prediction(
        input_files=files,
        model_path=args.model_path,
        output_dir=args.output_dir,
        batch_size=args.batch_size,
        result_json=args.result_json,
    )
    if args.json:
        print(json.dumps(result))
    else:
        print(f"{result['status']}: {result['message']}", file=sys.stderr)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
