"""Run the whole pipeline: collect jobs, score them, show the best ones."""

from config import SAFE_MODE
from collector import collect
from db import summary
from matcher import score_jobs, show_top


def main():
    print("=== Job bot ===")
    if SAFE_MODE:
        print("SAFE MODE: the bot will not submit anything.")
    else:
        print("WARNING: SAFE_MODE is off. Auto-submit breaks Indeed's rules.")
        print("Your Indeed account can be closed.")

    print("\n-- 1. Collect jobs --")
    saved = collect()
    print(f"Saved/updated: {saved}")

    print("\n-- 2. Score jobs with the AI --")
    score_jobs()

    print("\n-- 3. Best matches --")
    show_top()

    total, scored, applied = summary()
    print(f"\nDatabase: {total} jobs, {scored} scored, {applied} applied.")


if __name__ == "__main__":
    main()
