(() => {
    const form = document.querySelector('[data-marketing-form]');
    if (!form) return;
    const venue = form.querySelector('[name=venue]');
    const dependent = form.querySelector('[name=court], [name=promotion]');
    const submit = form.querySelector('[type=submit]');
    const status = form.querySelector('[data-scope-status]');
    if (!venue || !dependent) return;
    let active;
    venue.addEventListener('change', async () => {
        active?.abort();
        const controller = new AbortController(); active = controller;
        const previous = dependent.value;
        dependent.replaceChildren(new Option(dependent.name === 'court' ? 'Todas las canchas del establecimiento' : 'Sin promoción vinculada', ''));
        if (!venue.value) { dependent.disabled = false; submit.disabled = false; status.textContent = ''; return; }
        dependent.disabled = true; submit.disabled = true; status.textContent = 'Cargando opciones…';
        const url = new URL(location.href); url.search = ''; url.searchParams.set('venue', venue.value);
        const timeout = setTimeout(() => controller.abort(), 10000);
        let failed = false;
        try {
            const response = await fetch(url, {credentials:'same-origin', cache:'no-store', signal:controller.signal});
            if (!response.ok) throw new Error('scope');
            const document = new DOMParser().parseFromString(await response.text(), 'text/html');
            const select = document.getElementById(dependent.id);
            if (!select) throw new Error('scope');
            if (active !== controller) return;
            dependent.replaceChildren(...Array.from(select.options).map(option => option.cloneNode(true)));
            dependent.value = Array.from(dependent.options).some(option => option.value === previous) ? previous : '';
            status.textContent = 'Opciones actualizadas.';
        } catch (_) {
            if (active !== controller) return;
            failed = true; status.textContent = 'No se pudieron cargar las opciones. Selecciona nuevamente el establecimiento o recarga la página.';
        } finally {
            clearTimeout(timeout);
            if (active === controller) { dependent.disabled = false; submit.disabled = failed; }
        }
    });
})();
