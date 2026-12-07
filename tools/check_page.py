# Checks a built public page (or preview) before it goes live. Reads files only; changes nothing.
# Usage: python3 tools/check_page.py <repo dir> <page file> [<page file> ...]
# Fails (exit 1) on:
#   - a script on the page that is not valid JavaScript (node --check);
#   - a missing part the public copy needs (the data loader, the service worker, the depth-correction code);
#   - anything that must never be public: the 18-inch report or Black Lough notes, an embedded image (chart images
#     are never public), an email address other than the page's own and Waterways Ireland's, or the owner's
#     ratings or lead-line checks in any data file beside the page.
import sys, os, re, json, glob, subprocess, tempfile

repo, pages = sys.argv[1], sys.argv[2:]
fails = []

NEVER = [
    (r'black\s+lough', 'Black Lough notes'),
    (r'\b18[\s-]?(inch|inches|in)\b(?!\s+(the|a|an|of|on|at|to|for|and|or)\b)', 'the 18-inch report'),
    (r'\b45\s?cm\b', 'the 18-inch report'),
    (r'eighteen[\s-]*inch', 'the 18-inch report'),
    (r'data:image/', 'an embedded image'),
]
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
EMAIL_OK = re.compile(r'^(info@leehughes\.ie|[A-Za-z0-9._%+-]+@waterwaysireland\.org|noreply@anthropic\.com)$', re.I)
NEEDS = ['data.json?t=', 'serviceWorker', 'MANUAL_MAX', 'Shannon Chart Depth', '[hidden]:not([hidden=until-found i])']

def scan(name, text):
    for pat, what in NEVER:
        m = re.search(pat, text, re.I)
        if m:
            a = max(0, m.start() - 40)
            fails.append('%s: looks like %s: "...%s..."' % (name, what, text[a:m.end() + 40].replace('\n', ' ')))
    for e in sorted(set(EMAIL.findall(text))):
        if not EMAIL_OK.match(e):
            fails.append('%s: email address %s' % (name, e))

for page in pages:
    h = open(page).read()
    name = os.path.relpath(page, repo)
    if not h.startswith('<!doctype html>'):
        fails.append(name + ': does not start with <!doctype html>')
    if len(h) < 50000:
        fails.append(name + ': under 50 KB (%d bytes)' % len(h))
    for s in NEEDS:
        if s not in h:
            fails.append(name + ': missing ' + s)
    scan(name, h)
    for n, js in enumerate(re.findall(r'<script>(.*?)</script>', h, flags=re.S)):
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
            f.write(js)
        r = subprocess.run(['node', '--check', f.name], capture_output=True, text=True)
        os.unlink(f.name)
        if r.returncode:
            fails.append('%s: script %d is not valid JavaScript: %s' % (name, n + 1, (r.stderr.strip().splitlines() or ['?'])[-1]))

# The data files the public pages read. The owner's ratings and checks must never be among them.
for f in sorted(glob.glob(os.path.join(repo, '*.json'))):
    name = os.path.basename(f)
    text = open(f).read()
    scan(name, text)
    try:
        d = json.loads(text)
    except ValueError:
        fails.append(name + ': not valid JSON')
        continue
    if isinstance(d, dict):
        for k in ('ratings', 'checks', 'myRatings', 'myNotes'):
            if k in d:
                fails.append('%s: has a "%s" section (private)' % (name, k))

for f in fails:
    print('FAIL', f)
print('%d page(s) checked, %d problem(s)' % (len(pages), len(fails)))
sys.exit(1 if fails else 0)
