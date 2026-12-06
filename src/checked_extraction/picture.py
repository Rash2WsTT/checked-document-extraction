"""How soft is a picture? Measured in code, before anything is believed.

Two AI models can agree on a value and both be wrong when the picture is too
soft: the blur removes the difference between a 6 and an 8, and no reader can
get it back. Reading the picture again does not help. What helps is to know,
for each picture, how soft it is compared with the size of its own text.

The measure is one number, the softness:

    softness = width of the edges of the letters / height of the text lines

Both are measured in dots of the picture, so the number does not depend on
how large the picture is. A crisp scan gives about 0.08: the edge of a letter
is a small part of its height. When the edges are a quarter of the height of
the letters, the inside of a 6, an 8 and a 3 has run together.

How it is measured, in short:
1. Uneven light is taken out: every dot is compared with the paper around it.
2. The text is found (dots clearly darker than the paper near them), and the
   tilt of the page is found, so that text lines can be told apart.
3. Edge width: on the slope of each stroke, how tall the stroke is divided by
   how steep the slope is. Grain adds sharp dots that fool simpler measures;
   here only slopes that belong to text strokes are looked at.
4. Line height: the page is cut into upright strips, and in each strip the
   height of every text line is measured.
5. The softness of the page is the middle value over all its text lines.

Nothing here asks an AI model anything. Needs the numpy and Pillow packages.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# The two lines, set on 6 Dec 2026 from 112 pictures read by the real models (476 readings):
# up to 0.20 no document number or date was misread in any reading (59 pictures); between
# 0.20 and 0.22 two invoice numbers were misread the same way in every reading by both models
# (at 0.206 and 0.209); above 0.22, 14 of 29 pictures had a misread number or date, the lowest
# at 0.223. All of these pictures were made by this project's own program. They are settings
# of run().
SOFT_LINE = 0.20      # above this, the invoice / receipt number is marked on that document
POOR_LINE = 0.22      # above this, the picture is turned away
_ADDED = 0.83         # blur added by the measuring itself (smoothing and slope), taken out again


@dataclass(frozen=True)
class PictureQuality:
    """What was measured on one picture (for a file with several pages: on its softest page)."""

    softness: Optional[float]         # edge width / text height; None when no text could be measured
    text_height: Optional[float] = None    # dots
    edge_width: Optional[float] = None     # dots
    tilt: float = 0.0                 # degrees the page was turned back by
    lines: int = 0                    # how many pieces of text line the value rests on

    @property
    def percent(self) -> Optional[int]:
        """Softness as a whole percent, rounded up, so 20.1% never shows as 20."""
        if self.softness is None:
            return None
        return int(-(-self.softness * 100 // 1))


def _np():
    import numpy
    return numpy


def _blocks(a, size, how):
    np = _np()
    rows, cols = a.shape[0] // size, a.shape[1] // size
    return how(a[:rows * size, :cols * size].reshape(rows, size, cols, size), axis=(1, 3))


def _spread(small, shape, size):
    """A value per block -> the same value on every dot of the block."""
    np = _np()
    big = np.repeat(np.repeat(small, size, axis=0), size, axis=1)
    out = np.empty(shape, dtype=small.dtype)
    rows, cols = big.shape
    out[:rows, :cols] = big
    if rows < shape[0]:
        out[rows:, :cols] = big[-1:, :]
    if cols < shape[1]:
        out[:, cols:] = out[:, cols - 1:cols]
    return out


def _largest_nearby(a, reach):
    """For every dot, the largest value within `reach` dots of it."""
    np = _np()
    rows, cols = a.shape
    padded = np.pad(a, ((reach, reach), (0, 0)), mode="edge")
    out = a.copy()
    for i in range(2 * reach + 1):
        np.maximum(out, padded[i:i + rows], out=out)
    padded = np.pad(out, ((0, 0), (reach, reach)), mode="edge")
    result = out.copy()
    for j in range(2 * reach + 1):
        np.maximum(result, padded[:, j:j + cols], out=result)
    return result


def _smooth(a):
    """A light smoothing (weights 1-2-1 both ways) that quiets grain without hiding the strokes."""
    np = _np()
    p = np.pad(a, 1, mode="edge")
    a = (p[:-2, 1:-1] + 2 * p[1:-1, 1:-1] + p[2:, 1:-1]) / 4
    p = np.pad(a, 1, mode="edge")
    return (p[1:-1, :-2] + 2 * p[1:-1, 1:-1] + p[1:-1, 2:]) / 4


def _run_lengths(mask):
    """For every marked dot, how many marked dots lie side by side in its row."""
    np = _np()
    rows, cols = mask.shape
    m = np.zeros((rows, cols + 2), dtype=np.int8)
    m[:, 1:-1] = mask
    change = np.diff(m.ravel())
    starts, ends = np.flatnonzero(change == 1), np.flatnonzero(change == -1)
    lengths = ends - starts
    out = np.zeros(m.size, dtype=np.int32)
    if lengths.size:
        inside = np.arange(int(lengths.sum())) - np.repeat(np.cumsum(lengths) - lengths, lengths)
        out[1:][np.repeat(starts, lengths) + inside] = np.repeat(lengths, lengths)
    return out.reshape(rows, cols + 2)[:, 1:-1]


def _ink(grey):
    """How much darker each dot is than the paper around it: 0 = paper, 1 = black."""
    np = _np()
    g = grey.astype(np.float32)
    size = max(12, min(g.shape) // 48)
    if min(g.shape) < 3 * size:
        return None
    from PIL import Image

    paper = _largest_nearby(_blocks(g, size, lambda x, axis: np.percentile(x, 90, axis=axis)), 1)
    # the paper's brightness changes smoothly across a photo, so it is spread smoothly, not block by block
    paper = np.asarray(Image.fromarray(paper.astype(np.float32)).resize((g.shape[1], g.shape[0]), Image.BILINEAR))
    paper = np.maximum(paper, 1.0)
    return _smooth(np.clip(1.0 - g / paper, 0, 1))


def _lined_up(mask, turned: bool):
    """How strongly the rows of this mask alternate between text and gaps, at its best angle.

    Returns the angle and the strength, so that an upright and a sideways reading of the same
    picture can be compared."""
    np = _np()
    from PIL import Image

    full = Image.fromarray((mask.T if turned else mask).astype(np.uint8) * 255)

    def sized(longest):
        scale = longest / max(full.size)
        if scale >= 1:
            return full
        return full.resize((max(1, int(full.width * scale)), max(1, int(full.height * scale))), Image.BILINEAR)

    def score(picture, angle):
        rows = np.asarray(picture.rotate(float(angle), resample=Image.BILINEAR), dtype=np.float32).sum(axis=1)
        return float(np.var(rows))

    small, fine = sized(350), sized(700)
    rough = max(np.arange(-20.0, 20.01, 1.0), key=lambda a: score(small, a))     # a quick look on a small copy
    best = max(np.arange(rough - 1, rough + 1.01, 0.2), key=lambda a: score(fine, a))
    return float(best), score(fine, best)


def measure(image) -> PictureQuality:
    """Measure one picture (a PIL image). Returns softness None when no text could be measured."""
    np = _np()
    from PIL import Image

    nothing = PictureQuality(None)
    ink = _ink(np.asarray(image.convert("L")))
    if ink is None:
        return nothing
    dark = float(np.percentile(ink, 99.5))                # how dark the text is on this picture
    if dark < 0.05:
        return nothing
    near = _spread(_largest_nearby(_blocks(ink, 8, np.max), 1), ink.shape, 8)
    text = (near > 0.35 * dark) & (ink > 0.5 * near)      # dots that are at least half as dark as the stroke they belong to
    across, down = _run_lengths(text), _run_lengths(text.T).T
    thick = np.minimum(across, down)
    if not text.any():
        return nothing
    # Shadows, borders, logos and the table under a photo are not text: they are far thicker than
    # a stroke. The thinner quarter of the marked dots says how thick a stroke is on this picture.
    usual = float(np.quantile(thick[text], 0.25))
    text &= thick <= max(6.0, 3 * usual)
    # Ruled lines, page edges and shadow bands run on far longer than any word does.
    text &= np.maximum(across, down) <= max(60.0, 0.25 * min(text.shape))
    if int(text.sum()) < 200 or float(text.mean()) > 0.25:
        return nothing
    upright = float(np.quantile(down[text], 0.9))         # a first idea of the letter height
    reach = int(min(12, max(3, round(upright / 3))))      # how far the top of a stroke can be from its slope

    slope_down, slope_across = np.gradient(ink)
    slope = np.hypot(slope_across, slope_down)
    top = _largest_nearby(ink, reach)
    on_slope = (top > 0.35 * dark) & (slope > 0.125 * top / reach) & (slope >= 0.999 * _largest_nearby(slope, 1))
    width = np.zeros_like(ink)
    width[on_slope] = 0.607 * top[on_slope] / slope[on_slope]

    angle, as_is = _lined_up(text, turned=False)
    angle_turned, sideways = _lined_up(text, turned=True)
    upright_runs = float(np.mean(down[text] > across[text]))      # share of text dots that sit in upright runs
    if sideways > 3 * as_is or (sideways > 1.5 * as_is and upright_runs > 0.6):
        text, width, angle = text.T, width.T, angle_turned        # the page lies on its side

    def turn(a):
        return np.asarray(Image.fromarray(a).rotate(angle, resample=Image.NEAREST, expand=True))

    text = turn(text.astype(np.uint8) * 255) > 0
    width = turn(np.ascontiguousarray(width, dtype=np.float32))
    cols = text.shape[1]
    strips = max(4, cols // 160)
    step = max(1, cols // strips)
    found = []                                            # (line height, edge width) for every piece of a text line
    for k in range(strips):
        part, widths = text[:, k * step:(k + 1) * step], width[:, k * step:(k + 1) * step]
        rows = part.sum(axis=1)
        change = np.diff(np.concatenate([[0], (rows > 0).astype(np.int8), [0]]))
        for a, b in zip(np.flatnonzero(change == 1), np.flatnonzero(change == -1)):
            height = int(b - a)
            if height < 4 or int(rows[a:b].sum()) < 4 * height:
                continue
            here = widths[max(a - 2, 0):b + 2]
            here = here[here > 0]
            if here.size < 15:
                continue
            found.append((height, _edge(float(np.median(here)))))
    if len(found) < 3:
        return nothing
    values = np.array(found, dtype=np.float32)
    return PictureQuality(
        softness=float(np.median(values[:, 1] / values[:, 0])),
        text_height=float(np.median(values[:, 0])), edge_width=float(np.median(values[:, 1])),
        tilt=angle, lines=len(found))


def _edge(measured: float) -> float:
    """Edge width with the blur of the measuring itself taken out."""
    return max(measured ** 2 - _ADDED, 0.04) ** 0.5


def pictures_in(path: Path | str) -> list:
    """The page pictures of a file: the picture itself, or the pictures stored in a scanned PDF."""
    from PIL import Image

    path = Path(path)
    if path.suffix.lower() != ".pdf":
        with Image.open(path) as picture:
            picture.load()
            return [picture.copy()]
    from pypdf import PdfReader

    pages = []
    for page in PdfReader(str(path)).pages:
        stored = [entry.image for entry in page.images if entry.image is not None]
        if stored:
            pages.append(max(stored, key=lambda p: p.width * p.height))    # the scan of the page, not a small logo
    return pages


def quality_of(path: Path | str) -> PictureQuality:
    """Measure a file. With several pages, the softest page counts. Never raises: a file that
    cannot be opened or measured comes back with softness None."""
    try:
        measured = [measure(picture) for picture in pictures_in(path)]
    except Exception:
        return PictureQuality(None)
    if not measured or any(m.softness is None for m in measured):
        return PictureQuality(None)
    return max(measured, key=lambda m: m.softness)
