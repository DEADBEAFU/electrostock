/* HTTP client for the ElectroStock REST API. */

import { config } from "./config.js";

let apiKey = null;

export class ApiError extends Error {
    constructor(status, message) {
        super(message);
        this.name = "ApiError";
        this.status = status;
    }
}

function getErrorMessage(status) {
    switch (status) {
        case 401:
            return "API-ключ відсутній або неправильний.";
        case 403:
            return "Доступ заборонено.";
        case 404:
            return "Запитаний запис не знайдено.";
        case 409:
            return "Операція конфліктує з наявними даними.";
        case 422:
            return "Перевірте правильність введених даних.";
        case 429:
            return "Забагато запитів. Спробуйте пізніше.";
        default:
            if (status >= 500) {
                return "Помилка сервера. Спробуйте пізніше.";
            }

            return `Помилка HTTP ${status}.`;
    }
}

async function request(
    path,
    { method = "GET", body, key = apiKey } = {},
) {
    const headers = {
        Accept: "application/json",
    };

    if (key) {
        headers["X-API-Key"] = key;
    }

    if (body !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    let response;

    try {
        response = await fetch(`${config.apiBaseUrl}${path}`, {
            method,
            headers,
            body: body === undefined ? undefined : JSON.stringify(body),
            credentials: "omit",
            cache: "no-store",
            redirect: "error",
            referrerPolicy: "no-referrer",
            signal: AbortSignal.timeout(config.requestTimeout),
        });
    } catch (error) {
        if (error.name === "TimeoutError") {
            throw new ApiError(0, "Перевищено час очікування відповіді.");
        }

        throw new ApiError(0, "Не вдалося підключитися до API.");
    }

    if (!response.ok) {
        let message = getErrorMessage(response.status);

        if (response.status === 429) {
            const retryAfter = response.headers.get("Retry-After");

            if (retryAfter && /^\d+$/.test(retryAfter)) {
                message = `Ліміт запитів вичерпано. Повторіть через ${retryAfter} с.`;
            }
        }

        if (response.status === 409 && method === "DELETE" && path.startsWith("/components/")) {
            message = "Компонент використовується у специфікації проєкту. Спочатку вилучіть його з BOM.";
        }

        throw new ApiError(response.status, message);
    }

    if (response.status === 204) {
        return null;
    }

    try {
        return await response.json();
    } catch {
        throw new ApiError(
            response.status,
            "Сервер повернув некоректну відповідь.",
        );
    }
}

export async function authenticate(key) {
    apiKey = null;

    const result = await request("/auth/check", { key });

    if (
        result.authenticated !== true ||
        typeof result.key_id !== "string"
    ) {
        throw new ApiError(0, "Некоректна відповідь автентифікації.");
    }

    apiKey = key;

    return result;
}

export function clearApiKey() {
    apiKey = null;
}

export function getHealth() {
    return request("/health", { key: null });
}

export function getAuthor() {
    return request("/author", { key: null });
}

export function listComponents(parameters = {}) {
    const query = new URLSearchParams();

    for (const [name, value] of Object.entries(parameters)) {
        if (value !== undefined && value !== null && value !== "") {
            query.set(name, String(value));
        }
    }

    const queryString = query.toString();
    const path = queryString
        ? `/components?${queryString}`
        : "/components";

    return request(path);
}

export function getComponent(id) {
    return request(`/components/${encodeURIComponent(id)}`);
}

export function createComponent(component) {
    return request("/components", {
        method: "POST",
        body: component,
    });
}

export function updateComponent(id, component) {
    return request(`/components/${encodeURIComponent(id)}`, {
        method: "PUT",
        body: component,
    });
}

export function deleteComponent(id) {
    return request(`/components/${encodeURIComponent(id)}`, {
        method: "DELETE",
    });
}

export function getVersion() {
    return request("/version", { key: null });
}

export function listProjects(parameters = {}) {
    const query = new URLSearchParams();

    for (const [name, value] of Object.entries(parameters)) {
        if (value !== undefined && value !== null && value !== "") {
            query.set(name, String(value));
        }
    }

    return request(query.size ? `/projects?${query}` : "/projects");
}

export function getProject(id) {
    return request(`/projects/${encodeURIComponent(id)}`);
}

export function createProject(project) {
    return request("/projects", { method: "POST", body: project });
}

export function updateProject(id, project) {
    return request(`/projects/${encodeURIComponent(id)}`, {
        method: "PUT",
        body: project,
    });
}

export function deleteProject(id) {
    return request(`/projects/${encodeURIComponent(id)}`, {
        method: "DELETE",
    });
}

export function replaceBom(id, items) {
    return request(`/projects/${encodeURIComponent(id)}/bom`, {
        method: "PUT",
        body: { items },
    });
}

export function getAssemblyAnalysis(id, quantity) {
    return request(
        `/projects/${encodeURIComponent(id)}/analysis?quantity=${encodeURIComponent(quantity)}`,
    );
}
