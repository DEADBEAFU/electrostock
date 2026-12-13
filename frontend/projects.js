/* Project management, BOM editor and assembly analysis. */

import * as api from "./api.js";

const PAGE_SIZE = 10;
const MAX_BOM_ITEMS = 200;
const MAX_OFFSET = 1000000;
const byId = (id) => document.getElementById(id);

export function createProjectsWorkspace({
    runAction,
    showMessage,
    createElement,
    createActionButton,
    formatPrice,
    isBusy,
    reportError,
}) {
    const section = byId("projects-section");
    const projectDialog = byId("project-dialog");
    const deleteDialog = byId("project-delete-dialog");
    const bomDialog = byId("bom-dialog");
    const projectForm = byId("project-form");
    const state = {
        offset: 0,
        search: "",
        hasNext: false,
        selected: null,
        editingId: null,
        deletingId: null,
        draft: new Map(),
        pickerItems: [],
        pickerOffset: 0,
        pickerSearch: "",
        pickerHasNext: false,
    };

    function action(task, target = "project-message") {
        return runAction(task, target);
    }

    function syncControls() {
        const busy = isBusy();

        for (const button of byId("projects-body").querySelectorAll("[data-open-project-id]")) {
            const selected = String(state.selected?.id) === button.dataset.openProjectId;

            button.textContent = selected
                ? "До специфікації"
                : "Відкрити";
        }

        byId("project-prev").disabled = busy || state.offset === 0;
        byId("project-next").disabled = busy || !state.hasNext;
        byId("bom-prev").disabled = busy || state.pickerOffset === 0;
        byId("bom-next").disabled = busy || !state.pickerHasNext;

        for (const button of byId("bom-picker-body").querySelectorAll("button")) {
            button.disabled = busy || state.draft.has(Number(button.dataset.componentId)) || state.draft.size >= MAX_BOM_ITEMS;
        }
    }

    function clearAnalysis() {
        byId("analysis-result").hidden = true;
        byId("analysis-body").replaceChildren();
        byId("rate-details").hidden = true;
        for (const id of ["analysis-result-title", "analysis-status", "analysis-maximum", "analysis-shortages", "analysis-total", "analysis-purchase", "rate-status", "rate-usd", "rate-eur", "rate-date", "rate-fetched"]) {
            byId(id).textContent = "";
        }
        showMessage("analysis-message");
    }

    function clearSelection() {
        state.selected = null;
        byId("project-detail").hidden = true;
        byId("project-detail-title").textContent = "";
        byId("project-description").textContent = "";
        byId("bom-body").replaceChildren();
        byId("bom-count").textContent = "";
        byId("analysis-quantity").value = "1";
        showMessage("project-detail-message");
        clearAnalysis();
    }

    function clearDraft() {
        state.draft.clear();
        state.pickerItems = [];
        state.pickerOffset = 0;
        state.pickerSearch = "";
        state.pickerHasNext = false;
        byId("bom-search-form").reset();
        byId("bom-picker-body").replaceChildren();
        byId("bom-draft-body").replaceChildren();
        byId("bom-project-name").textContent = "";
        byId("bom-picker-info").textContent = "";
        byId("bom-draft-count").textContent = "";
        byId("bom-draft-empty").hidden = false;
        showMessage("bom-search-error");
        showMessage("bom-form-error");
        syncControls();
    }

    function reset() {
        section.hidden = true;
        state.offset = 0;
        state.search = "";
        state.hasNext = false;
        state.editingId = null;
        state.deletingId = null;
        byId("projects-body").replaceChildren();
        byId("project-page-info").textContent = "";
        byId("project-page").textContent = "1";
        byId("projects-empty").hidden = true;
        byId("project-search-form").reset();
        projectForm.reset();
        byId("project-delete-name").textContent = "";
        for (const id of ["project-message", "project-form-error", "project-delete-error"]) {
            showMessage(id);
        }
        clearSelection();
        clearDraft();
    }

    function renderProjects(projects) {
        const fragment = document.createDocumentFragment();

        for (const project of projects) {
            const row = document.createElement("tr");
            const name = document.createElement("td");
            name.append(createElement("span", project.name, "component-name"));
            if (project.description) {
                name.append(createElement("span", project.description, "component-value project-list-description"));
            }
            const actionsCell = document.createElement("td");
            const actions = document.createElement("div");
            actions.className = "row-actions";

            const openButton = createActionButton("Відкрити", () => action(async () => {
                if (state.selected?.id !== project.id) {
                    await loadDetail(project.id);
                }

                byId("project-detail").scrollIntoView({
                    block: "start",
                });
            }));

            openButton.dataset.openProjectId = String(project.id);

            actions.append(
                openButton,
                createActionButton("Редагувати", () => action(async () => openProjectForm(await api.getProject(project.id)))),
                createActionButton("Видалити", () => openDelete(project), true),
            );
            actionsCell.append(actions);
            row.append(name, createElement("td", project.updated_at), actionsCell);
            fragment.append(row);
        }
        byId("projects-body").replaceChildren(fragment);
        byId("projects-empty").hidden = projects.length !== 0;
        byId("project-page").textContent = Math.floor(state.offset / PAGE_SIZE) + 1;
        byId("project-page-info").textContent = projects.length
            ? `Проєкти ${state.offset + 1}–${state.offset + projects.length}`
            : "Проєктів не знайдено";
        syncControls();
    }

    async function loadProjects({ offset = state.offset, search = state.search } = {}) {
        const projects = await api.listProjects({ search, limit: PAGE_SIZE + 1, offset });
        if (!Array.isArray(projects)) {
            throw new api.ApiError(0, "Некоректна відповідь списку проєктів.");
        }
        if (!projects.length && offset > 0) {
            return loadProjects({ offset: 0, search });
        }
        state.offset = offset;
        state.search = search;
        state.hasNext = projects.length > PAGE_SIZE && offset + PAGE_SIZE <= MAX_OFFSET;
        byId("project-search").value = search;
        renderProjects(projects.slice(0, PAGE_SIZE));
    }

    function renderDetail(project, preserveQuantity = false) {
        if (!Array.isArray(project.bom)) {
            throw new api.ApiError(0, "Некоректна відповідь специфікації.");
        }
        const sameProject = state.selected?.id === project.id;
        state.selected = project;
        clearAnalysis();
        showMessage("project-detail-message");
        if (!preserveQuantity || !sameProject) {
            byId("analysis-quantity").value = "1";
        }
        byId("project-detail-title").textContent = project.name;
        byId("project-description").textContent = project.description || "Опис не вказано";
        byId("bom-count").textContent = `Позицій: ${project.bom.length}`;
        byId("bom-empty").hidden = project.bom.length !== 0;
        const fragment = document.createDocumentFragment();
        for (const item of project.bom) {
            const row = document.createElement("tr");
            row.append(
                createElement("td", item.component.name),
                createElement("td", item.component.category),
                createElement("td", item.required_quantity, "numeric-cell"),
                createElement("td", item.component.quantity, "numeric-cell"),
                createElement("td", formatPrice(item.component), "price-value"),
            );
            fragment.append(row);
        }
        byId("bom-body").replaceChildren(fragment);
        byId("project-detail").hidden = false;
    }

    async function loadDetail(id, preserveQuantity = false) {
        const project = await api.getProject(id);
        renderDetail(project, preserveQuantity);
    }

    async function refresh() {
        const id = state.selected?.id;
        await loadProjects();
        if (id !== undefined) {
            try {
                await loadDetail(id, true);
            } catch (error) {
                if (error instanceof api.ApiError && error.status === 404) {
                    clearSelection();
                    showMessage("project-message", "Обраний проєкт більше не існує.", "warning");
                    return;
                }
                clearSelection();
                throw error;
            }
        }
    }

    async function show() {
        section.hidden = false;
        clearSelection();
        await loadProjects();
    }

    function hide() {
        section.hidden = true;
        clearSelection();
        clearDraft();
    }

    function openProjectForm(project = null) {
        state.editingId = project?.id ?? null;
        projectForm.reset();
        byId("project-name").value = project?.name ?? "";
        byId("project-description-input").value = project?.description ?? "";
        byId("project-dialog-title").textContent = project ? "Редагування проєкту" : "Новий проєкт";
        showMessage("project-form-error");
        projectDialog.showModal();
        byId("project-name").focus();
    }

    async function afterMutation(message, callback) {
        try {
            await callback();
            showMessage("project-message", message, "success");
        } catch (error) {
            if (error instanceof api.ApiError && error.status === 401) {
                reportError(error, "project-message");
                return;
            }
            clearSelection();
            showMessage("project-message", `${message} Не вдалося оновити дані. Натисніть «Оновити».`, "warning");
        }
    }

    byId("add-project-button").addEventListener("click", () => openProjectForm());
    projectForm.addEventListener("submit", (event) => {
        event.preventDefault();
        action(async () => {
            const payload = {
                name: byId("project-name").value.trim(),
                description: byId("project-description-input").value.trim(),
            };
            if (!payload.name) {
                throw new api.ApiError(422, "Вкажіть назву проєкту.");
            }
            const editing = state.editingId !== null;
            const result = editing
                ? await api.updateProject(state.editingId, payload)
                : await api.createProject(payload);
            projectDialog.close();
            projectForm.reset();
            state.editingId = null;
            await afterMutation(editing ? "Проєкт оновлено." : "Проєкт створено.", async () => {
                await loadProjects(editing ? {} : { offset: 0, search: "" });
                await loadDetail(result.id);

                if (!editing) {
                    byId("project-detail").scrollIntoView({
                        block: "start",
                    });
                }
            });
        }, "project-form-error");
    });

    function openDelete(project) {
        if (isBusy()) {
            return;
        }
        state.deletingId = project.id;
        byId("project-delete-name").textContent = project.name;
        showMessage("project-delete-error");
        deleteDialog.showModal();
    }

    byId("project-confirm-delete").addEventListener("click", () => {
        action(async () => {
            const id = state.deletingId;
            await api.deleteProject(id);
            if (state.selected?.id === id) {
                clearSelection();
            }
            state.deletingId = null;
            deleteDialog.close();
            await afterMutation("Проєкт і його специфікацію видалено.", refresh);
        }, "project-delete-error");
    });

    byId("project-search-form").addEventListener("submit", (event) => {
        event.preventDefault();
        action(async () => {
            await loadProjects({ offset: 0, search: byId("project-search").value.trim() });
            clearSelection();
        });
    });
    byId("project-reset").addEventListener("click", () => action(async () => {
        await loadProjects({ offset: 0, search: "" });
        clearSelection();
    }));
    byId("project-refresh").addEventListener("click", () => action(refresh));
    byId("project-prev").addEventListener("click", () => action(async () => {
        await loadProjects({ offset: Math.max(0, state.offset - PAGE_SIZE) });
        clearSelection();
    }));
    byId("project-next").addEventListener("click", () => action(async () => {
        if (state.hasNext) {
            await loadProjects({ offset: state.offset + PAGE_SIZE });
            clearSelection();
        }
    }));

    function renderDraft() {
        const fragment = document.createDocumentFragment();
        for (const [id, item] of state.draft) {
            const row = document.createElement("tr");
            const quantityCell = document.createElement("td");
            const input = document.createElement("input");
            input.type = "number";
            input.min = "1";
            input.max = "1000000";
            input.step = "1";
            input.required = true;
            input.value = item.quantity;
            input.className = "bom-quantity-input";
            input.setAttribute("aria-label", `Кількість на пристрій: ${item.component.name}`);
            input.addEventListener("input", () => {
                item.quantity = input.value;
            });
            quantityCell.append(input);
            const removeCell = document.createElement("td");
            removeCell.append(createActionButton("Вилучити", () => {
                if (isBusy()) {
                    return;
                }
                state.draft.delete(id);
                renderDraft();
                renderPicker();
            }, true));
            row.append(createElement("td", item.component.name), quantityCell, removeCell);
            fragment.append(row);
        }
        byId("bom-draft-body").replaceChildren(fragment);
        byId("bom-draft-count").textContent = `${state.draft.size} / ${MAX_BOM_ITEMS}`;
        byId("bom-draft-empty").hidden = state.draft.size !== 0;
        syncControls();
    }

    function renderPicker() {
        const fragment = document.createDocumentFragment();
        for (const component of state.pickerItems) {
            const row = document.createElement("tr");
            const name = document.createElement("td");
            name.append(createElement("span", component.name, "component-name"));
            name.append(createElement("span", [component.category, component.value, component.package].filter(Boolean).join(" / "), "component-value"));
            const actionCell = document.createElement("td");
            const button = createActionButton(state.draft.has(component.id) ? "Додано" : "Додати", () => {
                if (isBusy() || state.draft.has(component.id) || state.draft.size >= MAX_BOM_ITEMS) {
                    return;
                }
                state.draft.set(component.id, { component, quantity: "1" });
                renderDraft();
                renderPicker();
            });
            button.dataset.componentId = String(component.id);
            actionCell.append(button);
            row.append(name, createElement("td", component.quantity, "numeric-cell"), createElement("td", formatPrice(component), "price-value"), actionCell);
            fragment.append(row);
        }
        byId("bom-picker-body").replaceChildren(fragment);
        byId("bom-picker-info").textContent = state.pickerItems.length
            ? `Компоненти ${state.pickerOffset + 1}–${state.pickerOffset + state.pickerItems.length}`
            : "Компонентів не знайдено";
        syncControls();
    }

    async function loadPicker({ offset = state.pickerOffset, search = state.pickerSearch } = {}) {
        const components = await api.listComponents({ search, limit: PAGE_SIZE + 1, offset });
        if (!Array.isArray(components)) {
            throw new api.ApiError(0, "Некоректна відповідь каталогу.");
        }
        if (!components.length && offset > 0) {
            return loadPicker({ offset: 0, search });
        }
        state.pickerOffset = offset;
        state.pickerSearch = search;
        state.pickerItems = components.slice(0, PAGE_SIZE);
        state.pickerHasNext = components.length > PAGE_SIZE && offset + PAGE_SIZE <= MAX_OFFSET;
        byId("bom-search").value = search;
        renderPicker();
    }

    byId("edit-bom-button").addEventListener("click", () => action(async () => {
        if (!state.selected) {
            return;
        }
        const project = await api.getProject(state.selected.id);
        renderDetail(project, true);
        clearDraft();
        for (const item of project.bom) {
            state.draft.set(item.component_id, { component: item.component, quantity: String(item.required_quantity) });
        }
        byId("bom-project-name").textContent = project.name;
        renderDraft();
        bomDialog.showModal();
        try {
            await loadPicker();
        } catch (error) {
            reportError(error, "bom-search-error");
        }
    }, "project-detail-message"));

    byId("bom-search-form").addEventListener("submit", (event) => {
        event.preventDefault();
        action(() => loadPicker({ offset: 0, search: byId("bom-search").value.trim() }), "bom-search-error");
    });
    byId("bom-prev").addEventListener("click", () => action(() => loadPicker({ offset: Math.max(0, state.pickerOffset - PAGE_SIZE) }), "bom-search-error"));
    byId("bom-next").addEventListener("click", () => action(async () => {
        if (state.pickerHasNext) {
            await loadPicker({ offset: state.pickerOffset + PAGE_SIZE });
        }
    }, "bom-search-error"));

    byId("bom-form").addEventListener("submit", (event) => {
        event.preventDefault();
        action(async () => {
            if (!state.selected) {
                return;
            }
            const items = [...state.draft].map(([id, item]) => ({ component_id: id, required_quantity: Number(item.quantity) }));
            if (items.length > MAX_BOM_ITEMS || items.some((item) => !Number.isSafeInteger(item.required_quantity) || item.required_quantity < 1 || item.required_quantity > 1000000)) {
                throw new api.ApiError(422, "Перевірте кількість кожного компонента (1–1000000 шт.).");
            }
            const result = await api.replaceBom(state.selected.id, items);
            bomDialog.close();
            renderDetail(result, true);
            try {
                await loadProjects();
                showMessage("project-detail-message", "Специфікацію збережено. Виконайте новий розрахунок.", "success");
            } catch (error) {
                if (error instanceof api.ApiError && error.status === 401) {
                    reportError(error, "project-detail-message");
                    return;
                }
                showMessage("project-detail-message", "Специфікацію збережено. Не вдалося оновити список проєктів.", "warning");
            }
        }, "bom-form-error");
    });
    bomDialog.addEventListener("close", clearDraft);

    function formatMoney(value) {
        if (value === null || value === undefined) {
            return "Недоступно";
        }
        const match = /^(\d+)\.(\d{2})$/.exec(String(value));
        if (!match) {
            return "Недоступно";
        }
        return `${new Intl.NumberFormat("uk-UA").format(BigInt(match[1]))},${match[2]} грн`;
    }

    function renderAnalysis(result) {
        byId("analysis-result-title").textContent = `Партія: ${result.target_quantity} шт.`;
        const status = byId("analysis-status");
        status.textContent = result.bom_empty ? "Порожня специфікація" : result.can_fulfill ? "Комплектування можливе" : "Недостатньо компонентів";
        status.className = `stock-status ${result.bom_empty ? "text-warning" : result.can_fulfill ? "text-success" : "text-danger"}`;
        byId("analysis-maximum").textContent = result.maximum_devices;
        byId("analysis-shortages").textContent = `${result.shortage_component_types} / ${result.total_component_types}`;
        byId("analysis-total").textContent = formatMoney(result.total_cost_uah);
        byId("analysis-purchase").textContent = formatMoney(result.purchase_cost_uah);
        const rates = result.exchange_rates;
        const messages = {
            fresh: "Курси отримано безпосередньо від НБУ.",
            cached: "Використано актуальні курси з кешу.",
            stale: "НБУ недоступний. Використано останні збережені курси; оцінка може бути застарілою.",
            unavailable: "Курси НБУ недоступні. Кількісний аналіз виконано; залежні від курсу суми недоступні.",
            not_required: "Для цього розрахунку конвертація валют не потрібна.",
        };
        const rateStatus = byId("rate-status");
        rateStatus.textContent = messages[rates.status] || "Невідомий стан валютних даних.";
        rateStatus.className = ["stale", "unavailable"].includes(rates.status) ? "text-warning" : "muted-text";
        byId("rate-details").hidden = rates.usd_uah == null || rates.eur_uah == null;
        byId("rate-usd").textContent = String(rates.usd_uah ?? "").replace(".", ",");
        byId("rate-eur").textContent = String(rates.eur_uah ?? "").replace(".", ",");
        byId("rate-date").textContent = rates.exchange_date ?? "";
        byId("rate-fetched").textContent = rates.fetched_at ?? "";
        const fragment = document.createDocumentFragment();
        for (const item of result.items) {
            const row = document.createElement("tr");
            row.append(
                createElement("td", item.name),
                createElement("td", item.required_per_device, "numeric-cell"),
                createElement("td", item.required_quantity, "numeric-cell"),
                createElement("td", item.stock_quantity, "numeric-cell"),
                createElement("td", item.deficit_quantity, `numeric-cell ${item.deficit_quantity ? "text-danger" : "text-success"}`),
                createElement("td", item.maximum_devices, "numeric-cell"),
                createElement("td", formatMoney(item.total_cost_uah), "numeric-cell"),
                createElement("td", formatMoney(item.purchase_cost_uah), "numeric-cell"),
            );
            fragment.append(row);
        }
        byId("analysis-body").replaceChildren(fragment);
        byId("analysis-result").hidden = false;
    }

    byId("analysis-quantity").addEventListener("input", clearAnalysis);
    byId("analysis-form").addEventListener("submit", (event) => {
        event.preventDefault();
        action(async () => {
            if (!state.selected) {
                return;
            }
            clearAnalysis();
            const quantity = byId("analysis-quantity").valueAsNumber;
            if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > 10000) {
                throw new api.ApiError(422, "Вкажіть кількість від 1 до 10000 пристроїв.");
            }
            const result = await api.getAssemblyAnalysis(state.selected.id, quantity);
            if (byId("analysis-quantity").valueAsNumber !== quantity) {
                showMessage("analysis-message", "Кількість змінено. Повторіть розрахунок.", "warning");
                return;
            }
            renderAnalysis(result);
        }, "analysis-message");
    });

    return { reset, show, hide, syncControls };
}
