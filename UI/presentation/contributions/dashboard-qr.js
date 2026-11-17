// Closing slide: QR code for the public, phone-friendly dashboard (Azure Static Web Apps).
// The QR image is a local file, so the slide also works offline (file://).
(function (P) {
"use strict";
const URL_TEXT = "ashy-smoke-0a5d3e200.3.azurestaticapps.net";

P.registerSection({ id: "dashboard", render(context) {
  const { h, slide } = context.shared;
  return slide(context.id, "Explore it yourself", "Try the results on your phone", null,
    h("div", { class: "qr-layout" },
      h("img", { class: "qr-code", src: "presentation/assets/dashboard-qr.png", alt: `QR code linking to https://${URL_TEXT}` }),
      h("div", { class: "qr-text" },
        h("p", { class: "qr-lede" }, "Scan to open the dashboard: every model on the same 70,055 test flights, by tier, month, carrier, time of day and weather."),
        h("p", { class: "qr-url" }, URL_TEXT),
        h("p", { class: "qr-note" }, "Aggregated results only; no flight-level data is published."))));
} });
})(window.Presentation);
