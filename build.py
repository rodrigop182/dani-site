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
        child_skip = (skip or child.tag in SKIP or "aria-hidden" in child.attrs
                      or "dl-faq__list" in child.attrs.get("class", ""))  # FAQ is edited as a list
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


def stable_keys(prefix, originals):
    """Field names from the ORIGINAL text, not the position: a layout change can orphan an edit, never misplace it."""
    keys, seen = [], {}
    for o in originals:
        k = prefix + hashlib.sha1(o.encode("utf-8")).hexdigest()[:6]
        seen[k] = seen.get(k, 0) + 1
        keys.append(k if seen[k] == 1 else f"{k}_{seen[k]}")
    return keys


# ---------- FAQ as a list (add / remove / reorder questions) ----------

FAQ_ITEM = """      <details class="dl-faq__item" name="dlfaq"{open}>
        <summary class="dl-faq__q">
          <span class="dl-faq__num">{num:02d}</span>
          <span class="dl-faq__pergunta">{q}</span>
          <span class="dl-faq__ico" aria-hidden="true"></span>
        </summary>
        <div class="dl-faq__a"><div class="dl-faq__a-in">
          {a}
        </div></div>
      </details>
"""


def _by_class(node, cls):
    for child in node.children:
        if cls in child.attrs.get("class", "").split():
            yield child
        yield from _by_class(child, cls)


def faq_list(fold_html):
    """(list node, [(question, answer markdown)]) or (None, [])."""
    walker = Walker(fold_html)
    walker.feed(fold_html)
    walker.close()
    box = next(_by_class(walker.root, "dl-faq__list"), None)
    if box is None:
        return None, []
    items = []
    for d in _by_class(box, "dl-faq__item"):
        q = next(_by_class(d, "dl-faq__pergunta"))
        a = next(_by_class(d, "dl-faq__a-in"))
        items.append({"pergunta": to_field(fold_html[q.start_end:q.end_start]),
                      "resposta": html_to_md(fold_html[a.start_end:a.end_start])})
    return box, items


def html_to_md(h):
    h = PRAZO_SPAN.sub(PRAZO_TOKEN, h)
    h = re.sub(r'<a\s[^>]*href="([^"]*)"[^>]*>(.*?)</a>', r"[\2](\1)", h, flags=re.S)
    h = re.sub(r"</?(?:strong|b)(?:\s[^>]*)?>", "**", h)
    h = re.sub(r"</?(?:em|i)(?:\s[^>]*)?>", "*", h)
    h = re.sub(r"<li(?:\s[^>]*)?>\s*", "\n- ", h)
    h = re.sub(r"<br\s*/?>", "  \n", h)
    h = re.sub(r"</(?:p|ul|ol)>", "\n\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    lines = [line.strip() for line in H.unescape(h).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def answer_html(md):
    """Markdown from the panel -> the same markup the original answers use (list class, link style)."""
    import markdown
    out = markdown.markdown(md or "")
    out = out.replace("<ul>", '<ul class="dl-faq__itens">')
    out = out.replace("<a href=", '<a style="color:#620303;font-weight:600;text-decoration:underline;" href=')
    return out.replace(PRAZO_TOKEN, "<span data-prazo></span>")


def render_faq(items):
    html_items = [FAQ_ITEM.format(open=" open" if i == 0 else "", num=i + 1, q=H.escape(it["pergunta"].strip(), quote=False),
                                  a=answer_html(it.get("resposta")))
                  for i, it in enumerate(items) if it.get("pergunta", "").strip()]
    half = (len(html_items) + 1) // 2
    cols = ["".join(html_items[:half]), "".join(html_items[half:])]
    return ('<div class="dl-faq__list">\n\n      <div class="dl-faq__col">\n' + cols[0]
            + '      </div>\n\n      <div class="dl-faq__col">\n' + cols[1] + "      </div>\n\n    </div>")


# ---------- images (swap a photo from the phone; uploads get resized to webp) ----------

IMG_URL = re.compile(r'(?:src|srcset)="([^" ,]+\.(?:webp|jpe?g|png|avif))[^"]*"|url\(["\']?([^"\')]+\.(?:webp|jpe?g|png|avif))["\']?\)', re.I)


def images(fold_html):
    """Distinct photo URLs of a fold, in order. Testimonial folds build their zoom URLs in JS: left out."""
    if "SHOTS" in fold_html:
        return []
    seen = []
    for m in IMG_URL.finditer(fold_html):
        url = m.group(1) or m.group(2)
        if url not in seen and "/favicon" not in url:
            seen.append(url)
    return seen


def image_label(fold_html, url):
    m = re.search(r'<img[^>]*src="' + re.escape(url) + r'"[^>]*alt="([^"]+)"', fold_html)
    return "🖼 " + short(H.unescape(m.group(1)) if m else url.rsplit("/", 1)[-1], 40)


def optimize(url):
    """Photo uploaded in the panel (assets/painel/x.jpg) -> out/painel-img/x.webp, max 1920px wide."""
    if not url.startswith("/_site/assets/painel/"):
        return url
    from PIL import Image
    src = ROOT / "assets" / "painel" / url.rsplit("/", 1)[-1]
    if not src.exists():
        raise SystemExit(f"imagem nao encontrada no repo: {src.name}")
    dest = OUT / "painel-img" / (src.stem + ".webp")
    dest.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src)
    im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
    im.thumbnail((1920, 4000))
    im.save(dest, "WEBP", quality=82, method=6)
    return f"/_site/assets/painel/{dest.name}"


# ---------- extract: folds -> conteudo/*.json + painel/config.yml ----------

def extract():
    files = [{"name": "prazo", "label": "⏱ Prazo de entrega e Black Friday", "file": "conteudo/site.json",
              "fields": [{"name": "prazo", "label": "Prazo (aparece nas 2 páginas do Mapa Kármico)", "widget": "string"},
                         {"name": "black_friday", "label": "Black Friday na página de anúncios (ligado = preço Black)",
                          "widget": "boolean", "required": False, "default": False},
                         {"name": "black_parcela", "label": "Black: valor da parcela em 12x (igual aparece na Kiwify). Vazio = mostra só à vista",
                          "widget": "string", "required": False}]}]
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
            tk = stable_keys("t", [to_field(src[n.start_end:n.end_start]) for n in texts])
            lk = stable_keys("l", [n.attrs["href"] + src[n.start_end:n.end_start] for n in links])
            for i, n in enumerate(texts):
                v = to_field(src[n.start_end:n.end_start])
                values[tk[i]] = v
                sub.append({"name": tk[i], "label": short(v), "widget": "text" if len(v) > 70 else "string"})
            for j, n in enumerate(links):
                values[lk[j]] = n.attrs["href"]
                sub.append({"name": lk[j], "label": "🔗 link: " + short(to_field(src[n.start_end:n.end_start]) or n.attrs["href"], 36),
                            "widget": "string"})
            box, faq = faq_list(src)
            if box is not None:
                values["perguntas"] = faq
                sub.insert(0, {"name": "perguntas", "label": "Perguntas (toque em + pra adicionar, arraste pra reordenar)",
                               "widget": "list", "summary": "{{fields.pergunta}}", "collapsed": True,
                               "fields": [{"name": "pergunta", "label": "Pergunta", "widget": "string"},
                                          {"name": "resposta", "label": "Resposta", "widget": "markdown",
                                           "editor_components": []}]})
            for k, url in zip(stable_keys("i", images(src)), images(src)):
                values[k] = url
                sub.append({"name": k, "label": image_label(src, url), "widget": "image", "required": False})
            if sub:
                content[key] = {**values, **{k: v for k, v in saved.get(key, {}).items() if k in values}}
                fields.append({"name": key, "label": f"{len(fields) + 1} · " + fold_label(src, fold.stem[3:]), "widget": "object",
                               "collapsed": True, "fields": sub})
        path.write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
        files.append({"name": page, "label": label, "file": f"conteudo/{page}.json", "fields": fields})
    config = {
        "backend": {"name": "github", "repo": "rodrigop182/dani-site", "branch": "main",
                    "base_url": "https://dani-painel-auth.rodrigomartins.workers.dev",  # "Entrar com GitHub" (Cloudflare Worker)
                    "commit_messages": {"update": "painel: {{path}}"}},
        "media_folder": "assets/painel", "public_folder": "/_site/assets/painel",
        "collections": [{"name": "site", "label": "Site da Dani", "editor": {"preview": False}, "files": files}],
    }
    (ROOT / "painel" / "config.yml").write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")
    print("conteudo + painel/config.yml generated:", {p: len(json.loads((ROOT / 'conteudo' / f'{p}.json').read_text(encoding='utf-8'))) for p in PAGES})


# ---------- build: templates + conteudo -> out/ ----------

def black_fold(page, fold, parcela):
    """Black Friday variant of a fold (paginas/<page>/black/), switched on in the panel."""
    src = (ROOT / "paginas" / page / "black" / fold.name).read_text(encoding="utf-8")
    if parcela:
        return src.replace("<strong>R$??,??</strong>", f"<strong>{H.escape(parcela)}</strong>")
    src = re.sub(r"<small>12X</small>\s*<strong>R\$\?\?,\?\?</strong>", "<small>À VISTA</small> <strong>R$113,90</strong>", src)
    return re.sub(r'\s*<p class="dani-investment-v3__cash">.*?</p>', "", src, count=1)


def build_page(page, prazo, black=None):
    values = json.loads((ROOT / "conteudo" / f"{page}.json").read_text(encoding="utf-8"))
    html = (ROOT / "paginas" / page / "moldura.html").read_text(encoding="utf-8")
    for fold in folds(page):
        use_black = black is not None and (ROOT / "paginas" / page / "black" / fold.name).exists()
        src = black_fold(page, fold, black) if use_black else fold.read_text(encoding="utf-8")
        mine = values.get("d" + fold.name[:2], {})
        texts, links = find(src)
        edits = []
        tk = stable_keys("t", [to_field(src[n.start_end:n.end_start]) for n in texts])
        lk = stable_keys("l", [n.attrs["href"] + src[n.start_end:n.end_start] for n in links])
        for k, n in zip(tk, texts):
            inner = src[n.start_end:n.end_start]
            if k in mine and mine[k] != to_field(inner):  # untouched copy stays byte-for-byte
                edits.append((n.start_end, n.end_start, from_field(mine[k], _is_plain(inner))))
        for k, n in zip(lk, links):
            if k in mine and mine[k] != n.attrs["href"]:
                tag = src[n.start:n.start_end]
                edits.append((n.start, n.start_end, re.sub(r'href="[^"]*"', lambda _, v=mine[k]: f'href="{H.escape(v)}"', tag, count=1)))
        box, faq = faq_list(src)
        if box is not None and "perguntas" in mine and mine["perguntas"] != faq:  # untouched list stays byte-for-byte
            edits.append((box.start, box.end, render_faq(mine["perguntas"])))
        for a, b, new in sorted(edits, reverse=True):
            src = src[:a] + new + src[b:]
        original = images(black_fold(page, fold, black) if use_black else fold.read_text(encoding="utf-8"))
        for k, url in zip(stable_keys("i", original), original):
            new_url = mine.get(k)
            if new_url and new_url != url:
                src = src.replace(url, optimize(new_url))
        before = ROOT / "paginas" / page / "black" / f"{fold.name[:2]}-antes.html"
        if black is not None and before.exists():  # Black Friday band between folds
            src = before.read_text(encoding="utf-8") + src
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
    site = json.loads((ROOT / "conteudo" / "site.json").read_text(encoding="utf-8"))
    prazo = site["prazo"].strip()
    black = (site.get("black_parcela") or "").strip() if site.get("black_friday") is True else None
    if not prazo or len(prazo) > 40:
        raise SystemExit("prazo vazio ou longo demais")
    for page in PAGES:
        print("built", build_page(page, prazo, black if page == "mk1" else None).relative_to(ROOT))


if __name__ == "__main__":
    extract() if "--extract" in sys.argv else build()
