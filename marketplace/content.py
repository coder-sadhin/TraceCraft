"""Text content for the public information pages (FAQ, process timeline, order states)."""

FAQ = [
    (
        'Buying',
        [
            (
                'How do I know a piece is genuine?',
                'Every piece has an on-chain ownership record and, once it ships, a small printed security label with an '
                'invisible 12-digit code. Photograph the label on the Verify page: we decode the code and check that it was '
                'issued for that exact piece and that the ownership record is intact.',
            ),
            (
                'How do I pay?',
                'Checkout shows the seller\'s bank details or payment QR code. You pay directly, then upload your receipt. '
                'The seller confirms the payment and ships the piece; ownership moves to you on the blockchain.',
            ),
            (
                'What if the seller never confirms my payment?',
                'You can message the seller from the order page, and admins can see every order. Until the seller confirms, '
                'the ownership does not move, so nothing is lost on-chain.',
            ),
            (
                'Can I resell a piece I bought?',
                'Yes. Open the piece from “My items” and choose Resell. The potter automatically receives a royalty on every '
                'resale, and the new sale is added to the same history.',
            ),
        ],
    ),
    (
        'Security labels',
        [
            (
                'Where is the code? I can\'t see anything.',
                'That is the point. The code is hidden in tiny blue-yellow colour shifts spread over the whole emblem, below '
                'what the eye notices. The “Reveal hidden code” demo on the home page shows the signal magnified 12×.',
            ),
            (
                'What photo should I take?',
                'Fill most of the frame with the label, hold the phone steady, use daylight or a bright lamp and avoid glare. '
                'You can upload up to three photos of the same label — they are combined for a more reliable result.',
            ),
            (
                'What does “Not genuine (000000000000)” mean?',
                'The emblem was found but carries no hidden code: it is an ordinary copy of our logo, not a label we issued.',
            ),
            (
                'What does “Suspicious” mean?',
                'The code is valid, but something is wrong: the label was revoked, the piece changed hands, or the same code '
                'is being scanned in many places (a sign of photocopies). Buy only through the official listing.',
            ),
            (
                'Can someone photocopy a label?',
                'A very good colour copy can carry the code too. That is why every scan is logged, labels can be revoked, and '
                'each code is tied to one piece and its current owner on the blockchain.',
            ),
        ],
    ),
    (
        'Product photos',
        [
            (
                'Can I download and share product photos?',
                'Yes. “Download certified photo” gives you a copy with an invisible certificate. Anyone can later check that '
                'copy on the Verify page to see which listing it comes from and whether it was edited.',
            ),
            (
                'What does “Edited copy” mean?',
                'The photo is based on one of our official photos, but parts were changed — a price, a logo, the piece '
                'itself. The result page shows the changed areas in red.',
            ),
            (
                'Does it work with screenshots and social media?',
                'Yes. Resized, compressed, cropped and padded copies are recognised. Very small images (under 200 px) or '
                'photos of a screen taken at a steep angle may not be.',
            ),
        ],
    ),
    (
        'Potters',
        [
            (
                'How do I start selling?',
                'Create an account, confirm your email, add your payment details in your profile and list a piece. After an '
                'admin approves it, it is minted on the blockchain in your name and appears in the shop.',
            ),
            (
                'How do I print labels?',
                'Open the piece and choose “Security label”. Download the PNG or the A4 PDF with cut marks and print at '
                '100% scale on an ordinary colour printer. Each label is 4.3 cm wide.',
            ),
            (
                'How do royalties work?',
                'You choose a royalty percentage when listing. Each time the piece is resold, that share of the price is '
                'recorded for you on the Royalties page.',
            ),
            (
                'Can I sell digital files?',
                'Yes. Mark the listing as digital and upload the file; buyers get a private download link after payment.',
            ),
        ],
    ),
]


PROCESS_STEPS = [
    {
        'who': 'Potter',
        'icon': 'fa-user-plus',
        'dot': 'bg-indigo-500',
        'title': 'Create an account',
        'text': 'Sign up with an email address and confirm it. Add bank details or a payment QR code in your profile so '
        'buyers can pay you.',
        'tags': ['Email confirmation'],
        'example': 'Hana Kim registers as <code class="mono">hana_kim</code>; her shop page becomes '
        '<code class="mono">/users/hana_kim/</code>.',
    },
    {
        'who': 'Potter',
        'icon': 'fa-plus',
        'dot': 'bg-indigo-500',
        'title': 'List a piece',
        'text': 'Upload photos and describe the clay, glaze, firing, size and price. Choose a royalty for future resales. '
        'The photos are certified automatically.',
        'tags': ['Certified photos', 'Royalty %'],
        'example': '“White Raku Moon Jar”, stoneware, raku-fired, ¥1,200, 8% royalty. Status: <em>pending approval</em>.',
    },
    {
        'who': 'Admin',
        'icon': 'fa-clipboard-check',
        'dot': 'bg-amber-500',
        'title': 'Review and approve',
        'text': 'An admin checks the listing. On approval the piece goes live in the shop and is minted as a token owned '
        'by the potter.',
        'chain': True,
        'tags': ['Mint'],
        'example': 'Ledger block #12: <code class="mono">MINT TC-2026-1010 → hana_kim</code>, linked by SHA-256 hash to '
        'block #11.',
    },
    {
        'who': 'Potter',
        'icon': 'fa-print',
        'dot': 'bg-indigo-500',
        'title': 'Print the security label',
        'text': 'Issue a label for the piece: a unique 12-digit code is hidden invisibly in the emblem. Print it at 100% '
        '(4.3 cm) and attach it to the piece or its box.',
        'chain': True,
        'tags': ['Label anchor', 'PNG / A4 PDF'],
        'example': 'Code <code class="mono">8402 7123 4170</code> → its fingerprint is anchored on the chain.',
    },
    {
        'who': 'Buyer',
        'icon': 'fa-bag-shopping',
        'dot': 'bg-purple-500',
        'title': 'Buy and pay',
        'text': 'The buyer checks out, pays the seller by bank transfer or QR code and uploads the receipt.',
        'tags': ['Receipt upload', 'Notifications'],
        'example': 'Order #31: <em>pending payment</em> → receipt uploaded → <em>pending verification</em>.',
    },
    {
        'who': 'Potter',
        'icon': 'fa-truck-fast',
        'dot': 'bg-indigo-500',
        'title': 'Confirm and ship',
        'text': 'The seller confirms the payment. Ownership moves to the buyer on the blockchain; the seller adds a '
        'tracking number.',
        'chain': True,
        'tags': ['Transfer', 'Tracking'],
        'example': 'Ledger block #19: <code class="mono">TRANSFER TC-2026-1010 hana_kim → noah_berg</code>.',
    },
    {
        'who': 'Buyer',
        'icon': 'fa-camera',
        'dot': 'bg-purple-500',
        'title': 'Verify on arrival',
        'text': 'The buyer photographs the label. The decoder reads the hidden code and checks that it belongs to this '
        'piece and that the buyer is now the recorded owner.',
        'tags': ['Genuine / Suspicious / Not genuine'],
        'example': 'Result: <strong class="text-emerald-700">Genuine</strong> · owner matches chain · decoded in 1.2 s.',
    },
    {
        'who': 'Anyone',
        'icon': 'fa-image',
        'dot': 'bg-purple-500',
        'title': 'Share and check photos',
        'text': 'Anyone can download a certified copy of a listing photo. If a copy shows up in an ad or a chat, upload it '
        'to see where it came from and whether it was edited.',
        'tags': ['Edit detection'],
        'example': 'A copy with a “SALE -70%” sticker → <strong class="text-orange-600">Edited copy</strong>, 9.9% changed, '
        'shared by potter Hana Kim.',
    },
    {
        'who': 'Owner',
        'icon': 'fa-arrows-rotate',
        'dot': 'bg-emerald-500',
        'title': 'Resell with royalty',
        'text': 'The owner can list the piece again. When it sells, ownership transfers on-chain and the potter receives '
        'the royalty automatically.',
        'chain': True,
        'tags': ['Royalty'],
        'example': 'Resold for ¥1,500 → ¥120 royalty recorded for Hana Kim.',
    },
]


ORDER_STATES = [
    {
        'name': 'Pending payment',
        'icon': 'fa-hourglass-half',
        'bg': 'bg-gray-100',
        'fg': 'text-gray-800',
        'text': 'The buyer sees the seller\'s bank details or QR code and pays.',
    },
    {
        'name': 'Pending verification',
        'icon': 'fa-receipt',
        'bg': 'bg-amber-50',
        'fg': 'text-amber-800',
        'text': 'Receipt uploaded; the seller is notified to check it.',
    },
    {
        'name': 'Completed',
        'icon': 'fa-link',
        'bg': 'bg-emerald-50',
        'fg': 'text-emerald-800',
        'text': 'Payment confirmed; ownership moved on-chain and royalties recorded.',
    },
    {
        'name': 'Shipped',
        'icon': 'fa-truck',
        'bg': 'bg-indigo-50',
        'fg': 'text-indigo-800',
        'text': 'The seller adds the carrier and tracking number.',
    },
]
