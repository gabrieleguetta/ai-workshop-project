"""Check a pilot laptop without exposing credentials. --live verifies real services."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import os
import platform
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).parent


def laptop_code(text: str) -> str:
    if not re.fullmatch(r"L[0-9]{2,4}", text):
        raise argparse.ArgumentTypeError("Use an anonymous laptop code such as L01.")
    return text


def check_laptop(
    live: bool = False,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    laptop_id: Optional[str] = None,
    log_dir: Optional[Path] = None,
    expected_commit: Optional[str] = None,
) -> dict:
    started = time.monotonic()
    checks: list[dict] = []
    result = {
        "schema_version": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "laptop_id": laptop_id
        if laptop_id is not None
        else os.environ.get("PILOT_LAPTOP_ID", "L01"),
        "python": platform.python_version(),
        "os": platform.system(),
        "live_requested": live,
        "checks": checks,
    }

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    check("python", sys.version_info >= (3, 9), "Python 3.9 or later is required.")
    dependencies = True
    for module, package in (
        ("pydantic", "pydantic"),
        ("httpx", "httpx"),
        ("dotenv", "python-dotenv"),
    ):
        try:
            importlib.import_module(module)
            version = importlib.metadata.version(package)
            check(package, True, version)
        except (ImportError, importlib.metadata.PackageNotFoundError):
            dependencies = False
            check(package, False, "Install requirements.txt in this virtual environment.")
    if dependencies:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
        from session_logging import (
            DEFAULT_LAPTOP_ID,
            LAPTOP,
            RecordingError,
            SessionLog,
            code_version,
        )

        laptop_id = (
            laptop_id
            if laptop_id is not None
            else os.environ.get("PILOT_LAPTOP_ID", DEFAULT_LAPTOP_ID)
        )
        result["laptop_id"] = laptop_id
        check("laptop_id", bool(LAPTOP.fullmatch(laptop_id)), "Use an anonymous code such as L01.")

        source_version = code_version()
        result["code"] = source_version
        if expected_commit:
            matched = bool(
                re.fullmatch(r"[a-fA-F0-9]{7,40}", expected_commit)
                and source_version["commit"]
                and source_version["commit"].startswith(expected_commit.lower())
                and source_version["tracked_changes"] is False
                and source_version["untracked_runtime_files"] is False
            )
            check(
                "tested_release",
                matched,
                "Commit must match, tracked files must be unchanged, and untracked runtime files must be absent.",
            )
        destination = log_dir or Path(
            os.environ.get("PLANNER_LOG_DIR", str(ROOT / "outputs/sessions"))
        )
        try:
            log = SessionLog(
                destination,
                "P00",
                laptop_id,
                "preflight",
                "preflight",
                purpose="preflight",
                code=source_version,
            )
            log.record("preflight_check", {"check": "write_and_flush", "ok": True})
            log.close("preflight_complete")
            events = [
                json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()
            ]
            check(
                "recording",
                events[-1]["event"] == "session_ended",
                "Timestamped JSONL written, flushed, and read successfully.",
            )
            result["sample_recording"] = log.path.name
        except (RecordingError, OSError, ValueError):
            check(
                "recording",
                False,
                "Cannot create and read a complete log. Check the chosen folder and disk space.",
            )
        try:
            import food_tools

            check(
                "ingredient_tables",
                bool(food_tools.FOODS),
                f"{len(food_tools.FOODS)} nutrition and price entries loaded.",
            )
        except Exception:
            check(
                "ingredient_tables",
                False,
                "Ingredient CSV files must exist and have matching valid rows.",
            )
        selected = provider or os.environ.get("PLANNER_PROVIDER", "auto")
        result["provider_requested"] = selected
        if live and all(c["ok"] for c in checks):
            from providers import PILOT_CODEX_MODEL, ProviderError, select_provider

            try:
                connection = select_provider(selected, model=model, codex_default=PILOT_CODEX_MODEL)
                result["provider"] = connection.name
                result["model"] = getattr(connection, "model", "")
                response = connection.complete(
                    [
                        {
                            "role": "system",
                            "content": "Connection test only. Do not use tools. Return message Ready, action respond, and arguments_json as the string {}.",
                        },
                        {"role": "user", "content": "Confirm the structured connection works."},
                    ]
                )
                check(
                    "live_model",
                    response.action == "respond"
                    and json.loads(response.arguments_json) == {}
                    and bool(response.message),
                    "Real authenticated structured response received.",
                )
            except ProviderError as error:
                check("live_model", False, str(error))
            except Exception:
                check(
                    "live_model",
                    False,
                    "Model setup or request failed. Check sign-in, model choice, and network.",
                )
            try:
                from models import Requirements, Slot
                from tools import MealDataRequest, RecipeQuery, build_tools, scale_recipe

                tools = build_tools()
                found = tools.search_recipes(
                    RecipeQuery(
                        dish="Shakshuka",
                        slot=Slot(id="preflight", day="Test", label="Dinner", diners=2),
                        requirements=Requirements(allergies=[], dietary=[], dislikes=[]),
                        scoped_preferences=[],
                    )
                )
                if found.status != "ok" or not found.recipes:
                    raise ValueError("No recipe returned")
                recipe = scale_recipe(found.recipes[0], 2)
                request = MealDataRequest(recipe=recipe, servings=2)
                nutrition = tools.get_nutrition(request)
                price = tools.get_prices(request)
                good = bool(
                    nutrition.status == "ok"
                    and nutrition.total
                    and nutrition.total.kcal is not None
                    and price.status == "ok"
                    and price.total
                    and price.total.amount is not None
                )
                check(
                    "live_food_tools",
                    good,
                    "Real recipe retrieved and scaled; nutrition and cost calculated from the local tables.",
                )
            except Exception:
                check(
                    "live_food_tools",
                    False,
                    "Recipe retrieval or estimates failed. Check Internet access and the ingredient tables.",
                )
    result["passed"] = all(c["ok"] for c in checks)
    result["live_verified"] = bool(
        live and result["passed"] and any(c["check"] == "live_model" for c in checks)
    )
    result["elapsed_seconds"] = round(time.monotonic() - started, 2)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--provider", choices=("auto", "codex", "openrouter"))
    parser.add_argument("--model")
    parser.add_argument("--laptop-id", type=laptop_code)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--expected-commit")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = check_laptop(
        args.live, args.provider, args.model, args.laptop_id, args.log_dir, args.expected_commit
    )
    code = result["laptop_id"]
    report_code = code if re.fullmatch(r"L[0-9]{2,4}", code) else "invalid-laptop"
    report = args.report or ROOT / "outputs" / (
        "preflight-" + report_code + "-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    )
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in result["checks"]:
        print(f"{'PASS' if item['ok'] else 'FAIL'} {item['check']}: {item['detail']}")
    print(f"Live services verified: {result['live_verified']}\nReport: {report}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
