// 时间记录列表与手动增删改，共用后端账户和分页数据。
const pageSize = 20;
let currentPage = 1;
let currentCategory = '';
let keyword = '';
let selectedRecord = null;
let loadVersion = 0;

const recordStatus = document.getElementById('records-status');
const recordList = document.getElementById('records-list');
const recordBody = document.getElementById('records-body');
const deleteButton = document.getElementById('btn-delete');
const editButton = document.getElementById('btn-edit');
const modal = document.getElementById('modal-overlay');
const categoryInput = document.getElementById('input-category');

function selectRecord(record) {
    selectedRecord = record;
    deleteButton.disabled = !record;
    editButton.disabled = !record;
}

function showRecordStatus(message) {
    selectRecord(null);
    recordBody.replaceChildren();
    recordList.hidden = true;
    recordStatus.textContent = message;
    recordStatus.hidden = false;
}

async function loadRecords(page = currentPage) {
    const version = ++loadVersion;
    currentPage = page;
    showRecordStatus('正在读取时间记录…');
    try {
        let records;
        let total;
        if (keyword) {
            const data = await api.search(keyword);
            if (version !== loadVersion) return;
            const matches = currentCategory
                ? data.results.filter(record => record.category === currentCategory)
                : data.results;
            total = matches.length;
            records = matches.slice((page - 1) * pageSize, page * pageSize);
        } else {
            const data = await api.getTimeRecords({ page, limit: pageSize, category: currentCategory });
            if (version !== loadVersion) return;
            records = data.records;
            total = data.total;
        }
        if (!Array.isArray(records) || !Number.isInteger(total)) throw new Error('记录数据格式有误');

        const pages = Math.max(1, Math.ceil(total / pageSize));
        if (page > pages) return loadRecords(pages);
        if (!records.length) {
            showRecordStatus(keyword || currentCategory ? '没有符合条件的记录' : '还没有时间记录');
            return;
        }
        renderRecords(records);
        renderPagination(page, pages);
        recordStatus.hidden = true;
        recordList.hidden = false;
    } catch (error) {
        if (version === loadVersion) showRecordStatus('时间记录读取失败，请点击刷新重试。' + error.message);
    }
}

function renderRecords(records) {
    for (const record of records) {
        const row = recordBody.insertRow();
        const category = document.createElement('span');
        category.className = 'record-category';
        category.textContent = record.category;
        const color = utils.categoryColor(record.category);
        category.style.color = color;
        category.style.backgroundColor = color + '20';
        row.insertCell().append(category);
        row.insertCell().textContent = record.description || '—';
        row.insertCell().textContent = record.duration_min + ' 分钟';
        row.insertCell().textContent = utils.timeAgo(record.created_at);

        const choice = document.createElement('input');
        choice.type = 'radio';
        choice.name = 'selected-record';
        choice.setAttribute('aria-label', '选择记录 ' + record.id);
        choice.onchange = () => selectRecord(record);
        row.insertCell().append(choice);
        row.onclick = () => {
            choice.checked = true;
            selectRecord(record);
        };
    }
}

function renderPagination(page, pages) {
    const pagination = document.getElementById('pagination');
    pagination.replaceChildren();
    if (pages === 1) return;
    const button = (label, target) => {
        const element = document.createElement('button');
        element.className = 'btn btn-outline btn-sm';
        element.textContent = label;
        element.disabled = target < 1 || target > pages;
        element.onclick = () => loadRecords(target);
        return element;
    };
    pagination.append(button('上一页', page - 1), '第 ' + page + ' / ' + pages + ' 页', button('下一页', page + 1));
}

function openForm(record) {
    categoryInput.querySelector('[data-extra-category]')?.remove();
    if (record && !Array.from(categoryInput.options).some(option => option.value === record.category)) {
        const option = new Option(record.category, record.category);
        option.dataset.extraCategory = '';
        categoryInput.add(option);
    }
    document.getElementById('edit-id').value = record?.id ?? '';
    document.getElementById('modal-title').textContent = record ? '编辑时间记录' : '添加时间记录';
    categoryInput.value = record?.category ?? '';
    document.getElementById('input-description').value = record?.description ?? '';
    document.getElementById('input-duration').value = record?.duration_min ?? '';
    modal.style.display = 'flex';
}

async function saveRecord() {
    const duration = Number(document.getElementById('input-duration').value);
    if (!categoryInput.value || !Number.isInteger(duration) || duration <= 0) {
        utils.toast('请选择类别并输入有效的分钟数', 'error');
        return;
    }
    const id = document.getElementById('edit-id').value;
    const record = {
        category: categoryInput.value,
        description: document.getElementById('input-description').value.trim(),
        duration_min: duration
    };
    const saveButton = document.getElementById('btn-save');
    saveButton.disabled = true;
    try {
        if (id) await api.put('/time-records/' + id, record);
        else await api.addTimeRecord(record);
        modal.style.display = 'none';
        utils.toast(id ? '记录已更新' : '记录已添加', 'success');
        await loadRecords(id ? currentPage : 1);
    } catch (error) {
        utils.toast('保存失败。' + error.message, 'error');
    } finally {
        saveButton.disabled = false;
    }
}

async function deleteSelectedRecord() {
    if (!selectedRecord || !confirm('确定删除所选记录？')) return;
    deleteButton.disabled = true;
    try {
        await api.deleteTimeRecord(selectedRecord.id);
        utils.toast('记录已删除', 'success');
        await loadRecords();
    } catch (error) {
        utils.toast('删除失败。' + error.message, 'error');
        deleteButton.disabled = !selectedRecord;
    }
}

function initRecords() {
    if (!auth.requireLogin()) return;

    const searchInput = document.getElementById('search-input');
    function search() {
        keyword = searchInput.value.trim();
        loadRecords(1);
    }
    document.getElementById('btn-search').onclick = search;
    searchInput.onkeydown = event => { if (event.key === 'Enter') search(); };
    document.getElementById('btn-refresh').onclick = () => loadRecords();
    document.getElementById('btn-add').onclick = () => openForm();
    editButton.onclick = () => openForm(selectedRecord);
    deleteButton.onclick = deleteSelectedRecord;
    document.getElementById('btn-save').onclick = saveRecord;
    document.getElementById('btn-cancel').onclick = () => { modal.style.display = 'none'; };
    modal.onclick = event => { if (event.target === modal) modal.style.display = 'none'; };
    const tabs = document.querySelectorAll('#filter-tabs .filter-tab');
    for (const tab of tabs) {
        tab.onclick = () => {
            currentCategory = tab.dataset.cat;
            for (const item of tabs) {
                item.classList.toggle('active', item === tab);
                item.setAttribute('aria-pressed', String(item === tab));
            }
            loadRecords(1);
        };
    }
    loadRecords(1);
}

document.addEventListener('DOMContentLoaded', initRecords);
