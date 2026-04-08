"""
Cache Manager Module
Handles smart caching with expiry for different data types
"""

import json
import os
import hashlib
from datetime import datetime
from config import RESEARCH_CACHE_FILE


class CacheManager:
    def __init__(self, cache_file=RESEARCH_CACHE_FILE):
        self.cache_file = cache_file
        self.cache = self._load_cache()

    def _load_cache(self):
        """Load cache from disk"""
        default_cache = {
            "enrichment": {},
            "identity": {},
            "news": {},
            "search": {},
            "scrapes": {},
            "message_templates": {}
        }
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r') as f:
                    loaded = json.load(f)
                    # Ensure all cache types exist
                    for key in default_cache:
                        if key not in loaded:
                            loaded[key] = {}
                    return loaded
            except:
                return default_cache
        return default_cache

    def save(self):
        """Save cache to disk"""
        with open(self.cache_file, 'w') as f:
            json.dump(self.cache, f, indent=2)

    def get(self, cache_type, key, max_age_days=None):
        """
        Get cached data if fresh enough

        Args:
            cache_type: 'enrichment', 'identity', or 'news'
            key: Cache key (e.g., "Company_City")
            max_age_days: Maximum age in days (None = never expires)

        Returns:
            Cached data or None if not found/expired
        """
        entry = self.cache.get(cache_type, {}).get(key)

        if not entry:
            return None

        # Check expiry
        if max_age_days is not None and 'timestamp' in entry:
            try:
                cached_time = datetime.fromisoformat(entry['timestamp'])
                age_days = (datetime.now() - cached_time).days

                if age_days > max_age_days:
                    return None  # Expired
            except:
                return None

        return entry.get('data')

    def set(self, cache_type, key, data):
        """
        Save data to cache with timestamp

        Args:
            cache_type: 'enrichment', 'identity', or 'news'
            key: Cache key
            data: Data to cache
        """
        if cache_type not in self.cache:
            self.cache[cache_type] = {}

        self.cache[cache_type][key] = {
            'data': data,
            'timestamp': datetime.now().isoformat()
        }

        self.save()

    def delete(self, cache_type, key):
        """Delete a specific cache entry"""
        if cache_type in self.cache and key in self.cache[cache_type]:
            del self.cache[cache_type][key]
            self.save()
            return True
        return False

    def clear(self, cache_type=None):
        """Clear cache (specific type or all)"""
        if cache_type:
            self.cache[cache_type] = {}
        else:
            self.cache = {
                "enrichment": {},
                "identity": {},
                "news": {},
                "search": {},
                "scrapes": {},
                "message_templates": {}
            }
        self.save()

    def stats(self):
        """Get cache statistics"""
        stats = {}
        for cache_type in ['enrichment', 'identity', 'news', 'search', 'scrapes', 'message_templates']:
            count = len(self.cache.get(cache_type, {}))
            stats[cache_type] = count
        return stats

    # =========================================================================
    # SEARCH RESULT CACHING (Serper API)
    # =========================================================================

    def _normalize_key(self, s):
        """Normalize string for cache key"""
        return str(s).lower().strip().replace(' ', '_').replace('/', '_')

    def get_search_cache(self, query_type, company_name, city):
        """
        Get cached search results (7-day expiry)

        Args:
            query_type: 'identity' or 'news'
            company_name: Company name
            city: City name

        Returns:
            Cached search results or None
        """
        key = f"{query_type}_{self._normalize_key(company_name)}_{self._normalize_key(city)}"
        return self.get('search', key, max_age_days=7)

    def set_search_cache(self, query_type, company_name, city, results):
        """Cache search results"""
        key = f"{query_type}_{self._normalize_key(company_name)}_{self._normalize_key(city)}"
        self.set('search', key, results)

    # =========================================================================
    # URL SCRAPE CACHING (Firecrawl API)
    # =========================================================================

    def get_scrape_cache(self, url):
        """
        Get cached scrape result by URL (30-day expiry)

        Args:
            url: URL that was scraped

        Returns:
            Cached content or None
        """
        url_hash = hashlib.md5(url.encode()).hexdigest()
        return self.get('scrapes', url_hash, max_age_days=30)

    def set_scrape_cache(self, url, content):
        """Cache scrape result"""
        url_hash = hashlib.md5(url.encode()).hexdigest()
        self.set('scrapes', url_hash, content)

    # =========================================================================
    # MESSAGE TEMPLATE CACHING (Claude API)
    # =========================================================================

    def get_message_template(self, profile_key):
        """
        Get cached message template (never expires)

        Args:
            profile_key: Profile key like "industry_biztype_size_country"

        Returns:
            Cached template or None
        """
        return self.get('message_templates', profile_key)

    def set_message_template(self, profile_key, messages):
        """Cache message template"""
        self.set('message_templates', profile_key, messages)