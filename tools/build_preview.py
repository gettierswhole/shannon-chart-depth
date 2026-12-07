# Builds the preview of the public page from the private page, without touching the live page.
# Usage: python3 tools/build_preview.py <private page file> <repo dir>
#   1. copies the private page, as published, to tools/source.html (the record the live page is promoted from);
#   2. builds the public copy from it (tools/build_public.py) into test/next/index.html, which reads the same live
#      files as the main page and carries a "preview" bar and a noindex tag.
# The live page (index.html) and the two test layouts change only when the "Promote preview" workflow runs
# (.github/workflows/promote.yml), after the page checks pass.
import sys, os, re, shutil, subprocess, tempfile

src, repo = sys.argv[1], sys.argv[2]
tools = os.path.dirname(os.path.abspath(__file__))
dst_src = os.path.join(repo, 'tools', 'source.html')
if os.path.abspath(src) != os.path.abspath(dst_src):
    shutil.copyfile(src, dst_src)

with tempfile.TemporaryDirectory() as tmp:
    built = os.path.join(tmp, 'index.html')
    subprocess.run([sys.executable, os.path.join(tools, 'build_public.py'), dst_src, built], check=True)
    p = open(built).read()

p = p.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex">', 1)
p = re.sub(r'<title>(.*?)</title>', r'<title>Preview: \1</title>', p, count=1, flags=re.S)
# The links to the test layouts are relative to the site root; leave them out here.
p = re.sub(r'\s*<p class="sub">Trying a simpler layout:.*?</p>', '', p, count=1, flags=re.S)
bar = ('<p style="max-width:960px;margin:0 auto;padding:10px 0 0;font-size:0.85rem;color:var(--muted)">'
       '<b style="color:var(--warn)">Preview, not live yet.</b> The next version of '
       '<a href="../../">the main page</a>, with the same live data. It goes live only when promoted.</p>\n')
if '<header class="masthead">' not in p:
    sys.exit('build_preview.py: masthead not found; preview not built')
p = p.replace('<header class="masthead">', bar + '<header class="masthead">', 1)
# The data files live at the site root, two folders up.
i = p.index('<script>')
p = p[:i] + '<script>window.SHANNON_BASE = "../../";</script>\n' + p[i:]

os.makedirs(os.path.join(repo, 'test', 'next'), exist_ok=True)
open(os.path.join(repo, 'test', 'next', 'index.html'), 'w').write(p)
print('preview', len(p))
