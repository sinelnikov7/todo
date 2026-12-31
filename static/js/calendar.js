import {api} from './api.js'

const months = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
    'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']
const statusHints = ['Есть задачи в ожидании', 'Все задачи выполнены', 'Есть отменённые задачи']
const weekdays = ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб']

function addDays(date, count) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate() + count)
}

function monday(date) {
    return addDays(date, -((date.getDay() + 6) % 7))
}

export function daysInMonth(year, month) {
    return new Date(year, month, 0).getDate()
}

// Use local calendar dates, without converting midnight to UTC.
function dateKey(date) {
    return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
        .map(n => String(n).padStart(2, '0')).join('-')
}

function localDate(key) {
    const [y, m, d] = key.split('-').map(Number)
    return new Date(y, m - 1, d)
}

function initialDate() {
    const year = Number(localStorage.getItem('selected_year'))
    const month = Number(localStorage.getItem('selected_month'))
    const day = Number(localStorage.getItem('selected_day'))
    if ([year, month, day].every(Number.isInteger) && year >= 1000 && year <= 9999 &&
        month >= 1 && month <= 12 && day > 0 && day <= daysInMonth(year, month)) {
        return new Date(year, month - 1, day)
    }
    return new Date()
}

function choice(value, label, active) {
    const button = document.createElement('button')
    button.value = value
    button.textContent = label
    button.setAttribute('aria-pressed', active)
    return button
}

function bindDateScroll(track, compact) {
    let drag
    let wheelTimer

    // Horizontal swipes use the browser's own scrolling and momentum.
    // Also let vertical drags and mouse users move the same strip.
    track.onpointerdown = event => {
        if (!compact() || !event.isPrimary || event.button !== 0) return
        drag = {id: event.pointerId, x: event.clientX, y: event.clientY,
            left: track.scrollLeft, time: event.timeStamp, speed: 0}
    }
    track.onpointermove = event => {
        if (drag?.id !== event.pointerId) return
        if (!drag.axis) {
            const dx = Math.abs(event.clientX - drag.x)
            const dy = Math.abs(event.clientY - drag.y)
            if (Math.max(dx, dy) < 8) return
            if (dx >= dy && event.pointerType === 'touch') {
                drag = null
                return
            }
            drag.axis = dx >= dy ? 'clientX' : 'clientY'
            drag.origin = dx >= dy ? drag.x : drag.y
            track.setPointerCapture(event.pointerId)
            track.classList.add('dragging')
        }
        const before = track.scrollLeft
        track.scrollLeft = drag.left + drag.origin - event[drag.axis]
        const elapsed = Math.max(1, event.timeStamp - drag.time)
        drag.speed = (track.scrollLeft - before) / elapsed
        drag.time = event.timeStamp
    }
    track.onpointerup = track.onpointercancel = event => {
        if (drag?.id !== event.pointerId) return
        track.classList.remove('dragging')
        if (drag.axis && event.type === 'pointerup' && event.timeStamp - drag.time < 80 &&
            !matchMedia('(prefers-reduced-motion: reduce)').matches) {
            track.scrollBy({left: drag.speed * 160, behavior: 'smooth'})
        }
        drag = null
    }
    track.onwheel = event => {
        if (!compact() || event.ctrlKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return
        const unit = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 :
            event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? track.clientWidth : 1
        event.preventDefault()
        track.classList.add('wheeling')
        track.scrollLeft += event.deltaY * unit
        clearTimeout(wheelTimer)
        wheelTimer = setTimeout(() => track.classList.remove('wheeling'), 120)
    }
}

function bindTaskDays(choose) {
    const dialog = document.querySelector('#days_dialog')
    const list = document.querySelector('#days_list')
    const message = document.querySelector('#days_message')
    const retry = document.querySelector('#days_retry')
    const template = document.querySelector('#day_row')
    const plural = new Intl.PluralRules('ru')
    const forms = {one: 'задача', few: 'задачи', many: 'задач'}
    const weekday = new Intl.DateTimeFormat('ru-RU', {weekday: 'long'})
    const fullDate = new Intl.DateTimeFormat('ru-RU', {dateStyle: 'full'})
    let revision = 0

    function render(days) {
        const selected = document.querySelector('#render_date').dateTime
        const content = document.createDocumentFragment()
        let group
        let previousMonth
        for (const {date, task_count: count, status} of days) {
            const day = localDate(date)
            const month = months[day.getMonth()] + ' ' + day.getFullYear()
            if (previousMonth !== month) {
                previousMonth = month
                group = document.createElement('section')
                const heading = document.createElement('h3')
                heading.textContent = month
                group.append(heading)
                content.append(group)
            }
            const row = template.content.firstElementChild.cloneNode(true)
            row.value = date
            row.dataset.status = status
            row.title = statusHints[status]
            if (date === selected) row.setAttribute('aria-current', 'true')
            const time = row.querySelector('time')
            time.dateTime = date
            time.textContent = day.getDate()
            row.querySelector('.weekday').textContent = weekday.format(day)
            const total = count + ' ' + forms[plural.select(count)]
            row.querySelector('.day-count').textContent = total
            row.setAttribute('aria-label', fullDate.format(day) + ', ' + total + ', ' + statusHints[status])
            group.append(row)
        }
        list.replaceChildren(content)
        list.scrollTop = 0
    }

    async function load() {
        const current = ++revision
        list.replaceChildren()
        retry.hidden = true
        message.textContent = 'Загружаем даты…'
        try {
            const days = await api.taskDays()
            if (current !== revision || !dialog.open) return
            render(days)
            message.textContent = days.length ? '' : 'У вас пока нет задач.'
        } catch (error) {
            if (current !== revision || !dialog.open) return
            message.textContent = 'Не удалось загрузить даты. ' + error.message
            retry.hidden = false
        }
    }

    document.querySelector('#task_days').onclick = () => {
        dialog.showModal()
        load()
    }
    retry.onclick = load
    dialog.querySelector('.close').onclick = () => dialog.close()
    list.onclick = event => {
        const row = event.target.closest('button')
        if (!row) return
        dialog.close()
        choose(localDate(row.value))
    }
}

export function initCalendar(onSelect) {
    const calendar = document.querySelector('.calendar')
    const mobile = matchMedia('(max-width: 820px)')
    const compact = () => mobile.matches && !calendar.classList.contains('expanded')
    const viewport = document.querySelector('#month_grid')
    const track = viewport.querySelector('.date-track')
    const grid = document.querySelector('#render_day')
    const picker = document.querySelector('#period_picker')
    const period = document.querySelector('#period')
    const year = document.querySelector('#year')
    const monthList = document.querySelector('#select_month')
    const expand = document.querySelector('#expand')
    const heading = document.querySelector('#render_date')
    const error = document.querySelector('#calendar_error')
    let selected
    let markers = {}
    let range
    let revision = 0

    function renderMarkers() {
        for (const button of grid.children) {
            const status = markers[button.value]
            if (status == null) {
                delete button.dataset.status
                button.removeAttribute('title')
            } else {
                button.dataset.status = status
                button.title = statusHints[status]
            }
        }
    }

    async function refreshMarkers() {
        const current = ++revision
        const first = grid.firstElementChild.value
        const last = grid.lastElementChild.value
        // The first and last supported years can have adjacent days outside the picker range.
        const start = first.length === 10 ? first : '1000-01-01'
        const end = last.length === 10 ? last : '9999-12-31'
        range = {start, end}
        error.textContent = ''
        try {
            const result = await api.calendar(start, end)
            if (current !== revision) return
            markers = result
        } catch {
            if (current !== revision) return
            markers = {}
            range = null
            error.textContent = 'Не удалось загрузить отметки задач.'
        }
        renderMarkers()
    }

    function showPicker(visible) {
        period.setAttribute('aria-expanded', visible)
        picker.hidden = !visible
        viewport.hidden = visible
        expand.hidden = visible
        year.value = selected.getFullYear()
        if (visible) year.select()
    }

    function choose(date, keepPosition = false) {
        const y = date.getFullYear()
        const m = date.getMonth()
        const d = date.getDate()
        if (y < 1000 || y > 9999) return
        selected = date
        showPicker(false)
        localStorage.setItem('selected_year', y)
        localStorage.setItem('selected_month', m + 1)
        localStorage.setItem('selected_day', d)
        const label = date.toLocaleDateString('ru-RU', {weekday: 'long', month: 'long', day: 'numeric'})
        heading.dateTime = dateKey(date)
        heading.textContent = label[0].toUpperCase() + label.slice(1) + ' ' + y
        if (keepPosition) {
            for (const button of grid.children) button.setAttribute('aria-pressed', button.value === heading.dateTime)
            if (!range) refreshMarkers()
        } else {
            renderDays()
        }
        onSelect(heading.dateTime)
    }

    function renderDays() {
        const strip = compact()
        const y = selected.getFullYear()
        const m = selected.getMonth()
        document.querySelector('#month_label').textContent = months[m] + ' ' + y
        monthList.replaceChildren(...months.map((name, i) => choice(i, name.slice(0, 3), i === m)))

        const first = new Date(y, m, 1)
        const start = strip ? first : monday(first)
        const offset = (first.getDay() + 6) % 7
        const days = daysInMonth(y, m + 1)
        const size = strip ? days : Math.ceil((offset + days) / 7) * 7
        const today = dateKey(new Date())
        const labels = []
        const buttons = Array.from({length: size}, (_, i) => {
            const item = addDays(start, i)
            if (strip || i < 7) {
                const label = document.createElement('span')
                label.textContent = weekdays[item.getDay()]
                labels.push(label)
            }
            const key = dateKey(item)
            const button = choice(key, item.getDate(), key === heading.dateTime)
            button.classList.toggle('outside', item.getMonth() !== m)
            button.setAttribute('aria-label', item.toLocaleDateString('ru-RU', {dateStyle: 'full'}))
            if (key === today) button.setAttribute('aria-current', 'date')
            return button
        })
        viewport.querySelector('.week').replaceChildren(...labels)
        grid.replaceChildren(...buttons)
        if (strip) {
            const weekStart = selected.getDate() - 1 - (selected.getDay() + 6) % 7
            track.scrollLeft = Math.max(0, weekStart) * track.clientWidth / 7
        }
        renderMarkers()
        if (!range || buttons[0].value < range.start || buttons[size - 1].value > range.end) refreshMarkers()
    }

    function changeMonth(y, m) {
        const day = Math.min(selected.getDate(), daysInMonth(y, m + 1))
        choose(new Date(y, m, day))
    }

    period.onclick = () => showPicker(picker.hidden)
    document.querySelector('#prev').onclick = () => changeMonth(selected.getFullYear(), selected.getMonth() - 1)
    document.querySelector('#next').onclick = () => changeMonth(selected.getFullYear(), selected.getMonth() + 1)
    document.querySelector('#prev_year').onclick = () => year.stepDown()
    document.querySelector('#next_year').onclick = () => year.stepUp()
    document.querySelector('#today').onclick = () => choose(new Date())
    year.required = true
    year.onkeydown = event => {
        if (event.key === 'Enter' && year.reportValidity()) changeMonth(year.valueAsNumber, selected.getMonth())
        if (event.key === 'Escape') showPicker(false)
    }
    monthList.onclick = event => {
        if (event.target.matches('button') && year.reportValidity()) {
            changeMonth(year.valueAsNumber, Number(event.target.value))
        }
    }
    bindDateScroll(track, compact)
    bindTaskDays(choose)
    grid.onclick = event => {
        if (!event.target.matches('button')) return
        choose(localDate(event.target.value), compact())
        grid.querySelector('[aria-pressed=true]').focus({preventScroll: true})
    }
    expand.onclick = () => {
        const expanded = calendar.classList.toggle('expanded')
        expand.setAttribute('aria-expanded', expanded)
        expand.textContent = expanded ? 'Свернуть' : 'Весь месяц'
        renderDays()
    }
    choose(initialDate())
    mobile.addEventListener('change', renderDays)
    return refreshMarkers
}
