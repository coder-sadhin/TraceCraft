"""Fresh demo data: handmade ceramics, potters, collectors, sales, resales,
royalties, reviews, messages — and everything recorded on the blockchain.

    python manage.py seed_data            # asks for confirmation
    python manage.py seed_data --yes      # no prompt

It goes through the same service functions the website uses (approve -> mint,
checkout -> receipt -> verify -> on-chain transfer), so the seed doubles as an
end-to-end check of the marketplace and blockchain code.
"""

import io
import random
import shutil
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from blockchain import services as chain
from blockchain.models import ChainConfig, ChainToken, ChainTransfer, LedgerBlock, Wallet
from communication.models import Announcement, Message, Notification
from customauth.models import User
from marketplace import services
from marketplace.models import (
    Category,
    OwnershipTransfer,
    PlatformSettings,
    Product,
    ProductActivity,
    ProductImage,
    Review,
    RoyaltyPayment,
    Wishlist,
)
from labels import services as label_services
from labels.models import ImageCertificate, ImageCheck, LabelDesign, ScanRecord, SecurityLabel
from labels.watermark import simulate as wm_simulate
from marketplace.qr import generate_product_qr
from marketplace.seed_art import render

ASSETS = Path(__file__).resolve().parents[2] / 'seed_assets'
PASSWORD = 'password123'

GLAZES = {
    'celadon': {'body': (150, 190, 160), 'gloss': 0.9},
    'pale_celadon': {'body': (185, 210, 190), 'gloss': 0.9},
    'tenmoku': {'body': (70, 40, 25), 'over': (150, 85, 40), 'dip': 0.35},
    'cobalt': {'body': (240, 240, 236), 'over': (35, 65, 150), 'dip': 0.3},
    'blue_white': {'body': (245, 245, 242), 'over': (40, 70, 160), 'dip': 0.18},
    'raku': {'body': (235, 232, 222), 'crackle': True, 'foot': (40, 35, 30)},
    'raku_copper': {'body': (120, 85, 60), 'over': (60, 120, 110), 'dip': 0.55, 'crackle': True, 'foot': (40, 35, 30)},
    'shino': {'body': (232, 205, 180), 'over': (200, 120, 80), 'dip': 0.5, 'speckle': True},
    'ash': {'body': (160, 140, 90), 'speckle': True, 'gloss': 0.4},
    'natural_ash': {'body': (125, 95, 60), 'over': (150, 150, 95), 'dip': 0.4, 'speckle': True, 'gloss': 0.35},
    'terracotta': {'body': (190, 95, 60), 'gloss': 0.2},
    'white_matte': {'body': (236, 233, 226), 'gloss': 0.25},
    'black_matte': {'body': (45, 45, 48), 'gloss': 0.3, 'speckle': True, 'speckle_color': (110, 100, 90)},
    'ochre': {'body': (205, 150, 60), 'over': (120, 60, 30), 'dip': 0.3},
    'talavera': {'body': (244, 240, 228), 'over': (30, 60, 150), 'center': (235, 170, 40)},
    'fez': {'body': (240, 236, 225), 'over': (20, 110, 120), 'center': (200, 60, 40)},
    'turquoise': {'body': (60, 165, 170), 'gloss': 0.9},
}

CATEGORIES = [
    ('Tea Ware', 'tea-ware', 'fa-mug-hot', 'Tea bowls, teapots and cups for the tea ceremony and daily tea.'),
    ('Vases', 'vases', 'fa-wine-bottle', 'Hand-thrown vases, bottles and bud vases.'),
    ('Bowls & Plates', 'bowls-plates', 'fa-circle', 'Tableware made to be used every day.'),
    ('Mugs & Cups', 'mugs-cups', 'fa-mug-saucer', 'Stoneware mugs and cups.'),
    ('Moon Jars & Sculpture', 'jars-sculpture', 'fa-chess-rook', 'Large jars and sculptural pieces.'),
    ('Tiles', 'tiles', 'fa-border-all', 'Hand-painted ceramic tiles.'),
    ('Raku & Wood-fired', 'raku-wood-fired', 'fa-fire', 'Pieces from raku, anagama and other special firings.'),
]

USERS = [
    # username, email, name, avatar, bio, location
    (
        'mei_lin',
        'mei@example.com',
        'Mei Lin',
        'profile_01.jpg',
        'Porcelain thrower from Jingdezhen. Third generation in a family of blue-and-white painters.',
        'Jingdezhen, China',
    ),
    (
        'kenji_sato',
        'kenji@example.com',
        'Kenji Sato',
        'profile_02.jpg',
        'Wood-fire potter in Mashiko. I fire an anagama kiln twice a year for five days.',
        'Mashiko, Japan',
    ),
    (
        'hana_kim',
        'hana@example.com',
        'Hana Kim',
        'profile_03.jpg',
        'Raku and moon jars. Thirty years at the wheel and still learning from the clay.',
        'Icheon, South Korea',
    ),
    (
        'omar_haddad',
        'omar@example.com',
        'Omar Haddad',
        'profile_04.jpg',
        'Zellige and painted tiles from the old medina of Fez.',
        'Fez, Morocco',
    ),
    (
        'sofia_ruiz',
        'sofia@example.com',
        'Sofía Ruiz',
        None,
        'Talavera tin-glaze painter. Every brushstroke by hand.',
        'Puebla, Mexico',
    ),
    (
        'aiko_tanaka',
        'aiko@example.com',
        'Aiko Tanaka',
        'profile_05.jpg',
        'Collector of Japanese tea ware and studio pottery.',
        'Kyoto, Japan',
    ),
    (
        'liam_carter',
        'liam@example.com',
        'Liam Carter',
        None,
        'Interior designer. I buy ceramics for clients and for my own shelves.',
        'London, UK',
    ),
    ('noah_berg', 'noah@example.com', 'Noah Berg', None, 'Coffee roaster who collects handmade mugs.', 'Oslo, Norway'),
]

# name, category, creator, price, royalty, shape/photo, glaze, clay, firing,
# glaze label, mark, dims, weight, location, description
PRODUCTS = [
    (
        'Celadon Bud Vase',
        'vases',
        'mei_lin',
        18500,
        8,
        'photo:product_01.jpg',
        None,
        'porcelain',
        'gas',
        'Celadon with iron drip',
        'Blue seal "梅"',
        '9 × 9 × 12 cm',
        '320 g',
        'Jingdezhen, China',
        'A small bud vase thrown from Jingdezhen porcelain. The celadon pools into a dark iron drip at the shoulder.',
    ),
    (
        'Blue-and-White Lotus Plate',
        'bowls-plates',
        'mei_lin',
        26000,
        8,
        'plate:flower',
        'blue_white',
        'porcelain',
        'gas',
        'Cobalt underglaze, clear glaze',
        'Blue seal "梅"',
        'Ø 26 cm',
        '780 g',
        'Jingdezhen, China',
        'Hand-painted lotus in cobalt underglaze, fired at 1300 °C in reduction.',
    ),
    (
        'Celadon Sake Bottle',
        'tea-ware',
        'mei_lin',
        15800,
        8,
        'sake_bottle',
        'pale_celadon',
        'porcelain',
        'gas',
        'Pale celadon',
        'Blue seal "梅"',
        '8 × 8 × 18 cm',
        '410 g',
        'Jingdezhen, China',
        'Tokkuri-style sake bottle with a soft pale-green celadon.',
    ),
    (
        'Cobalt Drip Cylinder Vase',
        'vases',
        'mei_lin',
        21000,
        8,
        'cylinder',
        'cobalt',
        'porcelain',
        'gas',
        'Cobalt over white',
        'Blue seal "梅"',
        '11 × 11 × 22 cm',
        '690 g',
        'Jingdezhen, China',
        'A tall cylinder dipped in cobalt glaze, letting the drips run freely down the white body.',
    ),
    (
        'Shino Tea Bowl (Chawan)',
        'tea-ware',
        'kenji_sato',
        42000,
        10,
        'tea_bowl',
        'shino',
        'stoneware',
        'wood',
        'Shino with scorch marks',
        'Incised "健"',
        'Ø 13 × 8 cm',
        '380 g',
        'Mashiko, Japan',
        'Matcha bowl fired for five days in an anagama kiln. The fire left orange flashing through the shino glaze.',
    ),
    (
        'Tenmoku Bottle Vase',
        'vases',
        'kenji_sato',
        33000,
        10,
        'bottle',
        'tenmoku',
        'stoneware',
        'gas',
        'Tenmoku with rust rim',
        'Incised "健"',
        '14 × 14 × 26 cm',
        '1.1 kg',
        'Mashiko, Japan',
        'A long-necked bottle in deep tenmoku breaking to rust where the glaze is thin.',
    ),
    (
        'Natural Ash Jar',
        'raku-wood-fired',
        'kenji_sato',
        58000,
        10,
        'amphora',
        'natural_ash',
        'stoneware',
        'wood',
        'Natural wood-ash deposit',
        'Incised "健"',
        '20 × 20 × 30 cm',
        '2.4 kg',
        'Mashiko, Japan',
        'No applied glaze: the green surface is wood ash that melted onto the jar inside the kiln.',
    ),
    (
        'Speckled Ash Mug',
        'mugs-cups',
        'kenji_sato',
        6800,
        5,
        'mug',
        'ash',
        'stoneware',
        'gas',
        'Speckled ash glaze',
        'Incised "健"',
        '9 × 12 × 10 cm',
        '360 g',
        'Mashiko, Japan',
        'Daily mug with a pulled handle. Holds 350 ml.',
    ),
    (
        'Black Matte Teapot',
        'tea-ware',
        'kenji_sato',
        29500,
        8,
        'teapot',
        'black_matte',
        'stoneware',
        'gas',
        'Black matte',
        'Incised "健"',
        '18 × 12 × 11 cm',
        '640 g',
        'Mashiko, Japan',
        'Side-handled pour, built-in strainer. Black matte glaze with iron speckles.',
    ),
    (
        'White Raku Moon Jar',
        'jars-sculpture',
        'hana_kim',
        120000,
        12,
        'moon_jar',
        'raku',
        'raku',
        'raku',
        'White crackle raku',
        'Stamp "HK"',
        '36 × 36 × 38 cm',
        '5.2 kg',
        'Icheon, South Korea',
        'Two thrown halves joined at the belly in the Joseon tradition, then raku fired. '
        'The crackle is smoked with pine needles.',
    ),
    (
        'Copper Raku Vase',
        'raku-wood-fired',
        'hana_kim',
        46000,
        12,
        'bud_vase',
        'raku_copper',
        'raku',
        'raku',
        'Copper matte and turquoise crackle',
        'Stamp "HK"',
        '16 × 16 × 18 cm',
        '820 g',
        'Icheon, South Korea',
        'Pulled red-hot from the kiln into sawdust: copper flashes and turquoise crackle.',
    ),
    (
        'Celadon Moon Jar (Small)',
        'jars-sculpture',
        'hana_kim',
        64000,
        12,
        'moon_jar',
        'celadon',
        'porcelain',
        'gas',
        'Korean celadon',
        'Stamp "HK"',
        '24 × 24 × 25 cm',
        '2.6 kg',
        'Icheon, South Korea',
        'A smaller moon jar in Goryeo-style celadon.',
    ),
    (
        'White Matte Planter',
        'jars-sculpture',
        'hana_kim',
        12500,
        6,
        'planter',
        'white_matte',
        'stoneware',
        'electric',
        'White matte',
        'Stamp "HK"',
        '22 × 22 × 18 cm',
        '1.6 kg',
        'Icheon, South Korea',
        'Planter with drainage hole and matching saucer.',
    ),
    (
        'Fez Zellige Tile Set (9)',
        'tiles',
        'omar_haddad',
        22000,
        8,
        'tiles',
        'fez',
        'terracotta',
        'wood',
        'Tin glaze, hand painted',
        'Signed on back',
        '10 × 10 cm each',
        '1.8 kg',
        'Fez, Morocco',
        'Nine hand-painted tiles. Fired in a wood kiln fuelled by olive pits.',
    ),
    (
        'Terracotta Amphora',
        'vases',
        'omar_haddad',
        17500,
        6,
        'amphora',
        'terracotta',
        'terracotta',
        'wood',
        'Burnished terracotta',
        'Signed on base',
        '18 × 18 × 32 cm',
        '1.9 kg',
        'Fez, Morocco',
        'Unglazed, burnished with a river stone before firing.',
    ),
    (
        'Turquoise Fez Bottle',
        'vases',
        'omar_haddad',
        14000,
        6,
        'sake_bottle',
        'turquoise',
        'earthenware',
        'wood',
        'Turquoise glaze',
        'Signed on base',
        '10 × 10 × 20 cm',
        '520 g',
        'Fez, Morocco',
        'The classic Fez turquoise on a slender bottle.',
    ),
    (
        'Talavera Serving Plate',
        'bowls-plates',
        'sofia_ruiz',
        16500,
        6,
        'plate:flower',
        'talavera',
        'earthenware',
        'gas',
        'Tin glaze, cobalt and ochre',
        'Painted "SR"',
        'Ø 30 cm',
        '1.2 kg',
        'Puebla, Mexico',
        'Certified Talavera from Puebla: tin glaze painted with cobalt and ochre.',
    ),
    (
        'Talavera Tile Panel',
        'tiles',
        'sofia_ruiz',
        19800,
        6,
        'tiles',
        'talavera',
        'earthenware',
        'gas',
        'Tin glaze, hand painted',
        'Painted "SR"',
        '3 × 3 tiles, 33 cm',
        '2.1 kg',
        'Puebla, Mexico',
        'A nine-tile panel for a kitchen splashback.',
    ),
    (
        'Dotted Breakfast Mug',
        'mugs-cups',
        'sofia_ruiz',
        5200,
        5,
        'photo:product_11.jpg',
        None,
        'earthenware',
        'electric',
        'Clear glaze over painted slips',
        'Painted "SR"',
        '9 × 12 × 9 cm',
        '330 g',
        'Puebla, Mexico',
        'Cheerful dots in coloured slips. Dishwasher safe.',
    ),
    (
        'Ochre Rim Bowl',
        'bowls-plates',
        'sofia_ruiz',
        7400,
        5,
        'tea_bowl',
        'ochre',
        'earthenware',
        'gas',
        'Ochre with brown rim',
        'Painted "SR"',
        'Ø 16 × 8 cm',
        '420 g',
        'Puebla, Mexico',
        'A deep everyday bowl for soup or salad.',
    ),
]

# (product name, buyer, days ago, resale-to or None, resale price, resale days ago)
SALES = [
    ('Shino Tea Bowl (Chawan)', 'aiko_tanaka', 120, 'liam_carter', 52000, 30),
    ('White Raku Moon Jar', 'liam_carter', 90, 'aiko_tanaka', 150000, 12),
    ('Blue-and-White Lotus Plate', 'aiko_tanaka', 70, None, None, None),
    ('Speckled Ash Mug', 'noah_berg', 60, None, None, None),
    ('Fez Zellige Tile Set (9)', 'liam_carter', 50, None, None, None),
    ('Tenmoku Bottle Vase', 'noah_berg', 40, 'aiko_tanaka', 38000, 8),
    ('Dotted Breakfast Mug', 'noah_berg', 25, None, None, None),
]
RESELL_LISTED = [('Blue-and-White Lotus Plate', 29000, 'like_new'), ('Speckled Ash Mug', 7200, 'good')]
PENDING_APPROVAL = ['Ochre Rim Bowl', 'White Matte Planter']


def _png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _receipt_image(amount, payer):
    img = Image.new('RGB', (520, 700), 'white')
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 520, 90], fill=(60, 70, 160))
    d.text((24, 30), 'DEMO BANK — TRANSFER RECEIPT', fill='white')
    lines = [
        f'Payer: {payer}',
        'Payee: TraceCraft escrow',
        f'Amount: JPY {amount:,.0f}',
        f'Date: {timezone.now():%Y-%m-%d %H:%M}',
        f'Ref: TX{random.randint(100000, 999999)}',
        '',
        'Status: SUCCESS',
    ]
    for i, line in enumerate(lines):
        d.text((24, 130 + i * 40), line, fill=(30, 30, 30))
    return _png_bytes(img)


class Command(BaseCommand):
    help = 'Delete ALL marketplace data and create fresh ceramic demo data.'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true', help='Do not ask for confirmation.')

    def handle(self, *args, **opts):
        if not opts['yes']:
            answer = input('This deletes ALL users, products, orders and blockchain records. Continue? [y/N] ')
            if answer.lower() not in ('y', 'yes'):
                raise CommandError('Aborted.')
        random.seed(7)
        self.step('Clearing database and media')
        self.clear()
        self.step('Platform settings & blockchain (local ledger)')
        PlatformSettings.objects.create(
            pk=1, platform_fee_percent=Decimal('3.00'), default_royalty_percent=Decimal('5.00')
        )
        ChainConfig.objects.create(
            pk=1,
            mode='local',
            enabled=True,
            auto_mint=True,
            rpc_url=settings.BLOCKCHAIN_RPC_URL,
            chain_id=settings.BLOCKCHAIN_CHAIN_ID,
        )
        self.step('Users')
        users = self.create_users()
        self.step('Categories')
        cats = {
            slug: Category.objects.create(name=n, slug=slug, icon=icon, description=desc)
            for n, slug, icon, desc in CATEGORIES
        }
        self.step('Products (+ images, QR codes, approval → mint)')
        products = self.create_products(users, cats)
        self.step('Sales, resales & royalties (each recorded on-chain)')
        self.create_sales(users, products)
        self.step('Open orders, reviews, wishlists, messages, activity')
        self.create_extras(users, products)
        self.step('Invisible security labels (encode + anchor) and example scans')
        self.create_labels(users, products)
        self.step('Certified product photos: downloads and example checks')
        self.create_photo_examples(users, products)
        self.step('Verifying ledger')
        result = chain.verify_chain()
        self.summary(result)

    # ------------------------------------------------------------------
    def create_labels(self, users, products):
        label_services.ensure_default_design()
        no_label = {'Celadon Sake Bottle', 'Turquoise Fez Bottle'}  # show that labels are optional
        issued = []
        for name, product in products.items():
            product.refresh_from_db()
            if not product.is_approved or name in no_label:
                continue
            label = label_services.issue_label(product, product.creator)
            label_services.mark_printed(label)
            issued.append(label)
        self.stdout.write(f'   {len(issued)} labels issued and anchored on-chain')

        class Upload(io.BytesIO):
            name = 'photo.jpg'

        def fake_photo(rgb, seed):
            img = Image.fromarray(wm_simulate.print_and_photograph(rgb, seed=seed))
            buf = Upload()
            img.save(buf, format='JPEG', quality=90)
            buf.seek(0)
            return buf

        # a few example scans so the admin pages have data (simulated print + phone photos)
        for i, label in enumerate(issued[:3]):
            with label.encoded_image.open('rb') as fh:
                rgb = np.asarray(Image.open(fh).convert('RGB'))
            scan = label_services.verify_upload(fake_photo(rgb, 40 + i), None, source='web')
            self.stdout.write(f'   scan of {label.product.name}: {scan.get_result_display()} ({scan.decoded_code})')
        original = label_services.design_rgb(LabelDesign.default())
        scan = label_services.verify_upload(fake_photo(original, 99), None, source='web')
        self.stdout.write(f'   scan of an unencoded emblem: {scan.get_result_display()} ({scan.decoded_code})')

    def create_photo_examples(self, users, products):
        from django.test import RequestFactory

        from labels import image_services

        certified = ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DISPLAY).count()
        self.stdout.write(f'   {certified} photos certified (display copies)')
        product = products['White Raku Moon Jar']
        pi = product.images.first()
        request = RequestFactory().get('/')
        request.user = product.creator
        request.META['REMOTE_ADDR'] = '203.0.113.10'
        cert = image_services.download_certificate(pi, request)
        self.stdout.write(f'   {product.creator.username} downloaded a certified copy ({cert.code})')

        class Upload(io.BytesIO):
            name = 'shared.jpg'

        def upload(img):
            buf = Upload()
            img.save(buf, format='JPEG', quality=85)
            buf.seek(0)
            return buf

        with cert.encoded_file.open('rb') as fh:
            shared = Image.open(fh).convert('RGB')
        shared.thumbnail((900, 900))
        check = image_services.check_image(upload(shared), None, source='web')
        self.stdout.write(f'   check of a re-shared copy: {check.get_status_display()}')
        edited = shared.copy()
        d = ImageDraw.Draw(edited)
        w, h = edited.size
        d.rectangle([int(w * 0.58), int(h * 0.06), int(w * 0.94), int(h * 0.24)], fill=(220, 30, 40))
        d.text((int(w * 0.62), int(h * 0.13)), 'SALE -70%', fill='white')
        check = image_services.check_image(upload(edited), None, source='web')
        self.stdout.write(
            f'   check of an edited copy: {check.get_status_display()} ({check.edited_fraction:.1%} changed)'
        )

    def step(self, text):
        self.stdout.write(self.style.MIGRATE_HEADING(f'• {text}'))

    def clear(self):
        with transaction.atomic():
            for model in (
                ImageCheck,
                ImageCertificate,
                ScanRecord,
                SecurityLabel,
                LabelDesign,
                ChainTransfer,
                ChainToken,
                LedgerBlock,
                Wallet,
                ChainConfig,
                RoyaltyPayment,
                Review,
                Wishlist,
                ProductActivity,
                Message,
                Notification,
                Announcement,
                OwnershipTransfer,
                ProductImage,
                Product,
                Category,
                PlatformSettings,
            ):
                model.objects.all().delete()
            User.objects.all().delete()
        media = Path(settings.MEDIA_ROOT)
        for sub in (
            'products',
            'qrcodes',
            'receipts',
            'avatars',
            'payment_qr',
            'digital',
            'labels',
            'certified',
            'image-checks',
            'cache',
        ):
            shutil.rmtree(media / sub, ignore_errors=True)

    def create_users(self):
        users = {}
        admin = User.objects.create_superuser(email='admin@tracecraft.local', password='admin123', username='admin')
        admin.profile.name = 'TraceCraft Admin'
        admin.profile.bank_details = (
            'TraceCraft Escrow (demo)\nDemo Bank, Tokyo Branch\n' 'Account: 1234567\nSWIFT: DEMOJPJT'
        )
        qr = qrcode.make('DEMO-PAYMENT:TraceCraft-Escrow:1234567')
        admin.profile.payment_qr.save(
            'admin_qr.png', ContentFile(_png_bytes(qr.get_image() if hasattr(qr, 'get_image') else qr)), save=False
        )
        admin.profile.save()
        users['admin'] = admin
        joined = timezone.now() - timedelta(days=200)
        for username, email, name, avatar, bio, location in USERS:
            u = User.objects.create_user(
                email=email, password=PASSWORD, username=username, is_active=True, verified_email=True
            )
            User.objects.filter(pk=u.pk).update(date_joined=joined + timedelta(days=random.randint(0, 40)))
            p = u.profile
            p.name, p.bio, p.address = name, bio, location
            p.bank_details = f'{name}\nDemo Bank\nAccount: {random.randint(1000000, 9999999)}'
            if avatar:
                p.avatar.save(avatar, ContentFile((ASSETS / 'profiles' / avatar).read_bytes()), save=False)
            p.save()
            users[username] = u
        chain.setup_all_wallets()
        return users

    def create_products(self, users, cats):
        products = {}
        for i, row in enumerate(PRODUCTS):
            (
                name,
                cat,
                creator,
                price,
                royalty,
                art,
                glaze,
                clay,
                firing,
                glaze_label,
                mark,
                dims,
                weight,
                location,
                desc,
            ) = row
            created = timezone.now() - timedelta(days=160 - i * 6)
            product = Product.objects.create(
                unique_code=f'TC-{created.year}-{1001 + i}',
                name=name,
                description=desc,
                category=cats[cat],
                creator=users[creator],
                current_owner=users[creator],
                current_price=Decimal(price),
                original_price=Decimal(price),
                royalty_percentage=Decimal(royalty),
                condition='new',
                clay_body=clay,
                firing_technique=firing,
                glaze=glaze_label,
                makers_mark=mark,
                dimensions=dims,
                weight=weight,
                location=location,
                created_at=created,
            )
            self.add_images(product, art, glaze, i)
            generate_product_qr(product)
            if name not in PENDING_APPROVAL:
                services.approve_product(product, users['admin'])
                Product.objects.filter(pk=product.pk).update(listed_at=created + timedelta(days=1))
                product.refresh_from_db()
            products[name] = product
            self.stdout.write(f'   {product.unique_code}  {name}')
        return products

    def add_images(self, product, art, glaze, i):
        if art.startswith('photo:'):
            fname = art.split(':', 1)[1]
            ProductImage.objects.create(
                product=product, position=0, image=ContentFile((ASSETS / 'products' / fname).read_bytes(), name=fname)
            )
            return
        shape, _, pattern = art.partition(':')
        backgrounds = [
            ((246, 243, 238), (222, 216, 207)),
            ((238, 240, 243), (214, 218, 224)),
            ((244, 238, 230), (220, 206, 190)),
        ]
        for n in range(2 if shape not in ('tiles', 'plate') else 1):
            data = render(
                {
                    'shape': shape,
                    'glaze': GLAZES[glaze],
                    'pattern': pattern or 'rings',
                    'bg': backgrounds[(i + n) % 3],
                },
                seed=i * 10 + n,
            )
            ProductImage.objects.create(
                product=product, position=n, image=ContentFile(data, name=f'{product.unique_code.lower()}_{n + 1}.jpg')
            )

    def sell(self, product, buyer, admin, days_ago, price=None, condition=None):
        """Run a full sale through the real services, then backdate it."""
        if price is not None:  # resale listing
            product.current_price = Decimal(price)
            product.condition = condition or 'like_new'
            product.is_listed = True
            product.is_approved = True
            product.status = Product.STATUS_ACTIVE
            product.save()
        transfer = services.start_checkout(product, buyer)
        transfer.payment_receipt.save(
            f'receipt_{transfer.pk}.png',
            ContentFile(_receipt_image(transfer.sale_price, buyer.display_name)),
            save=False,
        )
        transfer.status = OwnershipTransfer.STATUS_PENDING_VERIFICATION
        transfer.save()
        services.complete_transfer(transfer, admin)
        when = timezone.now() - timedelta(days=days_ago)
        OwnershipTransfer.objects.filter(pk=transfer.pk).update(
            created_at=when - timedelta(days=1),
            transfer_date=when,
            verified_at=when,
            completed_at=when,
            seller_paid=days_ago > 20,
            seller_paid_at=when + timedelta(days=2) if days_ago > 20 else None,
            tracking_number=f'YMT{random.randint(10**8, 10**9)}',
            shipping_carrier='Yamato',
            shipping_status='shipped',
        )
        Product.objects.filter(pk=product.pk).update(sold_at=when)
        product.refresh_from_db()
        return transfer

    def create_sales(self, users, products):
        admin = users['admin']
        for name, buyer, days, resale_to, resale_price, resale_days in SALES:
            product = products[name]
            t = self.sell(product, users[buyer], admin, days)
            self.stdout.write(f'   {name}: {t.from_user.username} → {buyer}  ¥{t.sale_price:,.0f}')
            if resale_to:
                t2 = self.sell(product, users[resale_to], admin, resale_days, resale_price, 'like_new')
                self.stdout.write(
                    f'   {name}: {buyer} → {resale_to}  ¥{t2.sale_price:,.0f}  '
                    f'(royalty ¥{t2.royalty_amount:,.0f} to {product.creator.username})'
                )
        # older royalties have been paid out
        for rp in RoyaltyPayment.objects.filter(transfer__completed_at__lt=timezone.now() - timedelta(days=20)):
            rp.status, rp.paid_at, rp.payment_method, rp.reference = (
                'paid',
                rp.transfer.completed_at + timedelta(days=3),
                'bank_transfer',
                f'RY-{rp.pk:04d}',
            )
            rp.save()
        # two owners put their purchases back on the market
        for name, price, condition in RESELL_LISTED:
            p = products[name]
            p.current_price, p.condition = Decimal(price), condition
            p.is_listed, p.status, p.listed_at = True, Product.STATUS_ACTIVE, timezone.now() - timedelta(days=3)
            p.condition_description = 'Displayed only, never used.'
            p.save()

    def create_extras(self, users, products):
        # an order waiting for the seller to verify the receipt
        t = services.start_checkout(products['Celadon Moon Jar (Small)'], users['liam_carter'])
        t.payment_receipt.save(
            f'receipt_{t.pk}.png', ContentFile(_receipt_image(t.sale_price, 'Liam Carter')), save=False
        )
        t.status = OwnershipTransfer.STATUS_PENDING_VERIFICATION
        t.save()
        # an order waiting for payment
        services.start_checkout(products['Talavera Tile Panel'], users['noah_berg'])

        reviews = [
            (
                'Shino Tea Bowl (Chawan)',
                'aiko_tanaka',
                5,
                'The fire marks are stunning',
                'Even more beautiful in person. Perfect weight for matcha.',
            ),
            (
                'Shino Tea Bowl (Chawan)',
                'liam_carter',
                5,
                'Museum quality',
                'I checked the trace page before buying — full history, very reassuring.',
            ),
            (
                'White Raku Moon Jar',
                'liam_carter',
                5,
                'Breathtaking',
                'The crackle pattern catches the evening light.',
            ),
            ('Speckled Ash Mug', 'noah_berg', 4, 'My daily coffee mug', 'Great handle. A bit heavier than expected.'),
            (
                'Fez Zellige Tile Set (9)',
                'liam_carter',
                5,
                'Client loved them',
                'Colours are vivid and the glaze is flawless.',
            ),
            ('Dotted Breakfast Mug', 'noah_berg', 4, 'Cheerful', 'Makes mornings better.'),
            ('Tenmoku Bottle Vase', 'noah_berg', 5, 'Deep glaze', 'Rust breaks on the rim are gorgeous.'),
        ]
        for pname, user, rating, title, body in reviews:
            Review.objects.create(
                product=products[pname],
                user=users[user],
                rating=rating,
                title=title,
                body=body,
                created_at=timezone.now() - timedelta(days=random.randint(1, 20)),
            )

        for user, names in {
            'aiko_tanaka': ['Celadon Bud Vase', 'Copper Raku Vase', 'Black Matte Teapot'],
            'liam_carter': ['Natural Ash Jar', 'Terracotta Amphora'],
            'noah_berg': ['Shino Tea Bowl (Chawan)', 'Cobalt Drip Cylinder Vase'],
        }.items():
            for n in names:
                Wishlist.objects.create(user=users[user], product=products[n])

        convo = [
            (
                'aiko_tanaka',
                'kenji_sato',
                'Shino Tea Bowl (Chawan)',
                'Regarding: Shino Tea Bowl',
                'Hello Kenji-san, which firing did this bowl come from? It looks like it sat close to the firebox.',
            ),
            (
                'kenji_sato',
                'aiko_tanaka',
                'Shino Tea Bowl (Chawan)',
                'Re: Regarding: Shino Tea Bowl',
                'Yes — spring firing, second chamber near the firebox. That is where the orange flashing comes from.',
            ),
            (
                'liam_carter',
                'hana_kim',
                'Celadon Moon Jar (Small)',
                'Regarding: Celadon Moon Jar (Small)',
                'Hi Hana, I just sent the payment receipt. Could you ship with extra padding? '
                'It is going to a client in Paris.',
            ),
            (
                'noah_berg',
                'sofia_ruiz',
                'Talavera Tile Panel',
                'Regarding: Talavera Tile Panel',
                'Can you make a second panel with the same pattern? I would like 18 tiles in total.',
            ),
        ]
        for i, (s, r, pname, subj, body) in enumerate(convo):
            Message.objects.create(
                sender=users[s],
                receiver=users[r],
                product=products[pname],
                subject=subj,
                body=body,
                is_read=i < 2,
                created_at=timezone.now() - timedelta(days=5 - i),
            )

        Announcement.objects.create(
            title='Spring wood-firing week',
            content='Kenji Sato opens his anagama kiln on Saturday — new tea bowls will be listed afterwards.',
            announcement_type='info',
            created_by=users['admin'],
        )

        # browsing activity so "popular" sorting has data
        viewers = [u for k, u in users.items() if k != 'admin']
        for p in products.values():
            if not p.is_approved:
                continue
            for _ in range(random.randint(3, 40)):
                ProductActivity.objects.create(
                    product=p,
                    activity_type='view',
                    user=random.choice(viewers + [None]),
                    ip_address=f'192.168.1.{random.randint(2, 250)}',
                    created_at=timezone.now() - timedelta(hours=random.randint(1, 900)),
                )

    def summary(self, verify):
        s = chain.status()
        ok = self.style.SUCCESS
        self.stdout.write('')
        self.stdout.write(ok('Seed complete!'))
        self.stdout.write(
            f'  Products: {Product.objects.count()}  ·  completed sales: '
            f'{OwnershipTransfer.objects.filter(status="completed").count()}  ·  royalties: '
            f'{RoyaltyPayment.objects.count()}'
        )
        self.stdout.write(
            f'  Blockchain ({s["mode_label"]}): {s["minted"]} minted, {s["transfers"]} transfers, '
            f'{s["block_number"]} blocks — ledger {"VALID" if verify["valid"] else "INVALID"}'
        )
        self.stdout.write('')
        self.stdout.write('  Admin:      admin@tracecraft.local / admin123')
        self.stdout.write(f'  Potters:    mei@ kenji@ hana@ omar@ sofia@example.com / {PASSWORD}')
        self.stdout.write(f'  Collectors: aiko@ liam@ noah@example.com / {PASSWORD}')
