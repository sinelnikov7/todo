import {api} from './api.js'
import {bindDialog} from './dialog.js'

const statuses = ['В ожидании', 'Выполнено', 'Отменено']

function taskCard(task) {
    const card = document.querySelector('#task_card').content.cloneNode(true)
    const article = card.querySelector('article')
    article.dataset.id = task.id
    article.dataset.status = task.status
    const time = card.querySelector('time')
    time.textContent = task.time.replace(/^(\d\d:\d\d):00$/, '$1')
    time.dateTime = task.time
    const title = task.title.trim() || 'Без описания'
    card.querySelector('.title_task').textContent = title
    const priority = card.querySelector('.priority')
    priority.hidden = !task.priority.trim()
    priority.querySelector('span').textContent = task.priority
    priority.querySelector('svg').style.color = task.color_priority
    card.querySelector('.status').textContent = statuses[task.status]
    const toggle = card.querySelector('.toggle')
    const done = task.status === 1
    toggle.setAttribute('aria-pressed', done)
    toggle.title = done ? 'Вернуть в ожидание' : 'Отметить выполненной'
    toggle.setAttribute('aria-label', toggle.title + ' — ' + title)
    return card
}

function showProgress(tasks) {
    const complete = tasks.filter(task => task.status === 1).length
    const percent = tasks.length ? Math.round(100 * complete / tasks.length) : 0
    document.querySelector('.progress').hidden = tasks.length === 0
    document.querySelector('.ring').style.setProperty('--progress', percent + '%')
    document.querySelector('#percent').textContent = percent + '%'
    document.querySelector('#completed').textContent = 'Выполнено ' + complete + ' из ' + tasks.length
}

export function initTasks(onTasksChanged) {
    const list = document.querySelector('#tasks')
    const message = document.querySelector('#message')
    const form = document.querySelector('#task_add')
    const fields = form.elements
    const remove = document.querySelector('#delete_task')
    const filters = document.querySelector('#filters')
    const empty = document.querySelector('.empty')
    const resetFilter = document.querySelector('#reset_filter')
    let date
    let taskId
    let filter = 'all'
    let tasks = []
    let revision = 0

    statuses.forEach((label, index) => fields.status.add(new Option(label, index)))

    function render() {
        const visible = tasks.filter(task => filter === 'all' || String(task.status) === filter)
        list.replaceChildren(...visible.map(taskCard))
        document.querySelector('#count').textContent = tasks.length
        showProgress(tasks)
        empty.hidden = visible.length > 0
        if (!visible.length) {
            document.querySelector('#empty_title').textContent = tasks.length
                ? 'Нет задач с таким статусом' : 'На этот день задач нет'
            document.querySelector('#empty_hint').textContent = tasks.length
                ? '' : 'Добавьте задачу или выберите другую дату.'
            resetFilter.hidden = !tasks.length
        }
    }

    function selectFilter(value) {
        filter = value
        for (const button of filters.children) {
            button.setAttribute('aria-pressed', button.dataset.filter === filter)
        }
    }

    filters.onclick = event => {
        const button = event.target.closest('button')
        if (!button) return
        selectFilter(button.dataset.filter)
        if (list.getAttribute('aria-busy') === 'false') render()
    }
    resetFilter.onclick = () => filters.querySelector('[data-filter=all]').click()

    async function refresh() {
        const current = ++revision
        list.setAttribute('aria-busy', 'true')
        list.replaceChildren()
        empty.hidden = true
        document.querySelector('.progress').hidden = true
        document.querySelector('#count').textContent = ''
        message.textContent = ''
        try {
            const result = await api.tasks(date)
            if (current !== revision) return
            tasks = result
            render()
            list.setAttribute('aria-busy', 'false')
        } catch (error) {
            if (current !== revision) return
            list.removeAttribute('aria-busy')
            message.textContent = error.message
        }
    }

    const dialog = bindDialog(form, ({employee, ...data}) => {
        data.status = Number(data.status)
        if (taskId != null) return api.update(taskId, data)
        return api.create({...data, date, user_id: employee ? Number(employee) : null})
    }, () => {
        onTasksChanged()
        selectFilter('all')
        return refresh()
    })

    function open(task) {
        form.reset()
        taskId = task?.id
        remove.hidden = !task
        document.querySelector('#task_heading').textContent = task ? 'Изменить задачу' : 'Новая задача'
        document.querySelector('#save_task').textContent = task ? 'Сохранить' : 'Добавить задачу'
        document.querySelector('#assignee').hidden = !!task || !fields.employee.length
        fields.time.step = task?.time.match(/:\d\d:0*[1-9]/) ? '1' : '60'
        if (task) {
            for (const key of ['time', 'status', 'priority', 'color_priority', 'title']) {
                fields.namedItem(key).value = task[key]
            }
        }
        dialog.open()
    }

    document.querySelector('#add_task').onclick = () => open()
    remove.onclick = () => dialog.run(() => api.remove(taskId))
    list.addEventListener('click', async event => {
        const button = event.target.closest('button')
        if (!button || button.disabled) return
        const card = button.closest('article')
        const id = card.dataset.id
        const current = revision
        const controls = card.querySelectorAll('button')
        controls.forEach(control => control.disabled = true)
        message.textContent = ''
        try {
            const task = await api.task(id)
            if (!card.isConnected) return
            if (button.matches('.edit')) {
                if (!document.querySelector('dialog[open]')) open(task)
            } else {
                const {time, title, priority, color_priority} = task
                const status = task.status === 1 ? 0 : 1
                await api.update(id, {time, title, priority, color_priority, status})
                onTasksChanged()
                if (current === revision) await refresh()
            }
        } catch (error) {
            if (current === revision) message.textContent = error.message
        } finally {
            controls.forEach(control => control.disabled = false)
        }
    })
    return selected => {
        date = selected
        selectFilter('all')
        return refresh()
    }
}
