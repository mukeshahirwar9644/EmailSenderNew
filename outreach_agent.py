"""
Main Outreach Agent Orchestrator
Ties all modules together for production cold outreach
"""

import time
from datetime import datetime

# Import our modules
from config import validate_config, MAX_DAILY_OUTREACH
from cache_manager import CacheManager
from enrichment import enrich_company, assess_research_quality
from research import perform_research
from messaging_strategyy import generate_messages
from sheets_manager import SheetsManager, prepare_sheet_update


def process_lead(company_name, city, cache_manager, manual_notes=None):
    """
    Process a single lead through the full pipeline

    Args:
        company_name: Name of the company
        city: City location
        cache_manager: Cache manager instance
        manual_notes: Optional manual notes from account manager

    Returns:
        dict: Processing results or None if failed
    """
    try:
        # Step 1: Enrichment (Apollo + BuiltWith)
        print("      📊 Step 1: Enrichment...")
        enriched_data = enrich_company(company_name, city, cache_manager)

        time.sleep(1)  # Rate limiting

        # Step 2: Research (Web search + scraping)
        print("\n      🔍 Step 2: Research...")
        research_data = perform_research(company_name, city, cache_manager)

        # Assess research quality
        quality = assess_research_quality(research_data, enriched_data)

        print(f"\n      📈 Research Quality: {quality}")
        print(f"         - Identity: {'✓' if research_data.get('identity') else '✗'}")
        print(f"         - News: {len(research_data.get('scraped_content', []))} articles")
        print(f"         - Enrichment: {'✓' if enriched_data.get('source') not in ['none', 'inferred'] else '✗'}")
        if manual_notes:
            print(f"         - Manual Notes: ✓")

        # Step 3: Generate messages (Claude) - with template caching
        print("\n      🤖 Step 3: Generating pitch...")
        pitch_data = generate_messages(enriched_data, research_data, manual_notes=manual_notes, cache_manager=cache_manager)

        fit_score = int(pitch_data.get('fit_score', 0))

        print(f"\n      ✅ Generated!")
        print(f"         - Fit Score: {fit_score}/10")
        print(f"         - Hook: {pitch_data.get('hook_type', 'generic')}")
        print(f"         - Service: {pitch_data.get('recommended_service', 'analytics')}")
        print(f"         - Preview: {pitch_data.get('day_0', '')[:80]}...")

        return {
            'enriched_data': enriched_data,
            'research_data': research_data,
            'pitch_data': pitch_data,
            'quality': quality,
            'fit_score': fit_score
        }

    except Exception as e:
        print(f"\n      ❌ Error processing lead: {str(e)}")
        return None


def main():
    """Main execution function"""

    print("\n" + "=" * 70)
    print("🚀 PRODUCTION OUTREACH AGENT v3.0")
    print("   Modular Architecture | Smart Routing | Google Sheets")
    print("=" * 70)

    # Validate configuration
    try:
        validate_config()
        print("✅ Configuration validated\n")
    except ValueError as e:
        print(f"❌ Configuration error: {str(e)}")
        return

    # Initialize components
    cache_manager = CacheManager()
    cache_stats = cache_manager.stats()
    print(f"📦 Cache loaded:")
    print(f"   - Enrichment: {cache_stats['enrichment']} companies")
    print(f"   - Identity: {cache_stats['identity']} companies")
    print(f"   - News: {cache_stats['news']} companies")
    print(f"   - Search results: {cache_stats.get('search', 0)} queries")
    print(f"   - Scrapes: {cache_stats.get('scrapes', 0)} URLs")
    print(f"   - Message templates: {cache_stats.get('message_templates', 0)} profiles\n")

    # Connect to Google Sheets
    sheets = SheetsManager()
    if not sheets.worksheet:
        print("❌ Failed to connect to Google Sheets")
        return

    # Load only new leads (Status = 'New' or empty)
    df = sheets.load_leads_for_research()
    if df.empty:
        print("✅ No new leads to research")
        return

    # Get today's queue (applies daily limit)
    queue = df.head(MAX_DAILY_OUTREACH)

    if queue.empty:
        print("\n✅ No leads to process today!")
        print("   All caught up! 🎉")
        return

    # Detect column names
    name_col = 'Vendor Name' if 'Vendor Name' in df.columns else 'Company' if 'Company' in df.columns else 'Name'
    city_col = 'City' if 'City' in df.columns else None

    if name_col not in df.columns:
        print(f"❌ Error: No company name column found")
        print(f"   Expected: 'Vendor Name', 'Company', or 'Name'")
        return

    print(f"\n📋 Processing {len(queue)} leads (limit: {MAX_DAILY_OUTREACH})")
    print("=" * 70)

    # Statistics
    stats = {
        'success': 0,
        'high_fit': 0,
        'low_fit': 0,
        'error': 0
    }

    # Process each lead
    for idx, row in queue.iterrows():
        company = str(row[name_col]).strip()
        city = str(row[city_col]).strip() if city_col else "India"
        current_status = str(row.get('Status', '')).strip()
        manual_notes = str(row.get('Manual_Notes', '')).strip()
        manual_notes = manual_notes if manual_notes and manual_notes.lower() != 'nan' else None

        print(f"\n{'=' * 70}")
        print(f"[{stats['success'] + stats['low_fit'] + stats['error'] + 1}/{len(queue)}] 🎯 {company}")
        print(f"   Current Status: {current_status or 'New'}")
        if manual_notes:
            print(f"   📝 Manual Notes: {manual_notes[:50]}{'...' if len(manual_notes) > 50 else ''}")
        print(f"{'=' * 70}")

        try:
            # Process the lead
            result = process_lead(company, city, cache_manager, manual_notes=manual_notes)

            if result:
                fit_score = result['fit_score']

                # Track stats
                if fit_score >= 7:
                    stats['high_fit'] += 1
                elif fit_score >= 5:
                    stats['success'] += 1
                else:
                    stats['low_fit'] += 1

                # Prepare sheet update
                updates = prepare_sheet_update(
                    result['enriched_data'],
                    result['pitch_data'],
                    result['quality']
                )

                # Update Google Sheets
                print(f"\n      💾 Updating Google Sheet...")
                if sheets.update_lead(idx, updates):
                    print(f"      ✅ Sheet updated | Status: {updates['Status']}")
                else:
                    stats['error'] += 1
            else:
                # Mark as error
                sheets.update_lead(idx, {
                    'Status': 'Error',
                    'Last_Updated': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                })
                stats['error'] += 1

            # Rate limiting between leads
            time.sleep(3)

        except Exception as e:
            print(f"\n      ❌ Fatal error: {str(e)}")
            stats['error'] += 1
            continue

    # Final summary
    print("\n" + "=" * 70)
    print("✅ PROCESSING COMPLETE!")
    print("=" * 70)

    total_processed = stats['success'] + stats['high_fit'] + stats['low_fit']

    print(f"\n📊 Summary:")
    print(f"   🎯 High Fit (7-10): {stats['high_fit']} leads")
    print(f"   ✅ Medium Fit (5-6): {stats['success']} leads")
    print(f"   ⚠️ Low Fit (<5): {stats['low_fit']} leads")
    print(f"   ❌ Errors: {stats['error']} leads")

    if total_processed > 0:
        quality_score = ((stats['high_fit'] * 10 + stats['success'] * 7) / total_processed)
        print(f"\n🎯 Average Fit Score: {quality_score:.1f}/10")

    print(f"\n💡 Next Steps:")
    print(f"   1. Open Google Sheet and filter by Status = 'Ready to Contact'")
    print(f"   2. Review messages for high-fit leads (Fit_Score >= 7)")
    print(f"   3. Manually approve or adjust messages as needed")
    print(f"   4. Update Status to 'Contacted - Day 0' after sending")
    print(f"   5. Run script again tomorrow for next batch")

    print(f"\n💰 API Usage Today:")
    print(f"   - Apollo: {total_processed} credits used")
    print(f"   - BuiltWith: {total_processed} lookups used")
    print(f"   - Serper searches: ~{total_processed * 2}")
    print(f"   - Message generations: {total_processed}")

    # Show AI Learning Status
    try:
        from ai_trainer import get_learning_summary
        learning_status = get_learning_summary()
        if learning_status:
            print(f"\n🎓 AI Learning Status:")
            for line in learning_status.split('\n'):
                print(f"   {line}")
            print(f"\n   📊 View detailed dashboard: python ai_trainer.py dashboard")
    except ImportError:
        pass

    print("\n" + "=" * 70 + "\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ Process interrupted by user")
        print("Progress has been saved to Google Sheets")
    except Exception as e:
        print(f"\n\n❌ Fatal error: {str(e)}")
        import traceback

        traceback.print_exc()