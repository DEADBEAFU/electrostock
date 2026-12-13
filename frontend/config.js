/* ElectroStock frontend configuration. */

const localOrigin = "http://127.0.0.1:5500";
const productionOrigin = "https://yevhen-mykola-svinarov.politechlinux.webuniverseua.com";

const apiOrigins = {
    [localOrigin]: "http://127.0.0.1:8000",
    [productionOrigin]: "https://api.yevhen-mykola-svinarov.politechlinux.webuniverseua.com",
};

const apiBaseUrl = apiOrigins[window.location.origin];

if (!apiBaseUrl) {
    throw new Error("Unsupported frontend origin");
}

export const config = Object.freeze({
    apiBaseUrl,
    requestTimeout: 10000,
    defaultPageSize: 10,
});
