"""
Enrichment Module
Handles company data enrichment via Apollo and BuiltWith
"""

import requests
import time
from config import APOLLO_API_KEY, BUILTWITH_API_KEY

def infer_business_type(company_name):
    """Fallback: Guess business type from company name"""
    name_lower = company_name.lower()

    # D2C/Retail indicators
    if any(word in name_lower for word in ['fashion', 'beauty', 'cosmetics', 'eyewear', 'clothing', 'store']):
        return {"business_type": "D2C", "industry": "Retail/Fashion", "source": "inferred"}

    # SaaS/Tech indicators
    if any(word in name_lower for word in ['tech', 'software', 'cloud', 'ai', 'analytics', 'data']):
        return {"business_type": "SaaS", "industry": "Technology", "source": "inferred"}

    # Service/Agency indicators
    if any(word in name_lower for word in ['consulting', 'agency', 'services', 'solutions']):
        return {"business_type": "B2B", "industry": "Professional Services", "source": "inferred"}

    return {"business_type": "B2B", "industry": "General", "source": "inferred"}

def assess_research_quality(research_data, enriched_data):
    """
    Assess the overall quality of research and enrichment data

    Args:
        research_data: dict from perform_research()
        enriched_data: dict from enrich_company()

    Returns:
        str: 'high', 'medium', or 'low'
    """
    score = 0

    # Check enrichment data quality
    if enriched_data:
        # Good source (Apollo vs inferred)
        if enriched_data.get('source') == 'apollo':
            score += 3
        elif enriched_data.get('source') == 'inferred':
            score += 1

        # Has industry info
        if enriched_data.get('industry') and enriched_data.get('industry') != 'Unknown':
            score += 1

        # Has employee count
        if enriched_data.get('employee_count') and enriched_data.get('employee_count') != 'Unknown':
            score += 1

        # Has website
        if enriched_data.get('website'):
            score += 1

        # Has tech stack data
        if enriched_data.get('tech_stack') and enriched_data['tech_stack'].get('categories'):
            score += 2

    # Check research data quality
    if research_data:
        # Has identity/about info
        if research_data.get('identity'):
            score += 2

        # Has scraped news/content
        scraped_content = research_data.get('scraped_content', [])
        if scraped_content:
            if len(scraped_content) >= 3:
                score += 3
            elif len(scraped_content) >= 1:
                score += 2

        # Has search results
        if research_data.get('search_results'):
            score += 1

    # Determine quality level
    if score >= 10:
        return 'high'
    elif score >= 5:
        return 'medium'
    else:
        return 'low'


def get_apollo_data(company_name):
    """
    Get basic company info from Apollo Search API (1 call)

    Returns:
        dict: Company data or None if failed
    """
    if not APOLLO_API_KEY:
        return None

    url = "https://api.apollo.io/v1/organizations/search"
    headers = {
        "Content-Type": "application/json",
        "X-Api-Key": APOLLO_API_KEY
    }
    payload = {
        "q_organization_name": company_name,
        "page": 1,
        "per_page": 1
    }

    try:
        print(f"      🔄 Apollo: Searching for {company_name}")
        response = requests.post(url, headers=headers, json=payload, timeout=15)

        if response.status_code == 200:
            results = response.json().get("organizations", [])

            if results:
                org = results[0]

                # Extract basic info
                industry_raw = org.get("industry", "Unknown")
                employee_count = org.get("estimated_num_employees", "Unknown")
                website = org.get("website_url") or org.get("primary_domain")

                # Clean website URL
                if website:
                    website = website.replace('http://', '').replace('https://', '').replace('www.', '').split('/')[0]

                # Classify business type
                industry_lower = str(industry_raw).lower()
                b_type = "B2B"  # Default

                if any(x in industry_lower for x in ['retail', 'ecommerce', 'consumer', 'fashion']):
                    b_type = "D2C"
                elif any(x in industry_lower for x in ['software', 'saas', 'technology', 'internet']):
                    b_type = "SaaS"
                elif any(x in industry_lower for x in ['finance', 'fintech', 'banking']):
                    b_type = "FinTech"
                elif any(x in industry_lower for x in ['health', 'medical', 'hospital', 'pharma']):
                    b_type = "Healthcare"

                data = {
                    "source": "apollo",
                    "name": org.get("name"),
                    "industry": industry_raw,
                    "employee_count": str(employee_count),
                    "revenue": org.get("estimated_annual_revenue"),
                    "website": website,
                    "linkedin": org.get("linkedin_url"),
                    "business_type": b_type,
                    "founded_year": org.get("founded_year"),
                    "city": org.get("city"),
                    "state": org.get("state"),
                    "country": org.get("country", "India")
                }

                print(f"      ✅ Apollo: {industry_raw} | {employee_count} employees | {data['country']}")
                return data
            else:
                print(f"      ⚠️ Apollo: No results found")
                return None

        elif response.status_code == 401:
            print(f"      ❌ Apollo: Invalid API key")
            return None
        elif response.status_code == 429:
            print(f"      ❌ Apollo: Rate limit exceeded")
            return None
        else:
            print(f"      ⚠️ Apollo: HTTP {response.status_code}")
            return None

    except Exception as e:
        print(f"      ⚠️ Apollo Error: {str(e)}")
        return None

def get_builtwith_data(domain):
    """
    Get tech stack categories from BuiltWith Free API (1 call)

    Returns:
        dict: Tech categories with counts or empty dict
    """
    if not BUILTWITH_API_KEY or not domain:
        return {}

    url = "https://api.builtwith.com/free1/api.json"
    params = {
        "KEY": BUILTWITH_API_KEY,
        "LOOKUP": domain
    }

    try:
        print(f"      🔧 BuiltWith: Scanning {domain}")
        response = requests.get(url, params=params, timeout=20)

        if response.status_code == 200:
            data = response.json()

            tech_data = {
                "analytics": 0,
                "javascript": 0,
                "widgets": 0,
                "hosting": 0,
                "ecommerce": 0,
                "cms": 0,
                "categories": []
            }

            # Parse groups
            if "groups" in data:
                for group in data["groups"]:
                    group_name = group.get("name", "").lower()
                    live_count = group.get("live", 0)

                    if live_count > 0:
                        # Map to our categories
                        if group_name in tech_data:
                            tech_data[group_name] = live_count

                        # Store all categories
                        tech_data["categories"].append({
                            "name": group_name,
                            "count": live_count
                        })

                print(f"      ✅ BuiltWith: {len(tech_data['categories'])} tech categories")
                return tech_data
            else:
                print(f"      ⚠️ BuiltWith: No data found")
                return {}

        elif response.status_code == 403:
            print(f"      ❌ BuiltWith: Invalid API key or out of credits")
            return {}
        else:
            print(f"      ⚠️ BuiltWith: HTTP {response.status_code}")
            return {}

    except Exception as e:
        print(f"      ⚠️ BuiltWith Error: {str(e)}")
        return {}

def assess_research_quality(research_data, enriched_data):
    """
    Assess the overall quality of research and enrichment data

    Args:
        research_data: dict from perform_research()
        enriched_data: dict from enrich_company()

    Returns:
        str: 'high', 'medium', or 'low'
    """
    score = 0

    # Check enrichment data quality
    if enriched_data:
        # Good source (Apollo vs inferred)
        if enriched_data.get('source') == 'apollo':
            score += 3
        elif enriched_data.get('source') == 'inferred':
            score += 1

        # Has industry info
        if enriched_data.get('industry') and enriched_data.get('industry') != 'Unknown':
            score += 1

        # Has employee count
        if enriched_data.get('employee_count') and enriched_data.get('employee_count') != 'Unknown':
            score += 1

        # Has website
        if enriched_data.get('website'):
            score += 1

        # Has tech stack data
        if enriched_data.get('tech_stack') and enriched_data['tech_stack'].get('categories'):
            score += 2

    # Check research data quality
    if research_data:
        # Has identity/about info
        if research_data.get('identity'):
            score += 2

        # Has scraped news/content
        scraped_content = research_data.get('scraped_content', [])
        if scraped_content:
            if len(scraped_content) >= 3:
                score += 3
            elif len(scraped_content) >= 1:
                score += 2

        # Has search results
        if research_data.get('search_results'):
            score += 1

    # Determine quality level
    if score >= 10:
        return 'high'
    elif score >= 5:
        return 'medium'
    else:
        return 'low'

def enrich_company(company_name, city, cache_manager):
    """
    Main enrichment function

    Args:
        company_name: Company to research
        city: City location
        cache_manager: CacheManager instance

    Returns:
        dict: Enriched company data
    """
    # Normalize company name for caching
    normalized_name = company_name.lower().strip().replace(' ', '_')
    cache_key = f"{company_name}_{city}"
    name_only_key = f"{normalized_name}_"  # Company-name-only key (no city)

    # Step 1: Try company-name-only cache first (saves API calls for same company, different city)
    cached_by_name = cache_manager.get('enrichment', name_only_key, max_age_days=None)
    if cached_by_name:
        print("      ♻️ Using cached enrichment (name-only match)")
        return cached_by_name

    # Step 2: Try with city (exact match)
    cached = cache_manager.get('enrichment', cache_key, max_age_days=None)
    if cached:
        print("      ♻️ Using cached enrichment")
        return cached

    # Default fallback
    enriched_data = {
        "source": "none",
        "name": company_name,
        "industry": "Unknown",
        "employee_count": "Unknown",
        "business_type": "unknown",
        "country": "India",
        "website": None,
        "tech_stack": {}
    }

    # Step 1: Get Apollo data
    apollo_data = get_apollo_data(company_name)

    if apollo_data:
        enriched_data.update(apollo_data)

        # Step 2: Get tech stack if we have a website
        if apollo_data.get('website'):
            time.sleep(1)  # Rate limiting
            tech_data = get_builtwith_data(apollo_data['website'])
            enriched_data['tech_stack'] = tech_data
    else:
        # Fallback to inference
        inferred = infer_business_type(company_name)
        enriched_data.update(inferred)
        print(f"      🔮 Inferred: {enriched_data['business_type']}")

    # Cache the result both ways (with city and name-only)
    cache_manager.set('enrichment', cache_key, enriched_data)
    cache_manager.set('enrichment', name_only_key, enriched_data)  # Also cache by name only

    return enriched_data

def determine_tech_profile(tech_stack):
    """
    Analyze tech stack to determine company's tech sophistication

    Returns:
        str: 'tech_heavy', 'moderate', 'minimal', or 'unknown'
    """
    if not tech_stack or not tech_stack.get('categories'):
        return 'unknown'

    analytics = tech_stack.get('analytics', 0)
    javascript = tech_stack.get('javascript', 0)
    widgets = tech_stack.get('widgets', 0)
    total_categories = len(tech_stack.get('categories', []))

    # Scoring
    if analytics >= 10 or javascript >= 15 or total_categories >= 20:
        return 'tech_heavy'
    elif analytics >= 5 or javascript >= 8 or total_categories >= 10:
        return 'moderate'
    elif total_categories > 0:
        return 'minimal'
    else:
        return 'unknown'

def get_primary_pain_point(tech_stack, business_type):
    """
    Determine primary pain point based on tech stack and business type

    Returns:
        str: Pain point key from config.PAIN_POINTS
    """
    if not tech_stack:
        return None

    analytics = tech_stack.get('analytics', 0)
    javascript = tech_stack.get('javascript', 0)
    widgets = tech_stack.get('widgets', 0)
    hosting = tech_stack.get('hosting', 0)

    # Priority-based selection
    if analytics >= 8:
        return 'analytics_high'
    elif widgets >= 15:
        return 'widgets_high'
    elif javascript >= 12:
        return 'javascript_high'
    elif hosting >= 5:
        return 'hosting_high'

    return None