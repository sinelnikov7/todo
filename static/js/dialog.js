export function bindDialog(form, save, afterSave) {
    const dialog = form.closest('dialog')
    const message = form.querySelector('[role=alert]')
    const close = dialog.querySelector('.close')
    function dismiss() {
        form.reset()
        message.textContent = ''
        dialog.close()
    }
    close.onclick = dismiss
    dialog.addEventListener('cancel', event => {
        event.preventDefault()
        if (!close.disabled) dismiss()
    })

    async function run(action) {
        if (close.disabled) return
        const controls = [...dialog.querySelectorAll('button, input, select, textarea')]
        controls.forEach(control => control.disabled = true)
        message.textContent = ''
        try {
            await action()
            dismiss()
        } catch (error) {
            message.textContent = error.message
            return
        } finally {
            controls.forEach(control => control.disabled = false)
        }
        await afterSave()
    }

    form.addEventListener('submit', event => {
        event.preventDefault()
        const data = Object.fromEntries(new FormData(form))
        run(() => save(data))
    })
    return {open: () => dialog.showModal(), run}
}
