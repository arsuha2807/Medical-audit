<script>
(() => {
    async function poll() {
        const panel = document.getElementById('episode-results');
        const pending = [...panel.querySelectorAll('[data-pending]')];
        if (!pending.length) return;
        try {
            if (document.hidden) return;
            const url = new URL(@json(route('episodes.statuses')));
            pending.forEach(el => url.searchParams.append('ids[]', el.dataset.pending));
            const response = await fetch(url, {cache: 'no-store', headers: {Accept: 'application/json'}});
            if (!response.ok) return;
            const statuses = await response.json();
            let refresh = false;
            for (const el of pending) {
                const state = statuses[el.dataset.pending];
                if (state === 'processing') el.textContent = 'В обработке';
                else if (state !== 'pending') refresh = true;
            }
            if (refresh) {
                const page = await fetch(location.href, {cache: 'no-store'});
                if (!page.ok || page.redirected) return;
                const html = new DOMParser().parseFromString(await page.text(), 'text/html');
                const updated = html.getElementById('episode-results');
                if (updated) panel.replaceWith(updated);
            }
        } catch { /* Retry temporary connection failures on the next tick. */ }
        finally { setTimeout(poll, 3000); }
    }
    setTimeout(poll, 1000);
})();
</script>
