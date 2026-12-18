import re
from datetime import datetime, timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone

from sysreptor.notifications import querysets
from sysreptor.pentests.rendering.error_messages import format_path
from sysreptor.users.models import PentestUser
from sysreptor.utils.crypto.fields import EncryptedField
from sysreptor.utils.models import BaseModel
from sysreptor.utils.utils import copy_keys, datetime_from_date


class NotificationSpecBase(BaseModel):
    """
    Base class for notification specifications.
    """

    title = models.CharField(max_length=255, help_text="Title of the notification displayed to users.")
    text = models.TextField(help_text="Main notification message body displayed to users.")
    link_url = models.TextField(null=True, blank=True, help_text="Optional URL where users can find more information or take action.")

    active_until = models.DateField(null=True, blank=True, db_index=True, help_text="Date until which the notification remains active. Notifications are automatically hidden after this date.")
    visible_for_days = models.IntegerField(null=True, blank=True, help_text="Number of days the notification remains visible after it is created for a user. When set, new users automatically receive this notification with the visibility period starting from their creation date.")
    user_conditions = models.JSONField(default=dict, blank=True, help_text='User attribute conditions that determine who receives this notification. Supports filtering by permissions. Example: {"is_superuser": true} to target only superusers, or {"is_designer": false} for non-designers. Leave empty to target all users.')

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return self.title

    @property
    def visible_until(self) -> datetime|None:
        out = None
        if self.visible_for_days:
            out = timezone.now() + timedelta(days=max(0, min(self.visible_for_days, 10_000)))
        if self.active_until:
            active_until_datetime = datetime_from_date(self.active_until)
            if not out or active_until_datetime < out:
                out = active_until_datetime
        return out



class RemoteNotificationSpec(NotificationSpecBase):
    """
    Specification for a remote notification that gets assigned to users.
    """
    objects = querysets.RemoteNotificationSpecManager()


class CustomNotificationSpec(NotificationSpecBase):
    """
    Specification for a custom, manual per-instance notification that gets assigned to users.
    """
    objects = querysets.CustomNotificationSpecManager()


class NotificationType(models.TextChoices):
    REMOTE = 'remote'
    CUSTOM = 'custom'

    MEMBER = 'member'
    FINISHED = 'finished'
    ARCHIVED = 'archived'
    DELETED = 'deleted'
    COMMENTED = 'commented'
    ASSIGNED = 'assigned'
    BACKUP_MISSING = 'backup_missing'
    PLUGIN = 'plugin'


class UserNotification(BaseModel):
    """
    Notification assigned to a specific user. Can marked as resolved.
    """

    MENTION_USERNAME_PATTERN = re.compile(r'(^|(?<=\s))@(?P<username>[\w\-.@]*\w)((?=[\s.:,;!?])|$)')

    user = models.ForeignKey(to=PentestUser, on_delete=models.CASCADE, related_name='notifications')
    type = models.CharField(max_length=50, choices=NotificationType.choices, db_index=True)
    read = models.BooleanField(default=False, db_index=True)
    visible_until = models.DateTimeField(null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(to=PentestUser, on_delete=models.SET_NULL, null=True, blank=True)
    additional_content = EncryptedField(models.JSONField(encoder=DjangoJSONEncoder, default=dict, blank=True))

    # Links to related objects
    remotenotificationspec = models.ForeignKey(to=RemoteNotificationSpec, on_delete=models.CASCADE, null=True, blank=True)
    customnotificationspec = models.ForeignKey(to=CustomNotificationSpec, on_delete=models.CASCADE, null=True, blank=True)
    project = models.ForeignKey(to='pentests.PentestProject', on_delete=models.CASCADE, null=True, blank=True)
    finding = models.ForeignKey(to='pentests.PentestFinding', on_delete=models.CASCADE, null=True, blank=True)
    section = models.ForeignKey(to='pentests.ReportSection', on_delete=models.CASCADE, null=True, blank=True)
    note = models.ForeignKey(to='pentests.ProjectNotebookPage', on_delete=models.CASCADE, null=True, blank=True)
    comment = models.ForeignKey(to='pentests.Comment', on_delete=models.CASCADE, null=True, blank=True)
    backuplog = models.ForeignKey(to='api_utils.BackupLog', on_delete=models.CASCADE, null=True, blank=True)

    objects = querysets.UserNotificationManager()

    @property
    def content(self) -> dict:
        additional_content = self.additional_content if isinstance(self.additional_content, dict) else {}
        content = additional_content.copy()

        # Format username
        created_by_name = 'Someone'
        if self.created_by:
            created_by_name = '@' + self.created_by.username
            if self.created_by.name:
                created_by_name += f' ({self.created_by.name})'

        # Add ID of referenced project
        if self.project_id:
            content['project_id'] = self.project_id

        if self.type == NotificationType.REMOTE and self.remotenotificationspec:
            content = copy_keys(self.remotenotificationspec, ['title', 'text', 'link_url'])
        elif self.type == NotificationType.CUSTOM and self.customnotificationspec:
            content = copy_keys(self.customnotificationspec, ['title', 'text', 'link_url'])
        elif self.type == NotificationType.MEMBER and self.project:
            content |= {
                'title': 'Added as member',
                'text': f'{created_by_name} added you as member to project "{self.additional_content.get("project_name")}"',
                'link_url': f'/projects/{self.project.id}/',
            }
        elif self.type == NotificationType.ASSIGNED:
            if self.finding:
                finding_title = self.additional_content.get("finding_title") or ''
                content |= {
                    'title': f'Assigned finding {finding_title}',
                    'text': f'{created_by_name} assigned you finding "{finding_title}"',
                    'link_url': f'/projects/{self.finding.project_id}/reporting/findings/{self.finding.finding_id}/',
                }
            elif self.section:
                section_title = self.additional_content.get("section_title") or ''
                content |= {
                    'title': f'Assigned section {section_title}',
                    'text': f'{created_by_name} assigned you section "{section_title}"',
                    'link_url': f'/projects/{self.section.project_id}/reporting/sections/{self.section.section_id}/',
                }
            elif self.note:
                note_title = self.additional_content.get("note_title") or ''
                content |= {
                    'title': f'Assigned note {note_title}',
                    'text': f'{created_by_name} assigned you note "{note_title}"',
                    'link_url': f'/projects/{self.note.project_id}/notes/{self.note.note_id}/',
                }
        elif self.type == NotificationType.COMMENTED and self.comment:
            comment_path = format_path(self.comment.path.removeprefix('data.'))
            if self.comment.text_range:
                comment_path += f':offset={self.comment.text_range.from_}'

            if self.comment.finding:
                finding_title = self.additional_content.get("finding_title") or ''
                content |= {
                    'title': f'New comment in finding {finding_title}',
                    'text': f'{created_by_name} commented on finding "{finding_title}"',
                    'link_url': f'/projects/{self.comment.finding.project_id}/reporting/findings/{self.comment.finding.finding_id}/#{comment_path}',
                }
            elif self.comment.section:
                section_title = self.additional_content.get("section_title") or ''
                content |= {
                    'title': f'New comment in section {section_title}',
                    'text': f'{created_by_name} commented on section "{self.additional_content.get("section_title")}"',
                    'link_url': f'/projects/{self.comment.section.project_id}/reporting/sections/{self.comment.section.section_id}/#{comment_path}',
                }
        elif self.type == NotificationType.FINISHED and self.project:
            content |= {
                'title': 'Project finished',
                'text': f'{created_by_name} finished project "{self.additional_content.get("project_name")}"',
                'link_url': f'/projects/{self.project.id}/',
                'project_id': self.project.id,
            }
        elif self.type == NotificationType.ARCHIVED:
            content |= {
                'title': 'Project archived. Delete all remaining evidence files',
                'text': f'{created_by_name} has archived the project "{self.additional_content.get("project_name")}". Ensure you delete all evidence files related to this project.',
            }
        elif self.type == NotificationType.DELETED:
            content |= {
                'title': 'Project deleted. Delete all remaining evidence files',
                'text': f'{created_by_name} deleted project "{self.additional_content.get("project_name")}". Ensure you delete all evidence files related to this project.',
            }
        elif self.type == NotificationType.BACKUP_MISSING:
            content |= {
                'title': 'Backup missing',
                'text': 'No backup was created in the last 30 days.',
                'link_url': 'https://docs.sysreptor.com/setup/backups/',
            }
        elif self.type == NotificationType.PLUGIN:
            # Notifications created by plugins: only return known keys of additional_content
            title, text, link_url = (additional_content.get(k) for k in ['title', 'text', 'link_url'])
            if not isinstance(link_url, str) or not re.match(r'^(https?://|/(?![/\\]))', link_url):
                # Only allow paths of the web UI and external http(s) URLs
                link_url = None
            content = {
                'title': title if isinstance(title, str) else '',
                'text': text if isinstance(text, str) else '',
                'link_url': link_url,
            }
            if self.project_id:
                content |= {'project_id': self.project_id, 'project_name': additional_content.get('project_name')}

        return content

