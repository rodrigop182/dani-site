"""Dani's site: static pages built from HTML templates + editable copy in conteudo/*.json.

  python build.py            build every page into out/ (what GitHub Actions publishes)
  python build.py --extract  (re)create conteudo/<page>.json and painel/config.yml from the folds

Copy is edited on the phone in /painel/ (Sveltia CMS -> commits conteudo/*.json -> Actions builds and uploads).
Layout/design lives in paginas/<page>/folds/*.html and base/; text in a fold is only the default.
"""
import hashlib
import html as H
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
PAGES = {  # page -> (public folder, label in the panel)
    "mk1": ("mapa-karmico", "Mapa Kármico (anúncios)"),
    "mk2": ("mapa-karmico-2", "Mapa Kármico (bio)"),
    "inicio": ("", "Início"),
    "faq": ("f-a-q", "F.A.Q."),
    "contato": ("contato-2", "Contato"),
}
PRAZO_SPAN = re.compile(r"<span data-prazo>[^<]*</span>")
PRAZO_TOKEN = "{prazo}"

INLINE = {"a", "b", "strong", "em", "i", "u", "br", "span", "small", "sup", "sub", "mark", "wbr"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP = {"script", "style", "svg", "noscript", "template", "iframe", "video", "audio", "select", "textarea",
        "button", "form", "picture", "img", "input"}


class Node:
    def __init__(self, tag, start, start_end, attrs):
        self.tag, self.start, self.start_end, self.attrs = tag, start, start_end, dict(attrs)
        self.end_start = self.end = None
        self.children, self.direct_text, self.text, self.inline_only = [], False, False, True


class Walker(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.lines = [0] + [i + 1 for i, ch in enumerate(text) if ch == "\n"]
        self.root = Node("#root", 0, 0, [])
        self.stack = [self.root]

    def _pos(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        start = self._pos()
        node = Node(tag, start, start + len(self.get_starttag_text()), attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        start = self._pos()
        self.stack[-1].children.append(Node(tag, start, start + len(self.get_starttag_text()), attrs))

    def handle_endtag(self, tag):
        for k in range(len(self.stack) - 1, 0, -1):
            if self.stack[k].tag == tag:
                pos = self._pos()
                for node in self.stack[k:]:
                    node.end_start, node.end = pos, pos + len(f"</{tag}>")
                del self.stack[k:]
                return

    def handle_data(self, data):
        if re.search(r"[^\W\d_]", data):  # letters only: numbering like "01" is design
            self.stack[-1].direct_text = True

    def handle_entityref(self, name):
        self.stack[-1].direct_text = True


def _summarize(node):
    node.text = node.direct_text
    for child in node.children:
        _summarize(child)
        node.text |= child.text
        if child.tag not in INLINE or not child.inline_only:
            node.inline_only = False


def _styled_inside(node):
    """An inline child with its own class/aria is design, not formatting: edit its pieces separately."""
    return any(c.attrs.get("class") or "aria-hidden" in c.attrs or _styled_inside(c) for c in node.children
               if "data-prazo" not in c.attrs)


def _collect(node, texts, links, skip=False):
    for child in node.children:
        child_skip = skip or child.tag in SKIP or "aria-hidden" in child.attrs
        if child.tag == "a" and child.attrs.get("href", "").startswith(("http", "/", "mailto:", "tel:")) and not child_skip:
            links.append(child)
        if (not child_skip and child.end is not None and child.text and child.inline_only
                and child.tag not in VOID and (child.direct_text or not _styled_inside(child))):
            texts.append(child)
            _collect(child, [], links, child_skip)  # links inside a text block stay editable
            continue
        _collect(child, texts, links, child_skip)


def find(fold_html):
    walker = Walker(fold_html)
    walker.feed(fold_html)
    walker.close()
    _summarize(walker.root)
    texts, links = [], []
    _collect(walker.root, texts, links)
    return texts, sorted(links, key=lambda n: n.start)


def _is_plain(inner):
    return "<" not in PRAZO_SPAN.sub("", inner)


def to_field(inner):
    """Fold html -> what the phone shows: plain text when possible, deadline as {prazo}."""
    inner = re.sub(r"\s+", " ", PRAZO_SPAN.sub(PRAZO_TOKEN, inner)).strip()
    return H.unescape(inner) if "<" not in inner else inner


def from_field(value, plain):
    value = H.escape(value, quote=False) if plain else value
    return value.replace(PRAZO_TOKEN, "<span data-prazo></span>")


def fold_label(fold_html, fallback):
    m = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", fold_html, re.S)
    text = " ".join(H.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()) if m else ""
    return short(text, 40) if text else fallback


def short(text, n=48):
    text = re.sub(r"<[^>]+>", "", text).strip()
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def folds(page):
    return sorted((ROOT / "paginas" / page / "folds").glob("[0-9][0-9]-*.html"))


# ---------- extract: folds -> conteudo/*.json + painel/config.yml ----------

def extract():
    files = [{"name": "prazo", "label": "⏱ Prazo de entrega", "file": "conteudo/site.json",
              "fields": [{"name": "prazo", "label": "Prazo (aparece nas 2 páginas do Mapa Kármico)", "widget": "string"}]}]
    site = ROOT / "conteudo" / "site.json"
    if not site.exists():
        site.write_text(json.dumps({"prazo": "3 dias úteis"}, ensure_ascii=False, indent=1), encoding="utf-8")
    for page, (_, label) in PAGES.items():
        path = ROOT / "conteudo" / f"{page}.json"
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}  # phone edits always win
        content, fields = {}, []
        for fold in folds(page):
            src = fold.read_text(encoding="utf-8")
            texts, links = find(src)
            key = "d" + fold.name[:2]
            values, sub = {}, []
            for i, n in enumerate(texts):
                v = to_field(src[n.start_end:n.end_start])
                values[f"t{i}"] = v
                sub.append({"name": f"t{i}", "label": short(v), "widget": "text" if len(v) > 70 else "string"})
            for j, n in enumerate(links):
                values[f"l{j}"] = n.attrs["href"]
                sub.append({"name": f"l{j}", "label": "🔗 link: " + short(to_field(src[n.start_end:n.end_start]) or n.attrs["href"], 36),
                            "widget": "string"})
            if sub:
                content[key] = {**values, **{k: v for k, v in saved.get(key, {}).items() if k in values}}
                fields.append({"name": key, "label": f"{len(fields) + 1} · " + fold_label(src, fold.stem[3:]), "widget": "object",
                               "collapsed": True, "fields": sub})
        path.write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
        files.append({"name": page, "label": label, "file": f"conteudo/{page}.json", "fields": fields})
    config = {
        "backend": {"name": "github", "repo": "rodrigop182/dani-site", "branch": "main",
                    "commit_messages": {"update": "painel: {{path}}"}},
        "media_folder": "assets/painel", "public_folder": "/_site/assets/painel",
        "collections": [{"name": "site", "label": "Site da Dani", "editor": {"preview": False}, "files": files}],
    }
    (ROOT / "painel" / "config.yml").write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")
    print("conteudo + painel/config.yml generated:", {p: len(json.loads((ROOT / 'conteudo' / f'{p}.json').read_text(encoding='utf-8'))) for p in PAGES})


# ---------- build: templates + conteudo -> out/ ----------

def build_page(page, prazo):
    values = json.loads((ROOT / "conteudo" / f"{page}.json").read_text(encoding="utf-8"))
    html = (ROOT / "paginas" / page / "moldura.html").read_text(encoding="utf-8")
    for fold in folds(page):
        src = fold.read_text(encoding="utf-8")
        mine = values.get("d" + fold.name[:2], {})
        texts, links = find(src)
        edits = []
        for i, n in enumerate(texts):
            inner = src[n.start_end:n.end_start]
            if f"t{i}" in mine and mine[f"t{i}"] != to_field(inner):  # untouched copy stays byte-for-byte
                edits.append((n.start_end, n.end_start, from_field(mine[f"t{i}"], _is_plain(inner))))
        for j, n in enumerate(links):
            if f"l{j}" in mine and mine[f"l{j}"] != n.attrs["href"]:
                tag = src[n.start:n.start_end]
                edits.append((n.start, n.start_end, re.sub(r'href="[^"]*"', lambda _: f'href="{H.escape(mine[f"l{j}"])}"', tag, count=1)))
        for a, b, new in sorted(edits, reverse=True):
            src = src[:a] + new + src[b:]
        marker = f"<!--FOLD {fold.name[:2]}-->"
        if marker not in html:
            raise SystemExit(f"{page}: {fold.name} has no slot in moldura.html")
        html = html.replace(marker, src)
    if "<!--FOLD " in html:
        raise SystemExit(f"{page}: moldura.html has a slot with no fold file")
    html = PRAZO_SPAN.sub(f"<span data-prazo>{H.escape(prazo)}</span>", html)
    version = hashlib.sha1(b"".join((ROOT / "base" / n).read_bytes() for n in ("base.css", "base.js"))).hexdigest()[:8]
    html = html.replace("{{VERSION}}", version).replace("</html>", "<!-- cortex-static -->\n</html>")
    dest = OUT / (PAGES[page][0] or "inicio") / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(html, encoding="utf-8", newline="\n")
    return dest


def build():
    prazo = json.loads((ROOT / "conteudo" / "site.json").read_text(encoding="utf-8"))["prazo"].strip()
    if not prazo or len(prazo) > 40:
        raise SystemExit("prazo vazio ou longo demais")
    for page in PAGES:
        print("built", build_page(page, prazo).relative_to(ROOT))


if __name__ == "__main__":
    extract() if "--extract" in sys.argv else build()
