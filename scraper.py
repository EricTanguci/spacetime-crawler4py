import re
from urllib.parse import urlparse
from urllib.parse import urljoin, urldefrag
from bs4 import BeautifulSoup
from collections import Counter
import json

unique_pages = set()
word_counter = Counter()
longest_page = ("", 0)
subdomains = {}

MAX_PAGES_PER_SUBDOMAIN = 200

STOP_WORDS = {
    "a","about","above","after","again","against","all","am","an","and",
    "any","are","aren't","as","at","be","because","been","before","being",
    "below","between","both","but","by","can't","cannot","could","couldn't",
    "did","didn't","do","does","doesn't","doing","don't","down","during",
    "each","few","for","from","further","get","got","had","hadn't","has",
    "hasn't","have","haven't","having","he","he'd","he'll","he's","her",
    "here","here's","hers","herself","him","himself","his","how","how's",
    "i","i'd","i'll","i'm","i've","if","in","into","is","isn't","it",
    "it's","its","itself","let's","me","more","most","mustn't","my",
    "myself","no","nor","not","of","off","on","once","only","or","other",
    "ought","our","ours","ourselves","out","over","own","same","shan't",
    "she","she'd","she'll","she's","should","shouldn't","so","some","such",
    "than","that","that's","the","their","theirs","them","themselves","then",
    "there","there's","these","they","they'd","they'll","they're","they've",
    "this","those","through","to","too","under","until","up","very","was",
    "wasn't","we","we'd","we'll","we're","we've","were","weren't","what",
    "what's","when","when's","where","where's","which","while","who",
    "who's","whom","why","why's","with","won't","would","wouldn't","you",
    "you'd","you'll","you're","you've","your","yours","yourself","yourselves",
}

ALLOWED_DOMAINS = [
    r".*\.ics\.uci\.edu$",
    r".*\.cs\.uci\.edu$",
    r".*\.informatics\.uci\.edu$",
    r".*\.stat\.uci\.edu$",
]

ALLOWED_EXACT = {
    "ics.uci.edu", "cs.uci.edu",
    "informatics.uci.edu", "stat.uci.edu",
}

def tokenize(text):
    return re.findall(r"[a-z]{2,}", text.lower())

def is_trap(url):
    parsed = urlparse(url)
    path = parsed.path.lower()
    query = parsed.query.lower()
    if len(url) > 250:
        return True
    parts = [p for p in path.split("/") if p]
    if len(parts) > 8:
        return True
    if len(parts) != len(set(parts)) and len(parts) > 4:
        return True
    if re.search(r"(calendar|date|day|month|year|event)", path):
        if re.search(r"\d{4}[-/]\d{2}", path) or re.search(r"\d{4}[-/]\d{2}", query):
            return True
    trap_params = ["sort","order","filter","action","do","share","login",
                   "redirect","replytocom","ical","outlook-ical","tribe-bar-date",
                   "page","subpage","subPage","idx","s%5B%5D","s[]"]
    for tp in trap_params:
        if tp in query:
            return True
    if re.search(r"(wp-admin|wp-login|wp-json|wp-content/uploads|/feed$|"
                 r"/xmlrpc|/trackback|/attachment|/embed$|/print$|"
                 r"/comment-page|/pdf-viewer)", path):
        return True
    return False

def low_information(text):
    return len(text.split()) < 25

def scraper(url, resp):
    links = extract_next_links(url, resp)
    filtered = [link for link in links if is_valid(link)]

    if len(unique_pages) % 50 == 0 and len(unique_pages) > 0:
        save_progress()
        save_report()

    return filtered

def extract_next_links(url, resp):
    # Implementation required.
    # url: the URL that was used to get the page
    # resp.url: the actual url of the page
    # resp.status: the status code returned by the server. 200 is OK, you got the page. Other numbers mean that there was some kind of problem.
    # resp.error: when status is not 200, you can check the error here, if needed.
    # resp.raw_response: this is where the page actually is. More specifically, the raw_response has two parts:
    #         resp.raw_response.url: the url, again
    #         resp.raw_response.content: the content of the page!
    # Return a list with the hyperlinks (as strings) scrapped from resp.raw_response.content
    links = []

    if resp.status != 200 or resp.raw_response is None:
        return links

    try:
        content_type = resp.raw_response.headers.get("Content-Type", "")
        if "text/html" not in content_type and "text/plain" not in content_type:
            return links
    except Exception:
        return links

    try:
        html = resp.raw_response.content
        if html is None or len(html) == 0:
            return links
        if len(html) > 10_000_000:
            return links
    except Exception:
        return links

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        return links

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)

    if low_information(text):
        return links

    words = tokenize(text)
    defragged_url, _ = urldefrag(url)
    defragged_url = defragged_url.rstrip("/")

    parsed_check = urlparse(defragged_url)
    hostname_check = parsed_check.hostname
    if hostname_check and hostname_check in subdomains:
        if len(subdomains[hostname_check]) > MAX_PAGES_PER_SUBDOMAIN:
            return links

    global longest_page
    if defragged_url not in unique_pages:
        unique_pages.add(defragged_url)

        if len(words) > longest_page[1]:
            longest_page = (defragged_url, len(words))

        filtered = [w for w in words if w not in STOP_WORDS and len(w) > 1]
        word_counter.update(filtered)

        parsed = urlparse(defragged_url)
        hostname = parsed.hostname
        if hostname and hostname.endswith(".uci.edu"):
            if hostname not in subdomains:
                subdomains[hostname] = set()
            subdomains[hostname].add(defragged_url)

    base_url = resp.raw_response.url if resp.raw_response.url else url
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:")):
            continue
        full_url = urljoin(base_url, href)
        full_url, _ = urldefrag(full_url)
        full_url = full_url.rstrip("/")
        links.append(full_url)

    return links

def is_valid(url):
    # Decide whether to crawl this url or not. 
    # If you decide to crawl it, return True; otherwise return False.
    # There are already some conditions that return False.
    try:
        parsed = urlparse(url)
        if parsed.scheme not in set(["http", "https"]):
            return False

        hostname = parsed.hostname
        if hostname is None:
            return False

        domain_ok = False
        if hostname in ALLOWED_EXACT:
            domain_ok = True
        else:
            for pattern in ALLOWED_DOMAINS:
                if re.match(pattern, hostname):
                    domain_ok = True
                    break
        if not domain_ok:
            return False

        if is_trap(url):
            return False

        return not re.match(
            r".*\.(css|js|bmp|gif|jpe?g|ico"
            + r"|png|tiff?|mid|mp2|mp3|mp4"
            + r"|wav|avi|mov|mpeg|ram|m4v|mkv|ogg|ogv|pdf"
            + r"|ps|eps|tex|ppt|pptx|doc|docx|xls|xlsx|names"
            + r"|data|dat|exe|bz2|tar|msi|bin|7z|psd|dmg|iso"
            + r"|epub|dll|cnf|tgz|sha1"
            + r"|thmx|mso|arff|rtf|jar|csv"
            + r"|rm|smil|wmv|swf|wma|zip|rar|gz"
            + r"|apk|img|sql|db|bak|tmp|log|conf|cfg"
            + r"|war|xml|rss|atom|svg|woff|woff2|ttf|eot"
            + r"|mpg|flv|odt|ods|odp|bib|r|m|py|java|c|cpp|h"
            + r"|php|ipynb|json)$", parsed.path.lower())

    except TypeError:
        print ("TypeError for ", parsed)
        raise

def save_report(filename="report.txt"):
    with open(filename, "w", encoding="utf-8") as f:
        f.write("=" * 60 + "\n")
        f.write("WEB CRAWLER REPORT\n")
        f.write("=" * 60 + "\n\n")
        f.write(f"1. Unique pages found: {len(unique_pages)}\n\n")
        f.write(f"2. Longest page (by word count):\n")
        f.write(f"   URL:   {longest_page[0]}\n")
        f.write(f"   Words: {longest_page[1]}\n\n")
        f.write("3. 50 most common words:\n")
        for rank, (word, count) in enumerate(word_counter.most_common(50), 1):
            f.write(f"   {rank:>2}. {word:<20} {count}\n")
        f.write("\n")
        f.write(f"4. Subdomains found: {len(subdomains)}\n")
        for subdomain in sorted(subdomains.keys()):
            f.write(f"   {subdomain}, {len(subdomains[subdomain])}\n")
    print(f"Report saved to {filename}")

def save_progress(filename="crawler_progress.json"):
    data = {
        "unique_page_count": len(unique_pages),
        "longest_page_url": longest_page[0],
        "longest_page_words": longest_page[1],
        "top_50_words": word_counter.most_common(50),
        "subdomains": {k: len(v) for k, v in subdomains.items()},
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)