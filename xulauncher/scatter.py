"""Stable, non-overlapping placement for the window overview."""

from random import Random


def arrange(windows, width, height):
    """Return card rectangles in input order for (xid, x, y, w, h) records."""
    min_width, min_height = min(210, width), 184
    columns = width // min_width
    height = max(height, ((len(windows) + columns - 1) // columns) * min_height)
    cards = [None] * len(windows)
    centers, weights, offsets = [], [], []
    for xid, x, y, w, h in windows:
        rng = Random(xid)
        centers.append((x + w / 2 + rng.uniform(-60, 60), y + h / 2 + rng.uniform(-60, 60)))
        weights.append(max(0.7, min(1.3, (w * h / 800000) ** 0.25)) * rng.uniform(.78, 1.22))
        offsets.append((rng.uniform(.04, .96), rng.uniform(.04, .96), rng.uniform(.79, 1.0)))

    def place(ids, x, y, w, h):
        if len(ids) == 1:
            i = ids[0]
            _, _, _, source_w, source_h = windows[i]
            aspect = max(.65, min(2.35, source_w / max(1, source_h)))
            dx, dy, scale = offsets[i]
            # Leave breathing room around each preview, including its caption.
            limit_w = min(820, max(min_width - 20, int((w - 20) * scale)))
            limit_h = min(600, max(min_height - 20, int((h - 20) * scale)))
            image_w = min(limit_w - 22, round((limit_h - 80) * aspect))
            cw = max(min_width - 20, image_w + 22)
            ch = min(limit_h, max(160, round(image_w / aspect) + 80))
            cards[i] = (x + 10 + round((w - cw - 20) * dx),
                        y + 10 + round((h - ch - 20) * dy), cw, ch)
            return

        # Split along the longer axis. Reserve enough space in each branch
        # for every remaining card, even on a narrow portrait screen.
        across = (w / min_width > 1.3 * h / min_height and w >= 2 * min_width) or h < 2 * min_height
        length, unit, lanes = ((w, min_width, h // min_height) if across else
                               (h, min_height, w // min_width))
        ids.sort(key=lambda i: centers[i][0 if across else 1])
        total = sum(weights[i] for i in ids)
        partial = 0
        choices = []
        for n, i in enumerate(ids[:-1], 1):
            partial += weights[i]
            low = ((n + lanes - 1) // lanes) * unit
            high = length - ((len(ids) - n + lanes - 1) // lanes) * unit
            if low <= high:
                fraction = partial / total
                cut = max(low, min(high, round(length * fraction)))
                choices.append((abs(.5 - fraction) + abs(cut / length - fraction), n, cut))
        _, n, cut = min(choices)
        if across:
            place(ids[:n], x, y, cut, h)
            place(ids[n:], x + cut, y, w - cut, h)
        else:
            place(ids[:n], x, y, w, cut)
            place(ids[n:], x, y + cut, w, h - cut)

    if windows:
        place(list(range(len(windows))), 0, 0, width, height)
    return cards


def neighbor(cards, index, dx, dy):
    def center(rect):
        x, y, w, h = rect
        return x + w / 2, y + h / 2

    x, y = center(cards[index])
    choices = []
    for i, rect in enumerate(cards):
        u, v = center(rect)
        forward = (u - x) * dx + (v - y) * dy
        sideways = abs((u - x) * dy - (v - y) * dx)
        if forward > 0:
            choices.append((forward + 2 * sideways ** 2 / forward, i))
    return min(choices)[1] if choices else index
