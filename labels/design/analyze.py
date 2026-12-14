"""Prepare and assess logo designs for invisible encoding.

Any uploaded logo (PNG/JPG, transparent or not, any aspect ratio) is turned
into the 512 x 512 px reference the codec works with (4.33 cm at 300 DPI,
below the 590 px / 5 cm limit), then scored:

  findability : SIFT keypoints -> can the decoder locate it in a photo?
  capacity    : share of pixels whose colour can carry a chroma signal
                (pure white / pure black clip and cannot)
  texture     : busy areas hide the signal better than flat colour
  self-test   : encode a code, simulate print + phone photos, try to decode
"""

import numpy as np
from PIL import Image, ImageOps

from labels.watermark import decode as wm_decode
from labels.watermark import embed as wm_embed
from labels.watermark import locate as wm_locate
from labels.watermark import metrics as wm_metrics
from labels.watermark import simulate as wm_simulate

SIZE = wm_embed.SIZE
PAPER = (244, 238, 228)  # warm paper tone used behind transparent areas / padding
SELF_TEST_CODE = '314159265358'


def prepare_logo_image(pil_image: Image.Image) -> np.ndarray:
    """Return a 512x512 RGB array: transparency flattened, aspect kept, padded with paper tone."""
    img = ImageOps.exif_transpose(pil_image)
    if img.mode in ('RGBA', 'LA', 'P'):
        img = img.convert('RGBA')
        bg = Image.new('RGBA', img.size, PAPER + (255,))
        img = Image.alpha_composite(bg, img)
    img = img.convert('RGB')
    img.thumbnail((SIZE, SIZE), Image.LANCZOS)
    canvas = Image.new('RGB', (SIZE, SIZE), PAPER)
    canvas.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
    arr = np.asarray(canvas).astype(np.float32)
    # a whisper of paper grain on the padding so even blank areas can carry signal
    grain = np.random.default_rng(7).normal(0, 2.0, arr.shape[:2])[..., None]
    pad = np.all(np.abs(arr - np.array(PAPER)) < 1, axis=2, keepdims=True)
    arr = np.where(pad, arr + grain, arr)
    return np.clip(arr, 0, 255).astype(np.uint8)


def analyse(rgb: np.ndarray) -> dict:
    keypoints = wm_locate.keypoint_count(rgb)
    ycc = wm_embed.rgb_to_ycbcr(rgb)
    y = ycc[..., 0]
    usable = float(np.mean((y > 22) & (y < 238)))
    texture = float(np.mean(wm_embed.texture_mask(rgb)))
    find_score = min(keypoints / 400, 1.0)
    score = round(100 * (0.4 * find_score + 0.4 * usable + 0.2 * min(texture / 1.1, 1.0)))
    verdict = 'excellent' if score >= 80 else 'good' if score >= 62 else 'poor'
    tips = []
    if keypoints < 200:
        tips.append('Add detail (text, outlines, patterns): the decoder needs distinctive features to find the logo.')
    if usable < 0.8:
        tips.append('Avoid large pure-white or pure-black areas; mid-tone colours can hide the code.')
    if texture < 0.75:
        tips.append('Large flat areas show the hidden pattern more easily; a light texture helps.')
    return {
        'keypoints': keypoints,
        'usable_area': round(usable * 100, 1),
        'texture': round(texture, 2),
        'score': score,
        'verdict': verdict,
        'tips': tips,
    }


def self_test(rgb: np.ndarray, key: str, strength: float, trials: int = 3) -> dict:
    encoded = wm_embed.encode(rgb, SELF_TEST_CODE, key, strength)
    quality = wm_metrics.report(rgb, encoded)
    ok = 0
    for seed in range(trials):
        photo = wm_simulate.print_and_photograph(encoded, seed=900 + seed)
        r = wm_decode.decode_image(photo, rgb, key)
        ok += r.status == 'ok' and r.code == SELF_TEST_CODE
    zero = wm_decode.decode_image(wm_simulate.print_and_photograph(rgb, seed=950), rgb, key)
    return {
        'strength': strength,
        'decoded': ok,
        'trials': trials,
        'unencoded_zero': zero.code == '000000000000',
        'quality': quality,
    }
