import {api} from './api.js'
import {initCalendar} from './calendar.js'
import {initTasks} from './tasks.js'
import {bindDialog} from './dialog.js'

async function initProfile() {
    const error = document.querySelector('#staff_error')
    const employee = document.querySelector('[name=employee]')
    const addTask = document.querySelector('#add_task')
    try {
        const user = await api.profile()
        const name = [user.name, user.surname].filter(Boolean)
        document.querySelector('#username').textContent = name.join(' ')
        document.querySelector('#avatar').textContent = name.map(part => part[0]).join('').toUpperCase()
        document.querySelector('.account').hidden = !name.length
        if (!user.is_admin) {
            addTask.disabled = false
            return
        }
        async function loadStaff() {
            error.textContent = ''
            try {
                const staff = await api.staff()
                employee.replaceChildren(new Option('Себе', user.id),
                    ...staff.map(person => new Option(person.name + ' ' + person.surname, person.id)))
            } catch (reason) {
                error.textContent = 'Не удалось обновить список сотрудников. ' + reason.message
            }
        }
        const dialog = bindDialog(document.querySelector('#staff_add'), api.createStaff, loadStaff)
        const staffButton = document.querySelector('#staff')
        staffButton.onclick = dialog.open
        await loadStaff()
        staffButton.hidden = false
        addTask.disabled = false
    } catch (reason) {
        error.textContent = reason.message
    }
}

const selectDate = initTasks(() => refreshMarkers())
const refreshMarkers = initCalendar(selectDate)
initProfile()
