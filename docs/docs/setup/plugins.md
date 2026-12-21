# Plugins

SysReptor provides a plugin system to extend the functionality of the application without modifying the SysReptor core code.
Plugins can hook into the SysReptor core and provide additional features both in the API and the web UI.

The plugins `cyberchef`, `renderfindings`, and `scanimport` are enabled by default. All other plugins are disabled until you enable them.
Enable or disable plugins in the application settings web interface (https://sysreptor.example.com/settings/) by ticking plugin enabled checkboxes.

You can also enable plugins by setting [`ENABLED_PLUGINS`](/setup/configuration#plugins) in `app.env` (e.g. `ENABLED_PLUGINS=cyberchef,checkthehash`) and restarting your container (`docker compose up -d` from the `deploy` directory). If `ENABLED_PLUGINS` is set in `app.env`, it takes precedence and the Settings UI will be read-only for plugin enable/disable.


## Official Plugins

<BadgeSelfHosted /> <BadgeCloud />

Official plugins are maintained by the SysReptor team and are shipped inside official docker images.

| Plugin | Description |     |
| ------ | ----------- | --- |
| [cyberchef](https://github.com/Syslifters/sysreptor/tree/main/plugins/cyberchef) | CyberChef integration | |
| [graphqlvoyager](https://github.com/Syslifters/sysreptor/tree/main/plugins/graphqlvoyager) | GraphQL Voyager integration | |
| [checkthehash](https://github.com/Syslifters/sysreptor/tree/main/plugins/checkthehash) | Hash identifier | |
| [customizetheme](https://github.com/Syslifters/sysreptor/tree/main/plugins/customizetheme) | Customize UI themes per instance | |
| [demoplugin](https://github.com/Syslifters/sysreptor/tree/main/plugins/demoplugin) | A demo plugin that demonstrates the plugin system | |
| [markdownexport](https://github.com/Syslifters/sysreptor/tree/main/plugins/markdownexport) | Export reports as Markdown documents in ZIP format | |
| [projectnumber](https://github.com/Syslifters/sysreptor/tree/main/plugins/projectnumber) | Automatically adds an incremental project number to new projects | |
| [webhooks](https://github.com/Syslifters/sysreptor/tree/main/plugins/webhooks) | Send webhooks on certain events | <BadgePro /> |
| [renderfindings](https://github.com/Syslifters/sysreptor/tree/main/plugins/renderfindings) | Render selected findings to pdf | <BadgePro /> |
| [rendersections](https://github.com/Syslifters/sysreptor/tree/main/plugins/rendersections) | Render single sections to PDF | <BadgePro /> |
| [scanimport](https://github.com/Syslifters/sysreptor/tree/main/plugins/scanimport) | Import scan results from various tools | <BadgePro /> |
| [jira](https://github.com/Syslifters/sysreptor/tree/main/plugins/jira) | Export findings to Jira issues | <BadgePro /> |





## Developing Custom Plugins
<BadgeSelfHosted />

It is possible to develop and load custom plugins to extend the functionality of SysReptor.
Custom plugins are only supported in self-hosted installations, but not in the cloud version.

### Getting Started
We recommend to develop and manage custom plugins in a separate Git repository, not in the SysReptor repository.
You can use our [example plugin repository](https://github.com/Syslifters/sysreptor-plugin-example) as a starting point.

First, you need to set up a new repository (either on GitHub or your internal version control system) with a directory structure similar to:

```
plugin-repository
├── .gitignore
├── .dockerignogre
├── Dockerfile
├── sysreptor.docker-compose.override.yml
├── custom_plugins/
│   ├── myplugin1/
│   │   ├── __init__.py
│   │   ├── apps.py
│   │   ├── models.py
│   │   ├── urls.py
│   │   ├── views.py
│   │   ├── serializers.py
│   │   ├── signals.py
│   │   ├── ...other .py files
│   │   ├── tests/
│   │   │   ├── __init__.py
│   │   │   ├── test_myplugin1.py
│   │   ├── migrations/
│   │   │   ├── __init__.py
│   │   │   └── ...auto-generated migrations
│   │   └── static/
│   │       ├── plugin.js
│   │       └── ...other HTML, CSS, JS assets
│   ├── myplugin2/
│   │   └── ...
│   └── ...additional plugins
└── ...additional top-level files
```

We recommend to create a parent directory that contains all your custom plugins (e.g. `custom_plugins`).
Plugin directories should contain a valid SysReptor plugin structure that can be loaded by the SysReptor core.
Use [demoplugin](https://github.com/Syslifters/sysreptor/tree/main/plugins/demoplugin) as a starting point.


::: info Use a unique `plugin_id` and module name.
When copying an existing plugin, make sure to change the module (plugin directory) name 
and to change the `plugin_id` in `apps.py`.
:::

### Plugin Loading
Custom plugins need to be made available to the SysReptor docker container.
This can be achieved by extending the SysReptor docker image and adding your custom plugins to the image.

```dockerfile title="Dockerfile example"
ARG SYSREPTOR_VERSION="latest"

# Optional build stage for frontend assets
FROM node:26-alpine3.24 AS plugin-builder
# Build frontend assets
COPY custom_plugins /custom_plugins
RUN cd /custom_plugins/myplugin1/frontend && npm install && npm run generate

# Extend the Sysreptor image with custom plugins
FROM syslifters/sysreptor:${SYSREPTOR_VERSION}
# Optional: install additional dependencies
# RUN pip install ...
ENV PLUGIN_DIRS=${PLUGIN_DIRS},/custom_plugins
COPY --from=plugin-builder /custom_plugins /custom_plugins
```

Use following code snippets to plug your extended docker image to the SysReptor docker-compose file:


::: info
Directly modifying `sysreptor/deploy/sysreptor/docker-compose.yml` is not recommended, because changes might get overwritten during [updates](/setup/updates).
The presented way is compatible with the `update.sh` script.
:::

First, modify `sysreptor/deploy/docker-compose.yml` to add an include docker compose include file.

```yaml title="sysreptor/deploy/docker-compose.yml"
name: sysreptor

include:
  - path:
      - sysreptor/docker-compose.yml
      # Path to sysreptor.docker-compose.override.yml in your plugin repository
      # Note: Path is relative to sysreptor/deploy/docker-compose.yml (or an absolute path)
      - ../../plugin-repository/sysreptor.docker-compose.override.yml
```

The content of `../../plugin-repository/sysreptor.docker-compose.override.yml` is merged with the original `sysreptor/docker-compose.yml` (from SysReptor core)
and allows extending or overriding docker compose configurations.
See https://docs.docker.com/reference/compose-file/include/ for more information about docker compose includes.


Then, override the `image` and `build` options in `sysreptor.docker-compose.override.yml` to use your extended SysReptor docker image with custom plugins included.
Note that paths in this file are relative to the `sysreptor/deploy` directory (from SysReptor core docker compose file).

```yaml title="sysreptor.docker-compose.override.yml example"
services:
  app:
    # Override the docker image
    image: !reset null
    build: 
      # Note: Path is relative to sysreptor/deploy/docker-compose.yml (or an absolute path)
      context: ../../plugin-repository
      args:
        SYSREPTOR_VERSION: ${SYSREPTOR_VERSION:-latest}
```



### Server-side Plugin
SysReptor plugins are Django apps can hook into the SysReptor core and provide additional functionality.
See the [Django documentation](https://docs.djangoproject.com/en/stable/ref/applications/) and [Django app tutorial](https://docs.djangoproject.com/en/stable/intro/tutorial01/) for more information about Django apps.

Each plugin needs at least an `__init__.py` and `apps.py` file with a minimal plugin configuration.
Use the [demoplugin](https://github.com/Syslifters/sysreptor/tree/main/plugins/demoplugin) as a starting point.

<<< @/../../plugins/demoplugin/apps.py


Besides `apps.py`, you can add arbitrary Python files to the plugin directory to structure your plugin code.
We recommend to stick to the Django app structure:

* `models.py` for database model classes
* `migrations/` directory for database migrations
* `admin.py` for Django admin configuration for your models
* `urls.py` for URL routing: URLs in variable `urlpatterns` are registered at `/api/plugins/<plugin_id>/api/...`
* `views.py` for API views e.g. [Django REST framework](https://www.django-rest-framework.org/) viewsets
* `serializers.py` for Django REST framework serializers
* `signals.py` for signal handlers listening to Django or SysReptor signals
* `static/` directory for static assets (e.g. JS, CSS, images): served at `/static/plugins/<plugin_id>/...`
  * `plugin.js` is the entrypoint for frontend plugins
* `tests/` directory for unit tests (highly recommended)


#### Python Imports and Dependencies
You are able to import and reuse modules from SysReptor core as well as other third-party libraries that are installed in the server's python environment (e.g. django).
Please note that the SysReptor core and third-party libraries are subject to change and updates, so be aware of potential breaking changes when importing internal modules.
In order to detect breaking changes early, we recommend writing [unit tests](#testing) for your plugin code.

When importing modules from your own plugin, prefer relative imports over absolute imports.

```python title="imports example"
# Prefer relative imports
from .models import DemoPluginModel
# over absolute imports
from sysreptor_plugins.demoplugin.models import DemoPluginModel
```

Plugins are able to reuse existing third-party libraries that are installed in the server's python environment.
If you need to install additional dependencies, you need to extend the `Dockerfile` and install the dependencies via `pip`.



#### Database models
If your plugin needs to store data in the database, you can define Django models in `models.py`.
You also need to create database migrations for your models to create/update the database schema.
SysReptor automatically applies plugin migrations on startup if the plugin is enabled
and also includes plugin models in [backups and restores](/setup/backups).

Here are the basic steps to create a Django models:

* Define your django model classes in `models.py`
* Create a `migrations/` directory and `migrations/__init__.py` file
* Ensure your plugin is loaded and enabled
* Run `docker compose run --rm app python3 manage.py makemigrations` to create the initial migration files
* Run `docker compose run --rm api python3 manage.py migrate` to apply the migrations

See the Django documentation for more information:
* https://docs.djangoproject.com/en/stable/topics/db/models/
* https://docs.djangoproject.com/en/stable/topics/migrations/


#### API Endpoints
You can define API endpoints in your plugin by defining API views in `views.py` and registering them in URL patterns to `urls.py`.

<<< @/../../plugins/demoplugin/urls.py

API views can be implemented as Django views or [Django REST framework](https://www.django-rest-framework.org/) viewsets.

<<< @/../../plugins/demoplugin/views.py

Django REST framework uses serializers to serialize and deserialize data between Python objects and JSON.
Define your serializers in `serializers.py`.

<<< @/../../plugins/demoplugin/serializers.py


#### Permissions
<BadgePro />

Plugins can register their own user permissions with `Permission.register()` in the plugin's `ready()` method.
Use a unique prefix so the permission is not granted by wildcards of other permissions. The recommended convention is `plugin.<plugin_name>.<permission_name>`.

```python title="apps.py example"
from sysreptor.plugins import Permission, PluginConfig

class DemoPluginConfig(PluginConfig):
    def ready(self) -> None:
        Permission.register('plugin.demoplugin.delete')
```

Permissions that use the recommended `plugin.<plugin_name>.` prefix are not included in any [predefined role](/users/user-permissions#predefined-roles).
Assign them to users via [custom roles](/users/user-permissions#custom-roles), either explicitly or via wildcards (e.g. `plugin.demoplugin.*`, `plugin.*`).
Wildcards of predefined roles also match plugin permissions with the same prefix: a permission named `project.jira` is granted to every regular user via `project.*`.
Superusers with enabled admin permissions have all registered permissions.

```json title="Example: Role for a plugin permission"
CUSTOM_USER_ROLES='[
  {
    "id": "demoplugin_admin",
    "name": "Demo Plugin Admin",
    "permissions": ["plugin.demoplugin.delete"]
  }
]'
```

Plugins have to enforce their permissions in API views via `request.user.has_permission()`.
In frontend pages of plugins, load the current user via `await useAuth().fetchUser()` and check permissions via `useAuth().hasPermission()`.
Menu entries can be [hidden](#menu-entries) for users without a permission.

Plugin permissions can be selected for restricted API tokens.
API views of plugins reject restricted API tokens by default. Set `allow_restricted_api_token = True` on views that enforce permissions for every action.

::: info Permissions are only available if the plugin is enabled.
Roles referencing permissions of disabled or uninstalled plugins stay valid, but the permissions are ignored.
:::


#### Public API Endpoints
API views based on Django REST framework require authentication by default.
Plain Django views and websocket consumers do not require authentication, unless you enforce it yourself.

Plugins can provide public API endpoints that are accessible without authentication, e.g. for [public pages](#public-pages).
Set `authentication_classes = []` and define the `permission_classes` of the view explicitly.

```python title="views.py example"
from sysreptor.utils.api import EnforceCsrfViewMixin

class DemoPluginPublicThrottle(throttling.AnonRateThrottle):
    scope = 'demoplugin_public'
    rate = '60/m'

class DemoPluginPublicEchoView(EnforceCsrfViewMixin, views.APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [DemoPluginPublicThrottle]
    parser_classes = [parsers.JSONParser]
```

::: warning Public API endpoints are accessible by everyone who can reach your SysReptor installation.
* Never return or modify data that requires authorization. If visitors should access specific data, protect it with a secret that cannot be guessed (e.g. a random token in the URL) and consider adding an expiry date
* Add `EnforceCsrfViewMixin` as first base class to reject cross-site requests that change state
* Only accept JSON via `parser_classes`, validate all inputs and limit their size
* Limit the request rate via `throttle_classes` with a rate defined by your plugin. `throttle_scope` only supports scopes defined by SysReptor core
* Treat data submitted by visitors as untrusted, also when displaying it to logged-in users later
:::


#### Signals
Plugins can listen to [Django signals](https://docs.djangoproject.com/en/stable/topics/signals/) to react to certain events in the SysReptor core.
SysReptor provides additional signals that are not part of Django in the `sysreptor.signals` module.

Signal handlers should be defined in your plugin's `signals.py` file.
In order to load the signal handlers, you need to register them in the `ready()` method of your plugin's `apps.py`.

```python title="apps.py example"
class DemoPluginConfig(PluginConfig):
    def ready(self):
        from . import signals  # noqa
```

<<< @/../../plugins/demoplugin/signals.py


#### Notifications
Plugins can create [in-app notifications](/users/notifications) for users.
Create notifications of type `NotificationType.PLUGIN` and pass `title`, `text` and an optional `link_url` in `additional_content`.
`title` and `text` are displayed as plain text. `link_url` can be a path of the SysReptor web UI (e.g. a page of your plugin) or an external `http(s)` URL. Links are opened in a new tab.
Other keys of `additional_content` are not returned to users. Optionally pass `project` to group the notification by project.

```python title="views.py example"
from sysreptor.plugins.models import NotificationType, UserNotification

UserNotification.objects.create_for_users(
    users=[user],
    type=NotificationType.PLUGIN,
    additional_content={
        'title': 'Demo Plugin reminder',
        'text': 'Do not forget to take a look at this',
        'link_url': f'/plugins/{DemoPluginConfig.plugin_id}/demopluginmodels/',
    },
)
```

`create_for_users()` does not create notifications while projects are imported or copied.
Plugins are responsible for selecting the notified users: only notify users that are allowed to access the referenced data
and do not include confidential information in `title` and `text` that the notified users are not allowed to see.
Take care when using data provided by third parties (e.g. customers) in notifications, especially in `link_url`.


#### Testing
We highly recommend writing unit tests for your plugins.
Unit tests ensure that

* your plugins work as expected and help in detecting breaking changes early
* detect when updates of SysReptor core break your plugins
* detect when your plugins break SysReptor core (especially when using signal handlers)

Unit tests should be placed in the `tests/` directory of your plugin.
[`pytest`](https://docs.pytest.org/en/stable/) and [`pytest-django`](https://pytest-django.readthedocs.io/en/latest/) are available in the SysReptor container and can be used to run your tests.

<<< @/../../plugins/demoplugin/tests/test_api.py

Run unit tests:

```shell
# Test a single plugin
docker compose run --rm -e ENABLED_PLUGINS=demoplugin app pytest --pyargs sysreptor_plugins.demoplugin
# Test all plugins
docker compose run --rm app pytest --pyargs sysreptor_plugins
# Run all tests (core + all plugins)
docker compose run --rm app pytest -n auto
```


### Frontend Plugin
Frontend plugins hook into the SysReptor web UI (single page application) and can register new menu entries and pages.


#### Frontend Plugin Entrypoint
Frontend plugins are loaded from the `/static/` directory and need to provide pre-built assets.
The entrypoint for frontend plugins is `plugin.js` in the `static/` directory.
`plugin.js` should perform setup actions for the frontend plugin, e.g. registering new menu entries and pages.

<<< @/../../plugins/demoplugin/frontend/public/plugin.js

Plugins can register new pages in the SysReptor web UI via `options.pluginHelpers.addRoute()`.
Pages are loaded in `iframes` to provide the most flexibility for loaded content.
HTML files loaded as `iframes` as well as any other assets (e.g. JS, CSS, images) should be placed in the `static/` directory.

The SysReptor web application uses session cookies for authentication, so you are able to access the SysReptor API from within plugin `iframes`.

Routes are registered in one of the following scopes:

| Scope | URL | Description |
| ----- | --- | ----------- |
| `main` | `/plugins/<plugin_id>/...` | Pages for logged-in users. Menu entries are added to the main menu |
| `project` | `/projects/<project_id>/plugins/<plugin_id>/...` | Pages of a project for logged-in users. Menu entries are added to the project menu |
| `public` | `/public/plugins/<plugin_id>/...` | Pages accessible without authentication. Menu entries are not supported |


#### Menu Entries
Routes with the `menu` option are added to the main menu or the project menu.
Set `permission` to only show a menu entry to users that have a [permission](#permissions).

```js title="plugin.js example"
options.pluginHelpers.addRoute({
  scope: 'main',
  route: { /* ... */ },
  menu: {
    title: 'Demo Plugin',
    icon: 'mdi-puzzle',
    // Only show the menu entry to users with this permission
    permission: 'plugin.demoplugin.delete',
  },
});
```

::: warning Hiding menu entries is no access control
Pages of hidden menu entries can still be opened via their URL. Enforce permissions in the API views of your plugin.
:::


#### Public Pages
Pages registered in the `public` scope are accessible without authentication, e.g. to let customers without a SysReptor user account fill in a form.
Public pages are not added to menus. Share the link to the page instead.

Visitors of public pages are usually not logged in: the `user` passed to `iframeComponent()` can be `null` and only [public API endpoints](#public-api-endpoints) can be used.
Public pages can also be opened by logged-in users. They are loaded in the origin of SysReptor like any other plugin page: treat URL parameters and data submitted by visitors as untrusted.
Do not include confidential data in public pages, other static assets or the frontend settings of your plugin. They are accessible without authentication.


#### Vue/Nuxt Pages
SysReptor provides some Vue/Nuxt UI components to be reused in plugins to ensure a consistent look and feel.
For that, you need to introduce an additional build step to compile your Vue/Nuxt pages into static assets that can be loaded in `iframes`.
We recommend to place your Vue/Nuxt code in the `frontend/` directory of your plugin and write output files to the `static/` directory.

SysReptor provides the [Nuxt Layer](https://nuxt.com/docs/getting-started/layers) `plugin-base-layer`.
This layer contains basic plugin configurations and UI components that can be used in plugins.
The source code of this layer is located in the main SysReptor repository and needs to be included during the build step (e.g. via git submodule).
See https://github.com/Syslifters/sysreptor-plugin-example/tree/main/custom_plugins/myplugin1/frontend for an example setup.

To build the frontend assets, you need to run the following commands:

```shell
cd demoplugin/frontend
# Install JS dependencies
npm install
# Build the frontend assets
npm run generate
```

Here are some notes to get you started:

* See the [Nuxt documentation](https://nuxt.com/) for the basic setup and configuration
* URLs to other SysReptor pages (also from the same plugin): 
  * use full paths with plugin ID
  * e.g. `/plugins/${pluginId}/...`, `/projects/${projectId}/plugins/${pluginId}/...` or `/public/plugins/${pluginId}/...`
* navigate to other SysReptor pages: 
  * from inside plugin `iframes` you need to perform a top-level navigation to not load the page inside the `iframe`
  * set `<a href="..." target="_top">` or use `await navigateTo(..., { open: { target: "_top" } })`
* fetch data from plugin API: 
  * use full URLs with plugin ID
  * e.g. `/api/plugins/${pluginId}/api/...`
* importing components:
  * components (from nuxt-base-layer and local component) are auto-imported
  * if you want to import them explicitely use `import { ... } from '#components'`
  * composables, utilities, etc. (from nuxt-base-layer and local) can be imported via `import { ... } from '#imports'`


::: info <DocBadge icon="mdi:help-circle" class="lg middle" label="Further questions?" />

Need help or have questions? Get support and [connect with us and the SysReptor community](https://github.com/Syslifters/sysreptor/discussions/).

:::
