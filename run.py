"""
CLI Runner — Free Version
Run autonomous job research directly from terminal. Zero API costs.

Usage:
  python run.py "Find AI startups hiring Backend Engineers"
  python run.py "Remote Python FastAPI jobs" --max-companies 5
  python run.py --stats
  python run.py --check          # Verify your setup is working
"""
from __future__ import annotations

import asyncio
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


async def check_setup():
    """Verify all free components are working."""
    print("\n🔍 Checking setup...\n")
    all_ok = True

    # 1. Check LLM
    from config.settings import settings
    print(f"LLM Provider: {settings.llm_provider.upper()}")

    if settings.llm_provider == "groq":
        if not settings.groq_api_key or settings.groq_api_key == "gsk_your_groq_key_here":
            print("  ❌ GROQ_API_KEY not set in .env")
            print("     → Sign up free at https://console.groq.com")
            all_ok = False
        else:
            print(f"  ✅ Groq key found (model: {settings.groq_model})")

    elif settings.llm_provider == "huggingface":
        if not settings.hf_token or settings.hf_token == "hf_your_token_here":
            print("  ⚠️  HF_TOKEN not set — will use anonymous (slower)")
        else:
            print(f"  ✅ HuggingFace token found (model: {settings.hf_model})")

    elif settings.llm_provider == "ollama":
        import httpx
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{settings.ollama_base_url}/api/tags")
                models = resp.json().get("models", [])
                model_names = [m.get("name", "") for m in models]
                if settings.ollama_model in " ".join(model_names):
                    print(f"  ✅ Ollama running, model '{settings.ollama_model}' available")
                else:
                    print(f"  ⚠️  Ollama running but '{settings.ollama_model}' not found")
                    print(f"     → Run: ollama pull {settings.ollama_model}")
                    available = [m.get("name") for m in models[:5]]
                    if available:
                        print(f"     Available: {', '.join(available)}")
        except Exception:
            print("  ❌ Ollama not running")
            print("     → Install: https://ollama.com")
            print("     → Start: ollama serve")
            print(f"     → Pull model: ollama pull {settings.ollama_model}")
            all_ok = False

    # 2. Check Playwright
    print("\nPlaywright:")
    try:
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            await browser.close()
        print("  ✅ Playwright + Chromium working")
    except Exception as e:
        print(f"  ❌ Playwright error: {e}")
        print("     → Run: playwright install chromium")
        all_ok = False

    # 3. Check DuckDuckGo
    print("\nDuckDuckGo Search:")
    try:
        from duckduckgo_search import AsyncDDGS
        async with AsyncDDGS() as ddgs:
            results = []
            async for r in ddgs.text("python backend jobs", max_results=2):
                results.append(r)
        print(f"  ✅ DuckDuckGo working ({len(results)} results)")
    except Exception as e:
        print(f"  ⚠️  DDG error: {e} (will use HTML fallback)")

    # 4. Check output dirs
    print("\nDirectories:")
    Path("output").mkdir(exist_ok=True)
    Path("logs").mkdir(exist_ok=True)
    print("  ✅ output/ and logs/ ready")

    print("\n" + ("✅ All good! Ready to search." if all_ok else "⚠️  Fix issues above then retry."))
    print()


async def main():
    parser = argparse.ArgumentParser(
        description="Autonomous Job Research Agent — FREE VERSION",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run.py "Find AI startups hiring Backend Engineers"
  python run.py "Remote FastAPI Python jobs" --max-companies 5 --max-jobs 3
  python run.py --stats
  python run.py --check
        """,
    )
    parser.add_argument("query", nargs="?", help="Job search query")
    parser.add_argument("--max-companies", type=int, default=10)
    parser.add_argument("--max-jobs", type=int, default=5)
    parser.add_argument("--stats", action="store_true", help="Show Excel database stats")
    parser.add_argument("--check", action="store_true", help="Verify setup is working")

    args = parser.parse_args()

    if args.check:
        await check_setup()
        return

    if args.stats:
        from excel.excel_manager import excel_manager
        from config.settings import settings
        stats = excel_manager.get_stats()
        print(f"\n📊 Job Database — {settings.excel_output_path}")
        print("─" * 40)
        if not stats["file_exists"]:
            print("No jobs yet. Run a search first.")
        else:
            for k, v in stats.items():
                print(f"  {k}: {v}")
        print()
        return

    if not args.query:
        parser.print_help()
        print('\n❌ Provide a query. Example:')
        print('   python run.py "Find AI startups hiring Backend Engineers"')
        sys.exit(1)

    from config.settings import settings
    print(f"\n🤖 Autonomous Job Research Agent — FREE VERSION")
    print(f"   LLM:          {settings.llm_provider.upper()}")
    print(f"   Query:        {args.query}")
    print(f"   Max companies:{args.max_companies}")
    print(f"   Max jobs:     {args.max_jobs}")
    print(f"   Output:       {settings.excel_output_path}")
    print(f"   Cost:         $0.00 (100% free)\n")

    from agents.pipeline import pipeline
    from excel.excel_manager import excel_manager

    try:
        state = await pipeline.run(
            query=args.query,
            max_companies=args.max_companies,
            max_jobs_per_company=args.max_jobs,
        )

        print("\n" + "═" * 55)
        print("✅ DONE")
        print("═" * 55)
        print(f"  Jobs found:          {len(state.final_jobs)}")
        print(f"  Saved to Excel:      {state.jobs_saved}")
        print(f"  Duplicates skipped:  {state.duplicates_skipped}")
        print(f"  Errors:              {len(state.errors)}")
        print(f"  File:                {excel_manager.path}")

        if state.scored_jobs:
            print(f"\n🏆 Top Matches:")
            for i, job in enumerate(state.scored_jobs[:5], 1):
                score_emoji = "🟢" if job.fit_score >= 70 else "🟡" if job.fit_score >= 40 else "🔴"
                print(f"  {i}. {score_emoji} [{job.fit_score:3d}/100] {job.job_title} @ {job.company_name}")
                if job.remote_status:
                    print(f"       📍 {job.remote_status} | {job.location}")

        if state.errors:
            print(f"\n⚠️  Errors:")
            for e in state.errors[:5]:
                print(f"  • {e}")

        print()

    except KeyboardInterrupt:
        print("\n⚠️  Stopped by user")
    finally:
        await pipeline.shutdown()


if __name__ == "__main__":
    asyncio.run(main())