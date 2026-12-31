async function request(path, method = 'GET', data) {
    const token = document.cookie.match(/(?:^|;\s*)access-token=([^;]+)/)?.[1]
    if (!token) throw new Error('Войдите в аккаунт заново.')
    const headers = {'access-token': token}
    if (data) headers['Content-Type'] = 'application/json'
    let response
    try {
        response = await fetch(path, {method, headers, body: JSON.stringify(data)})
    } catch {
        throw new Error('Нет соединения с сервером. Проверьте сеть и повторите попытку.')
    }
    const result = await response.json().catch(() => null)
    if (!response.ok) {
        const error = new Error(response.status === 401 ? 'Войдите в аккаунт заново.' :
            typeof result?.detail === 'string' ? result.detail :
            response.status === 422 ? 'Проверьте заполненные поля.' : 'Ошибка сервера. Попробуйте ещё раз.')
        error.status = response.status
        throw error
    }
    if (!result) throw new Error('Сервер вернул некорректный ответ.')
    if (typeof result.status === 'string') throw new Error(result.status)
    return result
}

export const api = {
    profile: () => request('/auth/profile'),
    staff: () => request('/auth/staff'),
    createStaff: data => request('/auth/staff', 'POST', data),
    calendar: (start, end) => request('/todo/calendar?' + new URLSearchParams({start, end})),
    taskDays: () => request('/todo/calendar/days'),
    async tasks(date) {
        try {
            const schedule = await request('/todo/shedule/?get_date=' + date)
            return schedule.tasks
        } catch (error) {
            // Для даты без расписания сервер возвращает 404.
            if (error.status === 404) return []
            throw error
        }
    },
    task: id => request('/todo/task/' + id),
    create: data => request('/todo/task', 'POST', data),
    update: (id, data) => request('/todo/task/' + id, 'PATCH', data),
    remove: id => request('/todo/task/' + id, 'DELETE')
}
