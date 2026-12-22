import copy
import io
import json
import tarfile

import pytest
from django.db.models import Max, ProtectedError, QuerySet, RestrictedError
from rest_framework.exceptions import ValidationError

from sysreptor.pentests.collab.text_transformations import SelectionRange
from sysreptor.pentests.fielddefinition.validators import validate_agent_skills
from sysreptor.pentests.import_export import (
    export_findings,
    export_notes,
    export_project_types,
    export_projects,
    export_templates,
    import_findings,
    import_notes,
    import_project_types,
    import_projects,
    import_templates,
    parse_agent_skills,
)
from sysreptor.pentests.import_export.import_export import build_tarinfo
from sysreptor.pentests.models import (
    Language,
    NoteType,
    PentestProject,
    ProjectNotebookPage,
    ProjectType,
    SourceEnum,
    UploadedAsset,
    UploadedImage,
    UploadedProjectFile,
)
from sysreptor.pentests.models.files import ProjectNotebookExcalidrawFile, UploadedTemplateImage
from sysreptor.tests.mock import (
    create_archived_project,
    create_comment,
    create_finding,
    create_png_file,
    create_project,
    create_project_type,
    create_projectnotebookpage,
    create_template,
    create_user,
    create_usernotebookpage,
    override_configuration,
    update,
)
from sysreptor.tests.utils import assertKeysEqual
from sysreptor.utils.fielddefinition.types import serialize_field_definition_legacy
from sysreptor.utils.utils import copy_keys


def archive_to_file(archive_iterator):
    return io.BytesIO(b''.join(archive_iterator))


def create_archive(archive_data: list[dict]):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w|gz') as archive:
        for data in archive_data:
            data_json = json.dumps(data).encode()
            archive.addfile(tarinfo=build_tarinfo(name=data['id'] + '.json', size=len(data_json)), fileobj=io.BytesIO(data_json))
    buffer.seek(0)
    return buffer


def members_equal(a, b):
    def format_members(m):
        return sorted([(m['user'], set(m['roles'])) for m in a.values('user', 'roles')], key=lambda i: i[0])

    return format_members(a) == format_members(b)


@pytest.mark.django_db()
class TestImportExport:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.user = create_user(
            images_kwargs=[{'name': 'image-note.png'}],
            files_kwargs=[{'name': 'file.txt'}],
            notes_kwargs=[],
        )
        u_note1 = create_usernotebookpage(user=self.user, title='Note 1', text='Note text 1 ![](/images/name/image-note.png)')
        create_usernotebookpage(user=self.user, parent=u_note1, title='Note 1.1', text='Note text 1.1 [](/files/name/file.txt)')
        create_usernotebookpage(user=self.user, type=NoteType.EXCALIDRAW, title='Note 2', excalidraw_data={'elements': [{'id': 'element1'}]})

        self.template = create_template(
            language=Language.ENGLISH_US,
            translations_kwargs=[
                {'language': Language.GERMAN_DE, 'data': {'title': 'Template translation', 'description': 'Template description translation ![](/images/name/image.png)'}},
            ],
            images_kwargs=[{'name': 'image.png'}],
        )
        self.project_type = create_project_type()
        self.project = create_project(
            project_type=self.project_type,
            members=[self.user],
            report_data={'field_user': str(self.user.id)},
            findings_kwargs=[
                {'assignee': self.user, 'template': self.template, 'data': {'description': '![](/images/name/image.png)'}},
                {'assignee': None, 'template': None},
            ],
            notes_kwargs=[],
            images_kwargs=[
                {'name': 'image.png', 'content': create_png_file() + b'image1'},
                {'name': 'image-note.png', 'content': create_png_file() + b'image2'}],
            files_kwargs=[{'name': 'file.txt', 'content': b'file1'}],
            comments=True,
        )
        create_comment(
            finding=self.project.findings.first(),
            text='Comment text',
            path='data.field_markdown',
            text_range=SelectionRange(anchor=0, head=10),
            user=self.user,
            answers_kwargs=[{'text': 'Answer text', 'user': self.user}, {'text': 'Answer 2', 'user': None}],
        )

        self.p_note1 = create_projectnotebookpage(project=self.project, order=1, title='Note 1', text='Note text 1 ![](/images/name/image-note.png)')
        self.p_note1_1 = create_projectnotebookpage(project=self.project, parent=self.p_note1, title='Note 1.1', text='Note text 1.1 [](/files/name/file.txt)')
        self.p_note2 = create_projectnotebookpage(project=self.project, order=2, type=NoteType.EXCALIDRAW, title='Note 2', excalidraw_data={'elements': [{'id': 'element1'}]})

        with override_configuration(COMPRESS_IMAGES=False):
            yield

    def update_references(self, text, files_original, files_updated):
        updated_map = {f.file.read(): f.name for f in sorted(files_updated, key=lambda f: f.updated)}
        for f_name, f_content in files_original:
            if f_name in text:
                text = text.replace(f_name, updated_map[f_content])
        return text

    def assert_export_import_files(self, imported, original):
        if isinstance(imported, QuerySet):
            imported = imported.order_by('name')
        if isinstance(original, QuerySet):
            original = original.order_by('name')

        for i, o in zip(imported, original, strict=True):
            assertKeysEqual(i, o, ['name'])
            assert i.file.read() == o.file.read()
            assert i.original is None

    def test_export_import_template(self):
        archive = archive_to_file(export_templates([self.template]))
        self.template.refresh_from_db()
        imported = import_templates(archive)
        assert len(imported) == 1
        t = imported[0]

        assert t.created == self.template.created
        assert set(t.tags) == set(self.template.tags)
        assert t.source == SourceEnum.IMPORTED

        for i, o in zip(t.translations.all(), self.template.translations.all(), strict=True):
            assertKeysEqual(i, o, ['created', 'is_main', 'language', 'status', 'data', 'data_all', 'title', 'custom_fields'])
        assert t.main_translation in set(t.translations.all())

        assert {(i.name, i.file.read()) for i in t.images.all()} == {(i.name, i.file.read()) for i in self.template.images.all()}
        self.assert_export_import_files(t.images.all(), self.template.images.all())

    def test_import_template_v1(self):
        template_data = {
            "format": "templates/v1",
            "id": "674f559c-ca41-4925-a24a-586a8b74c51e",
            "created": "2023-01-19T18:27:50.592000Z",
            "updated": "2023-06-29T11:21:42.996947Z",
            "tags": [
                "web",
                "dev",
            ],
            "language": "de-DE",
            "status": "finished",
            "data": {
                "title": "Test template",
                "description": "Test description",
            },
        }
        archive = create_archive([template_data])
        imported = import_templates(archive)

        assert len(imported) == 1
        t = imported [0]

        assert set(t.tags) == set(template_data['tags'])
        assert t.source == SourceEnum.IMPORTED

        assert t.translations.count() == 1
        assert t.main_translation.template == t
        assertKeysEqual(t.main_translation, template_data, ['language', 'status'])
        assert t.main_translation.data == template_data['data']
        assert t.images.all().count() == 0

    def test_export_import_project_type(self):
        archive = archive_to_file(export_project_types([self.project_type]))
        self.project_type.refresh_from_db()
        imported = import_project_types(archive)

        assert len(imported) == 1
        t = imported[0]

        assertKeysEqual(t, self.project_type, [
            'created', 'name', 'language', 'status', 'tags',
            'report_sections', 'finding_fields', 'finding_ordering', 'finding_grouping',
            'default_notes',
            'report_template', 'report_styles', 'report_preview_data'])
        assert t.source == SourceEnum.IMPORTED

        self.assert_export_import_files(t.assets.all(), self.project_type.assets.all())

    def test_import_project_type_v1(self):
        # Remove document_history field from report_sections because order of properties changed
        section = next(s for s in self.project_type.report_sections if s['id'] == 'other')
        section['fields'] = [f for f in section['fields'] if f['id'] not in ['document_history']]
        self.project_type.save()

        project_type_data = {
            "format": "projecttypes/v1",
            "id": str(self.project_type.id),
            "finding_fields": serialize_field_definition_legacy(self.project_type.finding_fields_obj),
            "finding_field_order": self.project_type.finding_fields_obj.keys(),
            "report_fields": serialize_field_definition_legacy(self.project_type.all_report_fields_obj),
            "report_sections": [s | {'fields': [f['id'] for f in s['fields']]} for s in self.project_type.report_sections],
            'assets': [],
        } | copy_keys(self.project_type, [
            'name', 'language', 'status', 'tags',
            'finding_ordering', 'default_notes',
            'report_template', 'report_styles', 'report_preview_data',
        ])
        archive = create_archive([project_type_data])
        imported = import_project_types(archive)

        assert len(imported) == 1
        t = imported[0]

        assertKeysEqual(t, self.project_type, [
            'name', 'language', 'status',
            'report_sections', 'finding_fields', 'finding_ordering', 'default_notes',
            'report_template', 'report_styles', 'report_preview_data'])
        assertKeysEqual(t, self.project_type, ['name', 'language', 'status', 'finding_fields', 'finding_ordering', 'report_sections', 'default_notes', 'report_template', 'report_styles', 'report_preview_data'])
        assert set(t.tags) == set(project_type_data['tags'])
        assert t.source == SourceEnum.IMPORTED
        assert t.assets.all().count() == 0

    def test_import_project_type_default_notes_toml_nulls(self):
        """TOML cannot represent null; omitted parent/checked must be restored on import."""
        parent_id = '11111111-1111-1111-1111-111111111111'
        child_id = '22222222-2222-2222-2222-222222222222'
        project_type_data = {
            'format': 'projecttypes/v2',
            'id': str(self.project_type.id),
            'assets': [],
            'default_notes': [
                # Top-level note as packed from TOML (no parent/checked keys)
                {
                    'id': parent_id,
                    'order': 1,
                    'title': 'Preparation',
                    'text': '',
                    'type': 'text',
                    'icon_emoji': '📚',
                },
                # Child with parent set, but checked omitted
                {
                    'id': child_id,
                    'parent': parent_id,
                    'order': 1,
                    'title': 'Study Notes',
                    'text': 'Notes...',
                    'type': 'text',
                },
                # Checkbox child with explicit checked=false must be preserved
                {
                    'id': '33333333-3333-3333-3333-333333333333',
                    'parent': parent_id,
                    'order': 2,
                    'title': 'To Do X',
                    'text': '',
                    'type': 'text',
                    'checked': False,
                },
            ],
        } | copy_keys(self.project_type, [
            'name', 'language', 'status', 'tags',
            'report_sections', 'finding_fields', 'finding_ordering', 'finding_grouping',
            'report_template', 'report_styles', 'report_preview_data',
        ])
        archive = create_archive([project_type_data])
        imported = import_project_types(archive)

        assert len(imported) == 1
        notes = {n['id']: n for n in imported[0].default_notes}
        assert notes[parent_id]['parent'] is None
        assert notes[parent_id]['checked'] is None
        assert notes[child_id]['parent'] == parent_id
        assert notes[child_id]['checked'] is None
        assert notes['33333333-3333-3333-3333-333333333333']['checked'] is False

    def assert_export_import_comments(self, obj_original, obj_imported):
        for i_c, o_c in zip(obj_imported.comments.order_by('created'), obj_original.comments.order_by('created'), strict=True):
            assertKeysEqual(i_c, o_c, ['created', 'user', 'text', 'path', 'text_range', 'text_original'])

            for i_ca, o_ca in zip(i_c.answers.order_by('created'), o_c.answers.order_by('created'), strict=True):
                assertKeysEqual(i_ca, o_ca, ['created', 'user', 'text'])

    def assert_export_import_project(self, project, p):
        assertKeysEqual(p, project, ['name', 'language', 'tags', 'data', 'override_finding_ordering'])
        assert members_equal(p.members, project.members)
        assert p.source == SourceEnum.IMPORTED

        for i, s in zip(p.sections.order_by('section_id'), project.sections.order_by('section_id'), strict=True):
            assertKeysEqual(i, s, ['section_id', 'created', 'assignee', 'status', 'data'])
            self.assert_export_import_comments(s, i)

        for i, f in zip(p.findings.order_by('finding_id'), project.findings.order_by('finding_id'), strict=True):
            assertKeysEqual(i, f, ['finding_id', 'created', 'assignee', 'status', 'order', 'template', 'data'])
            self.assert_export_import_comments(f, i)

        assertKeysEqual(p.project_type, project.project_type, [
            'created', 'name', 'language',
            'report_sections', 'finding_fields', 'finding_ordering', 'finding_grouping',
            'default_notes',
            'report_template', 'report_styles', 'report_preview_data'])
        assert p.project_type.source == SourceEnum.IMPORTED_DEPENDENCY
        assert p.project_type.linked_project == p

        self.assert_export_import_files(p.project_type.assets.all(), project.project_type.assets.all())

    def test_export_import_project(self):
        archive = archive_to_file(export_projects([self.project]))
        self.project.refresh_from_db()
        imported = import_projects(archive)
        assert len(imported) == 1
        p = imported[0]
        self.assert_export_import_project(self.project, p)
        self.assert_export_import_files(p.images.all(), [i for i in self.project.images.order_by('name') if self.project.is_file_referenced(i, notes=False)])
        assert p.notes.count() == 0
        assert p.files.count() == 0

    def test_export_import_project_all(self):
        archive = archive_to_file(export_projects([self.project], export_all=True))
        self.project.refresh_from_db()
        imported = import_projects(archive)
        assert len(imported) == 1
        p = imported[0]
        self.assert_export_import_project(self.project, p)
        self.assert_export_import_files(p.images.all(), self.project.images.all())

        for i, s in zip(p.notes.order_by('note_id'), self.project.notes.order_by('note_id'), strict=True):
            assertKeysEqual(i, s, ['note_id', 'created', 'type', 'title', 'text', 'checked', 'icon_emoji', 'order', 'excalidraw_data'])
            assert i.parent.note_id == s.parent.note_id if s.parent else i.parent is None
        self.assert_export_import_files(p.files.all(), self.project.files.all())

    # def test_import_nonexistent_user(self):
    #     # export project with members and assignee, delete user, import => members and assignee == NULL
    #     # export project with UserField, delete user, import => user inlined in project.imported_members
    #     archive = archive_to_file(export_projects([self.project]))
    #     old_user_id = self.user.id
    #     old_user_roles = self.project.members.all()[0].roles
    #     self.project.members.all().delete()
    #     self.user.delete()
    #     p = import_projects(archive)[0]

    #     assert p.members.count() == 0
    #     assert p.sections.exclude(assignee=None).count() == 0
    #     assert p.findings.exclude(assignee=None).count() == 0

    #     # Check UUID of nonexistent user is still present in data
    #     assert p.data == self.project.data
    #     for i, s in zip(p.findings.order_by('created'), self.project.findings.order_by('created')):
    #         assertKeysEqual(i, s, ['finding_id', 'created', 'assignee', 'status', 'order', 'template', 'data'])

    #     # Test nonexistent user is added to project.imported_members
    #     assert len(p.imported_members) == 1
    #     assert p.imported_members[0]['id'] == str(old_user_id)
    #     assert p.imported_members[0]['roles'] == old_user_roles
    #     assertKeysEqual(p.imported_members[0], self.user, [
    #         'email', 'phone', 'mobile',
    #         'name', 'title_before', 'first_name', 'middle_name', 'last_name', 'title_after',
    #     ])

    #     # Test re-create user: at re-import the original user should be referenced
    #     archive2 = archive_to_file(export_projects([p]))
    #     self.user.id = old_user_id
    #     self.user.save()
    #     p2 = import_projects(archive2)[0]
    #     assert p2.members.count() == 1
    #     assert len(p2.imported_members) == 0
    #     members_equal(p2.members, self.project.members)

    def test_import_nonexistent_template_reference(self):
        archive = archive_to_file(export_projects([self.project]))
        self.template.delete()
        p = import_projects(archive)[0]

        assert p.findings.exclude(template_id=None).count() == 0

    def test_import_wrong_archive(self):
        archive = archive_to_file(export_templates([self.template]))
        with pytest.raises(ValidationError):
            import_projects(archive)

    def test_export_import_notes_project(self):
        archive = archive_to_file(export_notes(self.project))
        notes = list(self.project.notes.all().select_related('parent'))
        images = {(i.name, i.file.read()) for i in self.project.images.all() if self.project.is_file_referenced(i, findings=False, sections=False, notes=True)}
        files = {(f.name, f.file.read()) for f in self.project.files.all() if self.project.is_file_referenced(f, findings=False, sections=False, notes=True)}
        excalidraw = {(n.note_id, json.dumps(n.excalidraw_data)) for n in notes}
        self.project.refresh_from_db()
        self.project.notes.all().delete()
        self.project.images.all().delete()
        self.project.files.all().delete()

        # Import notes
        imported = import_notes(archive, context={'project': self.project})
        assert len(imported) == len(notes)
        for i, n in zip(sorted(imported, key=lambda n: n.title), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['note_id', 'created', 'title', 'text', 'checked', 'icon_emoji', 'order'])
            assert (i.parent.note_id if i.parent else None) == (n.parent.note_id if n.parent else None)
        assert {(i.name, i.file.read()) for i in self.project.images.all()} == images
        assert {(f.name, f.file.read()) for f in self.project.files.all()} == files
        assert {(n.note_id, json.dumps(n.excalidraw_data)) for n in imported} == excalidraw

        # Import notes again: test name collission prevention
        archive.seek(0)
        imported2 = import_notes(archive, context={'project': self.project})
        assert len(imported2) == len(notes)
        for i, n in zip(sorted(imported2, key=lambda n: n.title), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['type', 'title', 'checked', 'icon_emoji'])
            assert i.text == self.update_references(n.text, images.union(files), list(self.project.images.all()) + list(self.project.files.all()))
            assert i.note_id != n.note_id
            if n.parent:
                assert i.parent.note_id != n.parent.note_id

        assert len(self.project.images.all()) == len(images) * 2
        assert len(self.project.files.all()) == len(files) * 2

    def test_export_import_notes_user(self):
        archive = archive_to_file(export_notes(self.user))
        notes = list(self.user.notes.all().select_related('parent'))
        images = {(i.name, i.file.read()) for i in self.user.images.all()}
        files = {(f.name, f.file.read()) for f in self.user.files.all()}
        excalidraw = {(n.note_id, json.dumps(n.excalidraw_data)) for n in notes}
        self.user.refresh_from_db()
        self.user.notes.all().delete()
        self.user.images.all().delete()
        self.user.files.all().delete()

        # Import notes
        imported = import_notes(archive, context={'user': self.user})
        assert len(imported) == len(notes)
        for i, n in zip(sorted(imported, key=lambda n: n.title), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['note_id', 'created', 'type', 'title', 'text', 'checked', 'icon_emoji', 'order'])
            assert (i.parent.note_id if i.parent else None) == (n.parent.note_id if n.parent else None)
        assert {(i.name, i.file.read()) for i in self.user.images.all()} == images
        assert {(f.name, f.file.read()) for f in self.user.files.all()} == files
        assert {(n.note_id, json.dumps(n.excalidraw_data)) for n in imported} == excalidraw

        # Import notes again: test name collission prevention
        archive.seek(0)
        imported2 = import_notes(archive, context={'user': self.user})
        assert len(imported2) == len(notes)
        for i, n in zip(sorted(imported2, key=lambda n: n.title), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['title', 'checked', 'icon_emoji'])
            assert i.text == self.update_references(n.text, images.union(files), list(self.user.images.all()) + list(self.user.files.all()))
            assert i.note_id != n.note_id
            if n.parent:
                assert i.parent.note_id != n.parent.note_id

        assert len(self.user.images.all()) == len(images) * 2
        assert len(self.user.files.all()) == len(files) * 2

    def test_import_notes_design(self):
        archive = archive_to_file(export_notes(self.user))
        notes = list(self.user.notes.all().exclude(type__in=[NoteType.EXCALIDRAW]).select_related('parent'))
        images = {(i.name, i.file.read()) for i in self.user.images.all()}
        files = {(f.name, f.file.read()) for f in self.user.files.all()}

        update(self.project_type, default_notes=[])
        self.project_type.assets.all().delete()

        # Import notes
        imported = import_notes(archive, context={'project_type': self.project_type})
        assert len(imported) == len(notes)
        for i, n in zip(sorted(imported, key=lambda n: n['title']), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['type', 'title', 'checked', 'icon_emoji', 'order'])
            assert i['id'] == str(n.note_id)
            assert i['parent'] == (str(n.parent.note_id) if n.parent else None)
            assert i['text'] == n.text.replace('/files/name/', '/assets/name/').replace('/images/name/', '/assets/name/')
        assert {(a.name, a.file.read()) for a in self.project_type.assets.all()} == images | files

        # Import notes again: test name collission prevention
        archive.seek(0)
        imported2 = import_notes(archive, context={'project_type': self.project_type})
        assert len(imported2) == len(notes)
        for i, n in zip(sorted(imported2, key=lambda n: n['title']), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['title', 'checked', 'icon_emoji'])
            text_expected = self.update_references(n.text, images.union(files), list(self.project_type.assets.all())) \
                .replace('/files/name/', '/assets/name/') \
                .replace('/images/name/', '/assets/name/')
            assert i['text'] == text_expected
            assert i['id'] != str(n.note_id)
            if n.parent:
                assert i['parent'] != str(n.parent.note_id)

        self.project_type.refresh_from_db()
        assert len(self.project_type.default_notes) == len(notes) * 2
        assert len(self.project_type.assets.all()) == (len(images) + len(files)) * 2

    @pytest.mark.parametrize('agents_dir', [False, True])
    def test_parse_agent_skills(self, agents_dir):
        # Tree: [unrelated,.agents/skills/]{my-skill/{SKILL.md,diagram(excalidraw)},other-skill}
        # If .agents/skills exists, only notes below it are imported
        self.project.notes.all().delete()
        parent = None
        if agents_dir:
            create_projectnotebookpage(project=self.project, title='unrelated', order=1)
            agents = create_projectnotebookpage(project=self.project, title='.agents', order=2)
            parent = create_projectnotebookpage(project=self.project, title='skills', parent=agents, order=1)
        skill = create_projectnotebookpage(project=self.project, title='my-skill', parent=parent, order=1)
        create_projectnotebookpage(project=self.project, title='SKILL.md', parent=skill, order=1, text='![](/images/name/image.png)')
        create_projectnotebookpage(project=self.project, title='diagram', parent=skill, order=2, type=NoteType.EXCALIDRAW)
        create_projectnotebookpage(project=self.project, title='other-skill', parent=parent, order=2)

        models = [ProjectNotebookPage, UploadedImage, UploadedProjectFile, UploadedAsset]
        counts_before = [m.objects.count() for m in models]
        res = parse_agent_skills(archive_to_file(export_notes(self.project)))
        assert [m.objects.count() for m in models] == counts_before, 'Nothing is saved'

        assert res['warnings'] == [
            '1 file(s) skipped, because files are not supported in agent skills.',
            '1 Excalidraw drawing(s) skipped, because Excalidraw is not supported in agent skills.',
        ]
        notes = {n['title']: n for n in res['notes']}
        assert {t: (n['parent'], n['order']) for t, n in notes.items()} == {
            'my-skill': (None, 1),
            'SKILL.md': (notes['my-skill']['id'], 1),
            'other-skill': (None, 2),
        }
        assert all(set(n) == {'id', 'type', 'parent', 'order', 'checked', 'icon_emoji', 'title', 'text'} for n in res['notes'])
        validate_agent_skills(json.dumps(res['notes']))
        assert not ({n['id'] for n in res['notes']} & {str(n.note_id) for n in self.project.notes.all()}), 'IDs are always new'

    def test_export_import_notes_project_partial_toplevel(self):
        archive = archive_to_file(export_notes(self.project, notes=[self.p_note1]))
        notes = [self.p_note1, self.p_note1_1]
        images = {(i.name, i.file.read()) for i in [self.project.images.filter_name('image-note.png').get()]}
        files = {(f.name, f.file.read()) for f in [self.project.files.filter_name('file.txt').get()]}
        self.project.refresh_from_db()
        self.project.notes.all().delete()
        self.project.images.all().delete()
        self.project.files.all().delete()

        # Import notes
        imported = import_notes(archive, context={'project': self.project})
        assert len(imported) == len(notes)
        for i, n in zip(sorted(imported, key=lambda n: n.title), sorted(notes, key=lambda n: n.title), strict=True):
            assertKeysEqual(i, n, ['note_id', 'created', 'title', 'text', 'checked', 'icon_emoji', 'order'])
            assert (i.parent.note_id if i.parent else None) == (n.parent.note_id if n.parent else None)
        assert {(i.name, i.file.read()) for i in self.project.images.all()} == images
        assert {(f.name, f.file.read()) for f in self.project.files.all()} == files

    def test_export_import_notes_project_partial_sublevel(self):
        archive = archive_to_file(export_notes(self.project, notes=[self.p_note1_1]))
        files = {(f.name, f.file.read()) for f in [self.project.files.filter_name('file.txt').get()]}
        self.project.refresh_from_db()
        self.project.notes.all().delete()
        self.project.images.all().delete()
        self.project.files.all().delete()

        # Import notes
        imported = import_notes(archive, context={'project': self.project})
        assert len(imported) == 1
        assertKeysEqual(imported[0], self.p_note1_1, ['note_id', 'created', 'title', 'text', 'checked', 'icon_emoji', 'order'])
        assert imported[0].parent is None
        assert self.project.images.count() == 0
        assert {(i.name, i.file.read()) for i in self.project.images.all()} == set()
        assert {(f.name, f.file.read()) for f in self.project.files.all()} == files

    def test_export_import_notes_partial_mixed(self):
        archive = archive_to_file(export_notes(self.project, notes=[self.p_note1_1, self.p_note2]))
        files = {(f.name, f.file.read()) for f in [self.project.files.filter_name('file.txt').get()]}
        self.project.refresh_from_db()
        self.project.notes.all().delete()
        self.project.images.all().delete()
        self.project.files.all().delete()

        # Import notes
        imported = import_notes(archive, context={'project': self.project})
        assert len(imported) == 2
        assertKeysEqual(imported[0], self.p_note1_1, ['note_id', 'created', 'title', 'text', 'checked', 'icon_emoji', 'order'])
        assertKeysEqual(imported[1], self.p_note2, ['note_id', 'created', 'title', 'text', 'checked', 'icon_emoji', 'order'])
        assert imported[0].parent is None
        assert imported[1].parent is None
        assert imported[1].excalidraw_data == self.p_note2.excalidraw_data
        assert {(i.name, i.file.read()) for i in self.project.images.all()} == set()
        assert {(f.name, f.file.read()) for f in self.project.files.all()} == files

    def test_export_import_findings(self):
        commented = 'highlighted'
        prefix = '![](/images/name/image.png) [](/files/name/file.txt) '
        finding1 = self.project.findings.order_by('order').first()
        update(finding1, data=finding1.data | {
            'description': prefix + commented,
        })
        create_comment(
            finding=finding1,
            path='data.description',
            text_range=SelectionRange(anchor=len(prefix), head=len(prefix) + len(commented)),
            user=self.user,
            answers_kwargs=[],
        )
        findings = list(self.project.findings.order_by('order'))
        images = {(i.name, i.file.read()) for i in self.project.images.all() if self.project.is_file_referenced(i, findings=True, sections=False, notes=False)}
        files = {(f.name, f.file.read()) for f in self.project.files.all() if self.project.is_file_referenced(f, findings=True, sections=False, notes=False)}
        assert images == {(i.name, i.file.read()) for i in [self.project.images.filter_name('image.png').get()]}
        assert files == {(f.name, f.file.read()) for f in [self.project.files.filter_name('file.txt').get()]}

        archive = archive_to_file(export_findings(self.project))
        target = create_project(project_type=self.project_type, members=[self.user], findings_kwargs=[{}], images_kwargs=[], files_kwargs=[])
        existing_max_order = target.findings.aggregate(max_order=Max('order'))['max_order'] or 0
        existing_section_comments = sum(s.comments.count() for s in target.sections.all())

        imported = import_findings(archive, context={'project': target})
        assert len(imported) == len(findings)
        for idx, (i, f) in enumerate(zip(sorted(imported, key=lambda x: x.order), findings, strict=True), start=1):
            assertKeysEqual(i, f, ['finding_id', 'created', 'status', 'template_id', 'assignee_id'])
            assert i.data == f.data
            assert i.order == existing_max_order + idx
            self.assert_export_import_comments(f, i)
        assert {(i.name, i.file.read()) for i in target.images.all()} == images
        assert {(f.name, f.file.read()) for f in target.files.all()} == files
        assert sum(s.comments.count() for s in target.sections.all()) == existing_section_comments

        # Import again: ID and file name collision prevention
        archive.seek(0)
        imported2 = import_findings(archive, context={'project': target})
        assert len(imported2) == len(findings)
        for i, f in zip(sorted(imported2, key=lambda x: x.order), findings, strict=True):
            assertKeysEqual(i, f, ['status', 'template_id', 'assignee_id'])
            assert i.finding_id != f.finding_id
            assert i.order > existing_max_order + len(findings)
            assert i.data['description'] == self.update_references(
                f.data['description'], images.union(files), list(target.images.all()) + list(target.files.all()),
            )
            for i_c, o_c in zip(i.comments.order_by('created'), f.comments.order_by('created'), strict=True):
                assertKeysEqual(i_c, o_c, ['created', 'user', 'text', 'path', 'text_original'])
                assert i_c.path_absolute == f'findings.{i.finding_id}.{i_c.path}'
                assert str(f.finding_id) not in i_c.path_absolute
                if i_c.path == 'data.description' and i_c.text_range:
                    # File rename shifts offsets; selection must still cover the commented text
                    assert i_c.text_original == commented
                    assert i.data['description'][i_c.text_range.from_:i_c.text_range.to] == commented
                    assert i_c.text_range != o_c.text_range
                else:
                    assertKeysEqual(i_c, o_c, ['text_range'])
                for i_ca, o_ca in zip(i_c.answers.order_by('created'), o_c.answers.order_by('created'), strict=True):
                    assertKeysEqual(i_ca, o_ca, ['created', 'user', 'text'])
        assert target.images.count() == len(images) * 2
        assert target.files.count() == len(files) * 2

    def test_export_import_findings_partial(self):
        finding = self.project.findings.order_by('order').first()
        update(finding, data=finding.data | {
            'description': '![](/images/name/image.png)',
        })
        archive = archive_to_file(export_findings(self.project, findings=[finding]))
        images = {(i.name, i.file.read()) for i in [self.project.images.filter_name('image.png').get()]}

        target = create_project(project_type=self.project_type, findings_kwargs=[], images_kwargs=[], files_kwargs=[])
        imported = import_findings(archive, context={'project': target})
        assert len(imported) == 1
        assertKeysEqual(imported[0], finding, ['finding_id', 'created', 'status', 'template_id'])
        assert imported[0].data == finding.data
        assert {(i.name, i.file.read()) for i in target.images.all()} == images
        assert target.files.count() == 0
        self.assert_export_import_comments(finding, imported[0])

    def test_export_import_findings_incompatible_design(self):
        finding = create_finding(self.project, data={
            'title': 'Incompatible finding',
            'field_markdown': '# markdown',
            'field_enum': 'enum1',
            'field_string': 'keep me',
        })
        archive = archive_to_file(export_findings(self.project, findings=[finding]))

        # Target design: type change, removed enum choice, removed field
        finding_fields = copy.deepcopy(self.project_type.finding_fields)
        next(f for f in finding_fields if f['id'] == 'field_markdown').update({'type': 'number', 'default': 1})
        next(f for f in finding_fields if f['id'] == 'field_enum')['choices'] = [{'value': 'enum2', 'label': 'Enum Value 2'}]
        finding_fields = [f for f in finding_fields if f['id'] != 'field_string']
        target = create_project(
            project_type=create_project_type(finding_fields=finding_fields),
            findings_kwargs=[], images_kwargs=[], files_kwargs=[],
        )
        imported = import_findings(archive, context={'project': target})
        assert len(imported) == 1
        data = imported[0].data_all
        assert data.get('field_markdown') is None
        assert data.get('field_enum') is None
        assert data.get('field_string') == 'keep me'


@pytest.mark.django_db()
class TestLinkedProject:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.project_type = create_project_type(source=SourceEnum.IMPORTED_DEPENDENCY)
        self.project = create_project(project_type=self.project_type, source=SourceEnum.IMPORTED)
        update(self.project_type, linked_project=self.project)

    def test_prevent_delete_project_type_still_used(self):
        # Project_type still used by project
        with pytest.raises(RestrictedError):
            self.project_type.delete()

    def test_delete_project_type_unused(self):
        # Project_type not used anymore: can be deleted
        update(self.project, project_type=create_project_type())
        self.project_type.delete()

    def test_delete_linked_project(self):
        # On delete linked_project: project_type should also be deleted
        self.project.delete()
        assert not ProjectType.objects.filter(id=self.project_type.id).exists()

    def test_delete_linked_project_multiple_project_types(self):
        # On delete linked_project
        unused_pt = create_project_type(linked_project=self.project, source=SourceEnum.IMPORTED_DEPENDENCY)

        self.project.delete()
        assert not ProjectType.objects.filter(id=self.project_type.id).exists()
        assert not ProjectType.objects.filter(id=unused_pt.id).exists()

    def test_delete_linked_project_project_type_used_by_another_project(self):
        # Edge case (should never occur by regular use): project-specific project_type used by multiple projects
        second_p = create_project(project_type=self.project_type)

        with pytest.raises(RestrictedError):
            self.project.delete()

        # Change second_p.project_type (or delete project) to be able to delete self.project
        update(second_p, project_type=second_p.project_type.copy(linked_project=second_p))

        self.project.delete()
        assert not ProjectType.objects.filter(id=self.project_type.id).exists()
        assert PentestProject.objects.filter(id=second_p.id).exists()


@pytest.mark.django_db()
class TestCopyModel:
    def assert_project_type_copy_equal(self, pt, cp, exclude_fields=None):
        assert pt != cp
        assert cp.copy_of == pt
        assert not cp.is_locked
        assertKeysEqual(pt, cp, {
            'name', 'language', 'status', 'tags', 'linked_project',
            'report_template', 'report_styles', 'report_preview_data',
            'report_sections', 'finding_fields', 'finding_ordering', 'finding_grouping',
            'default_notes',
        } - set(exclude_fields or []))

        for pt_a, cp_a in zip(pt.assets.order_by('name'), cp.assets.order_by('name'), strict=True):
            assert pt_a != cp_a
            assertKeysEqual(pt_a, cp_a, ['name', 'name_hash'])
            assert pt_a.file.read() == cp_a.file.read()
            if pt_a.original:
                assert pt_a.original.name == cp_a.original.name
                assert pt_a.original != cp_a.original
            else:
                assert cp_a.original is None

    def assert_comments_copy_equal(self, p, cp):
        for p_c, cp_c in zip(p.comments.order_by('created'), cp.comments.order_by('created'), strict=True):
            assert p_c != cp_c
            assertKeysEqual(p_c, cp_c, ['user', 'text', 'path', 'text_range', 'text_original'])

            for p_ca, cp_ca in zip(p_c.answers.order_by('created'), cp_c.answers.order_by('created'), strict=True):
                assert p_ca != cp_ca
                assertKeysEqual(p_ca, cp_ca, ['user', 'text'])

    def test_copy_project(self):
        user = create_user()
        p = create_project(members=[user], comments=True, readonly=True, source=SourceEnum.IMPORTED, images_kwargs=[{'name': 'image.png'}])
        create_projectnotebookpage(project=p, parent=p.notes.first(), type=NoteType.EXCALIDRAW)
        create_finding(project=p, template=create_template())
        UploadedImage.objects.create(linked_object=p, name='edited.png', original=p.images.first(), file=p.images.first().file)

        cp = p.copy()

        assert p != cp
        assert cp.copy_of == p
        assert not cp.readonly
        assertKeysEqual(p, cp, [
            'name', 'source', 'language', 'tags', 'override_finding_ordering', 'imported_members', 'data_all',
        ])
        self.assert_project_type_copy_equal(p.project_type, cp.project_type, exclude_fields=['source', 'linked_project'])
        assert cp.project_type.source == SourceEnum.SNAPSHOT
        assert cp.project_type.linked_project == cp
        assert cp.project_type.usage_count == 1
        assert members_equal(p.members, cp.members)

        for p_i, cp_i in zip(p.images.order_by('name'), cp.images.order_by('name'), strict=True):
            assert p_i != cp_i
            assertKeysEqual(p_i, cp_i, ['name', 'name_hash'])
            assert p_i.file.read() == cp_i.file.read()
            if p_i.original:
                assert p_i.name == cp_i.name
                assert p_i.original != cp_i.original
                assert p_i.original.name == cp_i.original.name
            else:
                assert cp_i.original is None

        for p_f, cp_f in zip(p.files.order_by('name'), cp.files.order_by('name'), strict=True):
            assert p_f != cp_f
            assertKeysEqual(p_f, cp_f, ['name', 'name_hash'])
            assert p_f.file.read() == cp_f.file.read()
            if p_f.original:
                assert p_f.name == cp_f.name
                assert cp_f.original != p_f.original
            else:
                assert cp_f.original is None

        for p_s, cp_s in zip(p.sections.order_by('section_id'), cp.sections.order_by('section_id'), strict=True):
            assert p_s != cp_s
            assertKeysEqual(p_s, cp_s, ['section_id', 'assignee', 'status', 'data'])
            self.assert_comments_copy_equal(p_s, cp_s)

        for p_f, cp_f in zip(p.findings.order_by('finding_id'), cp.findings.order_by('finding_id'), strict=True):
            assert p_f != cp_f
            assertKeysEqual(p_f, cp_f, ['finding_id', 'assignee', 'status', 'order', 'data', 'template'])
            self.assert_comments_copy_equal(p_f, cp_f)

        for p_n, cp_n in zip(p.notes.order_by('note_id'), cp.notes.order_by('note_id'), strict=True):
            assert p_n != cp_n
            assertKeysEqual(p_n, cp_n, ['note_id', 'type', 'title', 'text', 'checked', 'icon_emoji', 'order', 'excalidraw_data'])
            if p_n.parent:
                assert p_n.parent.note_id == cp_n.parent.note_id
                assert p_n.parent != cp_n.parent
            else:
                assert cp_n.parent is None
            if p_n.type == NoteType.EXCALIDRAW:
                assert p_n.excalidraw_file.pk != cp_n.excalidraw_file.pk

        for p_x, cp_x in zip(
            ProjectNotebookExcalidrawFile.objects.filter(linked_object__project=p).order_by('linked_object__note_id'),
            ProjectNotebookExcalidrawFile.objects.filter(linked_object__project=cp).order_by('linked_object__note_id'),
            strict=True,
        ):
            assert p_x != cp_x
            assert p_x.linked_object != cp_x.linked_object
            assert p_x.linked_object.note_id == cp_x.linked_object.note_id
            assert p_x.file.read() == cp_x.file.read()

    def test_copy_project_type(self):
        user = create_user()
        project = create_project()
        pt = create_project_type(source=SourceEnum.IMPORTED, linked_project=project, assets_kwargs=[{'name': 'file1.png'}])
        UploadedAsset.objects.create(linked_object=pt, name='edited.png', original=pt.assets.first(), file=pt.assets.first().file)

        pt.lock(user)
        cp = pt.copy()

        self.assert_project_type_copy_equal(pt, cp)
        assert cp.usage_count == 0

    def test_copy_template(self):
        user = create_user()
        t = create_template(images_kwargs=[{'name': 'image.png'}])
        UploadedTemplateImage.objects.create(linked_object=t, name='edited.png', original=t.images.first(), file=t.images.first().file)
        t.lock(user)
        cp = t.copy()

        assert t != cp
        assert cp.copy_of == t
        assert cp.usage_count == 0
        assert not cp.is_locked
        assert t.main_translation != cp.main_translation
        assertKeysEqual(t, cp, ['tags'])

        for t_i, cp_i in zip(t.images.order_by('name'), cp.images.order_by('name'), strict=True):
            assert t_i != cp_i
            assertKeysEqual(t_i, cp_i, ['name', 'name_hash'])
            assert t_i.file.read() == cp_i.file.read()
            if t_i.original:
                assert t_i.name == cp_i.name
                assert t_i.original != cp_i.original
                assert t_i.original.name == cp_i.original.name
            else:
                assert cp_i.original is None

        for t_tr, cp_tr in zip(t.translations.order_by('language'), cp.translations.order_by('language'), strict=True):
            assert t_tr != cp_tr
            assertKeysEqual(t_tr, cp_tr, ['language', 'status', 'is_main', 'risk_score', 'risk_level', 'title', 'data_all'])

    def test_copy_notes(self):
        p = create_project(notes_kwargs=[])
        n1 = create_projectnotebookpage(project=p, parent=None, order=1)
        n1_1 = create_projectnotebookpage(project=p, parent=n1, order=1, type=NoteType.EXCALIDRAW, excalidraw_data={'elements': [{'id': 'element1'}]})
        n2 = create_projectnotebookpage(project=p, parent=None, order=2)
        n2_1 = create_projectnotebookpage(project=p, parent=n2, order=1)

        # Note copied
        cp_n1 = n1.copy()
        assertKeysEqual(cp_n1, n1, ['type', 'title', 'text', 'checked', 'icon_emoji', 'excalidraw_data'])
        assert cp_n1.id != n1.id
        assert cp_n1.note_id != n1.note_id
        assert cp_n1.order == n1.order + 1

        # Child-notes copied
        cp_n1_1 = p.notes.get(parent=cp_n1)
        assertKeysEqual(cp_n1_1, n1_1, ['type', 'title', 'text', 'checked', 'icon_emoji', 'excalidraw_data'])
        assert cp_n1_1.id != n1_1.id
        assert cp_n1_1.note_id != n1_1.note_id
        assert cp_n1_1.order == n1_1.order
        assert cp_n1_1.excalidraw_file.pk != n1_1.excalidraw_file.pk

        # Order updated
        n2.refresh_from_db()
        assert n2.order == cp_n1.order + 1
        n2_1.refresh_from_db()
        assert n2_1.order == 1


class TestNormalizeDefaultNotes:
    @pytest.fixture
    def validator(self):
        from sysreptor.pentests.fielddefinition.validators import DefaultNotesValidator
        return DefaultNotesValidator()

    def test_empty(self, validator):
        validator([])

    def test_fills_missing_parent_and_checked(self, validator):
        notes = [
            {'id': '11111111-1111-1111-1111-111111111111', 'order': 1, 'title': 'Top', 'text': ''},
            {
                'id': '22222222-2222-2222-2222-222222222222',
                'parent': '11111111-1111-1111-1111-111111111111',
                'order': 1,
                'title': 'Child',
                'text': '',
            },
        ]
        validator(notes)
        assert notes[0]['parent'] is None
        assert notes[0]['checked'] is None
        assert notes[1]['parent'] == '11111111-1111-1111-1111-111111111111'
        assert notes[1]['checked'] is None

    def test_preserves_explicit_values(self, validator):
        notes = [
            {
                'id': '11111111-1111-1111-1111-111111111111',
                'parent': None,
                'order': 1,
                'checked': False,
                'title': 'Checkbox',
                'text': '',
            },
        ]
        validator(notes)
        assert notes[0]['parent'] is None
        assert notes[0]['checked'] is False

@pytest.mark.django_db()
class TestDeleteUser:
    def test_delete_member(self):
        u = create_user()
        p = create_project(members=[u])
        p_updated = p.updated
        member_info = {
            'id': str(u.id),
            'roles': p.members.get(user=u).roles,
        } | copy_keys(u, ['username', 'email', 'name', 'first_name', 'last_name'])
        u.delete()
        p.refresh_from_db()
        assert p.members.count() == 0
        assert len(p.imported_members) == 1
        assertKeysEqual(p.imported_members[0], member_info, member_info.keys())
        assert p.updated == p_updated

    def test_delete_non_member(self):
        u = create_user()
        u.delete()

    def test_delete_user_archived_project_member(self):
        u = create_user(public_key=True)
        create_archived_project(create_project(members=[u], readonly=True))
        with pytest.raises(ProtectedError):
            u.delete()

    def test_delete_user_unused_public_key(self):
        u = create_user(public_key=True)
        create_project(members=[u])
        u.delete()


