"""
enrich_leads_deep.py — Multi-Layer Email Discovery Pipeline

Replaces the homepage-only scraper with a deep, multi-layer email discovery engine.
Crawls subpages, PDFs, sitemaps, robots.txt, structured data, JS files, and more.
Each discovered email gets a confidence score. The best email wins.

Drop-in replacement for enrich_leads_free.py — same CLI interface.
"""

import sqlite3
import os
import re
import time
import json
import argparse
import random
import io
import urllib.parse
import xml.etree.ElementTree as ET
from html import unescape as html_unescape
from collections import defaultdict

import requests
from bs4 import BeautifulSoup

# Optional imports — graceful degradation if missing
try:
    from PyPDF2 import PdfReader
    HAS_PYPDF2 = True
except ImportError:
    HAS_PYPDF2 = False
    print("Warning: PyPDF2 not installed. PDF extraction disabled. Install with: pip install PyPDF2")

try:
    import dns.resolver
    HAS_DNS = True
except ImportError:
    HAS_DNS = False
    print("Warning: dnspython not installed. MX validation disabled. Install with: pip install dnspython")


# ─────────────────────────────────────────────────────
# Constants & Configuration
# ─────────────────────────────────────────────────────

# Max pages to crawl per domain (prevent runaway crawling)
MAX_PAGES_PER_DOMAIN = 25

# Max PDFs to download per domain
MAX_PDFS_PER_DOMAIN = 5

# Max PDF file size in bytes (2MB)
MAX_PDF_SIZE = 2 * 1024 * 1024

# Max JS files to scan per domain
MAX_JS_FILES = 10

# Request timeout (connect, read) in seconds
REQUEST_TIMEOUT = (3.05, 8)

# Delay between HTTP requests to the same domain (seconds)
CRAWL_DELAY = 0.5

# Common subpages where emails hide
COMMON_SUBPAGES = [
    "/contact", "/contact-us", "/contactus", "/get-in-touch",
    "/about", "/about-us", "/aboutus", "/about-company",
    "/team", "/our-team", "/leadership", "/management",
    "/support", "/help", "/faq", "/customer-service",
    "/careers", "/jobs", "/join-us", "/work-with-us",
    "/privacy", "/privacy-policy", "/terms", "/terms-of-service",
    "/legal", "/disclaimer", "/impressum",
    "/press", "/media", "/news", "/newsroom",
    "/investors", "/investor-relations",
    "/partners", "/vendors", "/suppliers",
    "/blog",
    "/sales",
]

# Email regex — robust pattern
EMAIL_REGEX = re.compile(
    r'[a-zA-Z0-9][a-zA-Z0-9._%+\-]*@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,15}'
)

# Obfuscated email patterns
OBFUSCATED_PATTERNS = [
    # john [at] company [dot] com
    re.compile(
        r'([a-zA-Z0-9._%+\-]+)\s*[\[\(]\s*at\s*[\]\)]\s*'
        r'([a-zA-Z0-9.\-]+)\s*[\[\(]\s*dot\s*[\]\)]\s*'
        r'([a-zA-Z]{2,15})',
        re.IGNORECASE
    ),
    # john(at)company(dot)com — no brackets
    re.compile(
        r'([a-zA-Z0-9._%+\-]+)\s*\(at\)\s*'
        r'([a-zA-Z0-9.\-]+)\s*\(dot\)\s*'
        r'([a-zA-Z]{2,15})',
        re.IGNORECASE
    ),
]

# Fullwidth character map for Unicode tricks
FULLWIDTH_MAP = {
    '\uff20': '@',   # ＠
    '\uff0e': '.',   # ．
}

# File extensions that are false positives
EXCLUDED_EXTENSIONS = (
    '.png', '.jpg', '.jpeg', '.gif', '.css', '.js', '.svg', '.webp',
    '.ico', '.woff', '.woff2', '.ttf', '.eot', '.map'
)

# Domains that are always false positives
EXCLUDED_DOMAINS = {
    'example.com', 'email.com', 'domain.com', 'yourcompany.com',
    'company.com', 'test.com', 'sentry.io', 'wixpress.com',
    'w3.org', 'schema.org', 'wordpress.org', 'gravatar.com',
    'googleapis.com', 'google.com', 'gstatic.com', 'jquery.com',
    'cloudflare.com', 'bootstrapcdn.com',
}

# Common guessable email prefixes
GUESS_PREFIXES = [
    "info", "sales", "contact", "hello", "support", "office",
    "admin", "hr", "careers", "marketing", "service", "enquiry",
    "inquiry",
]

# User-Agent header
HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/125.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
}

# Confidence scoring table
CONFIDENCE_SCORES = {
    'mailto_contact_page': 100,
    'schema_org':          95,
    'mailto_any_page':     90,
    'pdf_document':        85,
    'html_contact_page':   80,
    'cloudflare_decoded':  75,
    'html_comment':        70,
    'javascript_file':     65,
    'meta_tag':            60,
    'html_any_page':       50,
    'css_file':            40,
    'sitemap_discovery':   35,
    'guessed_mx_valid':    25,
    'guessed_no_mx':       15,
}


# ─────────────────────────────────────────────────────
# Utility Functions
# ─────────────────────────────────────────────────────

def extract_domain(url):
    """Extract the clean domain (e.g. example.com) from a URL."""
    if not url or url == 'N/A':
        return None
    try:
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc
        if domain.startswith("www."):
            domain = domain[4:]
        return domain.lower() if domain else None
    except Exception:
        return None


def normalize_url(base_url, path):
    """Join a base URL with a relative path and normalize."""
    try:
        full = urllib.parse.urljoin(base_url, path)
        parsed = urllib.parse.urlparse(full)
        # Only follow http/https
        if parsed.scheme not in ('http', 'https'):
            return None
        return full
    except Exception:
        return None


def is_same_domain(url, domain):
    """Check if a URL belongs to the same domain."""
    url_domain = extract_domain(url)
    if not url_domain:
        return False
    return url_domain == domain or url_domain.endswith('.' + domain)


def safe_get(url, timeout=REQUEST_TIMEOUT, max_size=None, stream=False):
    """
    Make a GET request with error handling, timeout, and optional size limit.
    Returns (response, error_string). Response may be None on failure.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout, stream=stream,
                            allow_redirects=True)
        if resp.status_code != 200:
            return None, f"HTTP {resp.status_code}"

        if max_size and not stream:
            content_length = resp.headers.get('Content-Length')
            if content_length and int(content_length) > max_size:
                return None, f"Too large ({content_length} bytes)"

        return resp, None
    except requests.exceptions.Timeout:
        return None, "Timeout"
    except requests.exceptions.ConnectionError:
        return None, "Connection error"
    except Exception as e:
        return None, str(e)


# ─────────────────────────────────────────────────────
# Email Cleaning & Validation
# ─────────────────────────────────────────────────────

def clean_email(email):
    """Normalize and clean a single email address."""
    email = email.strip().lower()
    # Remove trailing punctuation
    email = email.rstrip('.>,;:)]}"\'')
    email = email.lstrip('<([{"\' ')
    return email


def is_valid_email(email):
    """Check if an email passes basic validation."""
    email = clean_email(email)

    if not EMAIL_REGEX.fullmatch(email):
        return False

    # Check for excluded extensions (asset false positives)
    if any(email.endswith(ext) for ext in EXCLUDED_EXTENSIONS):
        return False

    # Check for excluded domains
    parts = email.split('@')
    if len(parts) != 2:
        return False
    domain = parts[1]
    if domain in EXCLUDED_DOMAINS:
        return False

    # Reject obviously fake
    local = parts[0]
    if local in ('noreply', 'no-reply', 'donotreply', 'do-not-reply',
                 'mailer-daemon', 'postmaster'):
        return False

    return True


def check_mx_record(domain):
    """Check if a domain has MX records (can receive email)."""
    if not HAS_DNS:
        return True  # Assume valid if we can't check

    try:
        answers = dns.resolver.resolve(domain, 'MX', lifetime=5)
        return len(answers) > 0
    except Exception:
        return False


_mx_cache = {}

def validate_email_domain(email):
    """Validate that the email's domain has MX records. Uses a cache."""
    domain = email.split('@')[1]
    if domain not in _mx_cache:
        _mx_cache[domain] = check_mx_record(domain)
    return _mx_cache[domain]


# ─────────────────────────────────────────────────────
# Tier 5: Deobfuscation & Decoding
# ─────────────────────────────────────────────────────

def decode_cloudflare_email(encoded_string):
    """
    Decode Cloudflare's data-cfemail obfuscation.
    The first two hex chars are the XOR key; remaining chars are XOR'd email bytes.
    """
    try:
        key = int(encoded_string[:2], 16)
        decoded = ''
        for i in range(2, len(encoded_string), 2):
            decoded += chr(int(encoded_string[i:i+2], 16) ^ key)
        return decoded
    except Exception:
        return None


def decode_html_entities(text):
    """Decode HTML entities like &#109;&#97;&#105;&#108; → mail."""
    return html_unescape(text)


def normalize_fullwidth(text):
    """Replace fullwidth Unicode characters with their ASCII equivalents."""
    for fw_char, ascii_char in FULLWIDTH_MAP.items():
        text = text.replace(fw_char, ascii_char)
    return text


def find_obfuscated_emails(text):
    """Find emails hidden with [at]/[dot] or (at)/(dot) patterns."""
    results = []
    for pattern in OBFUSCATED_PATTERNS:
        for match in pattern.finditer(text):
            local, domain, tld = match.groups()
            email = f"{local}@{domain}.{tld}"
            if is_valid_email(email):
                results.append(clean_email(email))
    return results


# ─────────────────────────────────────────────────────
# Tier 1: URL Discovery
# ─────────────────────────────────────────────────────

def discover_urls_from_robots(base_url, domain):
    """Parse robots.txt for interesting paths."""
    urls = set()
    robots_url = normalize_url(base_url, '/robots.txt')
    if not robots_url:
        return urls

    resp, err = safe_get(robots_url)
    if not resp:
        return urls

    # Look for Sitemap directives
    for line in resp.text.splitlines():
        line = line.strip()
        if line.lower().startswith('sitemap:'):
            sitemap_url = line.split(':', 1)[1].strip()
            urls.add(('sitemap', sitemap_url))

        # Look for paths that might contain contact info
        if line.lower().startswith(('allow:', 'disallow:')):
            path = line.split(':', 1)[1].strip()
            for keyword in ('contact', 'about', 'team', 'support', 'help', 'careers'):
                if keyword in path.lower():
                    full_url = normalize_url(base_url, path.rstrip('*'))
                    if full_url and is_same_domain(full_url, domain):
                        urls.add(('robots_hint', full_url))

    return urls


def discover_urls_from_sitemap(sitemap_url, domain, max_urls=50):
    """Parse sitemap.xml and extract relevant URLs."""
    urls = set()
    resp, err = safe_get(sitemap_url)
    if not resp:
        return urls

    try:
        # Handle sitemap index (contains links to other sitemaps)
        root = ET.fromstring(resp.content)
        ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}

        # Check if it's a sitemap index
        sitemap_refs = root.findall('.//sm:sitemap/sm:loc', ns)
        if sitemap_refs:
            # It's a sitemap index — recurse into child sitemaps (limit to 3)
            for ref in sitemap_refs[:3]:
                child_urls = discover_urls_from_sitemap(ref.text, domain, max_urls=20)
                urls.update(child_urls)
            return urls

        # It's a regular sitemap — extract URLs
        locs = root.findall('.//sm:url/sm:loc', ns)
        contact_keywords = (
            'contact', 'about', 'team', 'support', 'help', 'career',
            'job', 'press', 'media', 'investor', 'partner', 'blog',
            'author', 'privacy', 'legal', 'faq', 'sales'
        )
        for loc in locs:
            url = loc.text
            if url and is_same_domain(url, domain):
                path_lower = urllib.parse.urlparse(url).path.lower()
                if any(kw in path_lower for kw in contact_keywords):
                    urls.add(('sitemap', url))
                    if len(urls) >= max_urls:
                        break
    except ET.ParseError:
        pass
    except Exception:
        pass

    return urls


def discover_all_urls(base_url, domain):
    """
    Combine all URL discovery methods:
    - Common subpages
    - robots.txt
    - sitemap.xml
    """
    urls_to_crawl = set()

    # Always crawl the homepage
    urls_to_crawl.add(('homepage', base_url))

    # Common subpages
    for path in COMMON_SUBPAGES:
        full = normalize_url(base_url, path)
        if full:
            urls_to_crawl.add(('common_subpage', full))

    # Robots.txt
    robot_results = discover_urls_from_robots(base_url, domain)
    sitemap_urls = []
    for source, url in robot_results:
        if source == 'sitemap':
            sitemap_urls.append(url)
        else:
            urls_to_crawl.add((source, url))

    # Sitemaps (from robots.txt or standard locations)
    if not sitemap_urls:
        sitemap_urls = [
            normalize_url(base_url, '/sitemap.xml'),
            normalize_url(base_url, '/sitemap_index.xml'),
        ]

    for smap_url in sitemap_urls:
        if smap_url:
            sitemap_results = discover_urls_from_sitemap(smap_url, domain)
            urls_to_crawl.update(sitemap_results)

    return urls_to_crawl


# ─────────────────────────────────────────────────────
# Tier 2: Deep Web Crawling + Email Extraction
# ─────────────────────────────────────────────────────

def classify_page(url):
    """Classify a page URL for confidence scoring."""
    path = urllib.parse.urlparse(url).path.lower()
    if any(kw in path for kw in ('contact', 'get-in-touch', 'reach-us')):
        return 'contact_page'
    return 'any_page'


def extract_emails_from_html(html_text, url, domain):
    """
    Extract emails from HTML using multiple methods:
    - Body text regex
    - mailto: links
    - HTML comments
    - Cloudflare data-cfemail
    - Schema.org / ld+json
    - Meta tags
    - Obfuscated patterns
    """
    results = []  # list of (email, source, confidence)
    page_type = classify_page(url)
    soup = BeautifulSoup(html_text, 'html.parser')

    # Decode HTML entities in the full text
    full_text = decode_html_entities(soup.get_text(separator=' '))
    full_text = normalize_fullwidth(full_text)

    # --- Method 1: mailto: links ---
    for link in soup.find_all('a', href=True):
        href = link['href']
        if href.lower().startswith('mailto:'):
            email = href[7:].split('?')[0].strip()
            email = clean_email(email)
            if is_valid_email(email):
                source = f'mailto_{page_type}'
                results.append((email, source, CONFIDENCE_SCORES.get(source, 50)))

    # --- Method 2: Regex on body text ---
    for match in EMAIL_REGEX.findall(full_text):
        email = clean_email(match)
        if is_valid_email(email):
            source = f'html_{page_type}'
            results.append((email, source, CONFIDENCE_SCORES.get(source, 50)))

    # --- Method 3: HTML comments ---
    comments = soup.find_all(string=lambda text: isinstance(text, type(soup.new_string(''))) and
                             isinstance(text, type(soup.new_string(''))))
    # BeautifulSoup Comment extraction
    from bs4 import Comment
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        for match in EMAIL_REGEX.findall(str(comment)):
            email = clean_email(match)
            if is_valid_email(email):
                results.append((email, 'html_comment', CONFIDENCE_SCORES['html_comment']))

    # --- Method 4: Cloudflare data-cfemail ---
    for tag in soup.find_all(attrs={'data-cfemail': True}):
        decoded = decode_cloudflare_email(tag['data-cfemail'])
        if decoded and is_valid_email(decoded):
            results.append((clean_email(decoded), 'cloudflare_decoded',
                           CONFIDENCE_SCORES['cloudflare_decoded']))

    # --- Method 5: Schema.org / ld+json ---
    for script in soup.find_all('script', type='application/ld+json'):
        try:
            data = json.loads(script.string or '')
            emails_found = _extract_emails_from_json(data)
            for email in emails_found:
                if is_valid_email(email):
                    results.append((clean_email(email), 'schema_org',
                                   CONFIDENCE_SCORES['schema_org']))
        except (json.JSONDecodeError, TypeError):
            pass

    # --- Method 6: Meta tags ---
    for meta in soup.find_all('meta'):
        content = meta.get('content', '') or ''
        for match in EMAIL_REGEX.findall(content):
            email = clean_email(match)
            if is_valid_email(email):
                results.append((email, 'meta_tag', CONFIDENCE_SCORES['meta_tag']))

    # --- Method 7: Obfuscated patterns ---
    for email in find_obfuscated_emails(full_text):
        results.append((email, f'html_{page_type}', CONFIDENCE_SCORES.get(f'html_{page_type}', 50)))

    # --- Method 8: Regex on raw HTML (catches things BeautifulSoup misses) ---
    raw_html = decode_html_entities(html_text)
    raw_html = normalize_fullwidth(raw_html)
    for match in EMAIL_REGEX.findall(raw_html):
        email = clean_email(match)
        if is_valid_email(email):
            source = f'html_{page_type}'
            results.append((email, source, CONFIDENCE_SCORES.get(source, 50)))

    return results


def _extract_emails_from_json(data):
    """Recursively extract email fields from JSON-LD data."""
    emails = []
    if isinstance(data, dict):
        for key, value in data.items():
            if key.lower() == 'email' and isinstance(value, str):
                emails.append(value.replace('mailto:', ''))
            else:
                emails.extend(_extract_emails_from_json(value))
    elif isinstance(data, list):
        for item in data:
            emails.extend(_extract_emails_from_json(item))
    return emails


def discover_resources_on_page(soup, base_url, domain):
    """Find PDFs, JS files, and CSS files linked from a page."""
    pdfs = set()
    js_files = set()
    css_files = set()

    for link in soup.find_all(['a', 'link'], href=True):
        href = link['href']
        full_url = normalize_url(base_url, href)
        if not full_url:
            continue

        lower_href = href.lower()
        if lower_href.endswith('.pdf'):
            pdfs.add(full_url)
        elif lower_href.endswith('.css'):
            if is_same_domain(full_url, domain):
                css_files.add(full_url)

    for script in soup.find_all('script', src=True):
        src = script['src']
        full_url = normalize_url(base_url, src)
        if full_url and is_same_domain(full_url, domain):
            js_files.add(full_url)

    return pdfs, js_files, css_files


# ─────────────────────────────────────────────────────
# Tier 3: PDF Document Extraction
# ─────────────────────────────────────────────────────

def extract_emails_from_pdf(pdf_url):
    """Download a PDF and extract emails from its text content."""
    if not HAS_PYPDF2:
        return []

    results = []
    resp, err = safe_get(pdf_url, max_size=MAX_PDF_SIZE)
    if not resp:
        return results

    try:
        # Check actual content size
        if len(resp.content) > MAX_PDF_SIZE:
            return results

        reader = PdfReader(io.BytesIO(resp.content))
        text_parts = []
        for page in reader.pages[:20]:  # Limit to first 20 pages
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)

        full_text = ' '.join(text_parts)
        full_text = decode_html_entities(full_text)
        full_text = normalize_fullwidth(full_text)

        for match in EMAIL_REGEX.findall(full_text):
            email = clean_email(match)
            if is_valid_email(email):
                results.append((email, 'pdf_document', CONFIDENCE_SCORES['pdf_document']))

        # Also check for obfuscated patterns
        for email in find_obfuscated_emails(full_text):
            results.append((email, 'pdf_document', CONFIDENCE_SCORES['pdf_document']))

    except Exception as e:
        print(f"    PDF parse error: {e}")

    return results


# ─────────────────────────────────────────────────────
# Tier 2 (cont): JavaScript & CSS Scanning
# ─────────────────────────────────────────────────────

def extract_emails_from_js(js_url):
    """Download a JS file and regex-scan for email patterns."""
    results = []
    resp, err = safe_get(js_url)
    if not resp:
        return results

    text = resp.text[:500_000]  # Cap at 500KB of text
    for match in EMAIL_REGEX.findall(text):
        email = clean_email(match)
        if is_valid_email(email):
            results.append((email, 'javascript_file', CONFIDENCE_SCORES['javascript_file']))

    return results


def extract_emails_from_css(css_url):
    """Download a CSS file and check for email patterns (rare but possible)."""
    results = []
    resp, err = safe_get(css_url)
    if not resp:
        return results

    text = resp.text[:200_000]
    for match in EMAIL_REGEX.findall(text):
        email = clean_email(match)
        if is_valid_email(email):
            results.append((email, 'css_file', CONFIDENCE_SCORES['css_file']))

    return results


# ─────────────────────────────────────────────────────
# Tier 6: Pattern Generation (Guessing)
# ─────────────────────────────────────────────────────

def generate_guessed_emails(domain):
    """Generate common email patterns for a domain."""
    results = []
    has_mx = check_mx_record(domain) if HAS_DNS else None

    for prefix in GUESS_PREFIXES:
        email = f"{prefix}@{domain}"
        if has_mx is True:
            results.append((email, 'guessed_mx_valid', CONFIDENCE_SCORES['guessed_mx_valid']))
        elif has_mx is False:
            # Domain has no MX — guessed emails are worthless
            continue
        else:
            # Can't check MX
            results.append((email, 'guessed_no_mx', CONFIDENCE_SCORES['guessed_no_mx']))

    return results


# ─────────────────────────────────────────────────────
# Tier 8: Confidence Scoring & Selection
# ─────────────────────────────────────────────────────

def score_and_select(all_discoveries, domain):
    """
    Given a list of (email, source, confidence) tuples, deduplicate and
    pick the best email. Prefers emails matching the lead's domain.
    Returns (best_email, source, confidence, all_emails_json).
    """
    if not all_discoveries:
        return None, None, 0, '[]'

    # Deduplicate: keep highest confidence per email
    email_best = {}
    for email, source, confidence in all_discoveries:
        email = clean_email(email)
        if email not in email_best or confidence > email_best[email][1]:
            email_best[email] = (source, confidence)

    # Validate domains (MX check)
    validated = {}
    for email, (source, confidence) in email_best.items():
        if 'guessed' not in source:
            # Only MX-validate non-guessed emails (guessed already checked)
            if validate_email_domain(email):
                validated[email] = (source, confidence)
            else:
                # Domain has no MX — lower confidence significantly
                validated[email] = (source, max(confidence - 40, 5))
        else:
            validated[email] = (source, confidence)

    if not validated:
        return None, None, 0, '[]'

    # Build the all-emails JSON for debugging
    all_emails_list = [
        {"email": e, "source": s, "confidence": c}
        for e, (s, c) in sorted(validated.items(), key=lambda x: -x[1][1])
    ]
    all_emails_json = json.dumps(all_emails_list[:20])  # Cap at 20

    # Prefer emails whose domain matches the lead's website domain
    domain_matches = {e: (s, c) for e, (s, c) in validated.items()
                      if e.split('@')[1] == domain}

    candidates = domain_matches if domain_matches else validated

    # Pick highest confidence
    best_email = max(candidates, key=lambda e: candidates[e][1])
    best_source, best_confidence = candidates[best_email]

    return best_email, best_source, best_confidence, all_emails_json


# ─────────────────────────────────────────────────────
# Main Pipeline: Crawl a Single Domain
# ─────────────────────────────────────────────────────

def enrich_single_lead(website, domain):
    """
    Run the full multi-layer pipeline against a single website.
    Returns (best_email, source, confidence, all_emails_json).
    """
    all_discoveries = []

    # Ensure website has scheme
    if not website.startswith('http'):
        website = 'https://' + website

    base_url = website.rstrip('/')

    print(f"  [URL Discovery] Scanning robots.txt, sitemap, and common paths...")
    urls_to_crawl = discover_all_urls(base_url, domain)
    print(f"  [URL Discovery] Found {len(urls_to_crawl)} URLs to check")

    # Deduplicate URLs by normalized form
    seen_urls = set()
    unique_urls = []
    for source, url in urls_to_crawl:
        normalized = url.rstrip('/').lower()
        if normalized not in seen_urls:
            seen_urls.add(normalized)
            unique_urls.append((source, url))

    # Cap the number of pages
    if len(unique_urls) > MAX_PAGES_PER_DOMAIN:
        # Prioritize: homepage first, then contact pages, then rest
        def priority(item):
            src, url = item
            path = urllib.parse.urlparse(url).path.lower()
            if path in ('', '/'):
                return 0
            if 'contact' in path:
                return 1
            if any(kw in path for kw in ('about', 'team', 'support')):
                return 2
            return 3
        unique_urls.sort(key=priority)
        unique_urls = unique_urls[:MAX_PAGES_PER_DOMAIN]

    # Collect all linked resources
    all_pdfs = set()
    all_js = set()
    all_css = set()

    # Tier 2: Crawl each page
    pages_crawled = 0
    for source, url in unique_urls:
        resp, err = safe_get(url)
        if not resp:
            continue

        pages_crawled += 1
        content_type = resp.headers.get('Content-Type', '')
        if 'text/html' not in content_type and 'application/xhtml' not in content_type:
            continue

        html = resp.text
        page_emails = extract_emails_from_html(html, url, domain)
        all_discoveries.extend(page_emails)

        # Discover linked resources
        soup = BeautifulSoup(html, 'html.parser')
        pdfs, js_files, css_files = discover_resources_on_page(soup, url, domain)
        all_pdfs.update(pdfs)
        all_js.update(js_files)
        all_css.update(css_files)

        # Also discover internal links for deeper crawl within same domain
        for a_tag in soup.find_all('a', href=True):
            href = a_tag['href']
            full_url = normalize_url(url, href)
            if full_url and is_same_domain(full_url, domain):
                norm = full_url.rstrip('/').lower()
                # Check if link text suggests contact info
                link_text = (a_tag.get_text() or '').lower()
                if any(kw in link_text for kw in ('contact', 'email', 'reach', 'get in touch')):
                    if norm not in seen_urls:
                        seen_urls.add(norm)
                        unique_urls.append(('discovered_link', full_url))

        time.sleep(CRAWL_DELAY)

    print(f"  [Crawler] Crawled {pages_crawled} pages, found {len(all_discoveries)} email candidates so far")

    # Tier 3: PDF extraction
    if all_pdfs:
        pdf_list = list(all_pdfs)[:MAX_PDFS_PER_DOMAIN]
        print(f"  [PDF] Scanning {len(pdf_list)} PDFs...")
        for pdf_url in pdf_list:
            pdf_emails = extract_emails_from_pdf(pdf_url)
            all_discoveries.extend(pdf_emails)
            time.sleep(CRAWL_DELAY)

    # Tier 2 (cont): JavaScript scanning
    if all_js:
        js_list = list(all_js)[:MAX_JS_FILES]
        print(f"  [JS] Scanning {len(js_list)} JavaScript files...")
        for js_url in js_list:
            js_emails = extract_emails_from_js(js_url)
            all_discoveries.extend(js_emails)
            time.sleep(CRAWL_DELAY)

    # Tier 2 (cont): CSS scanning
    if all_css:
        css_list = list(all_css)[:5]
        for css_url in css_list:
            css_emails = extract_emails_from_css(css_url)
            all_discoveries.extend(css_emails)

    # Filter to only emails from the same domain (or closely related)
    # Keep all for scoring, but domain-match preference is in score_and_select
    filtered = []
    for email, source, confidence in all_discoveries:
        email = clean_email(email)
        if is_valid_email(email):
            filtered.append((email, source, confidence))

    print(f"  [Discovery] {len(filtered)} valid email candidates after filtering")

    # Tier 6: If nothing found, try guessing
    if not filtered or all(c < 50 for _, _, c in filtered):
        print(f"  [Guess] No high-confidence emails found. Generating pattern guesses for {domain}...")
        guesses = generate_guessed_emails(domain)
        filtered.extend(guesses)

    # Tier 8: Score and select best
    best_email, source, confidence, all_json = score_and_select(filtered, domain)
    return best_email, source, confidence, all_json


# ─────────────────────────────────────────────────────
# Database Integration
# ─────────────────────────────────────────────────────

def ensure_columns_exist(db_path):
    """Add new columns to the leads table if they don't exist yet."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Check existing columns
    cursor.execute("PRAGMA table_info(leads)")
    existing = {row[1] for row in cursor.fetchall()}

    new_columns = {
        'email_source': 'TEXT',
        'email_confidence': 'INTEGER DEFAULT 0',
        'emails_all': 'TEXT',
    }

    for col, col_type in new_columns.items():
        if col not in existing:
            cursor.execute(f"ALTER TABLE leads ADD COLUMN {col} {col_type}")
            print(f"  Added column '{col}' to leads table.")

    conn.commit()
    conn.close()


def enrich_leads_deep(db_path="outreach.db", limit=50):
    """
    Main entry point. Iterates through leads missing emails
    and runs the multi-layer pipeline on each.
    """
    ensure_columns_exist(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
    SELECT id, name, website FROM leads
    WHERE website IS NOT NULL AND website != 'N/A' AND (email IS NULL OR email = '')
    LIMIT ?
    """, (limit,))

    leads = cursor.fetchall()
    if not leads:
        print("No leads found that require email enrichment.")
        conn.close()
        return

    print(f"Starting DEEP email enrichment for {len(leads)} domains...")
    print(f"Pipeline: URL Discovery -> Multi-Page Crawl -> PDF -> JS/CSS -> Schema.org -> "
          f"Deobfuscation -> Guess -> MX Validation -> Scoring\n")

    updated_count = 0
    domain_cache = {}

    for lead_id, name, website in leads:
        domain = extract_domain(website)
        print(f"[{lead_id}] {name} — {website}")

        if not domain:
            print("  Skipped: Could not extract domain.\n")
            continue

        # Check domain cache
        if domain in domain_cache:
            cached = domain_cache[domain]
            if cached:
                best_email, source, confidence, all_json = cached
                print(f"  [Cache] Using cached result: {best_email} ({source}, {confidence}%)")
            else:
                print(f"  [Cache] Domain previously returned no results.\n")
                continue
        else:
            best_email, source, confidence, all_json = enrich_single_lead(website, domain)
            domain_cache[domain] = (best_email, source, confidence, all_json) if best_email else None

        if best_email:
            print(f"  [OK] Best email: {best_email} | Source: {source} | Confidence: {confidence}%")
            try:
                cursor.execute("""
                UPDATE leads
                SET email = ?, status = 'pending',
                    email_source = ?, email_confidence = ?, emails_all = ?
                WHERE id = ?
                """, (best_email, source, confidence, all_json, lead_id))
                conn.commit()
                updated_count += 1
            except sqlite3.IntegrityError:
                print("  -> Email already exists in database. Skipping duplicate.")
        else:
            print("  [--] No email found across all layers.")

        print()

        # Polite delay between domains
        time.sleep(random.uniform(1.0, 2.5))

    conn.close()
    print(f"\n{'='*60}")
    print(f"Deep enrichment complete.")
    print(f"  Leads processed: {len(leads)}")
    print(f"  Emails found:    {updated_count}")
    print(f"  Hit rate:        {updated_count/len(leads)*100:.1f}%")
    print(f"{'='*60}")


# ─────────────────────────────────────────────────────
# CLI Entry Point
# ─────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Deep multi-layer email enrichment pipeline. "
                    "Crawls subpages, PDFs, sitemaps, JS, structured data, and more."
    )
    parser.add_argument("--limit", type=int, default=50,
                        help="Maximum number of leads to enrich in this run")
    parser.add_argument("--db", default="outreach.db",
                        help="Path to SQLite database")
    args = parser.parse_args()

    enrich_leads_deep(args.db, args.limit)
