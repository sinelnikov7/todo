// Run from the project root with node tests/frontend-smoke.cjs [Chromium executable] [window width].
const {execFile, execFileSync} = require('node:child_process')
const fs = require('node:fs')
const http = require('node:http')
const path = require('node:path')
const os = require('node:os')

async function test() {
    const $ = selector => document.querySelector(selector)
    const assert = (ok, message) => { if (!ok) throw Error(message) }
    const tick = () => new Promise(resolve => setTimeout(resolve, 10))
    // Fetch body parsing and the subsequent list/marker reloads finish independently.
    async function waitFor(ready, description) {
        for (let attempt = 0; attempt < 100; attempt++) {
            if (ready()) return
            await tick()
        }
        throw Error('Timed out waiting for ' + description)
    }
    const result = text => document.body.textContent = text
    try {
        document.cookie = 'access-token=mock'
        let tasks = []
        let fail = true
        let finishPreviousMonth
        let calendarRequests = 0
        let dayRequests = 0
        const day = date => $('#render_day button[value="' + date + '"]')
        const dot = date => getComputedStyle(day(date), '::after')
        const mobile = matchMedia('(max-width: 820px)').matches
        if (mobile) {
            // Older mobile engines lack both small viewport units and native inert.
            const frame = document.createElement('iframe')
            frame.width = 420
            frame.height = 798
            frame.src = '/legacy-login'
            const loaded = new Promise(resolve => { frame.onload = resolve })
            document.body.append(frame)
            await loaded
            const auth = frame.contentDocument
            function checkForm(id) {
                const form = auth.getElementById(id)
                assert(!form.hasAttribute('inert'), id + ' is active')
                for (const field of form.querySelectorAll('input, .primary')) {
                    const box = field.getBoundingClientRect()
                    assert(auth.elementFromPoint(box.x + 12, box.y + box.height / 2) === field,
                        id + ' field covered: ' + (field.name || 'submit'))
                }
            }
            checkForm('login')
            auth.getElementById('signUp').click()
            checkForm('register')
            auth.getElementById('signIn').click()
            checkForm('login')
            frame.remove()
        }
        const staff = []
        window.fetch = async (url, {method, body, headers}) => {
            assert(headers['access-token'] === 'mock', 'token')
            const data = body && JSON.parse(body)
            if (url === '/auth/profile') return Response.json({id: 4, name: 'Ivan', surname: 'Test', is_admin: true})
            if (url === '/auth/staff') {
                if (method === 'POST') staff.push({...data, id: 8})
                return Response.json(staff)
            }
            if (url === '/todo/calendar/days') {
                if (++dayRequests === 1) return Response.json({}, {status: 503})
                return Response.json(tasks.length ? [
                    {date: '2028-02-29', task_count: 1, status: tasks[0].status},
                    {date: '2025-01-03', task_count: 22, status: 1}
                ] : [])
            }
            if (url.startsWith('/todo/calendar?')) {
                calendarRequests++
                const {start, end} = Object.fromEntries(new URL(url, location.href).searchParams)
                if (start.startsWith('2027-')) {
                    return new Promise(resolve => {
                        finishPreviousMonth = () => resolve(Response.json({}))
                    })
                }
                if (calendarRequests === 1) {
                    assert(mobile ? start === '2028-02-01' && end === '2028-02-29' :
                        start === '2028-01-31' && end === '2028-03-05', 'calendar range')
                }
                const days = {'2028-01-31': 0, '2028-02-25': 1, '2028-02-26': 2, '2028-03-05': 2}
                if (tasks.length) days['2028-02-29'] = tasks[0].status
                return Response.json(Object.fromEntries(Object.entries(days).filter(([date]) => date >= start && date <= end)))
            }
            if (url.startsWith('/todo/shedule/')) {
                if (!url.endsWith('2028-02-29')) return Response.json({}, {status: 404})
                return tasks.length ? Response.json({tasks}) : Response.json({}, {status: 404})
            }
            if (url === '/todo/task') {
                if (fail) return Response.json({detail: 'retry'}, {status: 422})
                assert(data.user_id === 4 && data.date === '2028-02-29', 'create payload')
                tasks.push({...data, id: 1})
                return Response.json(tasks[0])
            }
            assert(url === '/todo/task/1', 'task path')
            if (method === 'GET') return Response.json(tasks[0])
            if (method === 'PATCH') Object.assign(tasks[0], data)
            if (method === 'DELETE') tasks = []
            return Response.json({status: 200})
        }
        localStorage.setItem('selected_year', '2028')
        localStorage.setItem('selected_month', '2')
        localStorage.setItem('selected_day', '29')
        await import('/static/js/main.js')
        await waitFor(() => !$('#add_task').disabled && day('2028-02-26')?.dataset.status === '2', 'dashboard')
        assert(getComputedStyle($('.workspace')).display === 'grid', 'dashboard stylesheet')
        function checkMonth() {
            assert(getComputedStyle($('#render_day')).gridTemplateColumns.split(' ').length === 7, 'calendar columns')
            assert(document.querySelectorAll('#render_day button:not(.outside)').length === 29, 'leap year')
            assert(dot('2028-01-31').backgroundColor === 'rgb(244, 137, 25)', 'pending in previous month')
            assert(dot('2028-02-25').backgroundColor === 'rgb(22, 173, 118)', 'completed day')
            assert(dot('2028-03-05').backgroundColor === 'rgb(239, 72, 87)', 'cancelled in next month')
        }
        if (!mobile) checkMonth()
        assert(dot('2028-02-26').backgroundColor === 'rgb(239, 72, 87)', 'cancelled day')
        assert(dot('2028-02-29').content === 'none', 'no dot on empty day')
        $('#period').click()
        $('#prev_year').click()
        $('#select_month button[value="1"]').click()
        assert($('#render_date').dateTime === '2027-02-28', 'non-leap year')
        $('#period').click()
        $('#next_year').click()
        $('#select_month button[value="1"]').click()
        day('2028-02-29').click()
        await tick()
        finishPreviousMonth()
        await tick()
        assert(calendarRequests === 3 && day('2028-02-26').dataset.status === '2', 'ignore stale calendar')
        assert($('#render_date').dateTime === '2028-02-29', 'select leap day')
        assert(!$('#message').textContent && !$('#add_task').hidden, 'empty date')
        const grid = $('#render_day')
        if (mobile) {
            const track = $('.date-track')
            const strip = (first, last, weekday) => {
                const bounds = track.getBoundingClientRect()
                const buttons = [...grid.children].filter(button => {
                    const box = button.getBoundingClientRect()
                    return box.left >= bounds.left - 1 && box.right <= bounds.right + 1
                })
                assert(buttons.length === 7 && buttons[0].value === first && buttons[6].value === last,
                    'expected ' + first + ' to ' + last + ', visible ' + buttons.map(button => button.textContent))
                const label = $('.week').children[Number(buttons[0].textContent) - 1]
                assert(label.textContent === weekday && Math.abs(label.getBoundingClientRect().left - bounds.left) < 2,
                    'weekday follows number')
            }
            const scroll = deltaY => grid.dispatchEvent(new WheelEvent('wheel', {deltaY, bubbles: true, cancelable: true}))
            assert($('#prev').offsetLeft < $('#period').offsetLeft && $('#next').offsetLeft > $('#period').offsetLeft,
                'arrows surround month')
            assert(grid.children.length === 29 && !grid.querySelector('.outside'), 'only the selected month')
            strip('2028-02-23', '2028-02-29', 'Ср')
            scroll(5000)
            strip('2028-02-23', '2028-02-29', 'Ср')
            scroll(-5000)
            strip('2028-02-01', '2028-02-07', 'Вт')
            scroll(track.clientWidth * 18 / 7)
            strip('2028-02-19', '2028-02-25', 'Сб')
            assert(calendarRequests === 3 && $('#render_date').dateTime === '2028-02-29', 'browse without selecting')
            assert(day('2028-02-25').dataset.status === '1', 'marker after scrolling')
            day('2028-02-25').click()
            await tick()
            strip('2028-02-19', '2028-02-25', 'Сб')
            assert($('#render_date').dateTime === '2028-02-25', 'choose scrolled date')
            $('#expand').click()
            await tick()
            checkMonth()
            day('2028-02-29').click()
            $('#expand').click()
            await tick()
            strip('2028-02-23', '2028-02-29', 'Ср')
        } else {
            assert(grid.scrollHeight === grid.clientHeight, 'desktop shows entire month')
        }
        $('#next').click()
        assert($('#render_date').dateTime === '2028-03-29', 'next month')
        if (mobile) assert(grid.children.length === 31 && !grid.querySelector('.outside'), '31-day strip')
        $('#prev').click()
        assert($('#render_date').dateTime === '2028-02-29', 'previous month')
        await tick()
        $('#staff').click()
        const staffForm = $('#staff_add')
        for (const [key, value] of Object.entries({name:'Ann', surname:'Bell', email:'a@example.org', password:'test'})) {
            staffForm.elements[key].value = value
        }
        staffForm.requestSubmit()
        await waitFor(() => $('[name=employee]').length === 2, 'staff refresh')
        $('#add_task').click()
        const form = $('#task_add')
        form.elements.time.value = '10:00'
        form.elements.title.value = '<b>test</b>'
        form.requestSubmit()
        await waitFor(() => $('#task_dialog').open && $('#task_add p').textContent === 'retry', 'failed submit')
        assert(!day('2028-02-29').hasAttribute('data-status'), 'failed create leaves calendar unchanged')
        fail = false
        form.requestSubmit()
        await waitFor(() => $('.title_task') && day('2028-02-29').dataset.status === '0', 'created task')
        assert($('.title_task').textContent === '<b>test</b>' && !$('.title_task b'), 'literal text')
        assert(day('2028-02-29').dataset.status === '0' && day('2028-02-29').title, 'new task dot')
        assert(dayRequests === 0, 'load all days only on demand')
        $('#task_days').click()
        await waitFor(() => $('#days_dialog').open && !$('#days_retry').hidden, 'date list retry')
        $('#days_retry').click()
        await waitFor(() => document.querySelectorAll('#days_list h3').length === 2, 'dates grouped by year and month')
        assert($('.day-row[aria-current] .day-count').textContent === '1 задача', 'selected day and count')
        assert($('.day-row[value="2025-01-03"] .day-count').textContent === '22 задачи', 'plural form')
        $('.day-row[value="2025-01-03"] time').click()
        await tick()
        assert(!$('#days_dialog').open && $('#render_date').dateTime === '2025-01-03', 'open day from another year')
        assert(day('2025-01-03').getAttribute('aria-pressed') === 'true', 'calendar selection')
        $('#task_days').click()
        await waitFor(() => $('.day-row'), 'list of task days')
        $('.day-row').click()
        await waitFor(() => $('.title_task')?.textContent === '<b>test</b>', 'load chosen day tasks')
        $('.toggle').click()
        await waitFor(() => tasks[0].status === 1 && $('#percent').textContent === '100%' &&
            day('2028-02-29').dataset.status === '1', 'completion')
        $('#filters button[data-filter="0"]').click()
        assert(!$('.task') && !$('.empty').hidden, 'empty filter')
        assert(day('2028-02-29').dataset.status === '1', 'filter preserves completion dot')
        $('#reset_filter').click()
        $('.toggle').click()
        await waitFor(() => tasks[0].status === 0 && $('#percent').textContent === '0%' &&
            day('2028-02-29').dataset.status === '0', 'undo completion')
        assert(day('2028-02-29').dataset.status === '0', 'reopened day')
        $('.edit').click()
        await waitFor(() => $('#task_dialog').open, 'edit dialog')
        form.elements.title.value = 'updated'
        form.elements.status.value = '2'
        form.requestSubmit()
        await waitFor(() => $('.title_task')?.textContent === 'updated' &&
            day('2028-02-29').dataset.status === '2', 'edit')
        assert(day('2028-02-29').dataset.status === '2', 'cancelled day')
        $('#task_days').click()
        await waitFor(() => $('.day-row')?.dataset.status === '2', 'updated day status')
        $('#days_dialog .close').click()
        $('.edit').click()
        await waitFor(() => $('#task_dialog').open, 'delete dialog')
        $('#delete_task').click()
        await waitFor(() => !$('.edit') && tasks.length === 0 && !day('2028-02-29').title, 'delete')
        assert(!day('2028-02-29').title && dot('2028-02-29').content === 'none', 'last task removed')
        $('#task_days').click()
        await waitFor(() => !$('.day-row') && $('#days_message').textContent === 'У вас пока нет задач.', 'empty task days')
        result('SMOKE_OK')
    } catch (error) {
        result('SMOKE_FAILED ' + error.stack)
    }
}

const server = http.createServer((req, res) => {
    if (req.url === '/legacy-login') {
        const html = execFileSync(process.env.PYTHON || 'python', ['-c',
            "from jinja2 import Environment, FileSystemLoader; import sys; " +
            "sys.stdout.buffer.write(Environment(loader=FileSystemLoader('templates')).get_template('login.html').render().encode())"
        ], {encoding: 'utf8', windowsHide: true})
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        return res.end(html.replace('</head>', '<script>delete HTMLElement.prototype.inert</script>' +
            '<style>* { transition: none !important }</style></head>'))
    }
    if (req.url === '/') {
        const html = fs.readFileSync('templates/index.html', 'utf8')
            .replace(/{% if preview %}.*?{% endif %}/g, '')
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        return res.end(html.replace('<script type="module" src="/static/js/main.js"></script>', '')
            .replace('</body>', '<script>(' + test.toString() + ')()</script></body>'))
    }
    const pathname = req.url.split('?')[0]
    if (!/^\/static\/(js|css|img)\/[a-z_]+\.(js|css|svg)$/.test(pathname)) return res.writeHead(404).end()
    res.setHeader('Content-Type', pathname.endsWith('.js') ? 'text/javascript' :
        pathname.endsWith('.svg') ? 'image/svg+xml' : 'text/css')
    if (pathname === '/static/css/login.css') {
        return res.end(fs.readFileSync('.' + pathname, 'utf8').replaceAll('svh', 'unknownvh'))
    }
    res.end(fs.readFileSync('.' + pathname))
})
server.listen(0, '127.0.0.1', () => {
    const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'todo-smoke-'))
    const browser = process.argv[2] || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
    execFile(browser, ['--headless=new', '--disable-gpu', '--no-first-run', '--disable-background-networking',
        '--user-data-dir=' + profile, '--window-size=' + (process.argv[3] || 658) + ',910',
        '--virtual-time-budget=5000', '--dump-dom',
        'http://127.0.0.1:' + server.address().port], {timeout: 30000, windowsHide: true}, (error, html, stderr) => {
        server.close()
        if (error || !html.includes('SMOKE_OK</body>')) {
            console.error(error, html.slice(-500), stderr.slice(-300))
            process.exitCode = 1
        } else console.log('SMOKE_OK')
        fs.rmSync(profile, {recursive: true, force: true, maxRetries: 5})
    })
})
