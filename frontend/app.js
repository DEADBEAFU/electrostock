/* ElectroStock user interface logic. */

import { config } from "./config.js";
import * as api from "./api.js";
import { createProjectsWorkspace } from "./projects.js";

const byId = (id) => document.getElementById(id);

const authSection = byId("auth-section");
const catalogSection = byId("catalog-section");
const authForm = byId("auth-form");
const componentForm = byId("component-form");
const filterForm = byId("filter-form");
const componentDialog = byId("component-dialog");
const detailsDialog = byId("details-dialog");
const deleteDialog = byId("delete-dialog");
const aboutDialog = byId("about-dialog");

const state = {
    offset: 0,
    pageSize: config.defaultPageSize,
    hasNext: false,
    filters: {},
    busy: false,
    editingId: null,
    deletingId: null,
};

function createElement(tag, text, className = "") {
    const element = document.createElement(tag);

    element.textContent = text;

    if (className) {
        element.className = className;
    }

    return element;
}

function showMessage(id, message = "", type = "") {
    const element = byId(id);

    element.textContent = message;
    element.className = type ? `message message-${type}` : "message";
    element.hidden = !message;
}

function setBusy(busy) {
    state.busy = busy;

    for (const button of document.querySelectorAll("button")) {
        button.disabled = busy;
    }

    byId("api-key").disabled = busy;
    byId("page-size").disabled = busy;

    projectsWorkspace.syncControls();

    if (!busy) {
        byId("previous-page-button").disabled = state.offset === 0;
        byId("next-page-button").disabled = !state.hasNext;
        byId("page-size").value = String(state.pageSize);
    }
}

function closeDialogs() {
    for (const dialog of document.querySelectorAll("dialog[open]")) {
        dialog.close();
    }
}

function logout() {
    api.clearApiKey();
    closeDialogs();
    projectsWorkspace.reset();
    byId("workspace-nav").hidden = true;
    byId("catalog-nav").setAttribute("aria-current", "page");
    byId("projects-nav").removeAttribute("aria-current");

    state.offset = 0;
    state.pageSize = config.defaultPageSize;
    state.hasNext = false;
    state.filters = {};
    state.editingId = null;
    state.deletingId = null;

    authForm.reset();
    componentForm.reset();
    filterForm.reset();

    byId("components-body").replaceChildren();
    byId("component-details").replaceChildren();
    byId("delete-component-name").textContent = "";

    byId("connection-status").textContent = "Не підключено";
    byId("connection-status").classList.remove("is-connected");

    byId("logout-button").hidden = true;
    catalogSection.hidden = true;
    authSection.hidden = false;

    showMessage("auth-error");
    showMessage("catalog-message");
    showMessage("component-form-error");
    showMessage("delete-error");

    renderStatistics([]);
    renderPagination(0);

    byId("api-key").focus();
}

function reportError(error, target) {
    const message = error instanceof api.ApiError
        ? error.message
        : "Не вдалося виконати операцію.";

    if (
        error instanceof api.ApiError &&
        error.status === 401 &&
        authSection.hidden
    ) {
        logout();
        showMessage("auth-error", message, "error");
        return;
    }

    showMessage(target, message, "error");
}

async function runAction(action, errorTarget = "catalog-message") {
    if (state.busy) {
        return;
    }

    setBusy(true);
    showMessage(errorTarget);

    try {
        await action();
    } catch (error) {
        reportError(error, errorTarget);
    } finally {
        setBusy(false);
    }
}

function formatPrice(component) {
    return new Intl.NumberFormat("uk-UA", {
        style: "currency",
        currency: component.currency,
        currencyDisplay: "code",
    }).format(component.unit_price_minor / 100);
}

function getStockStatus(component) {
    if (component.quantity === 0) {
        return {
            text: "Відсутній",
            className: "text-danger",
        };
    }

    if (component.low_stock) {
        return {
            text: "Низький запас",
            className: "text-warning",
        };
    }

    return {
        text: "Достатньо",
        className: "text-success",
    };
}

function renderStatistics(components) {
    byId("stat-total").textContent = components.length;

    byId("stat-low-stock").textContent = components.filter(
        (component) => component.low_stock,
    ).length;

    byId("stat-out-of-stock").textContent = components.filter(
        (component) => component.quantity === 0,
    ).length;
}

function renderPagination(count) {
    const page = Math.floor(state.offset / state.pageSize) + 1;

    byId("page-number").textContent = page;

    byId("pagination-info").textContent = count
        ? `Позиції ${state.offset + 1}–${state.offset + count}`
        : "Компонентів не знайдено";

    byId("previous-page-button").disabled =
        state.busy || state.offset === 0;

    byId("next-page-button").disabled =
        state.busy || !state.hasNext;
}

function createActionButton(label, action, danger = false) {
    const className = danger
        ? "button-table button-table-danger"
        : "button-table";

    const button = createElement("button", label, className);

    button.type = "button";
    button.disabled = state.busy;
    button.addEventListener("click", action);

    return button;
}

function renderComponents(components) {
    const tbody = byId("components-body");
    const fragment = document.createDocumentFragment();

    for (const component of components) {
        const row = document.createElement("tr");

        const nameCell = document.createElement("td");
        nameCell.append(
            createElement("span", component.name, "component-name"),
        );

        if (component.value) {
            nameCell.append(
                createElement(
                    "span",
                    component.value,
                    "component-value",
                ),
            );
        }

        const stock = getStockStatus(component);
        const stockCell = document.createElement("td");

        stockCell.append(
            createElement(
                "span",
                String(component.quantity),
                `stock-quantity ${stock.className}`,
            ),
            createElement(
                "span",
                stock.text,
                `stock-status ${stock.className}`,
            ),
        );

        const priceCell = createElement(
            "td",
            formatPrice(component),
            "price-value",
        );

        const actionsCell = document.createElement("td");
        const actions = document.createElement("div");

        actions.className = "row-actions";

        actions.append(
            createActionButton(
                "Переглянути",
                () => runAction(() => openDetails(component.id)),
            ),
            createActionButton(
                "Редагувати",
                () => runAction(() => openEditForm(component.id)),
            ),
            createActionButton(
                "Видалити",
                () => openDeleteDialog(component),
                true,
            ),
        );

        actionsCell.append(actions);

        row.append(
            nameCell,
            createElement("td", component.category),
            createElement("td", component.package || "Не вказано"),
            createElement(
                "td",
                component.storage_location || "Не вказано",
            ),
            stockCell,
            priceCell,
            actionsCell,
        );

        fragment.append(row);
    }

    tbody.replaceChildren(fragment);
    byId("empty-state").hidden = components.length !== 0;

    renderStatistics(components);
    renderPagination(components.length);
}

function readFilters() {
    return {
        search: byId("search").value.trim(),
        category: byId("category-filter").value.trim(),
        low_stock: byId("stock-filter").value,
    };
}

async function loadCatalog({
    offset = state.offset,
    pageSize = state.pageSize,
    filters = state.filters,
} = {}) {
    const components = await api.listComponents({
        ...filters,
        limit: pageSize + 1,
        offset,
    });

    if (!Array.isArray(components)) {
        throw new api.ApiError(0, "Некоректна відповідь каталогу.");
    }

    if (components.length === 0 && offset > 0) {
        return loadCatalog({ offset: 0, pageSize, filters });
    }

    state.offset = offset;
    state.pageSize = pageSize;
    state.filters = { ...filters };

    state.hasNext =
        components.length > pageSize &&
        offset + pageSize <= 1000000;

    renderComponents(components.slice(0, pageSize));
}

async function refreshAfterChange(message, offset = state.offset) {
    try {
        await loadCatalog({ offset });
        showMessage("catalog-message", message, "success");
    } catch (error) {
        if (error instanceof api.ApiError && error.status === 401) {
            reportError(error, "catalog-message");
            return;
        }

        showMessage(
            "catalog-message",
            `${message} Не вдалося оновити список. Натисніть «Оновити».`,
            "warning",
        );
    }
}

/* Authentication */

authForm.addEventListener("submit", (event) => {
    event.preventDefault();

    runAction(async () => {
        const key = byId("api-key").value.trim();

        byId("api-key").value = "";

        if (!key) {
            throw new api.ApiError(401, "Введіть API-ключ.");
        }

        await api.authenticate(key);

        byId("connection-status").textContent = "Підключено";
        byId("connection-status").classList.add("is-connected");

        authSection.hidden = true;
        catalogSection.hidden = false;
        byId("workspace-nav").hidden = false;
        byId("logout-button").hidden = false;

        try {
            await loadCatalog({ offset: 0 });
        } catch (error) {
            reportError(error, "catalog-message");
        }
    }, "auth-error");
});

byId("logout-button").addEventListener("click", logout);

/* Catalog controls */

filterForm.addEventListener("submit", (event) => {
    event.preventDefault();

    runAction(() => loadCatalog({
        offset: 0,
        filters: readFilters(),
    }));
});

byId("reset-filters-button").addEventListener("click", () => {
    filterForm.reset();

    runAction(() => loadCatalog({
        offset: 0,
        filters: {},
    }));
});

byId("refresh-button").addEventListener("click", () => {
    runAction(() => loadCatalog());
});

byId("page-size").addEventListener("change", (event) => {
    const pageSize = Number(event.target.value);

    runAction(() => loadCatalog({
        offset: 0,
        pageSize,
    }));
});

byId("previous-page-button").addEventListener("click", () => {
    runAction(() => loadCatalog({
        offset: Math.max(0, state.offset - state.pageSize),
    }));
});

byId("next-page-button").addEventListener("click", () => {
    if (state.hasNext) {
        runAction(() => loadCatalog({
            offset: state.offset + state.pageSize,
        }));
    }
});

/* Component forms */

function openCreateForm() {
    state.editingId = null;

    componentForm.reset();

    byId("component-dialog-title").textContent = "Новий компонент";

    showMessage("component-form-error");
    componentDialog.showModal();
    byId("component-name").focus();
}

async function openEditForm(id) {
    const component = await api.getComponent(id);

    state.editingId = id;

    componentForm.reset();

    for (const field of [
        "name",
        "category",
        "value",
        "package",
        "storage_location",
        "quantity",
        "low_stock_threshold",
        "currency",
        "notes",
    ]) {
        componentForm.elements.namedItem(field).value = component[field];
    }

    byId("component-price").value =
        (component.unit_price_minor / 100).toFixed(2);

    byId("component-dialog-title").textContent = "Редагування компонента";

    showMessage("component-form-error");
    componentDialog.showModal();
    byId("component-name").focus();
}

function readComponentForm() {
    const data = new FormData(componentForm);

    const payload = {
        name: data.get("name").trim(),
        category: data.get("category").trim(),
        value: data.get("value").trim(),
        package: data.get("package").trim(),
        quantity: byId("component-quantity").valueAsNumber,
        low_stock_threshold: byId("component-threshold").valueAsNumber,
        storage_location: data.get("storage_location").trim(),
        unit_price_minor: Math.round(
            byId("component-price").valueAsNumber * 100,
        ),
        currency: data.get("currency"),
        notes: data.get("notes").trim(),
    };

    if (!payload.name || !payload.category) {
        throw new api.ApiError(422, "Вкажіть назву та категорію.");
    }

    for (const field of [
        "quantity",
        "low_stock_threshold",
        "unit_price_minor",
    ]) {
        if (!Number.isSafeInteger(payload[field]) || payload[field] < 0) {
            throw new api.ApiError(
                422,
                "Перевірте кількість, поріг запасу та ціну.",
            );
        }
    }

    return payload;
}

byId("add-component-button").addEventListener("click", openCreateForm);

componentForm.addEventListener("submit", (event) => {
    event.preventDefault();

    runAction(async () => {
        const component = readComponentForm();
        const editing = state.editingId !== null;

        if (editing) {
            await api.updateComponent(state.editingId, component);
        } else {
            await api.createComponent(component);
        }

        componentDialog.close();
        state.editingId = null;
        componentForm.reset();

        await refreshAfterChange(
            editing ? "Компонент оновлено." : "Компонент додано.",
            editing ? state.offset : 0,
        );
    }, "component-form-error");
});

/* Component details */

async function openDetails(id) {
    const component = await api.getComponent(id);
    const details = byId("component-details");

    const fields = [
        ["ID", component.id],
        ["Назва", component.name],
        ["Категорія", component.category],
        ["Номінал або значення", component.value],
        ["Корпус", component.package],
        ["Місце зберігання", component.storage_location],
        ["Кількість, шт.", component.quantity],
        ["Поріг низького запасу", component.low_stock_threshold],
        ["Стан запасу", getStockStatus(component).text],
        ["Ціна за одиницю", formatPrice(component)],
        ["Примітки", component.notes],
        ["Створено (UTC)", component.created_at],
        ["Оновлено (UTC)", component.updated_at],
    ];

    details.replaceChildren();

    for (const [label, value] of fields) {
        details.append(
            createElement("dt", label),
            createElement("dd", String(value ?? "") || "Не вказано"),
        );
    }

    detailsDialog.showModal();
}

/* Component deletion */

function openDeleteDialog(component) {
    if (state.busy) {
        return;
    }

    state.deletingId = component.id;

    byId("delete-component-name").textContent = component.name;

    showMessage("delete-error");
    deleteDialog.showModal();
}

byId("confirm-delete-button").addEventListener("click", () => {
    runAction(async () => {
        await api.deleteComponent(state.deletingId);

        state.deletingId = null;
        deleteDialog.close();

        await refreshAfterChange("Компонент видалено.");
    }, "delete-error");
});

/* Dialog controls */

for (const button of document.querySelectorAll("[data-close-dialog]")) {
    button.addEventListener("click", () => {
        if (!state.busy) {
            byId(button.dataset.closeDialog).close();
        }
    });
}

for (const dialog of document.querySelectorAll("dialog")) {
    dialog.addEventListener("cancel", (event) => {
        if (state.busy) {
            event.preventDefault();
        }
    });
}

/* Application information */

byId("about-button").addEventListener("click", () => {
    aboutDialog.showModal();
    byId("about-version").textContent = "Не перевірено";
    byId("about-revision").textContent = "Не перевірено";
    runAction(async () => {
        const version = await api.getVersion();
        byId("about-version").textContent = version.version;
        byId("about-revision").textContent = version.git_commit;
    }, "about-version-message");
});

byId("api-docs-link").href = `${config.apiBaseUrl}/docs`;

byId("page-size").value = String(state.pageSize);


/* Project workspace and navigation */

const projectsWorkspace = createProjectsWorkspace({
    runAction,
    showMessage,
    createElement,
    createActionButton,
    formatPrice,
    isBusy: () => state.busy,
    reportError,
});

byId("catalog-nav").addEventListener("click", () => {
    if (state.busy || !catalogSection.hidden) {
        return;
    }
    runAction(async () => {
        projectsWorkspace.hide();
        catalogSection.hidden = false;
        byId("catalog-nav").setAttribute("aria-current", "page");
        byId("projects-nav").removeAttribute("aria-current");
        await loadCatalog();
    });
});

byId("projects-nav").addEventListener("click", () => {
    if (state.busy || catalogSection.hidden) {
        return;
    }
    runAction(async () => {
        catalogSection.hidden = true;
        byId("projects-nav").setAttribute("aria-current", "page");
        byId("catalog-nav").removeAttribute("aria-current");
        await projectsWorkspace.show();
    }, "project-message");
});

projectsWorkspace.reset();
