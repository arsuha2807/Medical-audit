function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
}

async function uploadPDF() {
    const file = document.getElementById('fileInput').files[0];
    if (!file) { alert('Выберите PDF-файл'); return; }
    const body = new FormData();
    body.append('file', file);
    const diagnosis = document.getElementById('diagnosisInput').value.trim();
    if (diagnosis) body.append('diagnosis', diagnosis);
    const token = document.getElementById('tokenInput').value;
    const btn = document.getElementById('uploadBtn');
    btn.disabled = true;
    document.getElementById('loading').style.display = 'block';
    document.getElementById('result').classList.remove('show');
    try {
        const res = await fetch('/check_epicrisis', { method: 'POST', body,
            headers: token ? {'X-Audit-Token': token} : {} });
        const data = await res.json();
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : data.error || 'Ошибка сервера');
        displayResults(data);
    } catch (error) {
        alert(error.message);
    } finally {
        btn.disabled = false;
        document.getElementById('loading').style.display = 'none';
    }
}

function displayResults(data) {
    const labels = {
        COMPLIANT: ['badge-success', 'Соответствует'],
        NON_COMPLIANT: ['badge-danger', 'Не соответствует'],
        CATEGORY_MISSING_REQUIRED: ['badge-danger', 'Отсутствует обязательное'],
        NOT_APPLICABLE: ['badge-info', 'Не применимо'],
        REVIEW_REQUIRED: ['badge-warning', 'Требуется проверка'],
    };
    const score = data.quality_score === null ? 'Недостаточно данных' : escapeHtml(data.quality_score) + '%';
    let html = '<h2>Результаты проверки</h2><div class="score-container"><div class="score warning">' + score +
        '</div><p>Соответствие проверяемым критериям</p></div><ul>' +
        data.warnings.map(w => '<li>' + escapeHtml(w) + '</li>').join('') +
        '</ul><div class="table-wrapper"><table><thead><tr><th>Препарат / Процедура</th><th>Требование</th><th>Пояснение</th><th>Статус</th></tr></thead><tbody>';
    for (const result of data.results) {
        const [style, label] = labels[result.status] || ['badge-warning', result.status];
        html += '<tr><td>' + escapeHtml(result.drug) + '</td><td>' + escapeHtml(result.dosage) +
            '</td><td>' + escapeHtml(result.explanation || result.condition) + '</td><td><span class="badge ' +
            style + '">' + escapeHtml(label) + '</span></td></tr>';
    }
    const container = document.getElementById('result');
    container.innerHTML = html + '</tbody></table></div>';
    container.classList.add('show');
}
