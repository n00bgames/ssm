"""Read the production Overview and the scrolling branch Inventory panel locally."""
import re

from PIL import ImageOps

import ssm_scan


def words(image):
    # Limit the work per upload, but keep enough detail to read the small text.
    gray = ImageOps.invert(image.convert("L"))
    scale = min(2, 3200/max(gray.size))
    gray = gray.resize(tuple(max(1,round(n*scale)) for n in gray.size))
    return [(x/scale,y/scale,w/scale,h/scale,s) for x,y,w,h,s in ssm_scan.words(gray)]


def lines(tokens, tolerance):
    rows = []
    for word in sorted(tokens, key=lambda t:t[1]):
        if not rows or word[1]-rows[-1][0][1] > tolerance:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row) for row in rows]


def avesta_clock(tokens):
    # Read the date line immediately below the Avesta clock. Ignore Earth time,
    # the scheduler's year-only footer, and messages elsewhere on the screen.
    dates = set()
    for x,y,w,h,text in tokens:
        if text.casefold() != "avesta" or h < 4:
            continue
        # Scale relative to the label width so OCR height jitter is harmless.
        unit = w / 4
        region = [t for t in tokens if x-3.5*unit < t[0] < x+8*unit
                  and y+4.5*unit < t[1] < y+9*unit]
        for row in lines(region, unit*.48):
            match = re.fullmatch(r"tau\s*([0-9]{1,2})\s*[·•.\-–:]?\s*year\s*([0-9]{1,8})",
                                 " ".join(t[4] for t in row), re.I)
            if match:
                tau,year = map(int,match.groups())
                if 1 <= tau <= 24 and year*24+tau-1 <= 1_000_000_000:
                    dates.add((year,tau))
    if len(dates)==1:
        year,tau = dates.pop()
        return dict(year=year,tau=tau)


def production(tokens, image=None, preview=None):
    # Locate the two column headings instead of assuming a fixed screen size.
    pair = next(((a,b) for a in tokens if a[4].lower()=="produced"
                 for b in tokens if b[4].lower()=="used" and abs(a[1]-b[1]) < a[3]
                 and b[0]-a[0] > 2*a[2]), None)
    if not pair:
        raise ValueError("Crop to the Overview including Produced Items and Used Resources.")
    left,right = pair
    width = right[0]-left[0]
    top = left[1]
    caption = " ".join(t[4] for t in tokens if left[0]-width*.04 < t[0] < right[0]+width*.94
                       and top-width*.38 < t[1] < top+width*.13)
    if not re.search(r"last\s+7\s+taus?\b", caption, re.I):
        raise ValueError("Include the Last 7 taus label in your Overview screenshot.")
    total = "".join(t[4] for t in sorted(tokens) if right[0]+width*.5 < t[0] < right[0]+width*.96
                    and top-width*.45 < t[1] < top-width*.12 and t[4].isascii() and t[4].isdigit())

    # Item rows are tightly stacked. Stop at the blank space after the lists
    # so chat, hotkeys and other panels below the overview stay out of drafts.
    bottom = top+width*.18
    for y in sorted(t[1] for t in tokens if top+width*.11 < t[1] and
                    any(start+width*.067 < t[0] < start+width*.90 for start in (left[0],right[0]))):
        if y-bottom > width*.125:
            break
        bottom = max(bottom,y)

    def column(start):
        result = []
        cells = [t for t in tokens if start+width*.067 < t[0] < start+width*.90
                 and top+width*.11 < t[1] <= bottom]
        for row in lines(cells, width*.021):
            # The pack size in a name is not a quantity. Only read the right-aligned field.
            qty = "".join(t[4] for t in row if t[0]+t[2] > start+width*.77).replace(",", "")
            name = " ".join(t[4] for t in row if t[0]+t[2] <= start+width*.77)
            if name or qty:
                result.append(dict(resource=name[:128],quantity=int(qty) if re.fullmatch("[0-9]{1,9}",qty) else None))
        return result
    report = dict(total=int(total) if 0<len(total)<=9 else None,
                  produced=column(left[0]),used=column(right[0]))
    clock = avesta_clock(tokens)
    if clock:
        report["clock"] = clock
    if preview:
        box = (max(0,round(left[0]-width*.065)),max(0,round(top-width*.38)),
               min(image.width,round(right[0]+width*.91)),min(image.height,round(bottom+width*.06)))
        report["preview"] = preview(image.crop(box))
    return report


def inventory(image, tokens, stacks, preview):
    # The sticky branch totals and decay warnings must never become stacks.
    groups = []
    reported = None
    for x,y,w,h,text in sorted(tokens,key=lambda t:t[1]):
        if text.lower()=="items":
            for a,b,c,d,s in tokens:
                if abs(b-y)<h*.65 and 0<x-a-c<2*h and re.fullmatch(r"[0-9,]+",s):
                    reported=int(s.replace(",","") or 0)
        if not text.lower().startswith("volume") or h<4:
            continue
        line = [t for t in tokens if abs(t[1]-y)<.65*h]
        if any(t[4].lower()=="total" and 0<x-t[0]<2*w for t in line):
            continue
        numbers="".join(t[4] for t in sorted(line) if x<=t[0]<x+3.5*w)
        pair=re.search(r"(\d{1,9}(?:\.\d{1,3})?)/(\d{1,9}(?:\.\d{1,3})?)", numbers)
        labels = [t for t in tokens if x-h*.5<=t[0]<x+4.1*w and y-2.7*h<t[1]<y-h]
        title = " ".join(t[4] for t in sorted(labels)).strip()
        if title and any(c.isalpha() for c in title):
            groups.append((x,y,w,h,title,pair))
    if not groups:
        raise ValueError("Include a container name and its Volume line in the Inventory screenshot.")
    containers=[]
    for i,(x,y,w,h,title,pair) in enumerate(groups):
        stop=groups[i+1][1]-3*h if i+1<len(groups) else image.height
        selected=[s for s in stacks if y+h<s["box"][1]<stop and x<s["box"][2]<x+7*w]
        # Badge edges can differ by a pixel on the same row.
        selected.sort(key=lambda s:(round((s["box"][1]-y)/w),s["box"][2]))
        if not selected and (not pair or float(pair[1])!=0):
            continue
        area=image.crop((0,max(0,int(y-3*h)),image.width,min(image.height,int(stop))))
        containers.append(dict(name=title[:110],items=selected,
            load=float(pair[1]) if pair else None,capacity=float(pair[2]) if pair else None,
            preview=preview(area)))
    if not containers:
        raise ValueError("No complete stacks found. Include the name, Volume and item badges.")
    skipped=len(stacks)-sum(len(c["items"]) for c in containers)
    return dict(containers=containers,reported=reported,skipped=skipped)
