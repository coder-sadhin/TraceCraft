"""Upload validation (port of Flask app/utils/file_validator.py)."""

import os

ALLOWED_IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}
ALLOWED_RECEIPT_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | {'.pdf'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB


def is_valid_upload(f, allowed=ALLOWED_IMAGE_EXTENSIONS):
    if not f or not getattr(f, 'name', ''):
        return False
    ext = os.path.splitext(f.name)[1].lower()
    return ext in allowed and f.size <= MAX_FILE_SIZE


def collect_images(request, fields=('image1', 'image2', 'image3')):
    return [request.FILES[name] for name in fields if name in request.FILES and is_valid_upload(request.FILES[name])]
