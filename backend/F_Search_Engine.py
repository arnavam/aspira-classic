import time
from duckduckgo_search import DDGS
from duckduckgo_search.exceptions import DuckDuckGoSearchException
import logging
from functools import lru_cache


logger = logging.getLogger(__name__)
file_handler = logging.FileHandler('log/F_search_engine.log')
if not logger.hasHandlers():
    logger.addHandler(file_handler)

logger.debug("This is a test log message")

exclude_domains = ['reddit', 'coursera']
include_domains = []
exclude_title = ['course', 'tutorial']


from app.config import settings

@lru_cache(maxsize=1)
def get_ddgs():
    return DDGS()

@lru_cache(maxsize=1)
def get_tavily():
    if settings.TAVILY_API_KEY:
        try:
            from tavily import TavilyClient
            return TavilyClient(api_key=settings.TAVILY_API_KEY)
        except ImportError:
            logger.warning("tavily-python not installed")
    return None

def search(search_query='Machine Learning', no=2, items=None):
    a = []
    domains = list(include_domains) + list(items or [])
    start_time = time.time()
    
    results = []
    
    # 1. Try Tavily first
    tavily_client = get_tavily()
    tavily_success = False
    
    if tavily_client:
        try:
            logger.info("Trying Tavily search first...")
            all_queries = [search_query] + [f"{search_query} {i}" for i in domains]
            
            for q in all_queries:
                res = tavily_client.search(query=q, max_results=no if q == search_query else 1)
                for item in res.get('results', []):
                    results.append({'title': item.get('title', ''), 'href': item.get('url', '')})
            
            tavily_success = True
            logger.info("Tavily search successful.")
        except Exception as e:
            logger.warning(f"Tavily search failed: {e}. Falling back to DuckDuckGo.")
            results = []

    # 2. Fallback to DuckDuckGo
    if not tavily_success:
        ddgs = get_ddgs()
        try:
            results = list(ddgs.text(
                keywords=search_query,
                safesearch='off',
                timelimit='w',
                max_results=no
            ))

            for i in domains:
                try:
                    name = search_query + ' ' + i
                    I = list(ddgs.text(
                        keywords=name,
                        safesearch='off',
                        timelimit='w',
                        max_results=1
                    ))
                    if isinstance(I, list):
                        results += I

                except Exception as e:
                    logger.warning(f"Error with DDG keyword {i}: {e}")
        except DuckDuckGoSearchException as e:
            logger.warning(f"DDG Error: {e}")
            if "Ratelimit" in str(e):
                logger.warning("Rate limit exceeded.")
            results = []

    # Loop through the results and apply filters
    for idx, item in enumerate(results, 1):
        if isinstance(item, dict) and 'href' in item:
            if any(domain in item['href'] for domain in exclude_domains):
                continue
            if any(domain.lower() in item['title'].lower() for domain in exclude_title):
                continue

            logger.info(f"{idx}. {item['title']}")
            logger.info(f"Link: {item['href']}")
            logger.info('-' * 50)
            if item['href'] not in a:
                a.append(item['href'])

    logger.warning(time.time() - start_time)
    if not a:
        logger.error("No valid links found after applying filters.")
        print("No valid links found. Please try a different search query.")

    return a


if __name__ == "__main__":
    search_results = search('Machine Learning', no=10)
