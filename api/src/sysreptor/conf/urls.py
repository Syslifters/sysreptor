from channels.routing import URLRouter
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path, re_path
from django.utils.csp import CSP
from django.views.decorators.csp import csp_override
from django.views.generic.base import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerSplitView
from rest_framework.routers import DefaultRouter
from rest_framework_nested.routers import NestedSimpleRouter

from sysreptor.ai.views import ChatThreadViewSet
from sysreptor.api_utils.views import (
    ConfigurationViewSet,
    HealthcheckApiView,
    PluginApiView,
    PublicAPIRootView,
    PublicUtilsViewSet,
    UtilsViewSet,
)
from sysreptor.conf import plugins
from sysreptor.notifications.views import UserNotificationViewSet
from sysreptor.pentests.collab.fallback import ConsumerHttpFallbackView, ReadonlyConsumerHttpFallbackView
from sysreptor.pentests.consumers import (
    ProjectNoteExcalidrawConsumer,
    ProjectNotesConsumer,
    ProjectReportingConsumer,
    SharedNoteExcalidrawConsumer,
    SharedNotesPublicConsumer,
    UserNoteExcalidrawConsumer,
    UserNotesConsumer,
)
from sysreptor.pentests.views import (
    ArchivedProjectKeyPartViewSet,
    ArchivedProjectViewSet,
    CommentAnswerViewSet,
    CommentViewSet,
    FindingTemplateHistoryViewSet,
    FindingTemplateTranslationViewSet,
    FindingTemplateViewSet,
    PentestFindingViewSet,
    PentestProjectHistoryViewSet,
    PentestProjectViewSet,
    ProjectNotebookPageViewSet,
    ProjectNoteShareInfoViewSet,
    ProjectTypeHistoryViewSet,
    ProjectTypeViewSet,
    ReportSectionViewSet,
    SharedNotePublicViewSet,
    ShareInfoPublicViewSet,
    UploadedAssetViewSet,
    UploadedImageViewSet,
    UploadedProjectFileViewSet,
    UploadedTemplateImageViewSet,
    UploadedUserNotebookFileViewSet,
    UploadedUserNotebookImageViewSet,
    UserNotebookPageViewSet,
    UserNoteShareInfoViewSet,
    UserPublicKeyViewSet,
)
from sysreptor.users.views import (
    APITokenViewSet,
    AuthIdentityViewSet,
    AuthViewSet,
    MFAMethodViewSet,
    PentestUserViewSet,
)
from sysreptor.utils.static_files import get_static_html_response, static_html_file

router = DefaultRouter()
# Make trailing slash in URL optional to support loading images and assets by fielname
router.trailing_slash = '/?'
router.include_format_suffixes = False

router.register('pentestusers', PentestUserViewSet, basename='pentestuser')
router.register('projecttypes', ProjectTypeViewSet, basename='projecttype')
router.register('pentestprojects', PentestProjectViewSet, basename='pentestproject')
router.register('archivedprojects', ArchivedProjectViewSet, basename='archivedproject')
router.register('findingtemplates', FindingTemplateViewSet, basename='findingtemplate')
router.register('utils', UtilsViewSet, basename='utils')
router.register('utils/configuration', ConfigurationViewSet, basename='configuration')
router.register('utils/chat', ChatThreadViewSet, basename='chatthread')
router.register('auth', AuthViewSet, basename='auth')

user_router = NestedSimpleRouter(router, 'pentestusers', lookup='pentestuser')
user_router.register('mfa', MFAMethodViewSet, basename='mfamethod')
user_router.register('identities', AuthIdentityViewSet, basename='authidentity')
user_router.register('apitokens', APITokenViewSet, basename='apitoken')
user_router.register('notifications', UserNotificationViewSet, basename='notification')
user_router.register('publickeys', UserPublicKeyViewSet, basename='userpublickey')
user_router.register('notes/images', UploadedUserNotebookImageViewSet, basename='uploadedusernotebookimage')
user_router.register('notes/files', UploadedUserNotebookFileViewSet, basename='uploadedusernotebookfile')
user_router.register('notes', UserNotebookPageViewSet, basename='usernotebookpage')

usernotes_router = NestedSimpleRouter(user_router, 'notes', lookup='note')
usernotes_router.register('shareinfos', UserNoteShareInfoViewSet, basename='usernoteshareinfo')

project_router = NestedSimpleRouter(router, 'pentestprojects', lookup='project')
project_router.register('sections', ReportSectionViewSet, basename='section')
project_router.register('findings', PentestFindingViewSet, basename='finding')
project_router.register('notes', ProjectNotebookPageViewSet, basename='projectnotebookpage')
project_router.register('comments', CommentViewSet, basename='comment')
project_router.register('images', UploadedImageViewSet, basename='uploadedimage')
project_router.register('files', UploadedProjectFileViewSet, basename='uploadedprojectfile')
project_router.register('history', PentestProjectHistoryViewSet, basename='pentestprojecthistory')

comment_router = NestedSimpleRouter(project_router, 'comments', lookup='comment')
comment_router.register('answers', CommentAnswerViewSet, basename='commentanswer')

projectnotes_router = NestedSimpleRouter(project_router, 'notes', lookup='note')
projectnotes_router.register('shareinfos', ProjectNoteShareInfoViewSet, basename='projectnoteshareinfo')

projecttype_router = NestedSimpleRouter(router, 'projecttypes', lookup='projecttype')
projecttype_router.register('assets', UploadedAssetViewSet, basename='uploadedasset')
projecttype_router.register('history', ProjectTypeHistoryViewSet, basename='projecttypehistory')

archivedproject_router = NestedSimpleRouter(router, 'archivedprojects', lookup='archivedproject')
archivedproject_router.register('keyparts', ArchivedProjectKeyPartViewSet, basename='archivedprojectkeypart')

template_router = NestedSimpleRouter(router, 'findingtemplates', lookup='template')
template_router.register('translations', FindingTemplateTranslationViewSet, basename='findingtemplatetranslation')
template_router.register('images', UploadedTemplateImageViewSet, basename='uploadedtemplateimage')
template_router.register('history', FindingTemplateHistoryViewSet, basename='findingtemplatehistory')


public_router = DefaultRouter()
public_router.APIRootView = PublicAPIRootView
public_router.trailing_slash = router.trailing_slash
public_router.include_format_suffixes = router.include_format_suffixes

public_router.register('utils', PublicUtilsViewSet, basename='publicutils')
public_router.register('shareinfos', ShareInfoPublicViewSet, basename='publicshareinfo')

shareinfo_router = NestedSimpleRouter(public_router, 'shareinfos', lookup='shareinfo')
shareinfo_router.register('notes', SharedNotePublicViewSet, basename='sharednote')


def index(request, *args, **kwargs):
    return get_static_html_response(request, settings.BASE_DIR / 'frontend' / 'index.html')


@csp_override({
    'default-src': [CSP.NONE],
    'base-uri': [CSP.NONE],
    'form-action': [CSP.NONE],
    'frame-ancestors': [CSP.SELF],
    'script-src': [CSP.SELF, CSP.NONCE, CSP.WASM_UNSAFE_EVAL],
    'worker-src': [CSP.SELF, 'blob:'],
    'style-src': [CSP.SELF],
    'img-src': [CSP.SELF, 'blob:', 'data:'],
    'font-src': [CSP.SELF, 'data:'],
    'connect-src': ['blob:', 'data:'],
})
def pdfviewer_html_file(request):
    return static_html_file(request, 'pdfviewer/dist/viewer.html')


@csp_override({
    'default-src': [CSP.NONE],
    'base-uri': [CSP.NONE],
    'form-action': [CSP.NONE],
    'frame-src': [CSP.NONE],
    'frame-ancestors': [CSP.SELF],
    'script-src': [CSP.SELF, CSP.NONCE],
    'style-src': [CSP.SELF, CSP.UNSAFE_INLINE],
    'img-src': [CSP.SELF, 'data:', 'blob:'],
    'connect-src': [CSP.SELF, 'https://libraries.excalidraw.com/'],
    'worker-src': [CSP.SELF],
    'font-src': [CSP.SELF],
})
def excalidraw_html_file(request):
    return static_html_file(request, 'excalidraw/dist/index.html')


urlpatterns = [
    path('admin/login/', RedirectView.as_view(url='/users/self/admin/enable/', query_string=True)),
    path('admin/', admin.site.urls),
    re_path(r'^api/?$', RedirectView.as_view(url='/api/v1/')),
    path('api/v1/', include([
        path('', include(
            router.urls +
            user_router.urls +
            usernotes_router.urls +
            project_router.urls +
            comment_router.urls +
            projectnotes_router.urls +
            projecttype_router.urls +
            archivedproject_router.urls +
            template_router.urls,
        )),

        path('utils/healthcheck/', HealthcheckApiView.as_view(), name='utils-healthcheck'),
    ])),

    path('api/public/', include([
        path('', include(
            public_router.urls +
            shareinfo_router.urls,
        )),

        path('utils/healthcheck/', HealthcheckApiView.as_view(), name='publicutils-healthcheck'),

        # OpenAPI schema
        path('utils/openapi/', SpectacularAPIView.as_view(), name='publicutils-openapi-schema'),
        path('utils/swagger-ui/', SpectacularSwaggerSplitView.as_view(url_name='publicutils-openapi-schema'), name='publicutils-swagger-ui'),
    ])),

    # Plugins
    path('api/plugins/', include([
        path('', PluginApiView.as_view()),

         path('', include([
            *[path(f'{p.plugin_id}/api/', include((p.urlpatterns, p.label))) for p in plugins.enabled_plugins],
        ])),
    ])),

    # Websocket HTTP fallback
    path('api/ws/pentestprojects/<uuid:project_pk>/reporting/fallback/', ConsumerHttpFallbackView.as_view(consumer_class=ProjectReportingConsumer), name='projectreporting-fallback'),
    path('api/ws/pentestprojects/<uuid:project_pk>/notes/fallback/', ConsumerHttpFallbackView.as_view(consumer_class=ProjectNotesConsumer), name='projectnotebookpage-fallback'),
    path('api/ws/pentestusers/<str:pentestuser_pk>/notes/fallback/', ConsumerHttpFallbackView.as_view(consumer_class=UserNotesConsumer), name='usernotebookpage-fallback'),
    path('api/public/ws/shareinfos/<uuid:shareinfo_pk>/notes/fallback/', ReadonlyConsumerHttpFallbackView.as_view(consumer_class=SharedNotesPublicConsumer), name='sharednote-fallback'),

    # Static files
    path('robots.txt', lambda *args, **kwargs: HttpResponse("User-Agent: *\nDisallow: /\n", content_type="text/plain")),
    path('favicon.ico', RedirectView.as_view(url='/static/favicon.ico', permanent=True)),
    # HTML files passed on by StaticFilesMiddleware (other static files are served directly by the middleware)
    path('static/pdfviewer/dist/viewer.html', pdfviewer_html_file),
    path('static/excalidraw/dist/index.html', excalidraw_html_file),
    path('static/<path:path>', static_html_file, name='static-html'),

    # Fallback URL for SPA
    re_path(r'^(?!(api|admin|static)).*/?$', index),
]


websocket_urlpatterns = [
    path('api/ws/pentestprojects/<uuid:project_pk>/reporting/', ProjectReportingConsumer.as_asgi(), name='projectreporting-ws'),
    path('api/ws/pentestprojects/<uuid:project_pk>/notes/', ProjectNotesConsumer.as_asgi(), name='projectnotebookpage-ws'),
    path('api/ws/pentestprojects/<uuid:project_pk>/notes/<uuid:note_id>/excalidraw/', ProjectNoteExcalidrawConsumer.as_asgi(), name='projectnoteexcalidraw-ws'),
    path('api/ws/pentestusers/<str:pentestuser_pk>/notes/', UserNotesConsumer.as_asgi(), name='usernotebookpage-ws'),
    path('api/ws/pentestusers/<str:pentestuser_pk>/notes/<uuid:note_id>/excalidraw/', UserNoteExcalidrawConsumer.as_asgi(), name='usernoteexcalidraw-ws'),
    path('api/public/ws/shareinfos/<uuid:shareinfo_pk>/notes/', SharedNotesPublicConsumer.as_asgi(), name='sharednote-ws'),
    path('api/public/ws/shareinfos/<uuid:shareinfo_pk>/notes/<uuid:note_id>/excalidraw/', SharedNoteExcalidrawConsumer.as_asgi(), name='sharednoteexcalidraw-ws'),

    # Plugins
    *[path(f'api/plugins/{p.plugin_id}/ws/', URLRouter(p.websocket_urlpatterns)) for p in plugins.enabled_plugins],
]


if settings.DEBUG:
    urlpatterns = [
        path('__debug__/', include('debug_toolbar.urls')),
    ] + urlpatterns + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

