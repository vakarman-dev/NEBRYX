"""Page builders. Keep network, package resolution and disk I/O in the shared API."""
import json

from PySide6.QtWidgets import QFileDialog, QLineEdit, QPlainTextEdit, QSpinBox

from nebryx_cli import api
from .theme import icon
from .widgets import box, button, card, combo, details, label, row


def columns(window, *widgets):
    strip = box("columns", horizontal=True, gap=20)
    window.fit_columns(strip)
    for widget in widgets:
        strip.layout().addWidget(widget, 1)
    window.add(strip)


def scopes(tr):
    return [("", tr("Автовыбор", "Automatic")), ("--user", tr("Пользователь", "User")),
            ("--system", tr("Система", "System"))]


def overview(window):
    tr, theme = window.tr_text, window.theme

    def shortcut(key, title, caption):
        panel = box("card", pad=(20, 18, 18, 12), gap=10)
        panel.setMinimumHeight(152)
        glyph = label("", wrap=False)
        glyph.setPixmap(icon(key, theme).pixmap(26, 26))
        panel.layout().addWidget(glyph)
        panel.layout().addStretch()
        panel.layout().addWidget(label(title, 19, bold=True))
        foot = box(horizontal=True, gap=6)
        foot.layout().addWidget(label(caption, 13, "muted"), 1)
        foot.layout().addWidget(button(tr("Открыть", "Open"), lambda: window.navigate(key), name=title))
        panel.layout().addWidget(foot)
        return panel

    def render(data):
        unknown = tr("Не определено", "Unknown")

        def get(key):
            value = data.get(key)
            if value == "Нет записей":
                return tr(value, "No records")
            return unknown if not value or value in {"unknown", "не определено"} else value

        window.system = get("os")
        window.platform.setText(window.system)
        columns(window,
                card(theme, "overview", tr("Система", "System"), get("os"), get("kernel")),
                card(theme, "gpu", tr("Видеокарта", "Graphics"), get("gpu"), "CPU · " + get("cpu")),
                card(theme, "drivers", tr("Оперативная память", "Memory"), get("memory"),
                     tr("Диск", "Storage") + " · " + get("storage")))
        window.section(tr("Быстрые действия", "Quick actions"))
        columns(window,
                shortcut("updates", tr("Проверить обновления", "Check for updates"),
                         tr("Предварительный список пакетов", "Preview packages")),
                shortcut("drivers", tr("Найти драйверы", "Find drivers"),
                         tr("Проверить PCI ID и ядро", "Check PCI IDs and kernel")),
                shortcut("diagnostics", tr("Диагностика", "Diagnostics"),
                         tr("Проверить систему и источники", "Check system and sources")))
        window.section(tr("Источники пакетов", "Package sources"))
        captions = {"APT": tr("Репозитории Debian", "Debian repositories"),
                    "Pacman": tr("Системные репозитории", "System repositories"),
                    "Flathub": tr("Пользовательская и системная области", "User and system scopes"),
                    "AUR": tr("Сторонние сборки. Проверьте PKGBUILD", "Third-party builds. Review PKGBUILD")}
        for source in api.sources():
            enabled = source in window.config["sources"]
            window.add(row(theme, "packages", source, captions[source],
                           tr("Включён", "Enabled") if enabled else tr("Выключен", "Disabled")))
        if not api.sources():
            window.add(row(theme, "alert", tr("Нет доступных источников", "No available sources")))
        window.add(row(theme, "history", tr("Последние операции", "Recent operations"), get("last"),
                       action=button(tr("История", "History"), lambda: window.navigate("history"))))

    window.read(api.overview, render)


def clear(layout):
    while layout.count():
        widget = layout.takeAt(0).widget()
        widget.hide()
        widget.deleteLater()


def page_results(window, target, items, render, start=0):
    """Bound the number of Qt controls, even for a whole distro's inventory."""
    tr, layout = window.tr_text, target.layout()
    clear(layout)
    if not items:
        layout.addWidget(row(window.theme, "search", tr("Нет записей", "No results")))
        return
    step = 25
    if len(items) > step:
        paging = box(horizontal=True)
        for offset, title in [(-step, tr("Назад", "Previous")), (step, tr("Далее", "Next"))]:
            index = start + offset
            move = button(title, lambda i=index: page_results(window, target, items, render, i))
            move.setEnabled(0 <= index < len(items))
            paging.layout().addWidget(move)
        paging.layout().addWidget(label(f"{start + 1}–{min(start + step, len(items))} / {len(items)}"), 1)
        layout.addWidget(paging)
    for item in items[start:start + step]:
        layout.addWidget(render(item))
    window.scroll.verticalScrollBar().setValue(0)


def packages(window):
    tr, theme = window.tr_text, window.theme
    search = box("row", horizontal=True, pad=(12, 4, 6, 4))
    query = QLineEdit()
    query.setMaxLength(256)
    query.setPlaceholderText(tr("Поиск по названию или идентификатору…", "Search by name or ID…"))
    query.setAccessibleName(tr("Поиск пакетов", "Search packages"))
    query.addAction(icon("search", theme), QLineEdit.ActionPosition.LeadingPosition)
    search.layout().addWidget(query, 1)
    search.layout().addWidget(button(tr("Найти", "Search"), lambda: submit(), "primary"))
    window.add(search)
    filters = box(horizontal=True)
    source = combo(tr("Источник", "Source"),
                   [("", tr("Все источники", "All sources"))] + [(s, s) for s in api.sources()])
    scope = combo(tr("Область Flatpak", "Flatpak scope"), scopes(tr), window.config["scope"])
    scope.setVisible(source.currentData() == "Flathub")
    source.currentIndexChanged.connect(lambda: scope.setVisible(source.currentData() == "Flathub"))
    filters.layout().addWidget(source)
    filters.layout().addWidget(scope)
    filters.layout().addWidget(button(tr("Установленные", "Installed"), lambda: submit(True), "filter"))
    filters.layout().addStretch()
    window.add(filters)
    window.section(tr("Результаты поиска", "Search results"))
    results = box()
    window.add(results)

    def about_package(ref, local):
        def show(info):
            caption = "\n".join(f"{key}    {value or '—'}" for key, value in [
                ("ID", info.id), (tr("Источник", "Source"), info.source),
                (tr("Область", "Scope"), info.scope), (tr("Данные", "Origin"), info.origin),
                (tr("Установлен", "Installed"), info.installed), (tr("Доступен", "Candidate"), info.candidate)])
            remove = local or bool(info.installed)
            verb = tr("Удалить", "Remove") if remove else tr("Установить", "Install")
            if details(window, info.name, caption, verb + " · " + tr("План", "Preview"), symbol="packages"):
                args = ["remove" if remove else "install", ref.id]
                # Other Flatpak remotes are visible in local inventory too.
                if not (remove and ref.scope and ref.origin != "flathub"):
                    args.append("--" + ref.source.lower())
                if ref.scope:
                    args.append(ref.scope)
                window.plan(args)
        if local:
            show(ref)
        else:
            window.read(lambda: api.info(ref), show)

    def submit(local=False):
        term = query.text().strip()
        if not term and not local:
            query.setFocus()
            return
        src = source.currentData()
        area = scope.currentData() if src == "Flathub" else ""
        clear(results.layout())

        def work():
            if local:
                refs, errors = api.installed(src, area)
                return [p for p in refs if term.casefold() in f"{p.id} {p.name}".casefold()], errors
            return api.search(term, src, area)

        def render(result):
            refs, errors = result
            if errors:
                window.message("alert", tr("Поиск неполный", "Incomplete search"), "\n".join(errors),
                               button(tr("Повторить", "Retry"), lambda: window.read(work, render)))
            if refs or not errors:
                def make(ref):
                    origin = ref.origin if ref.scope and ref.origin else ref.source
                    caption = " · ".join(filter(None, (ref.id, origin, ref.scope)))
                    return row(theme, "packages", ref.name, caption,
                               tr("Установлен", "Installed") if local or ref.installed else ref.candidate,
                               button(tr("Подробнее", "Details"), lambda: about_package(ref, local),
                                      name=tr("Подробнее", "Details") + " · " + ref.id))
                page_results(window, results, refs, make)

        window.read(work, render)

    query.returnPressed.connect(submit)
    query.setFocus()


def updates(window):
    tr, theme = window.tr_text, window.theme

    def render(plan):
        size = plan["size"]
        status = tr("Заблокировано", "Blocked") if plan["blocked"] else tr("Вручную", "Manual")
        if not plan["blocked"] and not plan["actionable"]:
            status = tr("Изменений нет", "No changes")
        estimate = tr("Неизвестно", "Unknown") if size is None else f"{size / 2**20:.1f} MiB"
        columns(window,
                card(theme, "updates", tr("Изменения", "Changes"), plan["count"],
                     tr("По данным менеджеров", "Reported by package managers")),
                card(theme, "storage", tr("Загрузка", "Download"), estimate, tr("Оценка", "Estimate")),
                card(theme, "shield", tr("Проверка", "Review"),
                     status,
                     tr("Проверьте удаления и удержания", "Review removals and holds")))
        window.section(tr("План обновления", "Update plan"))
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(plan["text"])
        text.setMinimumHeight(240)
        text.setAccessibleName(tr("План обновления", "Update plan"))
        window.add(text)
        if plan["blocked"]:
            window.add(row(theme, "error", tr("Операция недоступна", "Cannot proceed"), plan["blocked"],
                           action=button(tr("Повторить", "Retry"), window.refresh)))
        elif plan["actionable"]:
            window.add(row(theme, "updates", tr("Проверьте изменения", "Review changes"),
                           tr("Автоматической перезагрузки нет", "No automatic restart"),
                           action=button(tr("Применить", "Apply"),
                                         lambda: window.confirm(plan["text"], ["update"]), "primary")))

    window.read(api.update_summary, render)


def drivers(window):
    tr, theme = window.tr_text, window.theme

    def render(devices):
        if not devices:
            window.add(row(theme, "gpu", tr("Видеокарты не обнаружены", "No GPUs detected")))
        for d in devices:
            unknown = tr("Не определено", "Unknown")
            columns(window,
                    card(theme, "gpu", tr("Видеокарта", "Graphics"), d["name"] or unknown, d["pci"]),
                    card(theme, "drivers", tr("Текущий модуль", "Current module"),
                         d["module"] or unknown, d["status"]))
            window.add(row(theme, "drivers", d["candidate"] or tr("Нет проверенного пакета", "No verified package"),
                           d["origin"] or unknown))
        window.section(tr("Перед установкой", "Before installing"))
        window.add(row(theme, "alert", tr("Возможен чёрный экран", "Risk of losing video output"),
                       tr("Проверьте ядро, заголовки, Secure Boot, DKMS и доступ к TTY.",
                          "Check kernel, headers, Secure Boot, DKMS and TTY access."),
                       action=button(tr("Отчёт", "Report"), lambda: window.read(
                           api.drivers, lambda text: details(window, tr("Драйверы", "Drivers"), text)))))
        for device in devices:
            args = ["drivers", "install"]
            target = device["pci"]
            if len(devices) > 1:
                if not target:
                    continue
                args.extend(["--pci", target])
            window.add(row(theme, "shield", tr("Проверка совместимости", "Compatibility check"),
                           target or tr("План без установки", "Preview without installing"),
                           action=button(tr("Сформировать план", "Preview plan"),
                                         lambda command=args: window.plan(command), "primary",
                                         name=tr("План", "Plan") + " · " + target)))
        window.add(row(theme, "history", tr("Журнал операций", "Operation log"),
                       action=button(tr("Открыть", "Open"), lambda: window.navigate("history"))))

    window.read(api.devices, render)


def diagnostics(window):
    tr, theme = window.tr_text, window.theme

    def render(report):
        issues = sum(str(value).startswith("!") for value in report.values())
        columns(window, card(theme, "diagnostics", tr("Проверки", "Checks"), len(report),
                             tr("Только чтение", "Read only")),
                card(theme, "network", tr("Источники", "Sources"), " · ".join(api.sources()) or "—",
                     tr("Настроенные менеджеры", "Detected managers")),
                card(theme, "alert" if issues else "shield", tr("Предупреждения", "Warnings"), issues,
                     tr("Изучите результаты", "Review the results")))
        window.section(tr("Результаты", "Results"))
        for title, text in report.items():
            caption = str(text)
            glyph = "alert" if caption.startswith("!") else "check" if caption == "OK" else "diagnostics"
            window.add(row(theme, glyph, title, caption[:140] + ("…" if len(caption) > 140 else ""),
                           action=button(tr("Подробнее", "Details"),
                                         lambda t=title, c=caption: details(window, t, c))))
        window.section(tr("Обслуживание", "Maintenance"))
        window.add(row(theme, "clean", tr("Кэш пакетов", "Package cache"),
                       tr("Сначала проверьте список файлов", "Review the file list first"),
                       action=button(tr("План очистки", "Preview cleanup"), lambda: window.plan(["clean"]))))

    window.read(api.diagnostics, render)


def history(window):
    tr, theme = window.tr_text, window.theme

    def export():
        path, _ = QFileDialog.getSaveFileName(window, tr("Экспорт журнала", "Export history"),
                                              "nebryx-history.json", "JSON (*.json);;Text (*.txt)")
        if path:
            window.write(lambda: api.export_history(path), window.success)

    def render(records):
        controls = box(horizontal=True)
        choices = [("", tr("Все результаты", "All results"))]
        choices += [(status, status) for status in sorted({r["status"] for r in records})]
        state = combo(tr("Статус", "Status"), choices)
        controls.layout().addWidget(state)
        controls.layout().addStretch()
        controls.layout().addWidget(button(tr("Экспорт журнала", "Export history"), export))
        window.add(controls)
        window.section(tr("Последние операции", "Recent operations"))
        results = box()
        window.add(results)

        def make(record):
            text = json.dumps(record, ensure_ascii=False, indent=2)
            return row(theme, "history", f'{record["action"]} · {record["backend"]}',
                       f'{record["time"]} · {record["id"]}', record["status"],
                       button(tr("Журнал", "Log"), lambda: details(window, record["id"], text, symbol="history")))

        def select():
            status = state.currentData()
            page_results(window, results, [r for r in records if not status or r["status"] == status], make)

        state.currentIndexChanged.connect(select)
        select()

    window.read(api.history, render)


def backup(window):
    tr, theme = window.tr_text, window.theme

    def export(kind):
        path, _ = QFileDialog.getSaveFileName(window, tr("Экспорт", "Export"),
                                              f"nebryx-{kind}.json", "JSON (*.json)")
        if path:
            window.write(lambda: api.backup(kind, path), window.success)

    def restore():
        path, _ = QFileDialog.getOpenFileName(window, tr("Восстановление", "Restore"), "", "JSON (*.json)")
        if path:
            window.plan(["backup", "restore", path])

    def render(status):
        columns(window,
                card(theme, "backup", tr("Снимки", "Snapshots"), status,
                     tr("Доступность зависит от настройки системы", "Requires system configuration")),
                card(theme, "lock", tr("Настройки NEBRYX", "NEBRYX settings"), tr("Экспорт JSON", "JSON export"),
                     tr("Без паролей и токенов", "No passwords or tokens")))
        window.section(tr("Безопасные операции", "Safe operations"))
        window.add(row(theme, "packages", tr("Экспорт списка пакетов", "Export package list"),
                       tr("Список версий, без копии системы", "Package versions only"),
                       action=button(tr("Экспорт", "Export"), lambda: export("packages"))))
        window.add(row(theme, "settings", tr("Экспорт конфигурации", "Export settings"),
                       action=button(tr("Экспорт", "Export"), lambda: export("config"))))
        window.add(row(theme, "history", tr("Восстановление", "Restore"),
                       tr("Проверка файла и предварительный план", "Validate the file and preview changes"),
                       action=button(tr("Выбрать файл", "Select file"), restore)))

    window.read(api.snapshots, render)


def settings(window):
    tr, theme, config = window.tr_text, window.theme, window.config
    window.section(tr("Внешний вид", "Appearance"))
    controls = {}

    def add(key, symbol, title, choices):
        control = combo(title, choices, config[key])
        controls[key] = control
        window.add(row(theme, symbol, title, action=control))

    add("theme", "settings", tr("Тема", "Theme"), [("system", tr("Системная", "System")),
        ("dark", tr("Тёмная", "Dark")), ("light", tr("Светлая", "Light"))])
    add("language", "info", tr("Язык", "Language"), [("ru", "Русский"), ("en", "English")])
    add("large_text", "overview", tr("Размер текста", "Text size"),
        [(False, tr("Обычный", "Normal")), (True, tr("Крупный", "Large"))])
    window.section(tr("Источники и журнал", "Sources and history"))
    enabled = {}
    for source in api.sources():
        state = combo(source, [(True, tr("Включён", "Enabled")), (False, tr("Выключен", "Disabled"))],
                      source in config["sources"])
        enabled[source] = state
        window.add(row(theme, "packages", source, action=state))
    add("scope", "network", tr("Область Flatpak", "Flatpak scope"), scopes(tr))
    limit = QSpinBox()
    limit.setRange(10, 500)
    limit.setValue(config["history_limit"])
    limit.setAccessibleName(tr("Число записей журнала", "History length"))
    window.add(row(theme, "history", tr("Число записей журнала", "History length"), action=limit))

    def save():
        value = {key: control.currentData() for key, control in controls.items()}
        selected = [s for s, control in enabled.items() if control.currentData()]
        if enabled and not selected:
            window.message("alert", tr("Выберите хотя бы один источник", "Select at least one source"))
            return
        # Preserve preferences for managers absent on this machine.
        selected.extend(s for s in config["sources"] if s not in enabled)
        value.update(sources=selected, history_limit=limit.value())

        def saved(_):
            window.configure(value)
            window.message("check", window.tr_text("Настройки сохранены", "Settings saved"))

        window.write(lambda: api.save_settings(value), saved)

    footer = box(horizontal=True)
    footer.layout().addWidget(button(tr("О программе", "About"), window.about))
    footer.layout().addStretch()
    footer.layout().addWidget(button(tr("Сохранить", "Save"), save, "primary"))
    window.add(footer)


PAGES = {
    "overview": (("Обзор", "Overview"), ("Состояние компьютера и быстрые действия", "System and quick actions"), overview),
    "packages": (("Программы", "Packages"), ("Один поиск по доступным источникам пакетов", "Search across package sources"), packages),
    "updates": (("Обновления", "Updates"), ("Проверьте изменения перед установкой", "Review changes before installing"), updates),
    "drivers": (("Драйверы", "Drivers"), ("Обнаружение оборудования и совместимых пакетов", "Detect hardware and compatible packages"), drivers),
    "diagnostics": (("Диагностика", "Diagnostics"), ("Проверки системы без автоматического изменения", "Read-only system checks"), diagnostics),
    "history": (("История", "History"), ("Журнал действий и результатов", "Operations and results"), history),
    "backup": (("Восстановление", "Recovery"), ("Контрольные точки и экспорт конфигураций", "Snapshots and configuration export"), backup),
    "settings": (("Настройки", "Settings"), ("Источники, язык и оформление", "Sources, language and appearance"), settings),
}
