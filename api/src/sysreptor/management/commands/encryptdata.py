import itertools
import logging
import warnings

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import override_settings

from sysreptor.pentests.models import BlindTrigramToken
from sysreptor.utils.crypto.fields import EncryptedField
from sysreptor.utils.crypto.storage import EncryptedStorageMixin
from sysreptor.utils.files import get_all_file_fields
from sysreptor.utils.utils import groupby_to_dict


def queryset_iterator(queryset, chunk_size):
    last_pk = None
    queryset = queryset.order_by('pk')
    while True:
        page = queryset if last_pk is None else queryset.filter(pk__gt=last_pk)
        rows = list(page[:chunk_size])
        if not rows:
            return
        yield from rows
        last_row = rows[-1]
        last_pk = last_row['pk'] if isinstance(last_row, dict) else last_row.pk


class Command(BaseCommand):
    help = 'Encrypt all data using the current encryption key. If data was encrypted with a different key, it is re-encrypted with the current key.'

    def add_arguments(self, parser) -> None:
        parser.add_argument('--decrypt', action='store_true', help='Decrypt all data')

    def encrypt_data(self):
        # Encrypt DB fields
        logging.info('Encrypting DB fields')
        for model in apps.get_models():
            encrypted_fields = []
            for field in model._meta.get_fields():
                if isinstance(field, EncryptedField):
                    encrypted_fields.append(field.name)
            if encrypted_fields:
                logging.info(f'  Encrypting DB fields for model {model._meta.label}: {", ".join(encrypted_fields)}')
                for batch in itertools.batched(queryset_iterator(model.objects.all(), 500), 500):
                    model.objects.bulk_update(batch, encrypted_fields)

        # Rebuild project search index: rebuilt via scheduled tasks in background
        BlindTrigramToken.objects.all().delete()

        # Encrypt files and file DB fields
        for storage_name, fields in groupby_to_dict(get_all_file_fields(), key=lambda f: f['storage_name']).items():
            storage = fields[0]['storage']
            if not isinstance(storage, EncryptedStorageMixin):
                continue
            logging.info(f'Encrypting files for storage {storage_name}')
            file_name_map = {}
            for field_info in fields:
                model = field_info['model']
                field_name = field_info['field_name']
                logging.info(f'  Encrypting file field {model._meta.label}.{field_name} in storage {storage_name}')
                self.encrypt_file_rows(
                    row_model=model,
                    queryset=model.objects.all(),
                    field_name=field_name,
                    storage=storage,
                    storage_name=storage_name,
                    file_name_map=file_name_map,
                )
                if hasattr(model, 'history'):
                    self.encrypt_file_rows(
                        row_model=model.history.model,
                        queryset=model.history.all(),
                        field_name=field_name,
                        storage=storage,
                        storage_name=storage_name,
                        file_name_map=file_name_map,
                    )

    def encrypt_file_rows(self, row_model, queryset, field_name, storage, storage_name, file_name_map):
        def encrypted_rows():
            for data in queryset_iterator(queryset.values('pk', field_name), 2000):
                if data[field_name] not in file_name_map:
                    try:
                        with storage.open(data[field_name], mode='rb') as old_file:
                            file_name_map[data[field_name]] = storage.save(name='new', content=old_file)
                            storage.delete(name=data[field_name])
                    except (FileNotFoundError, OSError):
                        file_name_map[data[field_name]] = data[field_name]
                        logging.warning(f'    File "{data[field_name]}" not found in storage "{storage_name}". Skipping.')
                data[field_name] = file_name_map[data[field_name]]
                yield row_model(**data)

        for batch in itertools.batched(encrypted_rows(), 2000):
            row_model.objects.bulk_update(batch, [field_name])

    def handle(self, decrypt, *args, **options):
        if not settings.ENCRYPTION_KEYS:
            raise CommandError('No ENCRYPTION_KEYS configured')

        if decrypt:
            if settings.DEFAULT_ENCRYPTION_KEY_ID:
                warnings.warn('A DEFAULT_ENCRYPTION_KEY_ID is configured. New and updated data will be encrypted while storing it. Set DEFAULT_ENCRYPTION_KEY_ID=None to permanently disable encryption.', stacklevel=1)

            with override_settings(DEFAULT_ENCRYPTION_KEY_ID=None, ENCRYPTION_PLAINTEXT_FALLBACK=True):
                self.encrypt_data()
        else:
            if not settings.DEFAULT_ENCRYPTION_KEY_ID:
                raise CommandError('No DEFAULT_ENCRYPTION_KEY_ID configured')
            if not settings.ENCRYPTION_KEYS.get(settings.DEFAULT_ENCRYPTION_KEY_ID):
                raise CommandError('Invalid DEFAULT_ENCRYPTION_KEY_ID')
            with override_settings(ENCRYPTION_PLAINTEXT_FALLBACK=True):
                self.encrypt_data()
