"""Puts Damith's edits (content/*.json) into index.html and shrinks his new photos.

Runs by itself after he saves in Pages CMS. If anything is badly broken it stops
before writing, so the live page stays exactly as it was. Run by hand with:
    python .github/scripts/build_content.py
"""
import datetime, html, json, re, sys
from pathlib import Path
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "index.html"
TA = "https://www.tripadvisor.co.uk/Attraction_Review-g293962-d34865549-Reviews-Travel_Singer_Sri_Lanka_Damith-Colombo_Western_Province.html"
CATS = {"guests", "places", "food", "car"}
FULL, THUMB = 1400, 500


def esc(s):
    return html.escape(str(s or "").strip(), quote=False)


def attr(s):
    return html.escape(str(s or "").strip()).replace("&#x27;", "'")


def warn(msg):
    print("::warning::" + msg.replace("\n", " "))


def load(name):
    return json.loads((ROOT / "content" / name).read_text("utf-8"))


def block(page, name, body):
    """Swap what sits between the two CMS comments, and nothing else."""
    rx = re.compile(r"(<!-- CMS:%s -->)(.*?)(<!-- /CMS:%s -->)" % (name, name), re.S)
    if len(rx.findall(page)) != 1:
        sys.exit("index.html should have exactly one CMS:%s block" % name)
    return rx.sub(lambda m: m[1] + body + m[3], page)


# ---------- reviews ----------
def initials(r):
    if r.get("initials"):
        return r["initials"]
    words = [w for w in re.split(r"[\s.]+", r["name"]) if w and w[0].isalnum() and w.lower() not in ("and", "&")]
    return "".join(w[0] for w in (words[:1] + words[-1:] if len(words) > 1 else words)).upper()


def review(r, i, n, svg):
    ta = r.get("source") == "Tripadvisor"
    text = str(r["text"]).strip()
    stars = min(5, max(1, int(r.get("stars") or 5)))
    cls = "rev-card rev-slide" + (" rev-short" if len(text) <= 110 else "") + (" rev-ta-card" if ta else "")
    o = ['        <figure class="%s" aria-roledescription="slide" aria-label="%d of %d">' % (cls, i, n)]
    if ta:
        dots = "<i></i>" * stars + '<i class="off"></i>' * (5 - stars)
        o += ['          <div class="ta-head">',
              '            <span class="ta-badge">%s</span>' % svg["badge"],
              '            <span class="ta-src"><b>Tripadvisor</b><span class="ta-bubbles" role="img" aria-label="%d of 5 bubbles">%s</span></span>' % (stars, dots),
              '          </div>']
    else:
        o += ['          ' + svg["quote"],
              '          <div class="rev-stars" role="img" aria-label="%d out of 5 stars">%s</div>' % (stars, svg["star"] * stars)]
    o.append("          <h3>%s</h3>" % esc(r["title"]))
    o.append('          <blockquote cite="%s">' % TA if ta else "          <blockquote>")
    o += ["            <p>%s</p>" % esc(p) for p in re.split(r"\n\s*\n", text) if p.strip()]
    o.append("          </blockquote>")
    stops = [s for s in (r.get("route") or []) if str(s).strip()]
    if stops and not ta:
        o.append('          <ul class="rev-route" aria-label="Their route">%s</ul>' % "".join("<li>%s</li>" % esc(s) for s in stops))
    small = " · ".join(esc(r[k]) for k in ("from", "trip", "month") if str(r.get(k) or "").strip())
    o += ['          <figcaption class="rev-who">',
          '            <span class="rev-avatar" aria-hidden="true">%s</span>' % esc(initials(r)),
          '            <span><b>%s</b><small>%s</small></span>' % (esc(r["name"]), small)]
    if ta:
        o.append('            <a class="ta-more ta-link" href="%s" target="_blank" rel="noopener">Read on Tripadvisor <span class="sr">(opens in a new tab)</span></a>' % TA)
    o += ["          </figcaption>", "        </figure>"]
    return "\n".join(o)


def reviews(page):
    good = []
    for r in load("reviews.json"):
        if not r.get("show"):
            continue
        if not all(str(r.get(k) or "").strip() for k in ("name", "title", "text")):
            warn("Skipped a review with no name, title or text: %s" % (r.get("name") or r.get("title") or "blank"))
            continue
        good.append(r)
    if not good:
        warn("No reviews are switched on, so the reviews were left as they were.")
        return page
    svg = json.loads((ROOT / ".github/scripts/review_icons.json").read_text("utf-8"))
    page = block(page, "reviews", "\n" + "\n".join(review(r, i, len(good), svg) for i, r in enumerate(good, 1)) + "\n        ")
    return block(page, "dots", '<i class="on"></i>' + "<i></i>" * (len(good) - 1))


# ---------- photos ----------
def shrink(src):
    """Replace the upload with a 1400px copy that has no location data, and make a small one for the grid."""
    im = Image.open(src)
    if max(im.size) > FULL or im.getexif():
        fmt = im.format
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((FULL, FULL), Image.LANCZOS)
        im = Image.frombytes("RGB", im.size, im.tobytes())  # leaves every bit of metadata behind
        im.save(src, fmt, quality=82, **({"optimize": True, "progressive": True} if fmt == "JPEG" else {}))
    out = ROOT / "images/thumbs" / ("new-%s.webp" % src.stem)
    if not out.exists():
        im = im.convert("RGB")
        im.thumbnail((THUMB, 890), Image.LANCZOS)
        im.save(out, "WEBP", quality=80)
    return out.relative_to(ROOT).as_posix()


def photos(page):
    folder = (ROOT / "images/new").resolve()
    tiles = []
    for p in reversed(load("photos.json")):  # newest first
        cap, path = str(p.get("caption") or "").strip(), str(p.get("photo") or "").lstrip("/")
        if not p.get("show") or not path:
            continue
        src = (ROOT / path).resolve()
        if not cap or src.parent != folder or not src.is_file():
            warn("Skipped a photo with no caption or no file: %s" % (cap or path))
            continue
        try:
            thumb = shrink(src)
        except Exception as e:
            warn("Could not read %s (%s)" % (src.name, e))
            continue
        cat = p.get("type") if p.get("type") in CATS else "places"
        tiles.append('\n        <li data-cat="%s" style="--focus:50%% 45%%"><button type="button" aria-label="View photo: %s"><img src="%s" data-full="%s" alt="%s" loading="lazy" decoding="async"></button></li>'
                     % (cat, attr(cap), attr(thumb), attr(path), attr(cap)))
    return block(page, "photos", "".join(tiles))


# ---------- notice ----------
def notice(page):
    n = load("notice.json")
    text, until, body = str(n.get("text") or "").strip(), str(n.get("until") or "")[:10], ""
    if until:
        try:
            datetime.date.fromisoformat(until)
        except ValueError:
            warn("The notice end date was not a real date, so it was ignored.")
            until = ""
    if n.get("show") and text:
        body = '<p class="notice"%s>%s</p>' % (' data-until="%s"' % until if until else "", esc(text))
    return block(block(page, "notice", body), "notice-form", body)


if __name__ == "__main__":
    old = PAGE.read_text("utf-8")
    new = notice(photos(reviews(old)))
    if new != old:
        PAGE.write_text(new, "utf-8")
    print("Page updated." if new != old else "Nothing to change.")
