const invoiceForm = document.querySelector("#invoice-form");
const invoiceApp = document.querySelector(".invoice-app");
const invoiceItemsData = JSON.parse(document.querySelector("#invoice-items-data").textContent);
const invoiceBody = document.querySelector("[data-invoice-lines]");
const invoiceLocale = document.documentElement.lang || "tr-TR";
const money = new Intl.NumberFormat(invoiceLocale, {minimumFractionDigits: 2, maximumFractionDigits: 2});
const emptyLineLabel = invoiceApp.dataset.emptyLabel;

function updatePreview() {
  const field = name => invoiceForm.elements.namedItem(name);
  const text = (selector, value, fallback = "—") => {
    const node = document.querySelector(selector);
    if (node) node.textContent = value.trim() || fallback;
  };
  text("[data-preview-customer]", field("customer_name").value);
  text("[data-preview-address]", field("postal_address").value || field("address").value);
  text("[data-preview-tax-office]", field("tax_office").value);
  text("[data-preview-tax-number]", field("tax_number").value);
  text("[data-preview-email]", field("email").value, "");
  text("[data-preview-description]", field("description").value, "");
  const date = field("invoice_date").value;
  document.querySelector("[data-preview-date]").textContent = date
    ? new Intl.DateTimeFormat(invoiceLocale).format(new Date(`${date}T12:00:00`))
    : "";
  const layout = field("layout").value;
  document.querySelector("[data-preview-layout]").textContent =
    invoiceForm.querySelector(`[name="layout"]:checked`)?.closest("label").textContent.trim() || "";
  let items = invoiceItemsData;
  if (["cumulative", "all_inclusive"].includes(layout) && items.length) {
    items = [{
      label: layout === "all_inclusive"
        ? invoiceApp.dataset.allInclusiveLabel
        : invoiceApp.dataset.cumulativeLabel,
      description: "",
      amount: items.reduce((total, item) => total + Number(item.amount), 0).toFixed(2),
    }];
  } else if (["income_cumulative", "accommodation_separate"].includes(layout)) {
    const groups = new Map();
    for (const item of invoiceItemsData) {
      const key = layout === "accommodation_separate"
        ? (item.category === "accommodation"
          ? invoiceApp.dataset.accommodationLabel
          : invoiceApp.dataset.otherLabel)
        : item.label;
      const group = groups.get(key) || {label: key, description: "", amount: 0};
      group.amount += Number(item.amount);
      groups.set(key, group);
    }
    items = [...groups.values()].map(item => ({...item, amount: item.amount.toFixed(2)}));
  }
  invoiceBody.replaceChildren();
  if (!items.length) {
    const row = invoiceBody.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 2;
    cell.textContent = emptyLineLabel;
    return;
  }
  let total = 0;
  for (const item of items) {
    const amount = Number(item.amount);
    total += amount;
    const row = invoiceBody.insertRow();
    row.insertCell().textContent = [item.label, item.description].filter(Boolean).join(" · ");
    row.insertCell().textContent = money.format(amount);
  }
  document.querySelector("[data-invoice-total]").textContent = `${money.format(total)} TL`;
}

for (const name of ["invoice_date", "customer_name", "tax_office", "tax_number", "address", "postal_address", "description", "email"]) {
  invoiceForm.elements.namedItem(name)?.addEventListener("input", updatePreview);
}
invoiceForm.querySelectorAll('[name="layout"]').forEach(radio => radio.addEventListener("change", updatePreview));
invoiceForm.elements.namedItem("bill_to_guest")?.addEventListener("change", event => {
  const url = new URL(window.location.href);
  if (event.target.value) url.searchParams.set("guest", event.target.value);
  else url.searchParams.delete("guest");
  window.location.assign(url);
});

document.querySelector("[data-invoice-print]").addEventListener("click", () => window.print());
if (new URLSearchParams(window.location.search).get("print") === "1") {
  window.addEventListener("load", () => window.print(), { once: true });
}
document.querySelector("[data-invoice-agency]").addEventListener("click", () => {
  invoiceForm.elements.namedItem("customer_name").value = invoiceForm.elements.namedItem("agency").value;
  updatePreview();
});
document.querySelector("[data-invoice-customer]").addEventListener("click", () => {
  const select = invoiceForm.elements.namedItem("bill_to_guest");
  invoiceForm.elements.namedItem("customer_name").value =
    select.selectedOptions[0]?.textContent || document.querySelector("[data-preview-customer]").textContent;
  updatePreview();
});
document.querySelector("[data-invoice-address]").addEventListener("click", () => {
  const address = invoiceForm.elements.namedItem("address");
  invoiceForm.elements.namedItem("postal_address").value = address.value;
  updatePreview();
});
document.querySelector("[data-invoice-export]").addEventListener("click", () => {
  const chargeRows = [...invoiceBody.rows].map(row => [
    invoiceApp.dataset.chargeLabel, ...[...row.cells].map(cell => cell.textContent),
  ]);
  const paymentRows = [...document.querySelector("[data-invoice-payments]").rows]
    .map(row => [invoiceApp.dataset.paymentLabel, ...[...row.cells].map(cell => cell.textContent)]);
  const rows = [
    [invoiceApp.dataset.typeLabel, invoiceApp.dataset.descriptionLabel, invoiceApp.dataset.amountLabel],
    ...chargeRows,
    [invoiceApp.dataset.paymentsLabel, "", ""],
    ...paymentRows,
    [invoiceApp.dataset.totalLabel, "", document.querySelector("[data-invoice-total]").textContent],
  ];
  const csv = rows
    .map(row => row.map(value => `"${value.replaceAll('"', '""')}"`).join(";"))
    .join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff", csv], {type: "text/csv;charset=utf-8"}));
  link.download = `invoice-draft-${invoiceApp.dataset.reservation}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

document.querySelector("[data-preview-time]").textContent =
  new Intl.DateTimeFormat(invoiceLocale, {hour: "2-digit", minute: "2-digit"}).format(new Date());
updatePreview();
