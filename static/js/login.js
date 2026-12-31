const card = document.querySelector('.auth-switch')
const login = document.querySelector('#login')
const register = document.querySelector('#register')

const requiredHints = {
    name: 'Введите имя',
    surname: 'Введите фамилию',
    email: 'Введите email',
    password: 'Введите пароль',
}

function bindValidation(form) {
    let attempted = false
    for (const field of form.querySelectorAll('input[required]')) {
        const hint = document.createElement('span')
        hint.id = field.id + '-error'
        hint.className = 'field-error'
        hint.setAttribute('aria-live', 'polite')
        field.after(hint)
        field.setAttribute('aria-describedby', hint.id)

        function updateHint() {
            if (!attempted) return
            const validity = field.validity
            if (validity.valid) {
                field.removeAttribute('aria-invalid')
                hint.textContent = ''
                return
            }
            field.setAttribute('aria-invalid', 'true')
            hint.textContent = validity.typeMismatch
                ? 'Укажите адрес в формате name@example.com'
                : requiredHints[field.name]
        }

        // Native validation blocks submission and fires "invalid" for each field.
        field.addEventListener('invalid', event => {
            event.preventDefault()
            attempted = true
            form.querySelector('[role="alert"]').textContent = ''
            updateHint()
            if (field === form.querySelector('input:invalid')) field.focus()
        })
        field.addEventListener('input', updateHint)
        field.addEventListener('change', updateHint)
    }
}

bindValidation(login)
bindValidation(register)

function setPasswordVisible(form, visible) {
    const field = form.elements.password
    const toggle = form.querySelector('.password-toggle')
    field.type = visible ? 'text' : 'password'
    toggle.title = visible ? 'Скрыть пароль' : 'Показать пароль'
    toggle.setAttribute('aria-label', toggle.title)
}

for (const form of [login, register]) {
    const toggle = form.querySelector('.password-toggle')
    toggle.hidden = false
    toggle.addEventListener('mousedown', event => event.preventDefault())
    toggle.addEventListener('click', () => {
        setPasswordVisible(form, form.elements.password.type === 'password')
    })
    form.addEventListener('submit', () => setPasswordVisible(form, false))
}

function showRegistration(active) {
    setPasswordVisible(active ? login : register, false)
    login.toggleAttribute('inert', active)
    register.toggleAttribute('inert', !active)
    card.classList.toggle('registering', active)
    const form = active ? register : login
    // Keep the on-screen keyboard from resizing the page during the slide.
    const target = matchMedia('(pointer: coarse)').matches ? 'h1' : 'input'
    form.querySelector(target).focus({preventScroll: true})
}

for (const button of card.querySelectorAll('.prompt button[aria-controls]')) {
    button.addEventListener('click', () => showRegistration(button.getAttribute('aria-controls') === 'register'))
}
