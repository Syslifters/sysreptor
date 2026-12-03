import contextlib
from datetime import timedelta
from unittest import mock
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.db import models
from django.test import override_settings
from django.utils import timezone
from pytest_django.asserts import assertNumQueries

from sysreptor.pentests.models import (
    DELETE_DATE_NEVER,
    ArchivedProject,
    BlindTrigramToken,
    CollabEvent,
    CollabEventType,
    CommentAnswer,
    NoteType,
    PentestProject,
)
from sysreptor.pentests.tasks import (
    automatically_archive_projects,
    automatically_delete_projects,
    cleanup_collab_events,
    cleanup_project_files,
    cleanup_template_files,
    cleanup_usernotebook_files,
    reconcile_updated,
    reset_stale_archive_restores,
    update_project_search_index,
)
from sysreptor.tasks.models import (
    PeriodicTask,
    PeriodicTaskInfo,
    PeriodicTaskSpec,
    TaskStatus,
    periodic_task_registry,
)
from sysreptor.tasks.tasks import execute_periodic_task
from sysreptor.tests.mock import (
    create_archived_project,
    create_comment,
    create_project,
    create_projectnotebookpage,
    create_shareinfo,
    create_template,
    create_user,
    mock_time,
    override_configuration,
    update,
)
from sysreptor.utils import crypto


@contextlib.contextmanager
def override_periodic_tasks(tasks):
    tasks_restore = periodic_task_registry.tasks
    try:
        periodic_task_registry.tasks = set(tasks)
        yield
    finally:
        periodic_task_registry.tasks = tasks_restore


@pytest.mark.django_db(transaction=True)
class TestPeriodicTaskScheduling:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.mock_task_success = mock.MagicMock()
        self.mock_task_failure = mock.MagicMock(side_effect=Exception)
        with override_periodic_tasks(tasks=[
            PeriodicTaskSpec(id='task_success', schedule=timedelta(days=1), func=self.mock_task_success),
            PeriodicTaskSpec(id='task_failure', schedule=timedelta(days=1), func=self.mock_task_failure),
        ]):
            yield

    def run_tasks(self):
        async_to_sync(PeriodicTask.objects.schedule_pending_tasks)()

    def test_initial_run(self):
        PeriodicTask.objects.all().delete()
        self.run_tasks()
        assert PeriodicTask.objects.all().count() == 2
        assert PeriodicTask.objects.get(id='task_success').status == TaskStatus.SUCCESS
        assert PeriodicTask.objects.get(id='task_failure').status == TaskStatus.FAILED
        assert self.mock_task_success.call_count == 1
        assert self.mock_task_failure.call_count == 1

    def test_not_rerun_until_schedule(self):
        prev = PeriodicTask.objects.create(id='task_success', status=TaskStatus.SUCCESS, started=timezone.now(), completed=timezone.now())
        self.run_tasks()
        t = PeriodicTask.objects.get(id='task_success')
        assert t.status == TaskStatus.SUCCESS
        assert t.started == prev.started
        assert not self.mock_task_success.called

    def test_rerun_after_schedule(self):
        PeriodicTask.objects.create(id='task_success', status=TaskStatus.SUCCESS, started=timezone.now() - timedelta(days=2), completed=timezone.now() - timedelta(days=2))
        start_time = timezone.now()
        self.run_tasks()
        t = PeriodicTask.objects.get(id='task_success')
        assert t.status == TaskStatus.SUCCESS
        assert t.started > start_time
        assert t.completed > start_time
        assert self.mock_task_success.call_count == 1

    def test_retry(self):
        PeriodicTask.objects.create(id='task_failure', status=TaskStatus.FAILED, started=timezone.now() - timedelta(hours=2), completed=timezone.now()- timedelta(hours=2))
        start_time = timezone.now()
        self.run_tasks()
        t = PeriodicTask.objects.get(id='task_failure')
        assert t.status == TaskStatus.FAILED
        assert t.started > start_time
        assert t.completed > start_time
        assert self.mock_task_failure.call_count == 1

    def test_running_not_scheduled(self):
        running = PeriodicTask.objects.create(id='task_success', status=TaskStatus.RUNNING, started=timezone.now())
        self.run_tasks()
        t = PeriodicTask.objects.get(id='task_success')
        assert t.status == TaskStatus.RUNNING
        assert t.started == running.started
        assert t.completed == running.completed
        assert not self.mock_task_success.called

    def test_running_timeout_retry(self):
        PeriodicTask.objects.create(id='task_success', status=TaskStatus.RUNNING, started=timezone.now() - timedelta(hours=2))
        start_time = timezone.now()
        self.run_tasks()
        t = PeriodicTask.objects.get(id='task_success')
        assert t.status == TaskStatus.SUCCESS
        assert t.started > start_time
        assert t.completed > start_time
        assert self.mock_task_success.call_count == 1

    def test_queued_run_immediately(self):
        PeriodicTask.objects.create(id='task_success', status=TaskStatus.QUEUED, started=timezone.now(), completed=timezone.now())
        start_time = timezone.now()
        self.run_tasks()
        t = PeriodicTask.objects.get(id='task_success')
        assert t.status == TaskStatus.SUCCESS
        assert t.started > start_time
        assert t.completed > start_time
        assert self.mock_task_success.call_count == 1

    def test_stale_duplicate_execute_skipped(self):
        PeriodicTask.objects.create(
            id='task_success', status=TaskStatus.SUCCESS,
            started=timezone.now() - timedelta(days=2), completed=timezone.now() - timedelta(days=2),
        )
        async_to_sync(execute_periodic_task)('task_success')
        async_to_sync(execute_periodic_task)('task_success')
        assert self.mock_task_success.call_count == 1

    def test_db_query_performance(self):
        self.run_tasks()

        with assertNumQueries(1):
            async_to_sync(PeriodicTask.objects.schedule_pending_tasks)()


@pytest.mark.django_db()
class TestCleanupUnreferencedFiles:
    @pytest.fixture(autouse=True)
    def setUp(self):
        with override_settings(SIMPLE_HISTORY_ENABLED=False):
            yield

    def file_exists(self, file_obj):
        try:
            file_obj.file.read()
            return True
        except FileNotFoundError:
            return False

    def run_cleanup_project_files(self, num_queries, last_success=None):
        with assertNumQueries(num_queries):
            async_to_sync(cleanup_project_files)(task_info=PeriodicTaskInfo(
                spec=next(filter(lambda t: t.id == 'cleanup_unreferenced_images_and_files', periodic_task_registry.tasks)),
                model=PeriodicTask(last_success=last_success),
            ))

    def run_cleanup_user_files(self, num_queries, last_success=None):
        with assertNumQueries(num_queries):
            async_to_sync(cleanup_usernotebook_files)(task_info=PeriodicTaskInfo(
                spec=next(filter(lambda t: t.id == 'cleanup_unreferenced_images_and_files', periodic_task_registry.tasks)),
                model=PeriodicTask(last_success=last_success),
            ))

    def run_cleanup_template_files(self, num_queries, last_success=None):
        with assertNumQueries(num_queries):
            async_to_sync(cleanup_template_files)(task_info=PeriodicTaskInfo(
                spec=next(filter(lambda t: t.id == 'cleanup_unreferenced_images_and_files', periodic_task_registry.tasks)),
                model=PeriodicTask(last_success=last_success),
            ))

    def test_unreferenced_files_removed(self):
        with mock_time(before=timedelta(days=10)):
            project = create_project(
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
            project_image = project.images.first()
            project_file = project.files.first()
            user = create_user(
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
            user_image = user.images.first()
            user_file = user.files.first()
            template = create_template(
                images_kwargs=[{'name': 'image.png'}],
            )
            template_image = template.images.first()
        self.run_cleanup_project_files(num_queries=1 + 5 + 2 * 3 + 2 * 1)
        self.run_cleanup_user_files(num_queries=1 + 3 + 2 * 3 + 2 * 1)
        self.run_cleanup_template_files(num_queries=1 + 2 + 1 * 3 + 1 * 1)
        # Deleted from DB
        assert project.images.count() == 0
        assert project.files.count() == 0
        assert user.images.count() == 0
        assert user.files.count() == 0
        assert template.images.count() == 0
        # Deleted from FS
        assert not self.file_exists(project_image)
        assert not self.file_exists(project_file)
        assert not self.file_exists(user_image)
        assert not self.file_exists(user_file)
        assert not self.file_exists(template_image)

    def test_recently_created_unreferenced_files_not_removed(self):
        project = create_project(
            images_kwargs=[{'name': 'image.png'}],
            files_kwargs=[{'name': 'file.pdf'}],
        )
        user = create_user(
            images_kwargs=[{'name': 'image.png'}],
        )
        template = create_template(
            images_kwargs=[{'name': 'image.png'}],
        )
        self.run_cleanup_project_files(num_queries=1)
        self.run_cleanup_user_files(num_queries=1)
        self.run_cleanup_template_files(num_queries=1)
        # DB objects exist
        assert project.images.count() == 1
        assert project.files.count() == 1
        assert user.images.count() == 1
        assert template.images.count() == 1
        # Files exist
        assert self.file_exists(project.images.first())
        assert self.file_exists(project.files.first())
        assert self.file_exists(user.images.first())
        assert self.file_exists(template.images.first())

    def test_referenced_files_in_section_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            project = create_project(
                report_data={'field_markdown': '![](/images/name/image.png)\n[](/files/name/file.pdf)'},
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
        self.run_cleanup_project_files(num_queries=1 + 5)
        assert project.images.count() == 1
        assert project.files.count() == 1

    def test_referenced_files_in_finding_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            project = create_project(
                findings_kwargs=[{'data': {'description': '![](/images/name/image.png)\n[](/files/name/file.pdf)'}}],
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
        self.run_cleanup_project_files(num_queries=1 + 5)
        assert project.images.count() == 1
        assert project.files.count() == 1

    def test_referenced_files_in_notes_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            project = create_project(
                notes_kwargs=[{'text': '![](/images/name/image.png)\n[](/files/name/file.pdf)'}],
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
        self.run_cleanup_project_files(num_queries=1 + 5)
        assert project.images.count() == 1
        assert project.files.count() == 1

    def test_referenced_files_in_excalidraw_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            project = create_project(
                notes_kwargs=[{'type': NoteType.EXCALIDRAW, 'excalidraw_data': {'elements': [
                    {'id': 'element1', 'type': 'image', 'fileId': 'image.png'},
                ]}}],
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[],
            )
        self.run_cleanup_project_files(num_queries=1 + 5)
        assert project.images.count() == 1

    def test_referenced_files_in_user_notes_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            user = create_user(
                notes_kwargs=[{'text': '![](/images/name/image.png)\n[](/files/name/file.pdf'}],
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
        self.run_cleanup_user_files(num_queries=1 + 3)
        assert user.images.count() == 1
        assert user.files.count() == 1

    def test_referenced_files_in_user_excalidraw_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            user = create_user(
                notes_kwargs=[{'type': NoteType.EXCALIDRAW, 'excalidraw_data': {'elements': [
                    {'id': 'element1', 'type': 'image', 'fileId': 'image.png'},
                ]}}],
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[],
            )
        self.run_cleanup_user_files(num_queries=1 + 3)
        assert user.images.count() == 1

    def test_referenced_files_in_templates_not_removed(self):
        with mock_time(before=timedelta(days=10)):
            template = create_template(
                data={'description': '![](/images/name/image.png)'},
                images_kwargs=[{'name': 'image.png'}],
            )
        self.run_cleanup_template_files(num_queries=1 + 2)
        assert template.images.count() == 1

    def test_original_files_not_removed_when_edited_exists(self):
        """Original files referenced by edited files should not be removed even when unreferenced in content"""
        with mock_time(before=timedelta(days=10)):
            project = create_project(
                notes_kwargs=[{'text': '![](/images/name/edited.png)\n[](/files/name/edited.pdf)'}],
                images_kwargs=[{'name': 'original.png'}, {'name': 'edited.png'}, {'name': 'edited-unreferenced.png'}],
                files_kwargs=[{'name': 'original.pdf'}, {'name': 'edited.pdf'}, {'name': 'edited-unreferenced.pdf'}],
            )
            update(project.images.filter_name('edited.png').get(), original=project.images.filter_name('original.png').get())
            update(project.images.filter_name('edited-unreferenced.png').get(), original=project.images.filter_name('original.png').get())
            update(project.files.filter_name('edited.pdf').get(), original=project.files.filter_name('original.pdf').get())
            update(project.files.filter_name('edited-unreferenced.pdf').get(), original=project.files.filter_name('original.pdf').get())

            user = create_user(
                notes_kwargs=[{'text': '![](/images/name/edited.png)\n[](/files/name/edited.pdf)'}],
                images_kwargs=[{'name': 'original.png'}, {'name': 'edited.png'}, {'name': 'edited-unreferenced.png'}],
                files_kwargs=[{'name': 'original.pdf'}, {'name': 'edited.pdf'}, {'name': 'edited-unreferenced.pdf'}],
            )
            update(user.images.filter_name('edited.png').get(), original=user.images.filter_name('original.png').get())
            update(user.images.filter_name('edited-unreferenced.png').get(), original=user.images.filter_name('original.png').get())
            update(user.files.filter_name('edited.pdf').get(), original=user.files.filter_name('original.pdf').get())
            update(user.files.filter_name('edited-unreferenced.pdf').get(), original=user.files.filter_name('original.pdf').get())

            # Test template images
            template = create_template(
                data={'description': '![](/images/name/edited.png)'},
                images_kwargs=[{'name': 'original.png'}, {'name': 'edited.png'}, {'name': 'edited-unreferenced.png'}],
            )
            update(template.images.filter_name('edited.png').get(), original=template.images.filter_name('original.png').get())
            update(template.images.filter_name('edited-unreferenced.png').get(), original=template.images.filter_name('original.png').get())

        # Run cleanup for all types
        self.run_cleanup_project_files(num_queries=1 + 5 + 2 * 3 + 2 * 1)
        self.run_cleanup_user_files(num_queries=1 + 3 + 2 * 3 + 2 * 1)
        self.run_cleanup_template_files(num_queries=1 + 2 + 1 * 3 + 1 * 1)

        # Original files not deleted
        assert project.images.count() == 2
        assert project.files.count() == 2
        assert user.images.count() == 2
        assert user.files.count() == 2
        assert template.images.count() == 2

    def test_file_referenced_by_multiple_projects(self):
        with mock_time(before=timedelta(days=10)):
            project_unreferenced = create_project(
                name='unreferenced',
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
                report_data={'field_markdown': 'not referenced'},
            )
            project_referenced = project_unreferenced.copy(name='referenced')
            update(
                obj=project_referenced.sections.filter(section_id='other').get(),
                data={'field_markdown': '![](/images/name/image.png)\n[](/files/name/file.pdf)'})
        self.run_cleanup_project_files(num_queries=1 + 5 + 2 * 3 + 2 * 1)

        # Files deleted for unreferenced project
        assert project_unreferenced.images.count() == 0
        assert project_unreferenced.files.count() == 0
        # Files not deleted for referenced project
        assert project_referenced.images.count() == 1
        assert project_referenced.files.count() == 1
        # Files still present on filesystem
        assert self.file_exists(project_referenced.images.first())
        assert self.file_exists(project_referenced.files.first())

    def test_optimized_cleanup(self):
        with mock_time(before=timedelta(days=20)):
            project_old = create_project(
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
            user_old = create_user(
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
            template_old = create_template(
                images_kwargs=[{'name': 'image.png'}],
            )
            project_new = create_project(
                images_kwargs=[{'name': 'image.png'}],
                files_kwargs=[{'name': 'file.pdf'}],
            )
            user_new = create_user(
                images_kwargs=[{'name': 'image.png'}],
            )
            template_new = create_template(
                images_kwargs=[{'name': 'image.png'}],
            )
        with mock_time(before=timedelta(days=10)):
            project_new.save()
            user_new.notes.first().save()
            template_new.save()
        last_task_run = timezone.now() - timedelta(days=15)
        self.run_cleanup_project_files(num_queries=1 + 5 + 2 * 3 + 2 * 1, last_success=last_task_run)
        self.run_cleanup_user_files(num_queries=1 + 3 + 2 * 3 + 2 * 1, last_success=last_task_run)
        self.run_cleanup_template_files(num_queries=1 + 2 + 1 * 3 + 1 * 1, last_success=last_task_run)

        # Old project should be ignored because it was already cleaned in the last run
        assert project_old.images.count() == 1
        assert project_old.files.count() == 1
        assert user_old.images.count() == 1
        assert user_old.files.count() == 1
        assert template_old.images.count() == 1
        # New project should be cleaned because it was modified after the last run
        assert project_new.images.count() == 0
        assert project_new.files.count() == 0
        assert user_new.images.count() == 0
        assert user_new.files.count() == 0
        assert template_new.images.count() == 0


@pytest.mark.django_db()
class TestResetStaleArchiveRestore:
    def test_reset_stale(self):
        with mock_time(before=timedelta(days=10)):
            archive = create_archived_project(project=create_project(members=[create_user(public_key=True) for _ in range(2)]))
            keypart = update(
                obj=archive.key_parts.first(),
                decrypted_at=timezone.now(),
                key_part={'key_id': 'shamir-key-id', 'key': 'dummy-key'})

        async_to_sync(reset_stale_archive_restores)(None)

        keypart.refresh_from_db()
        assert not keypart.is_decrypted
        assert keypart.decrypted_at is None
        assert keypart.key_part is None

    def test_reset_not_stale(self):
        with mock_time(before=timedelta(days=10)):
            archive = create_archived_project(project=create_project(members=[create_user(public_key=True) for _ in range(3)]))
            keypart1 = update(
                obj=archive.key_parts.first(),
                decrypted_at=timezone.now(),
                key_part={'key_id': 'shamir-key-id', 'key': 'dummy-key'})

        keypart2 = update(
            obj=archive.key_parts.exclude(pk=keypart1.pk).first(),
            decrypted_at=timezone.now(),
            key_part={'key_id': 'shamir-key-id-2', 'key': 'dummy-key2'})

        async_to_sync(reset_stale_archive_restores)(None)

        keypart1.refresh_from_db()
        assert keypart1.is_decrypted
        assert keypart1.decrypted_at is not None
        assert keypart1.key_part is not None
        keypart2.refresh_from_db()
        assert keypart2.is_decrypted
        assert keypart2.decrypted_at is not None
        assert keypart2.key_part is not None

    def test_reset_one_but_not_other(self):
        with mock_time(before=timedelta(days=10)):
            keypart1 = update(
                obj=create_archived_project(project=create_project(members=[create_user(public_key=True) for _ in range(2)])).key_parts.first(),
                decrypted_at=timezone.now(),
                key_part={'key_id': 'shamir-key-id', 'key': 'dummy-key'})

        keypart2 = update(
            obj=create_archived_project(project=create_project(members=[create_user(public_key=True) for _ in range(2)])).key_parts.first(),
            decrypted_at=timezone.now(),
            key_part={'key_id': 'shamir-key-id', 'key': 'dummy-key'})

        async_to_sync(reset_stale_archive_restores)(None)

        keypart1.refresh_from_db()
        assert not keypart1.is_decrypted
        keypart2.refresh_from_db()
        assert keypart2.is_decrypted


@pytest.mark.django_db()
class TestAutoProjectArchiving:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.user = create_user(public_key=True)
        self.project = create_project(readonly=True, members=[self.user])

        with override_configuration(
            AUTOMATICALLY_ARCHIVE_PROJECTS_AFTER=30,
            ARCHIVING_THRESHOLD=1,
        ):
            yield

    def test_archived(self):
        create_user(roles=['regular_user', 'global_archiver'], public_key=True)
        project_active = create_project(readonly=False, members=[self.user])

        with mock_time(after=timedelta(days=40)):
            automatically_archive_projects(None)
            assert ArchivedProject.objects.filter(name=self.project.name).exists()
            assert not PentestProject.objects.filter(id=self.project.id).exists()
            assert PentestProject.objects.filter(id=project_active.id).exists()

    @override_configuration(AUTOMATICALLY_ARCHIVE_PROJECTS_AFTER=None)
    def test_auto_archiving_disabled(self):
        with mock_time(after=timedelta(days=60)):
            automatically_archive_projects(None)
            assert PentestProject.objects.filter(id=self.project.id).exists()

    def test_project_below_auto_archive_time(self):
        with mock_time(after=timedelta(days=10)):
            automatically_archive_projects(None)
            assert PentestProject.objects.filter(id=self.project.id).exists()

    def test_counter_reset_on_unfinished(self):
        with mock_time(after=timedelta(days=20)):
            update(self.project, readonly=False)
        with mock_time(after=timedelta(days=21)):
            update(self.project, readonly=True)
        with mock_time(after=timedelta(days=40)):
            automatically_archive_projects(None)
            assert PentestProject.objects.filter(id=self.project.id).exists()
        with mock_time(after=timedelta(days=60)):
            automatically_archive_projects(None)
            assert ArchivedProject.objects.filter(name=self.project.name).exists()
            assert not PentestProject.objects.filter(id=self.project.id).exists()


@pytest.mark.django_db()
class TestAutoArchiveDeletion:
    @pytest.mark.parametrize(('delete_date', 'expected'), [
        (None, False),
        (DELETE_DATE_NEVER, False),
        ((timezone.now() + timedelta(days=1)).date(), False),
        (timezone.now().date(), True),
        ((timezone.now() - timedelta(days=1)).date(), True),
    ])
    def test_archive_delete_date(self, delete_date, expected):
        user = create_user(public_key=True)
        archive = create_archived_project(project=create_project(readonly=True, members=[user]))
        update(archive, delete_date=delete_date)
        project_finished = create_project(readonly=True, delete_date=delete_date, members=[user])
        project_active = create_project(readonly=False, delete_date=delete_date, members=[user])
        automatically_delete_projects(None)
        assert (not ArchivedProject.objects.filter(id=archive.id).exists()) == expected
        assert (not PentestProject.objects.filter(id=project_finished.id).exists()) == expected
        assert PentestProject.objects.filter(id=project_active.id).exists() is True


@pytest.mark.django_db()
class TestCleanupCollabEvents:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.collab_event = CollabEvent.objects.create(
            related_id=uuid4(),
            type=CollabEventType.UPDATE_TEXT,
            path='notes',
            version=1,
            data={'updates': []},
        )

    def test_delete(self):
        with mock_time(after=timedelta(days=1)):
            async_to_sync(cleanup_collab_events)(None)
            assert not CollabEvent.objects.filter(id=self.collab_event.id).exists()

    def test_not_deleted_too_new(self):
        async_to_sync(cleanup_collab_events)(None)
        assert CollabEvent.objects.filter(id=self.collab_event.id).exists()


@pytest.mark.django_db()
class TestUpdateProjectSearchIndex:
    def run_rebuild_project_search_index(self, num_queries):
        with assertNumQueries(num_queries):
            update_project_search_index(task_info=None)

    def test_rebuild_index_for_projects_idempotent_and_touches_updated(self):
        project = create_project(findings_kwargs=[{'data': {'description': 'this is some longer description for indexing'}}])
        finding = project.findings.first()
        assert BlindTrigramToken.objects.filter(project=project).count() == 0

        self.run_rebuild_project_search_index(num_queries=5)
        tokens_1 = BlindTrigramToken.objects.filter(project=project).values_list('token', 'updated')
        assert {u for _, u in tokens_1} == {finding.updated}

        # Content unchanged: no rebuild required
        self.run_rebuild_project_search_index(num_queries=1)

        # Full rebuild
        BlindTrigramToken.objects.all().delete()
        self.run_rebuild_project_search_index(num_queries=5)
        tokens_2 = BlindTrigramToken.objects.filter(project=project).values_list('token', 'updated')
        assert set(tokens_2) == set(tokens_1)

    def test_delete_only_change_does_not_cause_endless_stale_detection(self):
        project = create_project(findings_kwargs=[{'data': {'description': 'abcdefgh'}}])
        finding = project.findings.first()

        self.run_rebuild_project_search_index(num_queries=5)

        # Change data so token set shrinks (delete-only diff possible)
        update(finding, data={'description': 'abcd'})
        assert BlindTrigramToken.objects.filter(project=project).aggregate(m=models.Max('updated'))['m'] < finding.updated

        self.run_rebuild_project_search_index(num_queries=5)
        tokens = list(BlindTrigramToken.objects.filter(project=project).values_list('token', 'updated'))
        assert tokens
        assert {u for _, u in tokens} == {finding.updated}

        assert not BlindTrigramToken.objects.filter(project=project).search('efgh').exists()

    def test_only_stale_projects_rebuilt(self):
        project_stale = create_project(findings_kwargs=[{'data': {'description': 'abcdefgh'}}])
        project_fresh = create_project(findings_kwargs=[{'data': {'description': 'ijklmnop'}}])

        self.run_rebuild_project_search_index(num_queries=5)
        stale_updated_1 = BlindTrigramToken.objects.filter(project=project_stale).aggregate(m=models.Max('updated'))['m']
        fresh_updated_1 = BlindTrigramToken.objects.filter(project=project_fresh).aggregate(m=models.Max('updated'))['m']

        # Touch only one project => only this project's token timestamps should move.
        finding = project_stale.findings.first()
        update(finding, data={'description': 'abcdxxxx'})
        assert finding.updated > stale_updated_1

        self.run_rebuild_project_search_index(num_queries=5)
        stale_updated_2 = BlindTrigramToken.objects.filter(project=project_stale).aggregate(m=models.Max('updated'))['m']
        fresh_updated_2 = BlindTrigramToken.objects.filter(project=project_fresh).aggregate(m=models.Max('updated'))['m']
        assert stale_updated_2 == finding.updated
        assert fresh_updated_2 == fresh_updated_1

        # Content unchanged: no rebuild required
        self.run_rebuild_project_search_index(num_queries=1)

    def test_search(self):
        project = create_project(findings_kwargs=[{'data': {'description': 'this is some longer description for indexing'}}])
        finding = project.findings.first()
        self.run_rebuild_project_search_index(num_queries=5)

        assert list(PentestProject.objects.search([finding.data['description']])) == [project]

    def test_search_normalization(self):
        project = create_project(findings_kwargs=[{
            'data': {'description': 'Weak ＴＬＳ\t   ČrŸpTö\ncontent'},
        }])
        self.run_rebuild_project_search_index(num_queries=5)
        assert list(PentestProject.objects.search(['tls crypto'])) == [project]

    def test_search_across_multiple_encryption_keys(self):
        key1 = crypto.EncryptionKey(id='key1', key=b'a' * 32)
        key2 = crypto.EncryptionKey(id='key2', key=b'b' * 32)

        with override_settings(
            ENCRYPTION_KEYS={'key1': key1, 'key2': key2},
            DEFAULT_ENCRYPTION_KEY_ID='key1',
        ):
            project1 = create_project(
                name='p1',
                findings_kwargs=[{'data': {'description': 'sharedword project1 content'}}],
            )
            self.run_rebuild_project_search_index(num_queries=5)

            with override_settings(DEFAULT_ENCRYPTION_KEY_ID='key2'):
                project2 = create_project(
                    name='p2',
                    findings_kwargs=[{'data': {'description': 'sharedword project2 content'}}],
                )
                self.run_rebuild_project_search_index(num_queries=5)

                assert set(PentestProject.objects.search(['sharedword'])) == {project1, project2}


@pytest.mark.django_db()
class TestReconcileParentUpdated:
    def _assert_reconciled(self, parent, touch):
        reconcile_updated(None)
        parent.refresh_from_db()
        baseline, history_n = parent.updated, parent.history.count()

        with mock_time(after=timedelta(hours=1)):
            child = touch(parent)
            child.refresh_from_db()
        parent.refresh_from_db()
        assert parent.updated == baseline

        reconcile_updated(None)
        parent.refresh_from_db()
        child.refresh_from_db()
        assert parent.updated == child.updated
        assert parent.history.count() == history_n

    @pytest.mark.parametrize('kind', [
        'finding', 'section', 'note', 'comment', 'comment_answer',
        'member', 'share', 'excalidraw',
    ])
    def test_child_bumps_project_updated(self, kind):
        project = create_project(members=[create_user()], findings_kwargs=[{}], notes_kwargs=[{}])
        self._assert_reconciled(project, {
            'finding': lambda p: update(p.findings.first(), data={'description': 'x'}),
            'section': lambda p: update(p.sections.first(), status='finished'),
            'note': lambda p: update(p.notes.first(), text='x'),
            'comment': lambda p: create_comment(finding=p.findings.first(), answers_kwargs=[]),
            'comment_answer': lambda p: CommentAnswer.objects.create(comment=create_comment(finding=p.findings.first(), answers_kwargs=[]), text='a'),
            'member': lambda p: update(p.members.first(), roles=['lead']),
            'share': lambda p: create_shareinfo(projectnote=p.notes.first()),
            'excalidraw': lambda p: update(create_projectnotebookpage(project=p, type=NoteType.EXCALIDRAW).excalidraw_file),
        }[kind])
