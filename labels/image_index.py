"""Fast lookup of which certified product photo a query image shows.

Every display certificate points to one ORIGINAL photo (its reference). For
each reference we keep SIFT descriptors and an outline thumbnail, cached on disk
(MEDIA_ROOT/cache/image-index/) so restarts are cheap. Candidate ranking:

  1. FLANN k-NN over all reference descriptors -> votes per reference
     (finds crops, screenshots and phone photos of textured images)
  2. outline-thumbnail similarity over all references
     (finds whole-image copies even of texture-less photos)

The top few candidates are then verified geometrically and decoded by
labels.watermark.imagemark.verify_photo.
"""

import hashlib
import logging
import threading
from pathlib import Path

import cv2
import numpy as np
from django.conf import settings
from django.core.files.storage import default_storage

from labels.watermark import imagemark

logger = logging.getLogger(__name__)
MAX_CANDIDATES = 5
_lock = threading.Lock()
_state = {'signature': None, 'entries': [], 'flann': None, 'owners': None, 'thumbs': None}


class Entry:
    __slots__ = ('cert_id', 'reference_name', 'pts', 'des', 'thumb', 'aspect')

    def __init__(self, cert_id, reference_name, pts, des, thumb, aspect):
        self.cert_id, self.reference_name = cert_id, reference_name
        self.pts, self.des, self.thumb, self.aspect = pts, des, thumb, aspect


def load_original(reference_name):
    with default_storage.open(reference_name, 'rb') as fh:
        from labels.services import load_rgb

        return load_rgb(fh, max_side=imagemark.REF_MAX * 2)


def reference(reference_name, ref_id=None):
    """Full Reference (pixels + features) for decoding."""
    return imagemark.Reference.build(ref_id if ref_id is not None else reference_name, load_original(reference_name))


def cache_dir():
    return Path(settings.MEDIA_ROOT) / 'cache' / 'image-index'


def _entry(cert_id, reference_name):
    key = hashlib.sha1(reference_name.encode()).hexdigest()
    try:
        mtime = int(default_storage.get_modified_time(reference_name).timestamp())
    except Exception:
        mtime = 0
    path = cache_dir() / f'{key}-{mtime}.npz'
    if path.exists():
        try:
            d = np.load(path)
            return Entry(cert_id, reference_name, d['pts'], d['des'], d['thumb'], float(d['aspect']))
        except Exception:  # corrupt cache file: rebuild
            path.unlink(missing_ok=True)
    ref = reference(reference_name, cert_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, pts=ref.pts, des=ref.des, thumb=ref.thumb, aspect=ref.aspect)
    return Entry(cert_id, reference_name, ref.pts, ref.des, ref.thumb, ref.aspect)


def _signature(rows):
    return hashlib.sha1('|'.join(f'{pk}:{name}' for pk, name in rows).encode()).hexdigest()


def _ensure_index():
    from labels.models import ImageCertificate

    rows = list(
        ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DISPLAY)
        .order_by('pk')
        .values_list('pk', 'reference_name')
    )
    sig = _signature(rows)
    if _state['signature'] == sig:
        return
    with _lock:
        if _state['signature'] == sig:
            return
        entries = []
        for pk, name in rows:
            try:
                entries.append(_entry(pk, name))
            except Exception as exc:  # missing / unreadable original: skip, keep the index usable
                logger.warning('Image index: cannot load %s (%s)', name, exc)
        flann, owners = None, None
        des_list = [e.des for e in entries if e.des is not None and len(e.des)]
        if des_list:
            flann = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=64))
            flann.add([np.ascontiguousarray(d, np.float32) for d in des_list])
            flann.train()
            owners = [i for i, e in enumerate(entries) if e.des is not None and len(e.des)]
        thumbs = np.stack([e.thumb.ravel() for e in entries]) if entries else None
        _state.update(signature=sig, entries=entries, flann=flann, owners=owners, thumbs=thumbs)
        logger.info('Image index rebuilt: %d references', len(entries))


def candidates(query_rgb, limit=MAX_CANDIDATES):
    """Return [(cert_id, reference_name)] most likely first."""
    _ensure_index()
    entries = _state['entries']
    if not entries:
        return []
    ranked = []
    # 1. feature votes
    if _state['flann'] is not None:
        img = imagemark.working_copy(query_rgb, 1600)
        sift = cv2.SIFT_create(nfeatures=4000, contrastThreshold=0.01)
        _, des = sift.detectAndCompute(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), None)
        if des is not None and len(des) >= 10:
            votes = np.zeros(len(entries))
            for pair in _state['flann'].knnMatch(np.ascontiguousarray(des, np.float32), k=2):
                if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
                    votes[_state['owners'][pair[0].imgIdx]] += 1
            order = np.argsort(-votes)
            ranked += [int(i) for i in order[:limit] if votes[i] >= 6]
    # 2. outline-thumbnail similarity (whole-image copies, texture-less photos)
    h, w = query_rgb.shape[:2]
    views = [query_rgb]
    top, bottom, left, right = imagemark.trim_flat_borders(imagemark.working_copy(query_rgb, 800))
    scale = max(h, w) / max(imagemark.working_copy(query_rgb, 800).shape[:2])
    t, b, lft, r = (int(v * scale) for v in (top, bottom, left, right))
    if (b - t) > 32 and (r - lft) > 32 and (t, b, lft, r) != (0, h, 0, w):
        views.append(query_rgb[t:b, lft:r])
    best = np.full(len(entries), -1.0)
    for view in views:
        aspect = view.shape[1] / view.shape[0]
        sims = _state['thumbs'] @ imagemark.thumbnail(view).ravel()
        ok = np.array([abs(aspect / e.aspect - 1) <= 0.08 for e in entries])
        best = np.maximum(best, np.where(ok, sims, -1.0))
    ranked += [int(i) for i in np.argsort(-best)[:limit] if best[i] > 0.5]
    seen, result = set(), []
    for i in ranked:
        if i not in seen:
            seen.add(i)
            result.append((entries[i].cert_id, entries[i].reference_name))
    return result[: limit + 2]


def reset():
    _state.update(signature=None, entries=[], flann=None, owners=None, thumbs=None)
