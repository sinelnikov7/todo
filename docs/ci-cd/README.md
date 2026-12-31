# CI/CD с нуля для своего проекта

**Цель** — отправить ветку в GitHub, получить работающий сайт на отдельном поддомене и выпустить проверенный код в прод через Pull Request. В конце ты увидишь две версии приложения одновременно и проверишь, какая из них обслуживает каждый адрес.

В комплекте есть [генератор](make_project.py) и [шаблон проекта](template/). Они работают независимо от ToDo. В примере используются публичный репозиторий GitHub, отдельный VPS с Ubuntu 24.04, Python 3.12, FastAPI, PostgreSQL 16, Nginx и systemd. Имя `ship` объединяет файлы и службы примера.

> **Если проект уже есть**, начни с [карты переноса](#adapt). Сгенерируй пример в соседней папке. Команды установки рассчитаны на пустой VPS с одним проектом. На сервере с работающими сайтами сначала раздели пути, порты и имена служб и сделай резервные копии.

[1. Принцип работы](#flow) · [Один релиз по шагам](#lifecycle) · [2. Репозиторий](#repo) · [Настройки Actions](#actions) · [3. DNS и VPS](#server) · [4. PostgreSQL](#database) · [5. SSH и секреты](#secrets) · [6. Nginx и HTTPS](#https) · [7. Автодеплой](#systemd) · [8. Первый запуск](#first) · [9. Стенд и PR](#preview) · [10. Перенос](#adapt) · [11. Диагностика](#help)

<a id="flow"></a>
## 1. Как связаны GitHub и сервер

```text
Компьютер → git push → GitHub Actions → тесты с временной БД
                                           ↓
                                   GitHub Deployments
                                           ↑ опрос
VPS → systemd timer → deploy.py → новый процесс → проверка → Nginx
                                                            ↑
                                                 браузер по HTTPS
```

**CI** проверяет код после каждого изменения. **CD** публикует конкретный проверенный коммит. Длинный идентификатор коммита называется SHA. Сервер сверяет SHA перед переключением, а GitHub читает его обратно через `/healthz`. Так старая работающая версия не сможет подтвердить публикацию нового кода.

| Действие | Что произойдёт |
| --- | --- |
| Push в `release-002` | Тесты, затем стенд `https://release-002.app.example.com/` |
| Ещё один push в ту же ветку | Обновление по прежнему адресу |
| Draft PR в `main` | Проверка предполагаемого слияния. Можно продолжать тестирование |
| Обычный PR или Ready for review | После проверок запускается автоматическое слияние, затем отдельная публикация `main` |
| Push или ручной запуск для `main` | Обновление `https://app.example.com/` |
| Закрытие PR либо удаление ветки | Удаление процесса и маршрута стенда. Тестовые данные сохраняются |

Код забирает сам VPS через публичный GitHub API и Git. Через SSH GitHub передаёт только конфигурацию продакшена. Приватный ключ администратора в GitHub не нужен.

**Границы примера.** На одном VPS работают прод и до двух тестовых стендов. Стенды публичные. Выдавай право записи в репозиторий только доверенным участникам. Их код сможет работать на сервере и читать общие тестовые данные. Не используй реальные клиентские данные, боевую почту и платёжные ключи на стендах.

<a id="lifecycle"></a>

### Что происходит с одной веткой от push до удаления

Представь, что `main` уже работает на порту `18200`. В ветке `release-002` ты поменял ответ приложения с `Version 1` на `Version 2` и хочешь показать результат коллеге. Разберём, как обновляется сайт. Номера заявок, порты и SHA в примере условные. Повторить эксперимент на своём сервере можно в [шаге 9](#preview).

#### Первый push

**Ты выполняешь `git push -u origin release-002`. В какой момент появляется сайт?**

Сразу после push на GitHub уже есть ветка, но на VPS пока ничего не изменилось. Сначала `checks` должен пройти тесты. Затем `preview / publish` создаёт заявку. Допустим, GitHub присвоил ей номер `401`.

Сервер получает заявку, проверяет SHA и запускает копию приложения под именем `web401`. Для неё он выбирает свободный порт `18201`. Только после локальной проверки скрипт создаёт два файла Nginx и перечитывает конфигурацию.

```text
app.example.com              → 18200 → web400 → ship_prod
release-002.app.example.com  → 18201 → web401 → ship_preview
```

Открой `https://release-002.app.example.com/`. Твой коллега увидит `Version 2`, а посетители основного сайта — `Version 1`. Компьютер можно выключить, потому что обе копии приложения работают на VPS.

#### Повторный push

**Ты исправил опечатку, создал следующий коммит и снова выполнил `git push`. Нужно ли присылать коллеге новую ссылку?**

Ссылка остаётся прежней. Теперь заявка `402` запускает процесс `web402`. Порт `18201` пока занят старой версией. Новая получает `18202` и проходит проверку, пока коллега продолжает открывать `web401`.

```text
До переключения     Nginx → 18201 → web401
Проверка на VPS             18202 → web402
После переключения  Nginx → 18202 → web402
```

В `ship-release-002.conf` меняется порт. Файл `release-002.location` записывается по тому же пути с прежним адресом. Когда сайт по HTTPS подтвердит новый SHA, скрипт сохранит новое состояние ветки и остановит `web401`. Данные в `ship_preview` останутся.

Если запустить workflow повторно для **того же SHA уже работающего стенда**, скрипт проверит сайт и завершится без замены процесса. Для `main` новая заявка с тем же SHA позволяет применить обновлённые секреты.

#### Ошибка

**Ты отправил ещё один коммит. Actions показывает ошибку, а сайт открывается. Как узнать, какая версия работает?**

Сначала найди первое красное задание. Момент сбоя определяет, что успело измениться.

| Где произошёл сбой | Что случилось на VPS |
| --- | --- |
| `checks` | Заявку на публикацию этого коммита ещё не создавали. Работает `web402` |
| Новая копия не подключилась к БД | Локальная проверка не прошла. Nginx по-прежнему направляет запросы на `18202` |
| Ошибка при проверке HTTPS внутри `switch()` | Скрипт пытается вернуть прежние файлы Nginx и заново их загрузить |
| Только финальная проверка в GitHub не дождалась ответа | Сервер мог уже переключиться. Проверь SHA на самом сайте |

```powershell
git rev-parse HEAD
(Invoke-RestMethod https://release-002.app.example.com/healthz).revision
```

Первая команда показывает коммит в открытой локальной ветке, вторая — коммит, отвечающий через HTTPS. Для сравнения перейди в `release-002` и убедись, что локальный коммит отправлен в GitHub. Если это первая публикация и она сорвалась, предыдущей версии стенда может ещё не быть.

#### Слияние

**Стенд проверен. Почему после слияния в Actions появился ещё один запуск?**

Вернёмся к успешному второму push. В PR GitHub проверяет, как код ветки будет работать вместе с текущей `main`. Задание `merge` дополнительно ждёт, пока стенд подтвердит именно последний коммит ветки. После слияния у `main` появляется собственный SHA. Для него стартует отдельный запуск.

```text
PR          → checks → merge
main        → checks → production-config → production / publish
Завершение  → подтверждение SHA на основном сайте → уборка стенда
```

Для продакшена создаётся новый процесс со своими настройками и подключением к `ship_prod`. Основной сайт теперь отвечает `Version 2`. В приложении с задачами все записи, созданные на стенде при проверке, остались бы в `ship_preview`.

Если PR уже помечен `Merged`, а на сайте всё ещё `Version 1`, открой запуск для `main`. Статус PR подтверждает, что код попал в основную ветку. Выход версии на сайт проверяй через [сравнение SHA](#first).

#### Закрытие без выпуска

**Что произойдёт, если передумать и закрыть PR без слияния?**

Допустим, вместо выпуска ты закрыл PR. Задание `stop-preview` отправляет заявку `ship-stop`. При удалении самой ветки сервер также обнаружит её отсутствие при очередной сверке с GitHub.

- `stop()` удалит оба маршрута Nginx. Короткий адрес `/release-002/` начнёт возвращать 404.
- `remove_instance()` остановит веб-службу, уберёт файлы приложения и настройки этого экземпляра.
- Скрипт удалит состояние ветки и её ключ `release-002.key`. Основной сайт и общая тестовая БД сохранятся.

Для следующей ветки `release-003` появится своя пара файлов Nginx. Приложение подключится к прежней `ship_preview`. DNS по-прежнему отвечает для старого поддомена из-за маски `*.app`. Сертификат на диске тоже может остаться. Ни один из этих признаков сам по себе не означает, что старый процесс ещё работает.

<a id="repo"></a>
## 2. Создай проект и подключи GitHub Actions

**На компьютере.** Понадобятся Git, Python 3.10+ для генератора и OpenSSH. Примеры для компьютера написаны под PowerShell, для сервера — под Bash. Команды с доменом и именем репозитория выполняй со своими значениями.

| Пример | На что заменить |
| --- | --- |
| `example-owner/example-app` | Владелец и имя репозитория из URL GitHub, с исходным регистром |
| `app.example.com` | Основной адрес твоего приложения без `https://` и пути |
| `admin` в `admin@app.example.com` | Твой пользователь SSH с правом sudo |
| `my-service` | Любое имя новой локальной папки |

1. [Создай пустой публичный репозиторий](https://github.com/new) без README и лицензии. Убедись, что в настройках разрешены GitHub Actions.
2. Распакуй комплект. Открой PowerShell в папке с `make_project.py`.
3. Подставь свои значения. Генератор не использует сеть и откажется записывать в существующую папку.

```powershell
python .\make_project.py --repo example-owner/example-app --domain app.example.com --out ..\my-service
Set-Location ..\my-service
git init -b main
git add .github .gitattributes .gitignore app checks ops requirements-web.txt requirements-ci.txt
git diff --cached --stat
git commit -m "Initial project and deployment [skip ci]"
git remote add origin https://github.com/example-owner/example-app.git
git push -u origin main
git rev-parse HEAD
```

Сохрани последний SHA для проверки на сервере. Метка `[skip ci]` нужна только при первоначальной загрузке в пустой репозиторий, пока сервер ещё не готов. Удали её из дальнейших сообщений коммитов. [Как GitHub пропускает запуски](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/skip-workflow-runs).

**Что получилось.** Открой эти файлы в новом проекте, чтобы понять, что будешь настраивать.

| Файл | Назначение |
| --- | --- |
| `.github/workflows/release.yml` | События `on`, порядок задач `needs`, условия `if`, проверки, слияние и доставка конфигурации |
| `.github/workflows/deploy.yml` | Запись `ship-deploy` или `ship-stop` в GitHub Deployments, ожидание ответа сайта |
| `app/main.py` | Главная страница и проверка подключения к БД через `/healthz` |
| `checks/smoke.py` | Два теста HTTP через ASGI. Второй выполняет запрос к настоящему PostgreSQL |
| `ops/deploy.py` | Проверка запроса, загрузка кода, выбор порта, запуск, переключение Nginx и уборка |
| `ops/setup-receiver.sh` и `ops/runtime_config.py` | Отдельный пользователь SSH и проверка входящих параметров |
| `ops/ship-*.conf`, `*.service`, `*.timer` | Настройки Nginx, веб-процесса и таймера |

В **Settings → General → Pull Requests** включи **Allow merge commits**. Сценарий вызывает GitHub API с методом `merge`. Если правила ветки требуют ревью, сначала получи его. Оставь защиту ветки включённой. [Настройка способа слияния](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/configuring-commit-merging-for-pull-requests).

<a id="actions"></a>

### Настройки GitHub Actions в интерфейсе

Открой свой репозиторий на GitHub. Кнопка **Settings** доступна администраторам. В левом меню выбери **Actions → General**. После изменения параметров нажми **Save** под соответствующей группой.

| Что увидишь | Что выбрать для этого проекта | Зачем |
| --- | --- | --- |
| **Actions permissions** | Разреши действия GitHub. В режиме **Allow OWNER, and select non-OWNER, actions and reusable workflows** отметь **Allow actions created by GitHub** | Проверки используют `actions/checkout` и `actions/setup-python`. Второй workflow берётся из этого же репозитория |
| **Require actions to be pinned to a full-length commit SHA**, если доступно | Можно оставить включённым | Оба внешних действия в шаблоне закреплены полным SHA. Комментарий рядом показывает версию |
| **Workflow permissions** | **Read repository contents and packages permissions** | По умолчанию достаточно чтения. Каждое задание запрашивает нужные права в YAML |
| **Allow GitHub Actions to create and approve pull requests** | Оставь выключенным | PR открываешь ты. Скрипт проверяет уже открытый PR и вызывает операцию слияния. Обязательное одобрение даёт ревьюер |
| Запуски из форков | Оставь ограничения для недоверенного кода. Не передавай секреты и токены с записью в форки | В этом шаблоне автослияние предусмотрено только для релизных веток того же репозитория |

Политика организации может ограничить доступные варианты. Если GitHub блокирует конкретное действие, проверь его имя в журнале задания и разрешения организации. [Настройки GitHub Actions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository).

В **Settings → Environments** позже создашь `production` с доступом из `main` и четырьмя секретами из шага 5. **Settings → Secrets and variables → Actions** для этого примера заполнять не требуется. Токен `GITHUB_TOKEN` GitHub выдаёт на время задания. Персональный токен для этого сценария создавать не нужно.

В **Settings → General → Pull Requests** опция **Allow auto-merge** для этого сценария необязательна. Слияние выполняет задание `merge` через API после успешных проверок. Если установлена обязательная проверка, выбирай `checks`, которая запускается на PR. Требование успешного `production` до слияния заблокирует PR, ведь это задание запускается уже в `main`.

### Как читать release.yml

Сохраняй файлы в `.github/workflows/` от корня своего проекта. Первый файл определяет события, второй публикует запрос на развёртывание или остановку. Генератор записывает оба файла. Если настраиваешь вручную, полные версии можно раскрыть ниже.

**События.** Верхняя часть `release.yml` определяет, когда GitHub начнёт работу.

```yaml
name: Ship CI/CD

on:
  push:
    branches: [main, 'release-*']
  pull_request:
    branches: [main]
    types: [opened, reopened, synchronize, ready_for_review, closed]
  workflow_dispatch:
```

- `push.branches` проверяет ветку, в которую отправили коммит. Маска ловит и `release-demo`, но дальше проверка имени пропустит только числовой релиз.
- `pull_request.branches` задаёт целевую ветку PR. `synchronize` возникает при обновлении кода, `ready_for_review` — при выходе из Draft, `closed` позволяет убрать стенд.
- `workflow_dispatch` добавляет ручной запуск. Его также вызывает задание автоматического слияния, чтобы опубликовать новый коммит `main`.
- `concurrency` объединяет запуски по PR или ветке. Новый push в одну релизную ветку отменяет её предыдущий незавершённый запуск.

**Задание стенда.** Этот блок связывает проверку кода с публикацией.

```yaml
  preview:
    needs: checks
    if: github.event_name != 'pull_request' && startsWith(github.ref, 'refs/heads/release-')
    permissions:
      deployments: write
      contents: read
    uses: ./.github/workflows/deploy.yml
    with:
      branch: ${{ github.ref_name }}
      revision: ${{ github.sha }}
```

`needs: checks` требует успешной проверки. `if` ограничивает запуск релизной веткой вне события PR. `uses` указывает путь к локальному workflow. В `with` передаются короткое имя ветки и полный SHA. Например, при push в `release-002` значением `branch` будет `release-002`, а `revision` можно сверить командой `git rev-parse HEAD`.

| Задание | Что выполняет | Разрешения токена |
| --- | --- | --- |
| `checks` | На чистом runner Ubuntu поднимает контейнер БД, ставит Python, зависимости и выполняет тесты | `contents: read` для получения кода |
| `preview` и `production` | Вызывают `deploy.yml` с нужным коммитом | `contents: read` для проверки ветки, `deployments: write` для заявок и статусов |
| `merge` | Сверяет открытый PR и версию стенда, выполняет merge и запускает проверку `main` | `pull-requests: read`, `contents: write` и `actions: write` соответственно |
| `production-config` | Читает разрешённые Environment Secrets и доставляет настройки на VPS по SSH | `permissions: {}`. Токен API этому заданию не нужен |
| `stop-preview` | Вызывает тот же `deploy.yml` с `stop: true` | `contents: read`, `deployments: write` |

Если используешь дополнительные тесты, вставляй шаги в `checks.steps` после установки зависимостей. Команды `run` выполняются на временной машине GitHub. Скопируй в CI команды, которые проходят локально с чистой тестовой БД. [Синтаксис workflow](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax).

<details>
<summary>Полный файл .github/workflows/release.yml</summary>

```yaml
name: Ship CI/CD

on:
  push:
    branches: [main, 'release-*']
  pull_request:
    branches: [main]
    types: [opened, reopened, synchronize, ready_for_review, closed]
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ship-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'push' && startsWith(github.ref, 'refs/heads/release-') }}

jobs:
  checks:
    if: github.event.action != 'closed' && !github.event.deleted
    runs-on: ubuntu-24.04
    timeout-minutes: 12
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: ship
          POSTGRES_PASSWORD: ci-only
          POSTGRES_DB: ship_test
        ports: ['5432:5432']
        options: >-
          --health-cmd "pg_isready -U ship -d ship_test"
          --health-interval 3s --health-timeout 3s --health-retries 10
    env:
      DB_HOST: 127.0.0.1
      DB_PORT: '5432'
      DB_USER: ship
      DB_PASS: ci-only
      DB_NAME: ship_test
      APP_SECRET: ci-only
      SHIP_REVISION: ${{ github.sha }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: '3.12'
          cache: pip
          cache-dependency-path: requirements*.txt
      - name: Dependencies
        run: |
          python -m pip install -r requirements-ci.txt
          python -m pip check
      - name: Validate release name
        if: github.event_name != 'pull_request' && github.ref_name != 'main'
        run: |
          [[ "$GITHUB_REF_TYPE" == branch && "$GITHUB_REF_NAME" =~ ^release-[0-9]{1,6}(\.[0-9]{1,6}){0,2}$ ]]
      - name: Check HTTP and PostgreSQL
        run: python -m pytest -q checks/smoke.py

  preview:
    needs: checks
    if: github.event_name != 'pull_request' && startsWith(github.ref, 'refs/heads/release-')
    permissions:
      deployments: write
      contents: read
    uses: ./.github/workflows/deploy.yml
    with:
      branch: ${{ github.ref_name }}
      revision: ${{ github.sha }}

  merge:
    needs: checks
    if: >-
      github.event_name == 'pull_request' && !github.event.pull_request.draft &&
      github.event.pull_request.head.repo.full_name == github.repository &&
      startsWith(github.head_ref, 'release-')
    runs-on: ubuntu-24.04
    timeout-minutes: 32
    permissions:
      contents: write
      pull-requests: read
      actions: write
    steps:
      - name: Wait for the tested preview, then merge the exact PR head
        id: merge
        env:
          GH_TOKEN: ${{ github.token }}
          PR: ${{ github.event.pull_request.number }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
        run: |
          set -euo pipefail
          [[ "$GITHUB_HEAD_REF" =~ ^release-[0-9]{1,6}(\.[0-9]{1,6}){0,2}$ ]]
          url="https://${GITHUB_HEAD_REF//./-}.app.example.com/healthz"
          for attempt in {1..60}; do
            if curl -fs --max-time 5 "$url" | jq -e --arg sha "$HEAD_SHA" '.status=="ok" and .revision==$sha' >/dev/null; then
              break
            fi
            if [[ "$attempt" == 60 ]]; then echo "Preview unavailable at $HEAD_SHA"; exit 1; fi
            sleep 10
          done
          repo="repos/$GITHUB_REPOSITORY"
          gh api "$repo/pulls/$PR" | jq -e --arg sha "$HEAD_SHA" --arg base "$BASE_SHA" \
            '.state=="open" and (.draft|not) and .head.sha==$sha and .base.sha==$base and .base.ref=="main"'
          tested=$(gh api "$repo/git/commits/$GITHUB_SHA" --jq .tree.sha)
          merged=$(gh api -X PUT "$repo/pulls/$PR/merge" -f sha="$HEAD_SHA" -f merge_method=merge --jq 'select(.merged) | .sha')
          [[ "$merged" =~ ^[0-9a-f]{40}$ ]]
          # A new base between the final check and merge must never be deployed untested.
          [[ "$(gh api "$repo/git/commits/$merged" --jq .tree.sha)" == "$tested" ]]
          # A merge by GITHUB_TOKEN does not fire push. Start a fresh run on
          # main so the PR job can never receive production environment secrets.
          for attempt in {1..5}; do
            if gh api -X POST "$repo/actions/workflows/release.yml/dispatches" -f ref=main --silent; then break; fi
            if [[ "$attempt" == 5 ]]; then exit 1; fi
            sleep 5
          done
          for attempt in {1..75}; do
            if curl -fs --max-time 4 https://app.example.com/healthz | jq -e --arg sha "$merged" '.status=="ok" and .revision==$sha' >/dev/null; then exit 0; fi
            sleep 10
          done
          echo "::error::Merged, but production has not confirmed $merged"
          exit 1

  production-config:
    needs: checks
    if: github.event_name != 'pull_request' && github.ref == 'refs/heads/main'
    environment: production
    permissions: {}
    runs-on: ubuntu-24.04
    timeout-minutes: 3
    steps:
      - name: Send runtime settings to the restricted receiver
        env:
          DEPLOY_KEY: ${{ secrets.SHIP_CONFIG_KEY }}
          KNOWN_HOSTS: ${{ secrets.SHIP_KNOWN_HOSTS }}
          DB_PASS: ${{ secrets.DB_PASS }}
          APP_SECRET: ${{ secrets.APP_SECRET }}
        run: |
          set -euo pipefail
          umask 077
          dir=$(mktemp -d)
          trap 'rm -f "$dir/key" "$dir/hosts"; rmdir "$dir"' EXIT
          printf '%s\n' "$DEPLOY_KEY" > "$dir/key"
          printf '%s\n' "$KNOWN_HOSTS" > "$dir/hosts"
          unset DEPLOY_KEY KNOWN_HOSTS
          python3 -c '
          import json, os
          keys = ("DB_PASS", "APP_SECRET")
          settings = {key: os.environ[key] for key in keys}
          if not all(settings.values()):
              raise SystemExit("Missing production environment secrets")
          print(json.dumps({"sha": os.environ["GITHUB_SHA"], "settings": settings}))
          ' | ssh -T -i "$dir/key" -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=15 \
                -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$dir/hosts" ship-config@app.example.com

  production:
    needs: production-config
    permissions:
      deployments: write
      contents: read
    uses: ./.github/workflows/deploy.yml
    with:
      branch: main
      revision: ${{ github.sha }}

  stop-preview:
    needs: merge
    if: >-
      always() && !cancelled() && github.event_name == 'pull_request' &&
      github.event.pull_request.head.repo.full_name == github.repository &&
      startsWith(github.head_ref, 'release-') &&
      (github.event.action == 'closed' || needs.merge.result == 'success')
    permissions:
      deployments: write
      contents: read
    uses: ./.github/workflows/deploy.yml
    with:
      branch: ${{ github.head_ref }}
      revision: ${{ github.event.pull_request.head.sha }}
      stop: true
```

</details>

### Как deploy.yml связывается с сервером

`workflow_call` означает, что этот файл вызывается из другого workflow. Он принимает следующие параметры.

```yaml
name: Deploy Ship
on:
  workflow_call:
    inputs:
      branch:
        required: true
        type: string
      revision:
        required: true
        type: string
      stop:
        default: false
        type: boolean
```

1. В `publish` команда `gh api` проверяет, совпадает ли последний коммит ветки с `revision`. При обычном деплое создаётся запись с `task: ship-deploy`, при остановке — `ship-stop`. Это запись в GitHub Deployments, которую прочитает таймер на VPS.
2. Задание устанавливает статус `in_progress`. На странице запуска открой **Summary**. В сводке появится URL и SHA. Появление ссылки означает, что заявка создана. Готовность подтверждается следующим шагом.
3. Шаг **Verify live revision and PostgreSQL over HTTPS** опрашивает `/healthz` до 50 раз с паузой 10 секунд. Он ждёт `status: ok`, нужный SHA и доступную главную страницу. При остановке проверяет ответ 404 на коротком пути релиза.
4. Шаг **Record deployment result** записывает `success`, `failure` или `inactive`. Передаваемые через `workflow_call` права ограничены возможностями вызывающего задания. [Вызов другого workflow](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows).

<details>
<summary>Полный файл .github/workflows/deploy.yml</summary>

```yaml
name: Deploy Ship
on:
  workflow_call:
    inputs:
      branch:
        required: true
        type: string
      revision:
        required: true
        type: string
      stop:
        default: false
        type: boolean

permissions:
  contents: read
  deployments: write

jobs:
  publish:
    runs-on: ubuntu-24.04
    timeout-minutes: 12
    concurrency: ship-deploy-${{ inputs.branch }}
    env:
      BRANCH: ${{ inputs.branch }}
      SHA: ${{ inputs.revision }}
      STOP: ${{ inputs.stop }}
      GH_TOKEN: ${{ github.token }}
    steps:
      # No source checkout or execution of branch code in a job with write access.
      - name: Publish deployment request
        id: deploy
        run: |
          set -euo pipefail
          [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]
          if [[ "$BRANCH" == main && "$STOP" == false ]]; then
            url=https://app.example.com/
            production=true
          else
            [[ "$BRANCH" =~ ^release-[0-9]{1,6}(\.[0-9]{1,6}){0,2}$ ]]
            url="https://${BRANCH//./-}.app.example.com/"
            production=false
          fi
          task=ship-deploy
          if [[ "$STOP" == true ]]; then
            task=ship-stop
          else
            [[ "$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/$BRANCH" --jq .object.sha)" == "$SHA" ]]
          fi
          id=$(jq -n --arg ref "$SHA" --arg task "$task" --arg env "$BRANCH" --argjson prod "$production" \
             '{ref:$ref,task:$task,environment:$env,production_environment:$prod,transient_environment:($prod|not),auto_merge:false,required_contexts:[]}' |
             gh api -X POST "repos/$GITHUB_REPOSITORY/deployments" --input - --jq .id)
          [[ "$id" =~ ^[0-9]+$ ]]
          echo "id=$id" >> "$GITHUB_OUTPUT"
          echo "url=$url" >> "$GITHUB_OUTPUT"
          echo "### [$BRANCH]($url) · $SHA" >> "$GITHUB_STEP_SUMMARY"
          gh api -X POST "repos/$GITHUB_REPOSITORY/deployments/$id/statuses" -f state=in_progress \
            -f log_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" --silent
      - name: Verify live revision and PostgreSQL over HTTPS
        env:
          URL: ${{ steps.deploy.outputs.url }}
        run: |
          set -euo pipefail
          for attempt in {1..50}; do
            if [[ "$STOP" == true ]]; then
              if [[ "$(curl -s --max-time 5 -o /dev/null -w '%{http_code}' "https://app.example.com/$BRANCH/")" == 404 ]]; then exit 0; fi
            elif curl -fs --max-time 5 "${URL}healthz" | jq -e --arg sha "$SHA" '.status=="ok" and .revision==$sha' >/dev/null; then
              curl -fsS --max-time 10 "$URL" -o /dev/null
              exit 0
            fi
            sleep 10
          done
          echo "::error::Timed out waiting for $BRANCH $SHA"
          exit 1
      - name: Record deployment result
        if: always() && steps.deploy.outputs.id
        env:
          ID: ${{ steps.deploy.outputs.id }}
          URL: ${{ steps.deploy.outputs.url }}
          RESULT: ${{ job.status }}
        run: |
          state=failure
          if [[ "$RESULT" == success ]]; then
            state=success
            if [[ "$STOP" == true ]]; then state=inactive; fi
          fi
          gh api -X POST "repos/$GITHUB_REPOSITORY/deployments/$ID/statuses" \
            -f state="$state" -f environment_url="$URL" -f log_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" --silent
```

</details>

### Что должно появиться во вкладке Actions

Открой **Actions → Ship CI/CD → нужный запуск**. В графе выбери задание, затем раскрой его шаги. `Skipped` означает, что задание пропущено по условию или из-за зависимости. Сверяйся с типом события и ищи первую ошибку.

| Событие | Ожидаемые задания при успехе |
| --- | --- |
| Push или ручной запуск `release-002` | `checks → preview / publish`. Прод пропущен |
| Открытие Draft PR в `main` | Только `checks`. Стенд уже создаётся при push |
| Обычный PR из `release-002` | `checks → merge`, отдельный запуск для `main`, затем `stop-preview / publish` |
| Push или ручной запуск `main` | `checks → production-config → production / publish`. Стенд пропущен |
| Закрытие PR из релизной ветки без слияния | `stop-preview / publish`. Тесты пропущены |

Если после push в ветку с открытым PR видишь два запуска, проверь столбец события. Один публикует стенд для ветки, второй проверяет потенциальный результат слияния с `main`.

### Что именно GitHub отправил серверу?

Возьмём первый push в `release-002`. Когда тесты прошли, `deploy.yml` создаёт в GitHub запись о публикации. Вот несколько полей из возможного ответа API. Числа и SHA взяты для примера.

```json
{
  "id": 401,
  "environment": "release-002",
  "task": "ship-deploy",
  "sha": "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2"
}
```

- `environment` отвечает на вопрос «Какой сайт обновить?». Для этой заявки сервер выберет поддомен `release-002.app.example.com`.
- `sha` отвечает на вопрос «Какой код должен там работать?». Если ветка уже ушла вперёд, старая заявка не подойдёт.
- `id` отличает одну публикацию от другой. Из числа `401` получится имя экземпляра `web401`, даже если ты несколько раз публикуешь одну и ту же ветку.
- `task` говорит, что сделать. Для публикации используется `ship-deploy`, для остановки — `ship-stop`.

Где в этом JSON адрес сервера и пароль SSH? Их здесь нет. VPS сам опрашивает API, видит заявку и скачивает код из Git. Чтобы увидеть реальные номера публикаций своего публичного репозитория, после первого push ветки выполни в PowerShell следующее.

```powershell
$url = 'https://api.github.com/repos/example-owner/example-app/deployments?environment=release-002&per_page=5'
$deployments = Invoke-RestMethod $url
$deployments | Select-Object id, environment, task, sha
```

Если список пуст, проверь название ветки и шаг `Publish deployment request` в Actions. До успешного завершения `checks` новая заявка на стенд не появится.

<a id="server"></a>
## 3. Направь домены на VPS и подготовь Linux

**У владельца DNS-зоны.** Если зоной служит `example.com`, создай две записи типа A. Для домена в корне зоны вместо `app` и `*.app` используй `@` и `*`.

| Имя в зоне | Значение | Назначение |
| --- | --- | --- |
| `app` | Внешний IPv4 VPS | Прод и SSH |
| `*.app` | Тот же IPv4 | Поддомены всех релизов |

Если у провайдера есть проксирование, для этого примера выбери DNS only. Удали ошибочную AAAA-запись или настрой IPv6 на том же сервере. Нужен входящий TCP на 80 и 443 из интернета, а также SSH на 22 от администратора и GitHub Actions. Порты 5432 и 18200–18209 оставь внутренними. Серверу нужен исходящий HTTPS к GitHub, PyPI, Let's Encrypt и собственному домену.

**PowerShell.** Оба запроса должны вернуть адрес твоего VPS. Перед первым входом сверь отпечаток SSH с консолью хостинг-провайдера.

```powershell
Resolve-DnsName app.example.com -Type A
Resolve-DnsName release-002.app.example.com -Type A
ssh admin@app.example.com
```

### Почему поддомен уже отвечает в DNS, хотя ветку ещё не создавали?

Проверь любое ещё не занятое имя, например `release-987654.app.example.com`. Если wildcard-запись `*.app` настроена, DNS уже знает IP сервера. Для каждой ветки добавлять A-запись вручную не придётся.

Чтобы по этому имени открылась нужная страница, нужны ещё три вещи. Certbot получает сертификат для конкретного имени, Nginx связывает его с портом, а Uvicorn на этом порту запускает код ветки. Поэтому успешный `Resolve-DnsName` проверяет только первый шаг. Готовность сайта подтверждает `/healthz` с нужным SHA.

**На сервере.** Далее команды в блоках Bash выполняются в оболочке администратора. После повторного подключения вернись в указанную папку.

```bash
sudo -i
apt-get update
apt-get install -y git curl jq python3 python3-venv nginx certbot postgresql openssl
systemctl enable --now nginx postgresql
python3 --version
git clone --branch main --single-branch https://github.com/example-owner/example-app.git /root/ship-setup
cd /root/ship-setup
git rev-parse HEAD
```

Сравни SHA с локальным. Устанавливай серверные скрипты только из проверенной копии. Если SHA различаются, выясни, что изменилось. Файлы `ops/` из релизных веток автоматически не устанавливаются.

```bash
install -d -m 755 /opt/ship /opt/ship/releases /etc/nginx/ship
install -d -m 700 /etc/ship /var/lib/ship-cd
python3 -m venv /opt/ship/venv
/opt/ship/venv/bin/python -m pip install --only-binary=:all: -r requirements-web.txt
/opt/ship/venv/bin/python -m pip check
install -m 644 requirements-web.txt /opt/ship/requirements-web.txt
```

Ожидай `No broken requirements found`. На VPS общая среда Python. Скрипт блокирует релиз, если его `requirements-web.txt` отличается от проверенного файла на сервере.

<a id="database"></a>
## 4. Раздели данные

| База | Где находится | Срок жизни |
| --- | --- | --- |
| `ship_test` | Временный контейнер PostgreSQL 16 в GitHub Actions | Один запуск тестов |
| `ship_preview` | VPS, отдельная роль `ship_preview` | Общая для всех стендов, переживает закрытие PR |
| `ship_prod` | VPS, отдельная роль `ship_prod` | Постоянная боевая база |

### Создаётся ли новая база при каждом push?

**Только для автотестов.** Во время `checks` GitHub поднимает временный PostgreSQL и удаляет его после завершения задания. На VPS обе базы ты создашь один раз. Функция `prepare_preview()` подставляет в настройки каждого стенда одинаковые значения `DB_NAME=ship_preview` и `DB_USER=ship_preview`. Пароль берётся из одного файла `/etc/ship/preview.password`.

Например, в приложении с задачами ты создал на `release-002` задачу «Купить билеты». Открыв `release-003` под тем же тестовым пользователем, ты увидишь её там. Удалишь задачу во втором стенде — после обновления она исчезнет и в первом. Закрытие стенда само по себе записи не удаляет.

А вот ключ `APP_SECRET` у стендов разный. Для ветки `release-002` скрипт создаёт файл `/etc/ship/release-002.key`. При очередном push ключ остаётся прежним. При удалении стенда он удаляется. Если приложение подписывает этим ключом сессии, после повторного создания стенда понадобится снова войти.

**На своём компьютере** создай три разных значения по 64 шестнадцатеричных символа в нижнем регистре. Сохрани в менеджере паролей по порядку — пароль `ship_prod`, пароль `ship_preview`, ключ приложения `APP_SECRET`. Запускай в приватном терминале, не отправляй вывод в чат или Git.

```powershell
python -c "import secrets; print(*[secrets.token_hex(32) for i in range(3)], sep='\n')"
```

**На VPS из `/root/ship-setup`.** Выполни один раз на чистой установке. Скрипт создаёт две роли без прав суперпользователя, базы с отдельными владельцами и отзывает общий доступ. Введи по запросу первый пароль дважды, затем второй дважды. При повторной установке восстанови существующие базы и роли из резервной копии.

```bash
install -m 644 ops/create-databases.sql /opt/ship/create-databases.sql
runuser -u postgres -- psql -X -d postgres -f /opt/ship/create-databases.sql
```

Сохрани пароль тестовой роли только на VPS. Ввод в терминале скрыт. Дальше проверь оба подключения, вводя соответствующие пароли.

```bash
read -rsp 'Пароль ship_preview: ' preview_password
echo
if [[ "$preview_password" =~ ^[0-9a-f]{64}$ ]]; then
    (umask 077; printf '%s\n' "$preview_password" > /etc/ship/preview.password)
else
    echo 'Неверный формат. Повтори ввод.'
fi
unset preview_password
psql -h 127.0.0.1 -U ship_preview -d ship_preview -W -c 'SELECT current_database(), current_user'
psql -h 127.0.0.1 -U ship_prod -d ship_prod -W -c 'SELECT current_database(), current_user'
```

В каждой строке имя роли должно совпасть с именем её базы. Демонстрационному приложению достаточно `SELECT 1`. Для своего приложения отдельно подготовь схему обеих БД. [PostgreSQL в Ubuntu](https://documentation.ubuntu.com/server/how-to/databases/install-postgresql/) и [команды psql](https://www.postgresql.org/docs/16/app-psql.html).

<a id="secrets"></a>
## 5. Дай GitHub доступ только к доставке конфигурации

**PowerShell, второе окно.** Создай отдельный ключ вне репозитория. При запросе passphrase нажми Enter дважды. Если файл уже есть, остановись и выбери новое имя. Комментарий `ship-production-config` проверяет установочный скрипт.

```powershell
New-Item -ItemType Directory -Force "$HOME\.ssh" | Out-Null
ssh-keygen -t ed25519 -C ship-production-config -f "$HOME\.ssh\ship-production-config"
scp "$HOME\.ssh\ship-production-config.pub" admin@app.example.com:ship-production-config.pub
```

**На VPS.** Замени путь `/home/admin` на домашнюю директорию своего пользователя. В `authorized_keys` для `ship-config` устанавливается единственный ключ с принудительной командой. Приёмник принимает ограниченный JSON с SHA. Он не предоставляет GitHub произвольную командную оболочку. [Ограничения ключей OpenSSH](https://man.openbsd.org/sshd.8#AUTHORIZED_KEYS_FILE_FORMAT).

```bash
cd /root/ship-setup
bash ops/setup-receiver.sh /home/admin/ship-production-config.pub
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
awk '{print "app.example.com", $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub
```

Последняя команда выводит публичную строку `app.example.com ssh-ed25519 AAAA…`. Используй её после сверки отпечатка на доверенном сервере.

**В GitHub.** Открой **Settings → Environments → New environment**. Имя — `production`. В **Deployment branches and tags** выбери **Selected branches and tags** и добавь правило для ветки `main`. В **Environment secrets → Add environment secret** добавь ровно четыре записи. [Управление окружениями GitHub](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

| Имя | Значение |
| --- | --- |
| `DB_PASS` | Пароль роли `ship_prod` из шага 4 |
| `APP_SECRET` | Третье случайное значение. В демо зарезервировано для подписи данных |
| `SHIP_CONFIG_KEY` | Содержимое локального файла `ship-production-config` без `.pub`, с первой и последней строками ключа |
| `SHIP_KNOWN_HOSTS` | Полная публичная строка из команды `awk` |

В PowerShell можно скопировать ключ без печати в консоль. После вставки очисти буфер обмена.

```powershell
Get-Content -Raw "$HOME\.ssh\ship-production-config" | Set-Clipboard
```

GitHub скрывает сохранённые значения. Пустое поле **Update secret** предназначено для замены. В этом примере секреты читает только задание `production-config` из `main`. При смене пароля согласуй изменение с самим PostgreSQL, затем заново запусти публикацию `main`. [Как GitHub использует секреты](https://docs.github.com/en/actions/concepts/security/secrets).

### Зачем нужны два SSH-ключа и где потом лежат настройки?

Представь, что задание `production-config` подключается к VPS. Сначала GitHub должен убедиться, что подключился к твоему серверу. Потом сервер должен понять, что получившемуся соединению разрешено передавать настройки.

| Кто кого проверяет | Какие файлы участвуют |
| --- | --- |
| GitHub проверяет VPS | `SHIP_KNOWN_HOSTS` содержит публичный ключ хоста. Он берётся из `/etc/ssh/ssh_host_ed25519_key.pub` |
| VPS проверяет задание GitHub | У задания есть приватный `SHIP_CONFIG_KEY`. Соответствующая публичная часть хранится в `/var/lib/ship-config/.ssh/authorized_keys` |

После подключения SSH запускает только `runtime_config.py`. Скрипт проверяет формат настроек и привязку к коммиту, затем сохраняет ожидающую конфигурацию в `/var/lib/ship-config/inbox/pending.json`. В файле есть секреты. Не публикуй его содержимое в журналах или скриншотах.

Допустим, заявка для `main` получила номер `400`. При совпадении SHA скрипт создаёт `/etc/ship/web400.env` и запускает приложение. Когда новая версия отвечает по HTTPS, `/etc/ship/production.env` становится ссылкой на `web400.env`, а ожидающий файл удаляется.

**Почему после смены секрета сайт работает по-старому?** GitHub хранит новое значение, а уже запущенный процесс продолжает пользоваться прежним окружением. Запусти `Ship CI/CD → Run workflow → main`. Проверить, на какой файл ссылается действующая конфигурация, можно без вывода секретов.

```bash
readlink /etc/ship/production.env
```

<a id="https"></a>
## 6. Настрой Nginx и HTTPS

### Что именно лежит в Nginx

В примере основной сайт слушает `443`, а приложение доступно Nginx по внутреннему порту. Когда ты открываешь `https://release-002.app.example.com/healthz`, браузер отправляет запрос на тот же VPS, что и для основного сайта. По имени хоста Nginx выбирает блок `server`, по пути — блок `location`. [Как Nginx обрабатывает запрос](https://nginx.org/en/docs/http/request_processing.html).

| Файл на VPS | Кто создаёт | Когда меняется |
| --- | --- | --- |
| `/etc/nginx/conf.d/ship-http.conf` | Ты при установке | При смене домена или способа выдачи сертификатов |
| `/etc/nginx/conf.d/ship-main.conf` | Ты после получения сертификата | При изменении общих правил основного сайта |
| `/etc/nginx/ship/production.upstream` | Ты создаёшь заглушку, затем файл обновляет `deploy.py` | При переключении продакшена на новый процесс |
| `/etc/nginx/ship/release-002.location` | `deploy.py` | Создаётся для ветки и удаляется при закрытии |
| `/etc/nginx/conf.d/ship-release-002.conf` | `deploy.py` | Создаётся для ветки и удаляется при закрытии |

Первые два файла приведены целиком. Следующие три показывают пример после деплоя `main` и `release-002`. Порты 18200 и 18201 выбраны для иллюстрации. Реальные значения определяет `deploy.py`. Не закрепляй их вручную и не дублируй блоки из примеров в `nginx.conf`.

### HTTP и проверка домена

`/etc/nginx/conf.d/ship-http.conf`

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name app.example.com *.app.example.com;
    location ^~ /.well-known/acme-challenge/ { root /var/www/html; }
    location / { return 301 https://$host$request_uri; }
}
```

`listen 80` и `listen [::]:80` принимают HTTP по IPv4 и IPv6. В `server_name` указаны основной домен и маска поддоменов. DNS должен направлять их на сервер отдельно.

Когда Certbot создаёт файл `/var/www/html/.well-known/acme-challenge/TOKEN`, Nginx отдаёт его по пути `/.well-known/acme-challenge/TOKEN`. Этот запрос попадает в специальный `location ^~`. Для остальных путей `301` переводит браузер на HTTPS, сохраняя домен `$host`, путь и параметры `$request_uri`.

### Основной сайт и внутренний порт

`/etc/nginx/conf.d/ship-main.conf`

```nginx
server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name app.example.com;
    ssl_certificate /etc/letsencrypt/live/app.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/app.example.com/privkey.pem;
    include /etc/nginx/ship/*.location;
    location ~ ^/release- { return 404; }
    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        include /etc/nginx/ship/production.upstream;
    }
}
```

- `listen 443 ssl http2` включает HTTPS в конфигурации для Ubuntu 24.04. `ssl_certificate` указывает путь к цепочке сертификатов, `ssl_certificate_key` — путь к приватному ключу. Содержимое ключа остаётся на VPS.
- `include /etc/nginx/ship/*.location` подставляет точные правила коротких адресов активных стендов. Если точного правила нет, регулярное выражение `location ~ ^/release-` вернёт 404. Этот префикс зарезервирован для стендов.
- В `location /` Nginx передаёт приложению исходное имя сайта и информацию о том, что браузер подключился по HTTPS. Последний `include` вставляет внутрь блока команду, которая определяет адрес приложения. [Директива include](https://nginx.org/en/docs/ngx_core_module.html#include).

`/etc/nginx/ship/production.upstream` до первой публикации содержит `return 503;`. После неё файл выглядит так.

```nginx
proxy_pass http://127.0.0.1:18200;
```

Это одна директива внутри `location /`. Для запроса `https://app.example.com/healthz` получится `http://127.0.0.1:18200/healthz`. При следующем релизе порт может измениться. Публичный адрес остаётся прежним.

<a id="nginx-files"></a>

### Нужно ли создавать .location вручную при каждом push?

**Один раз** ты устанавливаешь `ship-main.conf`. В нём уже есть строка `include /etc/nginx/ship/*.location;`. Звёздочка означает, что при загрузке конфигурации Nginx прочитает все подходящие файлы из этой папки. При первой установке папка может быть пустой.

**Для каждой новой ветки** скрипт создаёт свою пару файлов после проверки нового процесса. Посмотри, как это устроено внутри `routes()` в `ops/deploy.py`. Вот одна запись из словаря, который она возвращает.

```python
NGINX / f"{branch}.location": (
    f"location = /{branch} {{ return 302 https://{host}/; }}\n"
    f"location = /{branch}/ {{ return 302 https://{host}/; }}\n"),
```

Слева от двоеточия Python собирает имя файла. Справа — текст, который нужно туда записать. При `branch = "release-002"` и `host = "release-002.app.example.com"` получатся две строки `location` из примера ниже. За запись на диск отвечает `switch()`. Само создание файла ещё не переключает трафик. Для этого `reload_nginx()` последовательно выполняет `nginx -t` и `systemctl reload nginx`.

Представь, что одновременно работают два стенда. Вот что будет на диске после публикации `release-003` рядом с `release-002`.

```text
/etc/nginx/
├── conf.d/
│   ├── ship-http.conf
│   ├── ship-main.conf
│   ├── ship-release-002.conf
│   └── ship-release-003.conf
└── ship/
    ├── production.upstream
    ├── release-002.location
    └── release-003.location
```

| Что ты сделал | Что поменяется в Nginx |
| --- | --- |
| Создал ветку только на компьютере | Ничего. Сервер о ней ещё не знает |
| Впервые опубликовал `release-002` | Появятся `release-002.location` и `ship-release-002.conf` |
| Обновил код в `release-002` | Обновятся файлы с теми же именами. Адрес сохранится, внутренний порт поменяется |
| Опубликовал `release-003` | Добавится вторая пара. Основной `ship-main.conf` останется прежним |
| Закрыл PR для `release-002` | После уборки исчезнут только два файла этого стенда. `release-003` продолжит работать |
| Обновил `main` | Изменится содержимое `production.upstream` |

**Зачем нужны оба файла?** Если убрать только `release-002.location`, короткая ссылка на основном сайте перестанет перенаправлять посетителя. Прямой поддомен всё ещё сможет работать через `ship-release-002.conf`. Если оставить только перенаправление, браузер получит адрес, но у Nginx не будет отдельного HTTPS-блока для этого стенда. Поэтому `stop()` удаляет оба файла вместе.

### Отдельный адрес релиза

`/etc/nginx/ship/release-002.location`

```nginx
location = /release-002 { return 302 https://release-002.app.example.com/; }
location = /release-002/ { return 302 https://release-002.app.example.com/; }
```

Знак `=` задаёт точное совпадение. Код `302` отправляет браузер на другой URL. Например, `https://app.example.com/release-002/` откроет `https://release-002.app.example.com/`. Для проверки конкретного маршрута сразу открывай `https://release-002.app.example.com/healthz`. Путь `/release-002/healthz` не совпадает с этими двумя правилами.

`/etc/nginx/conf.d/ship-release-002.conf`

```nginx
server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name release-002.app.example.com;
    ssl_certificate /etc/letsencrypt/live/release-002.app.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/release-002.app.example.com/privkey.pem;
    add_header X-Robots-Tag "noindex, nofollow" always;
    add_header Cache-Control "no-store" always;
    client_max_body_size 1m;
    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_pass http://127.0.0.1:18201;
    }
}
```

Здесь `proxy_pass` отправляет запрос внутреннему процессу приложения. Адрес в браузере остаётся `release-002.app.example.com`. Путь `/healthz` дойдёт до процесса на `127.0.0.1:18201`. `no-store` просит браузер не сохранять ответы, `noindex` просит поисковых роботов не индексировать стенд. Стенд остаётся публичным. `client_max_body_size 1m` ограничивает размер тела запроса. Для загрузки крупных файлов измени шаблон `routes()` в `ops/deploy.py` и установи проверенную копию скрипта.

### Как посмотреть конфигурацию своего сервера

**На VPS после создания стенда.** Если запущена другая ветка, подставь её имя в первой строке. `nginx -t` проверяет конфигурацию на диске. `nginx -T` дополнительно выводит содержимое подключаемых файлов. Пайп с `grep` оставляет только относящиеся к маршрутизации строки. [Параметры Nginx](https://nginx.org/en/docs/switches.html).

```bash
branch=release-002
nginx -t
nginx -T | grep -E '^# configuration file /etc/nginx/(conf.d/ship-|ship/)|server_name |proxy_pass |include /etc/nginx/ship/'
cat /etc/nginx/ship/production.upstream
cat "/etc/nginx/ship/$branch.location"
cat "/etc/nginx/conf.d/ship-$branch.conf"
```

Сверь три значения — порт в состоянии релиза, порт в `proxy_pass` и SHA в ответе приложения. Пример для ветки без точек и для `release-0.0.2` работает одинаково.

```bash
state="/var/lib/ship-cd/$branch.json"
jq '{port, sha}' "$state"
port=$(jq -r '.port' "$state")
curl -fsS "http://127.0.0.1:$port/healthz" | jq
curl -fsS "https://${branch//./-}.app.example.com/healthz" | jq
curl -sSI "https://app.example.com/$branch/" | grep -Ei '^(HTTP/|location:)'
```

Ожидай одинаковый `revision` в обоих JSON-ответах и `302` с адресом стенда в заголовке `Location`. Когда стенд удалён, короткий адрес отвечает `404`. После ручной правки статических конфигов выполни `nginx -t && systemctl reload nginx`. Проверка файлов сама по себе не меняет работающие процессы. Автодеплой выполняет проверку и перечитывание самостоятельно.

### Установка конфигурации на чистый сервер

**На VPS.** Сначала включи HTTP для проверки владения доменом. Certbot запишет временный файл в `/var/www/html/.well-known/acme-challenge/`. Центр сертификации должен прочитать его снаружи на порту 80. [Проверка HTTP-01](https://letsencrypt.org/docs/challenge-types/) и [режим webroot](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot).

```bash
cd /root/ship-setup
install -d -m 755 /var/www/html/.well-known/acme-challenge
install -m 644 ops/ship-http.conf /etc/nginx/conf.d/ship-http.conf
nginx -t && systemctl reload nginx
certbot certonly --webroot -w /var/www/html --cert-name app.example.com -d app.example.com
```

При первом запуске Certbot запросит контактные данные и согласие с условиями. Дождись успешной выдачи. Следующие команды применяй только при первой настройке. Строка `return 503` временно закрывает основной сайт, пока готовится первый процесс.

```bash
printf 'return 503;\n' > /etc/nginx/ship/production.upstream
install -m 644 ops/ship-main.conf /etc/nginx/conf.d/ship-main.conf
install -D -m 755 ops/reload-nginx.sh /etc/letsencrypt/renewal-hooks/deploy/ship-reload
nginx -t && systemctl reload nginx
systemctl enable --now certbot.timer
curl -sS -o /dev/null -w '%{http_code}\n' https://app.example.com/
```

**Ожидаемый результат сейчас — 503 с действующим HTTPS.** Если браузер показывает чужой сайт или ошибку сертификата, сначала проверь DNS и `server_name`.

Разберём запрос `https://release-002.app.example.com/healthz` после создания стенда.

1. DNS возвращает тот же IP, что для основного сайта.
2. Nginx принимает HTTPS. По имени поддомена он выбирает сертификат и правило `proxy_pass`.
3. Правило отправляет `/healthz` на внутренний порт нужного процесса, например `127.0.0.1:18201`.
4. FastAPI проверяет свою базу и отвечает SHA той версии, которую запустил systemd.

Скрипт сам создаёт конфигурацию и получает отдельный сертификат каждого стенда. Для `release-0.0.2` адрес будет `release-0-0-2.app.example.com`. Короткий путь `https://app.example.com/release-0.0.2/` перенаправит на корень поддомена. Для вложенных страниц открывай поддомен напрямую. [Как работает proxy_pass](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass).

<a id="systemd"></a>
## 7. Включи автодеплой на VPS

**На VPS.** Установи проверенную копию скрипта и три файла systemd.

```bash
cd /root/ship-setup
install -m 644 ops/deploy.py /opt/ship/deploy.py
install -m 644 ops/ship-web@.service ops/ship-cd.service ops/ship-cd.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now ship-cd.timer
systemctl list-timers ship-cd.timer
systemctl start ship-cd.service
journalctl -u ship-cd.service -n 25 --no-pager
```

### Почему сервер сам замечает push, даже если ты вышел из SSH?

При установке ты включил `ship-cd.timer`. Сам GitHub сохраняет заявку на деплой. Локальный таймер на VPS периодически запускает программу, которая проверяет список заявок. Эти три файла отвечают за разные части процесса.

**1. Кто решает, когда проверить GitHub?** Открой `/etc/systemd/system/ship-cd.timer`.

```ini
[Unit]
Description=Check Ship GitHub deployments

[Timer]
OnBootSec=45s
OnUnitInactiveSec=80s
AccuracySec=5s

[Install]
WantedBy=timers.target
```

`OnBootSec=45s` задаёт первый запуск относительно загрузки сервера. `OnUnitInactiveSec=80s` отсчитывает паузу с момента завершения предыдущей проверки. Если проверка заняла 20 секунд, между началами двух опросов пройдёт примерно 100 секунд. `AccuracySec` даёт systemd небольшой допуск. Поэтому новый стенд появляется с задержкой. [Как работают таймеры systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html).

**2. Как таймер узнаёт, какой Python-файл вызвать?** По совпадающему имени `ship-cd` он запускает `/etc/systemd/system/ship-cd.service`.

```ini
[Unit]
Description=Reconcile Ship deployments from GitHub
Wants=network-online.target
After=network-online.target nginx.service postgresql.service

[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/python3 -I /opt/ship/deploy.py
TimeoutStartSec=420
```

`ExecStart` показывает команду. `Type=oneshot` означает, что после одного прохода скрипт завершается. Поэтому одновременно можно видеть активный таймер и `inactive (dead)` у службы опроса. Работа сайта от этого не прекращается. [Типы служб systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html).

**3. Кто держит сайт запущенным?** Для каждой публикации `deploy.py` создаёт экземпляр по одному шаблону `/etc/systemd/system/ship-web@.service`. Вот его начало.

```ini
[Unit]
Description=Ship web instance %i
Wants=network-online.target postgresql.service
After=network-online.target postgresql.service

[Service]
DynamicUser=yes
WorkingDirectory=/opt/ship/releases/%i
EnvironmentFile=/etc/ship/%i.env
ExecStart=/opt/ship/venv/bin/python -B -m uvicorn app.main:app --host 127.0.0.1 --port ${SHIP_PORT} --no-access-log
Restart=on-failure
```

Для заявки `401` скрипт выполняет `systemctl start ship-web@web401.service`. Часть после `@` подставляется вместо `%i`. Остальные параметры берутся из файла окружения. [Шаблоны служб systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html).

| Что написано в шаблоне | Во что это превращается |
| --- | --- |
| `WorkingDirectory=/opt/ship/releases/%i` | Рабочая папка `/opt/ship/releases/web401` |
| `EnvironmentFile=/etc/ship/%i.env` | Настройки именно этого процесса в `/etc/ship/web401.env` |
| `app.main:app` | Объект `app` из файла `app/main.py` |
| `--port ${SHIP_PORT}` | В нашем примере `--port 18201` |
| `Restart=on-failure` | При аварийном завершении systemd попробует запустить процесс снова |

### Что делает deploy.py между двумя проверками?

Функция `reconcile()` читает список веток и последние заявки из [GitHub Deployments](https://docs.github.com/en/rest/deployments/deployments#create-a-deployment). Для публикации она рассматривает только свежие заявки от `github-actions[bot]` со статусом `in_progress` и актуальным SHA. Заявки старше девяти минут пропускаются.

Представь, что за минуту ты отправил коммиты A и B. Пока сервер готовил A, GitHub уже получил B. Прямо перед переключением `deploy()` ещё раз проверяет ветку. Если там уже B, скрипт отменяет публикацию A. Действующая версия продолжит работать, пока B не пройдёт все проверки.

**Где запоминается порт конкретной ветки?** После успешной проверки снаружи `deploy()` записывает `/var/lib/ship-cd/release-002.json`. Для заявки `401` содержимое выглядит примерно так.

```json
{"instance":"web401","sha":"a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2","port":18201}
```

При следующем push по этой записи скрипт узнает, какой процесс сейчас обслуживает ветку и кого можно остановить после переключения. Вручную менять порт в JSON не стоит. Запущенный процесс и маршруты Nginx от такой правки останутся прежними.

**Как найти работающий процесс?** На VPS после первого деплоя стенда выполни команды. Они подставят настоящий идентификатор вместо учебного `web401`.

```bash
instance=$(jq -er '.instance' /var/lib/ship-cd/release-002.json)
systemctl cat ship-cd.timer ship-cd.service
systemctl show "ship-web@$instance.service" -p ActiveState -p WorkingDirectory -p MainPID
```

Для запущенной копии ожидай `ActiveState=active`, рабочий каталог с тем же идентификатором и ненулевой `MainPID`. Если записи ещё нет, начни с журнала `journalctl -u ship-cd.service -n 60 --no-pager`.

**Критерий готовности** — таймер активен, ручной опрос завершился без ошибки. Пока нет запроса на публикацию, веб-процессов может не быть.

<a id="first"></a>
## 8. Запусти первую публикацию main

**GitHub → Actions → Ship CI/CD → Run workflow → main → Run workflow**. Если кнопки нет, убедись, что `release.yml` лежит в `.github/workflows/` именно в ветке по умолчанию и содержит `workflow_dispatch`. [Запуск вручную](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).

Открой запуск и последовательно проверь три задания.

1. **checks** устанавливает зависимости и запускает `python -m pytest -q checks/smoke.py` с временным PostgreSQL.
2. **production-config** отправляет по SSH конфигурацию для конкретного SHA. Приёмник кладёт её в защищённый каталог. После успешного запуска рабочую копию использует systemd.
3. **production / publish** создаёт заявку и ждёт нужный SHA на `/healthz`. Если хочется ускорить первый опрос, запусти на VPS `systemctl start ship-cd.service` после появления заявки.

**PowerShell в папке проекта.** Убедись, что GitHub и сайт показывают один и тот же коммит.

```powershell
git fetch origin main
$health = Invoke-RestMethod https://app.example.com/healthz
$health
$health.status -eq 'ok' -and $health.revision -eq (git rev-parse origin/main)
Invoke-RestMethod https://app.example.com/
```

Ожидай `True`, `Version 1` и `main`. Теперь приложение продолжит работать и после выключения компьютера.

### Зачем проверять SHA, если главная страница уже открылась?

Допустим, Nginx по ошибке всё ещё ведёт на старую версию. Страница откроется, и HTTP-код будет `200`. Даже запрос к БД может пройти успешно. Именно поэтому при запуске `deploy.py` передаёт новому процессу `SHIP_REVISION`, а приложение возвращает это значение через `/healthz`.

В `app/main.py` сначала выполняется `SELECT 1`. Если подключение удалось, сервер отдаст ответ такого вида.

```json
{"status":"ok","revision":"a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2"}
```

Скрипт на VPS проверяет новую копию дважды. До переключения он обращается прямо на локальный порт, после переключения — по публичному адресу через Nginx. Затем GitHub проверяет результат из внешней сети. Так можно отличить проблему запуска приложения от ошибки маршрутизации.

В демо `SELECT 1` подтверждает доступ к БД. Для приложения с задачами добавь проверку существования нужной таблицы, например `SELECT id FROM task LIMIT 0`, если таблица называется `task`. Тогда отсутствие таблицы или колонки `id` обнаружится до переключения сайта.

<a id="preview"></a>
## 9. Проверь стенд и автоматическое слияние

**Сначала создай видимое изменение.** На компьютере из чистой рабочей копии выполни команды.

```powershell
git switch main
git pull --ff-only origin main
git switch -c release-002
```

В `app/main.py` измени только текст `Version 1` на `Version 2`. Далее отправь ветку.

```powershell
git add app/main.py
git commit -m "Show Version 2 on preview"
git push -u origin release-002
```

Дождись зелёных **checks** и **preview / publish**. В сводке задания будет ссылка. Проверь обе версии рядом.

```powershell
Invoke-RestMethod https://app.example.com/
Invoke-RestMethod https://release-002.app.example.com/
$preview = Invoke-RestMethod https://release-002.app.example.com/healthz
$preview.status -eq 'ok' -and $preview.revision -eq (git rev-parse HEAD)
```

| Когда проверяешь | Основной адрес | Стенд |
| --- | --- | --- |
| Перед PR | `Version 1 · main` | `Version 2 · release-002` |
| Пока PR в Draft | `Version 1 · main` | Доступен для тестов |
| После выпуска и уборки | `Version 2 · main` | Короткий адрес отдаёт 404 |

**Теперь выпусти проверенный код.**

1. В GitHub открой **Pull requests → New pull request**, выбери `base: main` и `compare: release-002`. Начни с **Create draft pull request**, чтобы оставить время на ручные тесты.
2. Когда будешь готов выпустить версию, нажми **Ready for review**. Обычный PR сразу запускает этот сценарий. Кнопку Merge вручную нажимать не нужно.
3. Задание `merge` проверяет результат предполагаемого слияния, SHA стенда, базовую ветку и состояние PR. Затем вызывает API слияния. Если `main` успела измениться, обнови ветку и пройди проверки ещё раз.
4. После слияния запускается отдельный workflow для `main` через `workflow_dispatch`. Это важно, поскольку push от встроенного `GITHUB_TOKEN` обычно не создаёт ещё один запуск. [Правила запуска GitHub Actions](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow).
5. Дождись **production / publish** и **stop-preview**. Повтори проверку из шага 8. У слияния собственный SHA. Сравнивай прод с `origin/main`, а не с последним коммитом релизной ветки.

**Как убрать стенд без выпуска.** Закрой PR без слияния либо удали ненужную удалённую ветку. При следующей сверке сервер уберёт процесс и маршрут. Проверяй `curl.exe -I https://app.example.com/release-002/`. После удаления ожидается 404. DNS-запись по-прежнему может разрешаться. Данные `ship_preview` останутся для следующих релизов. Повторный запуск workflow для существующей ветки вернёт стенд.

**Практическое ограничение.** Одновременно доступны два стенда. Допустимы `release-1`, `release-002`, `release-0.0.2` и другие варианты с одной, двумя или тремя группами по 1–6 цифр. Используй тестовые учётные записи. Каждый стенд получает отдельный `APP_SECRET`, общими остаются данные в PostgreSQL. Отправку писем и внешние интеграции отключи в приложении при непустом `SHIP_PREVIEW`.

<a id="adapt"></a>
## 10. Как перенести схему в свой проект

**Для существующего репозитория** сгенерируй пример из шага 2 в отдельной папке с реальными `--repo` и `--domain`. Пропусти `git init`, `remote add` и первый push из примера. Работай с копией своего приложения на отдельной ветке. Сначала собери и проверь инфраструктуру, затем включай публикацию.

### Какие файлы взять

1. Скопируй `ops/` и оба файла `.github/workflows/` через сравнение. Если похожие файлы уже есть, совмести настройки вручную. Не перезаписывай работающий деплой. Учти, что один только push в `main` с активным workflow начнёт публикацию.
2. Объедини зависимости, правила `.gitignore` и `.gitattributes`. Сохрани LF для сценариев Linux. Собственные обработчики, модели и данные оставь в своём проекте.
3. Перенеси в приложение проверку `/healthz`, адаптируй тесты и перечисленные ниже точки входа. На каждый пользовательский сценарий добавь проверки своей бизнес-логики.
4. Подготовь из проверенной копии сервер и окружение GitHub по шагам 3–7. При первом подключении удобнее установить файлы инфраструктуры с проверенного коммита до активации workflow. В уже действующем приложении сначала прогони процедуру на отдельном тестовом домене.
5. Если хочешь сначала включить только CI, установи `if: ${{ false }}` на уровне заданий `preview`, `merge`, `production-config` и `stop-preview` вместо их условий. Задание `production` зависит от `production-config`. Верни исходные условия перед включением деплоя. Для первого прогона используй шаги 8–9.

| Часть твоего проекта | Где поменять | Что проверить |
| --- | --- | --- |
| Код находится в `src/` | `checkout()` в `ops/deploy.py` | Копируются все нужные каталоги. Включи шаблоны, статику и конфиги без секретов |
| Приложение запускается через `src.api:app` | `ExecStart` в `ops/ship-web@.service` | Uvicorn слушает `127.0.0.1`, использует `SHIP_PORT` и запускается из корня релиза |
| Свои тесты и сборка | `checks` в `release.yml` и `requirements-ci.txt` | CI проверяет те же зависимости, что устанавливаются на сервере |
| Своя схема БД | `create-databases.sql`, `prepare_preview()`, `deploy()` и код приложения | Заполни схему отдельно для CI, тестового и боевого окружений |
| Секреты почты или внешних API | Блок `env` шага передачи в задании `production-config`, список `keys` в `release.yml` и `FIELDS` в `runtime_config.py` | Для каждого нового параметра задай свою проверку. Сейчас формат из 64 hex-символов проверяется для всех полей |
| Иной путь вместо `/` или `/healthz` | `verify()` в `deploy.py`, оба YAML и тесты | Проверяй и HTTP-код, и точный SHA. Убери зависимость от страницы логина, если она требует сессию |
| Приватный репозиторий | `branch_heads()`, `github()` и `checkout()` в `deploy.py` | Нужна отдельная аутентификация VPS для чтения Git и API Deployments. В комплекте реализован публичный вариант |

**Пример для привычного FastAPI с `main.py` в корне.** В `checkout()` замени строку копирования каталога `app` следующим фрагментом. Оставь ниже цикл выставления прав. Укажи только реально существующие каталоги.

```python
for name in ("application", "infrastructure", "presentation", "templates", "static"):
    shutil.copytree(source / name, dest / name)
for name in ("main.py", "config.py"):
    shutil.copyfile(source / name, dest / name)
```

В `ship-web@.service` замени `app.main:app` на `main:app`. В тесте замени импорт на `from main import app`. Если твой фреймворк отличается, сохрани общий контракт сервера.

- Процесс запускается в каталоге релиза, слушает `127.0.0.1:$SHIP_PORT` и читает переменные окружения.
- Публичный `GET /healthz` проверяет БД и возвращает ровно `{"status":"ok","revision":"<полный SHIP_REVISION>"}`. Секреты и подробные исключения остаются вне ответа.
- `SHIP_PREVIEW` содержит имя ветки на стенде и пустую строку в production. `HOST` содержит публичный HTTPS-адрес. Установи для сессионных cookie область своего хоста, чтобы браузер не отправлял их соседним стендам.
- Файлы релиза заменяются целиком. Загрузки пользователей храни отдельно. При включённом `ProtectSystem=strict` приложению нужен специально разрешённый каталог записи или внешнее хранилище.
- Для Node.js, Django или другой платформы адаптируй зависимости, тесты, запуск и проверку состава релиза. Например, если CI создаёт `dist/`, серверу нужно отдельно передать проверенный артефакт этого SHA. Этот шаблон забирает только файлы из Git.

**Несколько проектов на одном VPS.** Задай второй проекту собственные пути в `/etc`, `/opt`, `/var/lib`, имена сервисов, пользователя SSH, роли и базы, Nginx-конфиги, домен и диапазон портов. Список занятых портов формируется по состоянию конкретного проекта. Запуск двух копий с одинаковыми параметрами приведёт к конфликту.

### Зависимости и миграции

Прод и стенды используют общую Python-среду в примере. Перед изменением пакетов подготовь отдельную проверенную среду и план переключения, проверь совместимость других активных релизов. Лишь после установки зависимостей обнови серверную копию `requirements-web.txt`. Для воспроизводимой сборки зафиксируй также транзитивные зависимости.

Автоматических миграций в комплекте нет. Сперва проверь изменения на отдельной копии данных. Сделай резервную копию, проверь восстановление, подготовь совместимое расширение схемы и только потом обнови приложение. Удаляй старые столбцы, когда предыдущая версия больше не нужна. Одновременные стенды должны понимать одну схему. Для несовместимых миграций понадобится отдельная тестовая база.

<a id="help"></a>
## 11. Если что-то пошло не так

**Сначала открой первое красное задание в GitHub Actions.** Определи, какая часть цепочки не завершилась. Дальше проверь на VPS только соответствующий этап.

```bash
systemctl list-timers ship-cd.timer
journalctl -u ship-cd.service -n 60 --no-pager
systemctl list-units 'ship-web@*'
nginx -t
df -h /opt/ship
certbot certificates
```

После успешного запуска можно сопоставить ветку, сервис и порт, не открывая файлы с секретами. Для основного сайта замени `release-002` на `main`.

```bash
branch=release-002
state="/var/lib/ship-cd/$branch.json"
jq '{sha, instance, port}' "$state"
unit=$(jq -r '.instance' "$state")
port=$(jq -r '.port' "$state")
journalctl -u "ship-web@$unit.service" -n 40 --no-pager
curl -fsS "http://127.0.0.1:$port/healthz"
curl -fsS https://release-002.app.example.com/healthz
```

| Симптом | Что проверить и сделать |
| --- | --- |
| Нет запуска | Проверь имя ветки, `on` в `release.yml`, разрешение Actions и отсутствие `[skip ci]` |
| `checks` упал | Первый упавший тест, зависимости, запуск PostgreSQL, наличие схемы в чистой базе CI |
| `403` при публикации или слиянии | Настройки Actions, права в YAML, правила `main`, обязательные ревью и разрешение merge-коммитов. Проверь доступ `deployments: write` у вызывающего и вызываемого workflow |
| Ошибка ключа SSH | Сверь комментарий публичного ключа, пользователя `ship-config`, переносы строк приватного ключа и доверенный ключ хоста. Не отключай проверку сервера |
| `Missing production environment secrets` | Открой `production → Environment secrets`, сверь имена, доступ ветки `main` и формат значений |
| `Timeout` в `publish` | Проверь таймер и журнал, доступ VPS к GitHub, DNS, порты 80/443, выдачу сертификата и совпадение SHA. После устранения запусти workflow заново для свежей заявки |
| Локально `/healthz` отвечает, снаружи ошибка | Сверь `server_name`, `proxy_pass`, публичный DNS, цепочку сертификата и порт Nginx |
| `502` либо `Health check failed` | Проверь `ExecStart`, импорт приложения, таблицы и учётные данные БД. Нужен также успешный `GET /` |
| `Web dependencies changed` | Подготовь проверенное окружение и синхронизируй список пакетов согласно шагу 10 |
| Два занятых стенда или мало места | Закрой ненужный PR. Порог блокировки деплоя — менее 150 МиБ свободного места |
| PR уже слит, но прод старый | Сначала сравни `origin/main` и `/healthz`. Проверь отдельный запуск для `main`, при необходимости запусти его вручную. Второе слияние не требуется |

**Если нужно поставить публикации на паузу**, выполни `systemctl stop ship-cd.timer`. Это оставит работающие сайты включёнными и позволит завершиться текущему заданию. Возобнови опрос командой `systemctl start ship-cd.timer`. Если заявка успела истечь, повтори запуск workflow.

**Если уже опубликованный релиз оказался неудачным**, создай новую ветку от свежей `main`. Команды ниже предполагают, что проблемное изменение пришло через merge-коммит с первым родителем `main`. Сначала посмотри историю и выбери правильный SHA. Для обычного коммита используй `git revert SHA` без `-m 1`.

```powershell
git switch main
git pull --ff-only origin main
git log --first-parent --oneline -10
git switch -c release-099
git revert -m 1 SHA_ПРОБЛЕМНОГО_MERGE
git push -u origin release-099
```

Выбери свободный номер релиза, проверь исправленный стенд и открой PR. Откат кода не восстанавливает удалённые данные.

### Когда настройка закончена

- [ ] Падение теста останавливает публикацию. Проверяй это в отдельной релизной ветке без открытого обычного PR.
- [ ] Один и тот же поддомен показывает обновлённый SHA после второго push.
- [ ] До слияния в проде старая версия, на стенде новая.
- [ ] После PR `/healthz` продакшена совпадает с `origin/main`.
- [ ] Короткий адрес закрытого стенда отдаёт 404, тестовая база доступна следующему релизу.
- [ ] Установленные службы стартуют после перезагрузки, сертификаты продлеваются, резервные копии БД проверены.
