import base64
import io
import json
import threading
import zipfile
from datetime import datetime
from unittest import mock

import pytest
from django.conf import settings
from django.core import serializers
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import connections
from django.forms import model_to_dict
from django.http import StreamingHttpResponse
from django.test import override_settings
from django.urls import reverse

from sysreptor.api_utils import backup_utils
from sysreptor.api_utils.backup_utils import destroy_database
from sysreptor.api_utils.models import BackupLog, BackupLogType, DbConfigurationEntry
from sysreptor.audit.models import AuditLogEntry
from sysreptor.management.commands import restorebackup
from sysreptor.notifications.models import RemoteNotificationSpec
from sysreptor.pentests.models import NoteType, PentestFinding, PentestProject, UploadedImage
from sysreptor.pentests.models.collab import CollabClientInfo, CollabEvent
from sysreptor.pentests.models.common import LockInfo
from sysreptor.tests.mock import (
    api_client,
    create_archived_project,
    create_comment,
    create_languagetool_ignore_word,
    create_png_file,
    create_project,
    create_project_type,
    create_template,
    create_user,
    override_configuration,
)
from sysreptor.utils import crypto
from sysreptor.utils.crypto.base import EncryptionKey
from sysreptor.utils.fielddefinition.types import FieldDefinition, StringField


@pytest.mark.django_db()
class TestBackup:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.backup_key = 'a' * 30
        self.configuration_value = 'b' * 30
        AuditLogEntry.objects.all().delete()
        with override_settings(
            BACKUP_KEY=self.backup_key,
            ENCRYPTION_KEYS={'test-key': crypto.EncryptionKey(id='test-key', key=b'a' * 32)},
            DEFAULT_ENCRYPTION_KEY_ID='test-key',
            ENCRYPTION_PLAINTEXT_FALLBACK=False,
            CONFIGURATION_DEFINITION_CORE=settings.CONFIGURATION_DEFINITION_CORE | FieldDefinition(fields=[StringField(id='DUMMY_SETTING', default='default')]),
        ), override_configuration(DUMMY_SETTING=self.configuration_value):
            self.user_system = create_user(is_system_user=True)

            # Data to be backed up
            self.user = create_user(mfa=True)
            self.project = create_project()
            self.image_history_only = UploadedImage.objects.create(
                linked_object=self.project, name='file-deleted.png', file=SimpleUploadedFile(name='file-deleted.png', content=create_png_file()))
            self.image_history_only.delete()
            self.project_type = create_project_type()
            self.template = create_template()
            self.archived_project = create_archived_project()
            self.remotenotificationspec = RemoteNotificationSpec.objects.create(title='test', text='test')
            self.languagetool_word = create_languagetool_ignore_word()
            self.comment = create_comment(finding=self.project.findings.first(), path='data.title', user=self.user)

            yield

    def assert_backup_obj(self, backup, obj, exclude_fields=None):
        data = next(filter(lambda e: e.object.pk == obj.pk, backup))
        assert data.object == obj
        obj_formatted = model_to_dict(obj, exclude=exclude_fields)
        if 'history_date' in obj_formatted:
            # Strip microseconds for comparison (stripped by serializer)
            df = obj_formatted['history_date'].isoformat()
            obj_formatted['history_date'] = datetime.fromisoformat(df[:23] + df[26:])
        assert model_to_dict(data.object, exclude=exclude_fields) == obj_formatted
        return data

    def assert_backup_file(self, backup, z, dir, obj, stored_encrypted=False):
        if obj.pk:
            self.assert_backup_obj(backup, obj)
        bak_img = z.read(f'{dir}/{obj.file.name}')
        assert bak_img.startswith(crypto.MAGIC) == stored_encrypted
        assert bak_img == obj.file.open('rb').read()

    def assert_backup(self, content):
        with zipfile.ZipFile(io.BytesIO(content), mode='r') as z:
            assert zipfile.Path(z, 'VERSION').read_text() == settings.VERSION
            assert zipfile.Path(z, 'migrations.json').exists()

            # Test that applications settings are backed up
            backup_configurations = json.loads(zipfile.Path(z, 'configurations.json').read_text())
            configuration_entry = next(filter(lambda e: e['name'] == 'DUMMY_SETTING', backup_configurations['configurations']))
            assert configuration_entry['value'] == self.configuration_value

            # Test that data is not encrypted in backup
            assert crypto.MAGIC not in z.read('backup.jsonl')
            backup = list(serializers.deserialize('jsonl', z.read('backup.jsonl')))

            # Test if objects are present in backup
            for o in [
                self.project, self.project.history.first(),
                self.project.findings.first(), self.project.findings.first().history.first(),
                self.project.sections.first(), self.project.sections.first().history.first(),
                self.project.notes.first(), self.project.notes.first().history.first(),
                self.project_type, self.project_type.history.first(),
                self.template, self.template.history.first(),
                self.template.main_translation, self.template.main_translation.history.first(),
                self.user.notes.first(),
                self.user.mfa_methods.first(),
                self.archived_project,
                self.remotenotificationspec,
                self.user.notifications.first(),
                self.comment,
            ]:
                self.assert_backup_obj(backup, o)
            self.assert_backup_obj(backup, self.languagetool_word, exclude_fields=['created_at', 'updated_at'])

            self.assert_backup_file(backup, z, 'uploadedimages', self.project.images.all().first())
            self.assert_backup_file(backup, z, 'uploadedimages', self.user.images.all().first())
            self.assert_backup_file(backup, z, 'uploadedimages', self.template.images.all().first())
            self.assert_backup_file(backup, z, 'uploadedimages', self.image_history_only)
            self.assert_backup_file(backup, z, 'uploadedassets', self.project_type.assets.all().first())
            self.assert_backup_file(backup, z, 'uploadedfiles', self.project.files.all().first())
            self.assert_backup_file(backup, z, 'uploadedfiles', self.user.files.all().first())
            self.assert_backup_file(backup, z, 'uploadedfiles', self.project.notes.filter(type=NoteType.EXCALIDRAW).first().excalidraw_file)
            self.assert_backup_file(backup, z, 'uploadedfiles', self.user.notes.filter(type=NoteType.EXCALIDRAW).first().excalidraw_file)
            self.assert_backup_file(backup, z, 'archivedfiles', self.archived_project, stored_encrypted=True)

    def backup_request(self, user=None, backup_key=None, aes_key=None):
        if not user:
            user = self.user_system
        if not backup_key:
            backup_key = self.backup_key
        return api_client(user).post(reverse('utils-backup'), data={'key': backup_key, 'aes_key': base64.b64encode(aes_key).decode() if aes_key else None})

    def test_backup(self):
        # Create backup
        res = self.backup_request()
        assert res.status_code == 200
        assert isinstance(res, StreamingHttpResponse)
        z = b''.join(res.streaming_content)
        self.assert_backup(z)
        assert list(BackupLog.objects.values_list('type', flat=True)) == [BackupLogType.BACKUP_FINISHED, BackupLogType.BACKUP_STARTED, BackupLogType.SETUP]

    def test_backup_permissions(self):
        user_regular = create_user()
        assert self.backup_request(user=user_regular).status_code == 403
        superuser = create_user(is_superuser=True)
        assert self.backup_request(user=superuser).status_code == 403
        superuser.admin_permissions_enabled = True
        assert self.backup_request(user=superuser).status_code == 200

    def test_invalid_backup_key(self):
        assert self.backup_request(backup_key=b'invalid' * 10).status_code == 400

    def test_backup_encryption(self):
        aes_key = b'a' * 32
        res = self.backup_request(aes_key=aes_key)
        assert res.status_code == 200
        assert isinstance(res, StreamingHttpResponse)
        enc = b''.join(res.streaming_content)
        assert enc.startswith(crypto.MAGIC)
        with crypto.open(fileobj=io.BytesIO(enc), key=crypto.EncryptionKey(id=None, key=aes_key)) as c:
            assert c.metadata['key_id'] is None
            z = c.read()
            self.assert_backup(z)

    @override_settings(BACKUP_FILE_PREFETCH_WORKERS=2, BACKUP_FILE_PREFETCH_SIZE=3)
    def test_backup_files_parallel_many_files(self):
        # Ensure backup works when number of files exceeds prefetch window size
        for i in range(50):
            UploadedImage.objects.create(
                linked_object=self.project,
                name=f'file-{i}.png',
                file=SimpleUploadedFile(name=f'file-{i}.png', content=create_png_file()),
            )
        res = self.backup_request()
        assert res.status_code == 200
        z = b''.join(res.streaming_content)
        self.assert_backup(z)

    def test_backup_files_handles_io_errors(self):
        # If a file cannot be opened during backup, it should be counted as an error and the backup should still complete
        failing_obj = self.project.images.all().first()

        open_original = storages['uploadedimages'].open
        def open_with_fail(name, *args, **kwargs):
            if name == failing_obj.file.name:
                raise FileNotFoundError(name)
            return open_original(name, *args, **kwargs)
        with mock.patch.object(storages['uploadedimages'], 'open', new=open_with_fail):
            res = self.backup_request()
            assert res.status_code == 200
            content = b''.join(res.streaming_content)

        with zipfile.ZipFile(io.BytesIO(content), mode='r') as z:
            # failing entry exists but is empty
            assert z.read(f'uploadedimages/{failing_obj.file.name}') == b''
            # at least one other known file is intact
            ok_obj = self.user.images.all().first()
            assert z.read(f'uploadedimages/{ok_obj.file.name}') == ok_obj.file.open('rb').read()


@pytest.mark.django_db()
class TestBackupRestore:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.backup_key = 'a' * 30
        self.backup_encryption_key = b'b' * 32
        self.configuration_value = 'c' * 30
        AuditLogEntry.objects.all().delete()
        with override_settings(
            BACKUP_KEY=self.backup_key,
            ENCRYPTION_KEYS={'test-key': crypto.EncryptionKey(id='test-key', key=b'a' * 32)},
            DEFAULT_ENCRYPTION_KEY_ID='test-key',
            ENCRYPTION_PLAINTEXT_FALLBACK=False,
            CONFIGURATION_DEFINITION_CORE=settings.CONFIGURATION_DEFINITION_CORE | FieldDefinition(fields=[StringField(id='DUMMY_SETTING', default='default')]),
        ), override_configuration(DUMMY_SETTING=self.configuration_value):
            self.user_system = create_user(is_system_user=True)

            # Data to be backed up
            self.user = create_user(mfa=True)
            self.project = create_project()
            self.project_type = create_project_type()
            self.template = create_template()
            self.archived_project = create_archived_project()
            self.languagetool_word = create_languagetool_ignore_word()
            self.comment = create_comment(finding=self.project.findings.first(), path='data.title', user=self.user)

            yield

    def backup_request(self, aes_key=None):
        return api_client(self.user_system).post(reverse('utils-backup'), data={'key': self.backup_key, 'aes_key': base64.b64encode(aes_key).decode() if aes_key else None})

    def delete_file(self, file_obj):
        file_name = file_obj.file.name
        file_content = file_obj.file.read()
        file_obj.file.storage.delete(file_name)
        return {
            'obj': file_obj,
            'name': file_name,
            'content': file_content,
        }

    def test_backup_restore(self):
        # Create backup
        res = self.backup_request(aes_key=self.backup_encryption_key)
        assert res.status_code == 200
        backup = b''.join(res.streaming_content)

        # Delete files
        deleted_files = [
            self.delete_file(self.project.images.first()),
            self.delete_file(self.project.files.first()),
            self.delete_file(self.project_type.assets.first()),
            self.delete_file(self.template.images.first()),
            self.delete_file(self.user.images.first()),
            self.delete_file(self.user.files.first()),
            self.delete_file(self.archived_project),
        ]
        # Delete DB data
        destroy_database()

        # Restore backup
        call_command(restorebackup.Command(), file=io.BytesIO(backup), key=EncryptionKey(id=None, key=self.backup_encryption_key), keepfiles=True)

        # Validate restored data
        self.project.refresh_from_db()
        self.project_type.refresh_from_db()
        self.template.refresh_from_db()
        self.user.refresh_from_db()
        self.archived_project.refresh_from_db()
        self.languagetool_word.refresh_from_db()
        self.comment.refresh_from_db()

        # Validate restored files
        for f in deleted_files:
            fo = f['obj']
            fo.refresh_from_db()
            assert fo.file.name == f['name']
            assert fo.file.read() == f['content']

        # No temporary DB data created
        assert CollabEvent.objects.count() == 0
        assert CollabClientInfo.objects.count() == 0
        assert LockInfo.objects.count() == 0

        # Settings restored to DB
        assert DbConfigurationEntry.objects.get(name='DUMMY_SETTING').value == json.dumps(self.configuration_value)

        # BackupLog entry created
        assert list(BackupLog.objects.values_list('type', flat=True)) == [BackupLogType.RESTORE, BackupLogType.BACKUP_STARTED, BackupLogType.SETUP]

        # Can add ignored word without ID conflict
        create_languagetool_ignore_word()

    def test_backup_restore_damaged(self):
        backup = b''.join(self.backup_request(aes_key=self.backup_encryption_key).streaming_content)
        backup = backup[:len(backup) - 100]

        with pytest.raises(CommandError):
            call_command(restorebackup.Command(), file=io.BytesIO(backup), key=EncryptionKey(id=None, key=self.backup_encryption_key), keepfiles=True)


class TestBackupDatabaseDump:
    def dump(self):
        return [json.loads(line) for line in backup_utils.create_database_dump()]

    @pytest.mark.django_db()
    @pytest.mark.parametrize(('page_size', 'page_bytes'), [(1, 8 * 1024 * 1024), (3, 8 * 1024 * 1024), (2000, 1)])
    def test_paging(self, page_size, page_bytes):
        create_user()
        create_template()
        for _ in range(3):
            create_project()
        expected = self.dump()

        with mock.patch.object(backup_utils, 'DB_DUMP_PAGE_SIZE', page_size), \
             mock.patch.object(backup_utils, 'DB_DUMP_PAGE_BYTES', page_bytes):
            actual = self.dump()
        assert actual == expected

        for model in [PentestProject, PentestFinding, UploadedImage]:
            assert [e['pk'] for e in actual if e['model'] == model._meta.label_lower] == \
                [str(pk) for pk in model.objects.order_by('pk').values_list('pk', flat=True)]

    @pytest.mark.django_db(transaction=True)
    def test_snapshot(self):
        project = create_project()
        dump = backup_utils.create_database_dump()
        actual = [json.loads(next(dump))]

        # Data written by other sessions while the dump is running is not part of the dump
        def create_data():
            try:
                create_project()
            finally:
                connections.close_all()
        thread = threading.Thread(target=create_data)
        thread.start()
        thread.join()

        actual += [json.loads(line) for line in dump]
        assert PentestProject.objects.count() == 2
        assert [e['pk'] for e in actual if e['model'] == 'pentests.pentestproject'] == [str(project.id)]
        dumped_projects = {e['fields']['project'] for e in actual if e['model'] in ['pentests.pentestfinding', 'pentests.reportsection']}
        assert dumped_projects == {str(project.id)}
