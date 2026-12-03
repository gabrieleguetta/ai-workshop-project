"""Analyse the study questionnaires exported from Google Forms.

Needs NumPy, pandas and SciPy:  pip install -r evaluation/requirements.txt

Export each form's responses as CSV (Responses tab > ⋮ > Download responses) into
evaluation/data/ (git-ignored, as is evaluation/results/), then:

    python evaluation/analyze_questionnaires.py evaluation/data/pre.csv evaluation/data/post.csv evaluation/data/pairwise.csv
    python evaluation/analyze_questionnaires.py --demo      # fake data + self-check

System A = Nutrition Planner, System B = plain chat. Every form question title starts
with its item code ("U1. ..."), set by create_forms.gs; columns are found by that code.

Writes to --out (default evaluation/results):
    results.md         all tables and tests, ready to copy into the results slides
    participants.csv   one row per participant: order, UMUX, TLX, pairwise composites
    priorities.csv     each participant's top-ranked priority (input for the LLM judge)
    open_answers.md    Q1/Q2 answers for thematic coding
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

PAIR_SCALE = {
    "A much more": 3, "A more": 2, "A slightly more": 1, "No difference": 0,
    "B slightly more": -1, "B more": -2, "B much more": -3,
}
OUTCOME = ["O1", "O2", "O3", "O4"]
INTERACTION = ["I1", "I2", "I3", "I4"]
REVERSED = ["O4"]  # "less satisfied": choosing A counts against A
UMUX = ["U1", "U2", "U3", "U4"]
TLX = [f"T{i}" for i in range(1, 7)]
MIN_N_TESTS = 3  # below this no test is run
PILOT_N = 10  # below this p-values are flagged as descriptive only


# ---------- helpers ----------

def col(df: pd.DataFrame, code: str) -> str:
    hits = [c for c in df.columns if c.startswith(code + ".")]
    if not hits:
        sys.exit(f"No column for item {code}: form titles must start with '{code}.'")
    return hits[0]


def items(df: pd.DataFrame, codes: list[str]) -> pd.DataFrame:
    return pd.DataFrame({c: df[col(df, c)] for c in codes}, index=df.index)


def ids(df: pd.DataFrame) -> pd.Series:
    return df[col(df, "ID")].astype(str).str.strip().str.upper()


def umux_score(u: pd.DataFrame) -> pd.Series:
    """Finstad (2010): odd items minus 1, even items 7 minus rating, sum / 24 * 100."""
    return ((u["U1"] - 1) + (7 - u["U2"]) + (u["U3"] - 1) + (7 - u["U4"])) / 24 * 100


def cronbach_alpha(df: pd.DataFrame) -> float:
    df = df.dropna()
    k = df.shape[1]
    if len(df) < 2 or k < 2:
        return float("nan")
    total_var = df.sum(axis=1).var(ddof=1)
    if total_var == 0:
        return float("nan")
    return k / (k - 1) * (1 - df.var(ddof=1).sum() / total_var)


def paired_test(diff: pd.Series) -> str:
    """A−B differences: paired t-test if they look normal (Shapiro p > .05), else Wilcoxon."""
    diff = diff.dropna()
    if len(diff) < MIN_N_TESTS or (diff == 0).all():
        return "not run (too few participants or no differences)"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        normal = stats.shapiro(diff).pvalue > 0.05
    if normal:
        t = stats.ttest_1samp(diff, 0)
        return f"paired t-test: t = {t.statistic:.2f}, p = {t.pvalue:.3f}"
    return wilcoxon(diff)


def wilcoxon(x: pd.Series) -> str:
    x = x.dropna()
    if len(x) < MIN_N_TESTS or (x == 0).all():
        return "not run (too few participants or no differences)"
    w = stats.wilcoxon(x)
    return f"Wilcoxon signed-rank: W = {w.statistic:.1f}, p = {w.pvalue:.3f}"


def check_ids(pre: set, post: set, pair: set, wide: pd.DataFrame) -> list[str]:
    """IDs missing from a form, and IDs without both a System A and a System B post-task row."""
    problems = []
    for name, have in [("pre-session", pre), ("post-task", post), ("pairwise", pair)]:
        missing = sorted((pre | post | pair) - have)
        if missing:
            problems.append(f"missing from {name} form: {', '.join(missing)}")
    for s in "AB":
        missing = sorted(wide.index[wide[f"umux_{s}"].isna()])
        if missing:
            problems.append(f"no System {s} post-task row (excluded from A/B tests): {', '.join(missing)}")
    return problems


def table(df: pd.DataFrame) -> str:
    return "```\n" + df.round(2).to_string() + "\n```\n"


# ---------- analysis ----------

def analyze(pre_csv: Path, post_csv: Path, pair_csv: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    # Sheets exports are sometimes .xlsx saved under a .csv name: sniff the zip header.
    read = lambda p: (pd.read_excel if open(p, "rb").read(2) == b"PK" else pd.read_csv)(p, dtype=str)
    pre, post, pair = (read(p) for p in (pre_csv, post_csv, pair_csv))
    pre = pre[~ids(pre).duplicated(keep="last")]  # a resubmission replaces the first
    md: list[str] = ["# Questionnaire results\n\n"]

    # Post-task: UMUX and raw NASA-TLX per participant and system.
    p = pd.DataFrame({
        "id": ids(post),
        "system": post[col(post, "S")].str.strip().str.upper(),
        "task": post[col(post, "K")].str.extract(r"(\d)", expand=False),
    })
    u = items(post, UMUX).astype(float)
    t = items(post, TLX).astype(float)
    p["umux"] = umux_score(u)
    p["tlx"] = t.mean(axis=1)
    p = p.drop_duplicates(["id", "system"], keep="last")  # a resubmission replaces the first
    wide = p.pivot(index="id", columns="system", values=["umux", "tlx"])
    wide.columns = [f"{m}_{s}" for m, s in wide.columns]
    wide = wide.reindex(columns=["umux_A", "umux_B", "tlx_A", "tlx_B"])  # a system may be missing
    task_conflicts = p.loc[p.duplicated(["id", "task"], keep=False), "id"].unique()
    first = p.loc[(p["task"] == "1") & ~p["id"].isin(task_conflicts)].set_index("id")["system"]
    wide["order"] = first.map({"A": "A→B", "B": "B→A"})

    # Pairwise: −3 (B much more) … +3 (A much more); positive always favours A.
    pw = items(pair, OUTCOME + INTERACTION).apply(lambda s: s.str.strip().map(PAIR_SCALE))
    pw[REVERSED] = -pw[REVERSED]
    pw.index = ids(pair)
    pw = pw[~pw.index.duplicated(keep="last")]
    wide["outcome"] = pw[OUTCOME].mean(axis=1)
    wide["interaction"] = pw[INTERACTION].mean(axis=1)

    # Data checks: IDs must match across the three forms and each needs both systems.
    problems = check_ids(set(ids(pre)), set(p["id"]), set(pw.index), wide)
    if len(task_conflicts):
        problems.append(
            "both systems have the same task number (excluded from order summaries): "
            + ", ".join(sorted(task_conflicts))
        )
    if problems:
        md.append("## Data checks: fix these IDs before reporting\n\n" + "".join(f"- {x}\n" for x in problems) + "\n")
        print("WARNING:\n  " + "\n  ".join(problems), file=sys.stderr)

    n = int(wide[["umux_A", "umux_B"]].notna().all(axis=1).sum())  # complete A/B pairs
    if n < PILOT_N:
        md.append(f"> **{n} complete A/B pairs: pilot-sized sample. Report descriptives; treat any "
                  "p-value below as illustrative only.**\n")

    # Participants and pre-session.
    pre_ids = ids(pre)
    md.append(f"\n## Participants (n = {len(pre)} pre-session)\n")
    for code in ["P1", "P3", "P4", "P5"]:
        counts = pre[col(pre, code)].value_counts().rename("count").to_frame()
        md.append(f"**{col(pre, code)}**\n\n" + table(counts))
    for code in ["P2", "P6"]:
        vals = pre[col(pre, code)].astype(float)
        md.append(f"**{col(pre, code)}**: mean {vals.mean():.2f}, SD {vals.std(ddof=1):.2f}\n\n")
    rank_cols = [c for c in pre.columns if c.startswith("P7.")]
    ranks = pre[rank_cols].copy()
    ranks.columns = [c.split("[")[-1].rstrip("]") for c in rank_cols]
    ranks.index = pre_ids
    top = ranks.apply(lambda r: next((k for k, v in r.items() if str(v).strip() == "1st"), ""), axis=1)
    priorities = pd.DataFrame({"top_priority": top}).join(ranks)
    priorities.index.name = "id"
    priorities.to_csv(out / "priorities.csv")
    md.append("**Top-ranked priority (P7)**\n\n" + table(top.value_counts().rename("count").to_frame()))

    # UMUX and TLX: A vs. B.
    md.append("\n## Usability (UMUX, 0–100, higher is better) and workload (raw NASA-TLX, 0–100, lower is better)\n")
    paired_rows = {}
    paired_scores = []
    for metric, label in [("umux", "UMUX"), ("tlx", "NASA-TLX")]:
        a, b = f"{metric}_A", f"{metric}_B"
        scores = wide[[a, b]].dropna()
        paired_scores.append(scores)
        paired_rows[label] = {
            "mean A": scores[a].mean(),
            "mean B": scores[b].mean(),
            "mean A−B": (scores[a] - scores[b]).mean(),
            "n pairs": len(scores),
        }
    summary = pd.DataFrame.from_dict(paired_rows, orient="index")
    md.append(table(summary))
    md.append(f"- UMUX A−B: {paired_test(wide['umux_A'] - wide['umux_B'])}\n")
    md.append(f"- NASA-TLX A−B: {paired_test(wide['tlx_A'] - wide['tlx_B'])}\n\n")
    by_order = pd.concat(paired_scores, axis=1).groupby(wide["order"]).mean()
    md.append("**By order (check for order effects)**\n\n" + table(by_order))

    # Pairwise items.
    md.append("\n## Pairwise preference (−3 = strongly B, +3 = strongly A; O4 reversed)\n")
    rows = []
    for code in OUTCOME + INTERACTION:
        x = pw[code].dropna()
        rows.append({
            "item": code, "n": len(x), "mean": x.mean(),
            "prefer A %": (x > 0).mean() * 100, "no diff %": (x == 0).mean() * 100,
            "prefer B %": (x < 0).mean() * 100, "test vs. no difference": wilcoxon(x),
        })
    md.append(table(pd.DataFrame(rows).set_index("item")))
    for name in ["outcome", "interaction"]:
        x = wide[name]
        md.append(f"- {name.capitalize()} composite (n = {x.notna().sum()}): mean {x.mean():.2f}; {wilcoxon(x)}\n")
    md.append("\n")

    # Reliability.
    u_adj = pd.DataFrame({"U1": u["U1"] - 1, "U2": 7 - u["U2"], "U3": u["U3"] - 1, "U4": 7 - u["U4"]})
    alphas = pd.Series({
        "Pairwise outcome (O1–O4)": cronbach_alpha(pw[OUTCOME]),
        "Pairwise interaction (I1–I4)": cronbach_alpha(pw[INTERACTION]),
        "UMUX (both systems' rows)": cronbach_alpha(u_adj),
        "NASA-TLX (both systems' rows)": cronbach_alpha(t),
    }, name="Cronbach's α")
    md.append("\n## Reliability (target α ≥ 0.7)\n\n" + table(alphas.to_frame()))

    wide.to_csv(out / "participants.csv")
    md.append("\n## Per participant\n\n" + table(wide))
    (out / "results.md").write_text("".join(md), encoding="utf-8")

    open_md = ["# Open answers\n"]
    for code in ["Q1", "Q2"]:
        open_md.append(f"\n## {col(pair, code)}\n\n")
        for pid, ans in zip(ids(pair), pair[col(pair, code)].fillna("")):
            if ans.strip():
                open_md.append(f"- **{pid}**: {ans.strip()}\n")
    (out / "open_answers.md").write_text("".join(open_md), encoding="utf-8")
    print(f"Wrote results for {n} complete A/B pairs to {out}/")


# ---------- demo / self-check ----------

def write_demo_csvs(folder: Path, n: int = 8, seed: int = 0) -> tuple[Path, Path, Path]:
    """Fake responses shaped like Google Forms exports (titles start with item codes)."""
    rng = np.random.default_rng(seed)
    pid = [f"P{i:02d}" for i in range(1, n + 1)]
    priorities = ["Taste", "Cost", "Cooking time", "Nutrition", "Variety"]
    pre = pd.DataFrame({"Timestamp": "2026-12-03", "ID. Participant ID": pid,
                        "P1. What is your age range?": rng.choice(["18–24", "25–34"], n),
                        "P2. On how many days": rng.integers(0, 8, n),
                        "P3. How do you usually decide": "On the day",
                        "P4. How often do you use AI chat": rng.choice(["Weekly", "Daily"], n),
                        "P5. Does anyone you cook for have": rng.choice(["No", "Yes"], n),
                        "P6. How much do you expect": rng.integers(1, 8, n)})
    for i, row in enumerate(priorities):
        pre[f"P7. Rank from most to least important [{row}]"] = [
            ["1st", "2nd", "3rd", "4th", "5th"][(i + k) % 5] for k in range(n)]
    post_rows = []
    for k, p in enumerate(pid):
        order = ["A", "B"] if k % 2 == 0 else ["B", "A"]
        for task, system in enumerate(order, start=1):
            better = system == "A"
            row = {"Timestamp": "2026-12-03", "ID. Participant ID": p,
                   "S. Which system": system, "K. Which task": f"Task {task}"}
            for c in UMUX:
                good = c in ("U1", "U3")
                base = 6 if better == good else 2
                row[f"{c}. item"] = int(np.clip(base + rng.integers(-1, 2), 1, 7))
            for c in TLX:
                row[f"{c}. item"] = int(rng.choice(range(0, 101, 5)) // 2 + (0 if better else 40))
            post_rows.append(row)
    labels = list(PAIR_SCALE)
    pair = pd.DataFrame({"Timestamp": "2026-12-03", "ID. Participant ID": pid})
    for c in OUTCOME + INTERACTION:
        pick = rng.integers(0, 3, n) if c not in REVERSED else rng.integers(4, 7, n)
        pair[f"{c}. item"] = [labels[i] for i in pick]
    pair["Q1. What did you change"] = "Swapped a dinner for something quicker"
    pair["Q2. What was confusing"] = ""
    paths = folder / "pre.csv", folder / "post.csv", folder / "pairwise.csv"
    pre.to_csv(paths[0], index=False)
    pd.DataFrame(post_rows).to_csv(paths[1], index=False)
    pair.to_csv(paths[2], index=False)
    return paths


def self_check() -> None:
    best = pd.DataFrame({"U1": [7], "U2": [1], "U3": [7], "U4": [1]})
    worst = pd.DataFrame({"U1": [1], "U2": [7], "U3": [1], "U4": [7]})
    assert umux_score(best).iloc[0] == 100 and umux_score(worst).iloc[0] == 0
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        analyze(*write_demo_csvs(folder), out=folder / "results")
        people = pd.read_csv(folder / "results" / "participants.csv")
        assert len(people) == 8
        assert people[["umux_A", "umux_B", "tlx_A", "tlx_B"]].stack().between(0, 100).all()
        assert (people["umux_A"] > people["umux_B"]).all()  # demo data favours A
        assert (people["outcome"] > 0).all()  # O4 reversal keeps A ahead
        assert set(people["order"]) == {"A→B", "B→A"}
        assert len(pd.read_csv(folder / "results" / "priorities.csv")) == 8
        print((folder / "results" / "results.md").read_text(encoding="utf-8")[:1500])

        # Bad data: a duplicated pre-session row, a mistyped post-task ID, then A-only post rows.
        pre_csv, post_csv, pair_csv = (folder / f for f in ("pre.csv", "post.csv", "pairwise.csv"))
        pre_df, post_df = pd.read_csv(pre_csv), pd.read_csv(post_csv)
        pd.concat([pre_df, pre_df.iloc[[0]]]).to_csv(pre_csv, index=False)
        post_df.loc[1, "ID. Participant ID"] = "P99"
        post_df.to_csv(post_csv, index=False)
        analyze(pre_csv, post_csv, pair_csv, out=folder / "bad")
        assert len(pd.read_csv(folder / "bad" / "priorities.csv")) == 8
        report = (folder / "bad" / "results.md").read_text(encoding="utf-8")
        assert "P99" in report and "7 complete A/B pairs" in report
        umux_row = next(line.split()[1:] for line in report.splitlines() if line.startswith("UMUX "))
        matched = people[people["id"] != "P01"]
        expected = [matched["umux_A"].mean(), matched["umux_B"].mean(),
                    (matched["umux_A"] - matched["umux_B"]).mean(), len(matched)]
        assert np.allclose([float(value) for value in umux_row], expected, atol=0.0051)
        # Conflicting task numbers leave order unknown while retaining valid score pairs.
        post_df.loc[post_df["ID. Participant ID"].eq("P02"), "K. Which task"] = "Task 1"
        post_df.to_csv(post_csv, index=False)
        analyze(pre_csv, post_csv, pair_csv, out=folder / "bad")
        report = (folder / "bad" / "results.md").read_text(encoding="utf-8")
        assert "excluded from order summaries): P02" in report and "7 complete A/B pairs" in report
        post_df[post_df["S. Which system"] == "A"].to_csv(post_csv, index=False)
        analyze(pre_csv, post_csv, pair_csv, out=folder / "bad")  # must not crash
    print("\nSelf-check passed.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # report text has − and α; Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pre", nargs="?", type=Path)
    ap.add_argument("post", nargs="?", type=Path)
    ap.add_argument("pairwise", nargs="?", type=Path)
    ap.add_argument("--out", type=Path, default=Path("evaluation/results"))
    ap.add_argument("--demo", action="store_true", help="run on fake data and check the output")
    args = ap.parse_args()
    if args.demo:
        self_check()
    elif args.pre and args.post and args.pairwise:
        analyze(args.pre, args.post, args.pairwise, args.out)
    else:
        ap.error("give pre.csv post.csv pairwise.csv, or --demo")


if __name__ == "__main__":
    main()
