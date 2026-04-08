"""
Research Module
Handles web search and content scraping with intelligent caching
"""

import requests
import re
import time
from datetime import datetime, timedelta
from config import SERPER_API_KEY, FIRECRAWL_API_KEY

# URLs to skip scraping (waste of API credits)
SKIP_EXTENSIONS = ['.pdf', '.mp4', '.mp3', '.zip', '.exe', '.jpg', '.png', '.gif', '.doc', '.docx', '.xls', '.xlsx']
SKIP_DOMAINS = ['youtube.com', 'twitter.com', 'facebook.com', 'instagram.com', 'linkedin.com', 'tiktok.com']


def should_scrape(url):
    """
    Check if URL is worth scraping (saves Firecrawl credits)

    Returns:
        bool: True if URL should be scraped
    """
    if not url:
        return False

    url_lower = url.lower()

    # Skip file extensions that won't have useful text
    if any(ext in url_lower for ext in SKIP_EXTENSIONS):
        return False

    # Skip social media domains
    if any(domain in url_lower for domain in SKIP_DOMAINS):
        return False

    return True


def search_google(query, num_results=5, date_filter=None):
    """
    Search Google via Serper API

    Args:
        query: Search query
        num_results: Number of results
        date_filter: Date filter (e.g., "2024-01-01")

    Returns:
        list: Search results
    """
    if not SERPER_API_KEY:
        return []

    url = "https://google.serper.dev/search"
    headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json"
    }

    # Add date filter to query if specified
    if date_filter:
        query = f"{query} after:{date_filter}"

    payload = {
        "q": query,
        "num": num_results,
        "gl": "in",
        "hl": "en"
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        if response.status_code == 200:
            return response.json().get("organic", [])
    except Exception as e:
        print(f"      ⚠️ Search failed: {str(e)}")

    return []


def search_news(company_name):
    """
    Search recent news via Serper News API

    Returns:
        list: News results
    """
    if not SERPER_API_KEY:
        return []

    url = "https://google.serper.dev/news"
    headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json"
    }

    payload = {
        "q": company_name,
        "num": 5,
        "gl": "in"
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        if response.status_code == 200:
            news_results = response.json().get("news", [])

            # Filter for recent news (rough check based on date string)
            recent_news = []
            for item in news_results:
                date_str = item.get('date', '').lower()
                # Include if mentions days, weeks, or 1-2 months
                if any(term in date_str for term in ['day', 'week', 'hour']):
                    recent_news.append(item)
                elif 'month' in date_str and any(num in date_str for num in ['1', '2']):
                    recent_news.append(item)

            return recent_news[:3]
    except Exception as e:
        print(f"      ⚠️ News search failed: {str(e)}")

    return []


def scrape_article(url, max_length=4000):
    """
    Scrape article content via Firecrawl

    Returns:
        str: Article content or None
    """
    if not FIRECRAWL_API_KEY:
        return None

    firecrawl_url = "https://api.firecrawl.dev/v0/scrape"

    headers = {
        "Authorization": f"Bearer {FIRECRAWL_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "url": url,
        "formats": ["markdown"],
        "onlyMainContent": True,
        "waitFor": 2000
    }

    try:
        response = requests.post(firecrawl_url, headers=headers, json=payload, timeout=25)

        if response.status_code == 200:
            content = response.json().get("data", {}).get("markdown", "")
            content = clean_scraped_content(content)
            return content[:max_length] if content else None
    except Exception as e:
        print(f"      ⚠️ Scrape failed: {str(e)}")

    return None


def clean_scraped_content(content):
    """Remove noise from scraped content"""
    if not content:
        return ""

    # Remove common noise patterns
    noise_patterns = [
        r'Subscribe.*newsletter',
        r'Sign up for.*updates',
        r'Cookie Policy',
        r'Privacy Policy',
        r'Terms of Service',
        r'\[.*?\]\(.*?\)',  # Markdown links
    ]

    for pattern in noise_patterns:
        content = re.sub(pattern, '', content, flags=re.IGNORECASE)

    # Remove excessive whitespace
    content = re.sub(r'\n{3,}', '\n\n', content)

    return content.strip()


def scrape_article_cached(url, cache_manager, max_length=4000):
    """
    Scrape article content with caching (saves Firecrawl credits)

    Args:
        url: URL to scrape
        cache_manager: CacheManager instance
        max_length: Max content length

    Returns:
        str: Article content or None
    """
    if not should_scrape(url):
        print(f"      ⏭️ Skipping (not useful): {url[:50]}...")
        return None

    # Check cache first
    cached = cache_manager.get_scrape_cache(url)
    if cached:
        print(f"      📦 Scrape cache hit")
        return cached

    # Make actual API call
    content = scrape_article(url, max_length)

    # Cache the result if successful
    if content:
        cache_manager.set_scrape_cache(url, content)

    return content


def perform_research(company_name, city, cache_manager):
    """
    Main research orchestration

    Args:
        company_name: Company to research
        city: City location
        cache_manager: CacheManager instance

    Returns:
        dict: Research data
    """
    print(f"\n    🔍 Researching: {company_name}...")

    cache_key = f"{company_name}_{city}"

    research_data = {
        "company": company_name,
        "city": city,
        "identity": None,
        "scraped_content": [],
        "timestamp": datetime.now().isoformat()
    }

    try:
        # Phase 1: Identity (website/about page)
        print("      🏢 Phase 1: Business identity...")
        cached_identity = cache_manager.get('identity', cache_key, max_age_days=None)

        if cached_identity:
            research_data["identity"] = cached_identity
            print("      📦 Cached identity")
        else:
            # Check if search results are cached
            identity_results = cache_manager.get_search_cache('identity', company_name, city)

            if identity_results:
                print("      📦 Cached identity search results")
            else:
                # Search for company about page
                identity_query = f"{company_name} {city} about company official"
                identity_results = search_google(identity_query, num_results=2)
                # Cache search results for 7 days
                cache_manager.set_search_cache('identity', company_name, city, identity_results)

            if identity_results:
                best_result = identity_results[0]
                # Use cached scraper
                scraped = scrape_article_cached(best_result.get("link"), cache_manager)
                if scraped and len(scraped) > 200:
                    research_data["identity"] = scraped
                    cache_manager.set('identity', cache_key, scraped)
                    print(f"      ✅ Scraped identity ({len(scraped)} chars)")

        time.sleep(1)

        # Phase 2: Recent News (expires after 14 days)
        print("      📰 Phase 2: Recent news...")
        cached_news = cache_manager.get('news', cache_key, max_age_days=14)

        if cached_news:
            research_data["scraped_content"] = cached_news
            try:
                cache_age = (datetime.now() - datetime.fromisoformat(
                    cache_manager.cache['news'][cache_key]['timestamp']
                )).days
                print(f"      📦 Cached news ({cache_age}d old)")
            except:
                print(f"      📦 Cached news")
        else:
            # Check if news search results are cached
            news_results = cache_manager.get_search_cache('news', company_name, city)

            if news_results:
                print("      📦 Cached news search results")
            else:
                print("      🔄 Fetching fresh news...")
                news_results = search_news(company_name)
                # Cache news search results for 7 days
                cache_manager.set_search_cache('news', company_name, city, news_results)

            for news_item in news_results:
                # Validate it's about this company
                if company_name.lower() in news_item.get('title', '').lower():
                    # Use cached scraper
                    article_content = scrape_article_cached(news_item.get('link'), cache_manager)
                    if article_content and len(article_content) > 200:
                        research_data["scraped_content"].append({
                            "url": news_item.get("link"),
                            "title": news_item.get("title"),
                            "content": article_content,
                            "date": news_item.get("date", "recent"),
                            "source": news_item.get("source", "unknown")
                        })
                        print(f"      ✅ News: {news_item.get('title', '')[:60]}...")
                        time.sleep(1)

                        if len(research_data["scraped_content"]) >= 2:
                            break  # Limit to 2 news articles

            # Strategic fallback if no news found
            if not research_data["scraped_content"]:
                print("      🔄 No recent news, trying strategic search...")

                # Check cache for strategic search
                strategic_results = cache_manager.get_search_cache('strategic', company_name, city)
                if strategic_results:
                    print("      📦 Cached strategic search results")
                else:
                    strategic_query = f"{company_name} announcement launch news India"
                    strategic_results = search_google(strategic_query, num_results=2)
                    cache_manager.set_search_cache('strategic', company_name, city, strategic_results)

                for result in strategic_results:
                    if company_name.lower() in result.get('title', '').lower():
                        # Use cached scraper
                        content = scrape_article_cached(result.get('link'), cache_manager)
                        if content:
                            research_data["scraped_content"].append({
                                "url": result.get("link"),
                                "title": result.get("title"),
                                "content": content,
                                "date": "Recent",
                                "source": "strategic_search"
                            })
                            print(f"      ✅ Strategic: {result.get('title', '')[:60]}...")
                            break

            # Cache news results
            cache_manager.set('news', cache_key, research_data["scraped_content"])
            print(f"      ✅ Found {len(research_data['scraped_content'])} articles")

    except Exception as e:
        print(f"      ❌ Research error: {str(e)}")

    return research_data


def assess_research_quality(research_data, enriched_data):
    """
    Assess quality of research data

    Returns:
        str: 'High', 'Medium', or 'Low'
    """
    news_count = len(research_data.get('scraped_content', []))
    has_identity = bool(research_data.get('identity')) and len(research_data.get('identity', '')) > 200
    has_enrichment = enriched_data.get('source') not in ['none', 'inferred']

    if news_count >= 2 and has_identity and has_enrichment:
        return "High"
    elif news_count >= 1 or has_identity:
        return "Medium"
    else:
        return "Low"