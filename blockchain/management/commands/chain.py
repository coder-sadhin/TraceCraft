"""Control the blockchain from the terminal.

python manage.py chain status
python manage.py chain mode local|ethereum
python manage.py chain deploy          # ethereum mode: deploy ProductRegistry
python manage.py chain wallets         # create wallets for all users
python manage.py chain sync            # mint pending products / replay transfers
python manage.py chain verify          # check the chain for tampering
"""

from django.core.management.base import BaseCommand, CommandError

from blockchain import services as chain


class Command(BaseCommand):
    help = 'Blockchain control: status | mode <local|ethereum> | deploy | wallets | sync | verify'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['status', 'mode', 'deploy', 'wallets', 'sync', 'verify'])
        parser.add_argument('value', nargs='?')

    def handle(self, action, value=None, **opts):
        if action == 'status':
            s = chain.status()
            rows = [
                ('Mode', s['mode_label']),
                ('Enabled', s['enabled']),
                ('Auto-mint', s['auto_mint']),
                ('Connected', s['connected']),
                ('Block height', s['block_number']),
                ('Contract', s.get('contract_address') or '—'),
                ('Minted products', s['minted']),
                ('Confirmed transfers', s['transfers']),
                ('Waiting / failed', s['failed_mints'] + s['failed_transfers']),
                ('Approved but unminted', s['unminted_products']),
                ('Wallets', s['wallets']),
                ('Detail', s['detail']),
            ]
            for k, v in rows:
                self.stdout.write(f'  {k:<24} {v}')
        elif action == 'mode':
            if value not in ('local', 'ethereum'):
                raise CommandError('Usage: chain mode local|ethereum')
            chain.set_mode(value)
            self.stdout.write(self.style.SUCCESS(f'Active network set to {value}.'))
        elif action == 'deploy':
            try:
                result = chain.deploy_contract()
            except Exception as exc:
                raise CommandError(f'Deployment failed: {exc}')
            self.stdout.write(self.style.SUCCESS(f'Contract deployed at {result["contract_address"]}'))
        elif action == 'wallets':
            self.stdout.write(self.style.SUCCESS(f'Created {chain.setup_all_wallets()} wallet(s).'))
        elif action == 'sync':
            r = chain.sync_all()
            style = self.style.WARNING if r['failed'] else self.style.SUCCESS
            self.stdout.write(
                style(f'{r["minted"]} minted, {r["transfers"]} transfers recorded, ' f'{r["failed"]} still failing.')
            )
        elif action == 'verify':
            r = chain.verify_chain()
            if r['valid']:
                self.stdout.write(self.style.SUCCESS(f'Chain valid ({r["checked"]} blocks checked).'))
            else:
                raise CommandError(f'Chain INVALID at block {r["broken_at"]}: {r["reason"]}')
