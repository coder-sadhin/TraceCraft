"""QR code generation for product traceability pages."""

import io

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from django.urls import reverse


def trace_url(product, request=None):
    path = reverse('main:trace', args=[product.unique_code])
    if request is not None:
        return request.build_absolute_uri(path)
    return settings.SITE_URL.rstrip('/') + path


def generate_product_qr(product, request=None, save=True):
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=4)
    qr.add_data(trace_url(product, request))
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buffer = io.BytesIO()
    img.save(buffer, format='PNG')
    if product.qr_code:
        product.qr_code.delete(save=False)
    product.qr_code.save(f'qr_{product.unique_code}.png', ContentFile(buffer.getvalue()), save=save)
    return product.qr_code.url
