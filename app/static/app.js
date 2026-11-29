const byId = id => document.getElementById(id);
const categories = {
  checking: {
    heading: "Current accounts",
    description: "Compare monthly fees, waiver conditions, debit cards and ATM access.",
    columns: [
      ["fee", "Monthly fee", "money"], ["fee_waiver", "Fee can be waived", "bool"],
      ["debit_cost", "Debit card"], ["atm", "ATM withdrawals"],
    ],
    extra: [["monthly_deposit", "Monthly funding threshold", "money"], ["min_balance", "Balance threshold", "money"]],
    sorts: [["bank", "Provider A–Z"], ["fee", "Monthly fee"]],
  },
  cards: {
    heading: "Credit cards",
    description: "Compare credit, charge and debit cards by annual fee, foreign purchase fees and repayment terms.",
    columns: [
      ["card_type", "Card type", "type"], ["annual_fee", "Annual fee", "money"],
      ["fx", "Foreign purchase fee", "percent"], ["apr", "Purchase APR"], ["rewards", "Rewards"],
    ],
    extra: [["cash", "Cash withdrawal fees"], ["repayment", "Repayment options"]],
    sorts: [["annual_fee", "Lowest annual fee"], ["fx", "Lowest foreign purchase fee"], ["bank", "Provider A–Z"]],
  },
  savings: {
    heading: "Easy-access savings",
    description: "Compare introductory and ongoing rates and estimate interest for your balance.",
    columns: [
      ["rate", "Headline rate", "percent"], ["ongoing", "Ongoing rate", "percent"],
      ["promo_months", "Intro period", "months"], ["estimate", "Est. interest", "money"],
      ["withdrawals", "Withdrawals"],
    ],
    extra: [["promo_cap", "Introductory balance cap", "cap"], ["protection", "Deposit protection"]],
    sorts: [["estimate", "Highest estimated interest"], ["rate", "Highest headline rate"], ["bank", "Provider A–Z"]],
  },
};
const params = new URLSearchParams(location.search);
let category = Object.hasOwn(categories, params.get("category")) ? params.get("category") : "checking";
let markets;
let offers = [];
let requestVersion = 0;
let loading = true;
let error = "";
const market = byId("market");
const sort = byId("sort");
const dialog = byId("dialog");

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

async function getJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("The comparison service could not load this data.");
  return response.json();
}

function currency(value, digits = 0) {
  return new Intl.NumberFormat("en", {
    style: "currency", currency: markets[market.value].currency,
    minimumFractionDigits: digits, maximumFractionDigits: Math.max(digits, 2),
  }).format(value);
}

function format(value, kind, field) {
  if (value == null) return "—";
  if (kind === "money") return currency(value, field === "estimate" ? 2 : 0);
  if (kind === "cap") return value === 0 ? "No stated limit" : currency(value);
  if (kind === "percent") return `${value}%`;
  if (kind === "months") return value ? `${value} mo.` : "Standard rate";
  if (kind === "type") return value[0].toUpperCase() + value.slice(1);
  if (kind === "bool") return value ? "Yes" : "No";
  return value;
}

function estimatedInterest(terms) {
  const balanceInput = byId("balance");
  const balance = balanceInput.valueAsNumber;
  const months = Number(byId("period").value);
  if (!balanceInput.validity.valid || !Number.isFinite(balance) || terms.rate == null || terms.promo_months == null) return null;
  if (terms.promo_months === 0) return balance * terms.rate * months / 1200;
  if (terms.promo_cap == null) return null;
  const promoMonths = Math.min(terms.promo_months, months);
  const promoBalance = terms.promo_cap === 0 ? balance : Math.min(balance, terms.promo_cap);
  const standardBalanceMonths = balance * months - promoBalance * promoMonths;
  if (standardBalanceMonths > 0 && terms.ongoing == null) return null;
  return (promoBalance * promoMonths * terms.rate + standardBalanceMonths * (terms.ongoing ?? 0)) / 1200;
}

function openDialog(title, content) {
  byId("dialog-title").textContent = title;
  byId("dialog-content").replaceChildren(...content);
  dialog.showModal();
}

byId("method").addEventListener("click", () => openDialog("Methodology", [
  element("p", "Current accounts show the standard monthly fee before any waiver. Use the fee filter to find accounts with no monthly fee, a waivable fee, or a fixed fee. See offer details for qualifying balance, funding and eligibility rules."),
  element("p", "Cards are grouped by credit, charge or debit. Purchase APR and cash withdrawal terms can differ. Select Details to see the available terms."),
  element("p", "Savings estimates use simple interest before tax, with a constant balance and unchanged rates. The introductory rate applies up to its duration and cap. Any remaining balance and time use the ongoing rate. A dash indicates missing information."),
  element("p", "The update service reads configured provider documents and proposes terms with supporting excerpts. Reviewed offers show a provider source and a verification date. Changes are published after review."),
]));

function sourceLink(url, label) {
  const link = element("a", label);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function showOffer(offer, estimate) {
  const config = categories[category];
  const content = [element("p", offer.name)];
  if (offer.verified_at) {
    const date = new Intl.DateTimeFormat("en", {dateStyle: "medium", timeZone: "UTC"}).format(new Date(offer.verified_at));
    content.push(element("p", `Last verified ${date}`), sourceLink(offer.url, "Provider terms"));
    if (offer.note) content.push(element("p", offer.note));
    if (offer.references?.length) {
      const references = element("ul");
      for (const {url, label} of offer.references) {
        const item = element("li");
        item.append(sourceLink(url, label));
        references.append(item);
      }
      content.push(references);
    }
    if (["pending", "error", "rejected"].includes(offer.source_status)) {
      content.push(element("p", "The latest source check did not confirm these terms. See the provider for current terms."));
    }
  }
  const terms = element("dl");
  for (const [field, label, kind] of [...config.columns, ...config.extra]) {
    terms.append(element("dt", label), element("dd", format(field === "estimate" ? estimate : offer.terms[field], kind, field)));
  }
  content.push(terms);
  if (offer.evidence) {
    const details = element("details");
    const evidence = element("dl");
    for (const [field, label] of [...config.columns, ...config.extra]) {
      if (offer.evidence[field]) evidence.append(element("dt", label), element("dd", offer.evidence[field]));
    }
    details.append(element("summary", "Source excerpts"), evidence);
    content.push(details);
  }
  openDialog(offer.bank, content);
}

function providerCell(offer) {
  const cell = element("td");
  const row = element("div", null, "provider");
  const initial = element("span", offer.bank.trim().slice(0, 2).toUpperCase(), "provider-mark");
  initial.setAttribute("aria-hidden", "true");
  const label = element("div");
  label.append(element("strong", offer.bank), element("small", offer.name));
  row.append(initial, label);
  cell.append(row);
  return cell;
}

function accountFeeType(terms) {
  if (terms.fee_waiver === true) return "waivable";
  if (terms.fee_waiver !== false || terms.fee == null) return "";
  return terms.fee === 0 ? "free" : "paid";
}

function renderRows() {
  const config = categories[category];
  const search = byId("search").value.trim().toLocaleLowerCase();
  const filterType = category === "cards" ? byId("card-type").value : "";
  const feeFilter = category === "checking" ? byId("account-fee").value : "";
  const matching = offers.filter(offer => `${offer.bank} ${offer.name}`.toLocaleLowerCase().includes(search)
    && (!filterType || offer.terms.card_type === filterType)
    && (!feeFilter || accountFeeType(offer.terms) === feeFilter));
  const rows = matching.map(offer => ({
    offer,
    estimate: category === "savings" ? estimatedInterest(offer.terms) : null,
  }));
  const key = sort.value;
  rows.sort((a, b) => {
    const byBank = a.offer.bank.localeCompare(b.offer.bank);
    if (key === "bank") return byBank;
    const left = key === "estimate" ? a.estimate : a.offer.terms[key];
    const right = key === "estimate" ? b.estimate : b.offer.terms[key];
    if (left == null || right == null) return Number(left == null) - Number(right == null) || byBank;
    return (key === "estimate" || key === "rate" ? right - left : left - right) || byBank;
  });
  const headers = element("tr");
  for (const label of ["Provider", ...config.columns.map(([, title]) => title), "Details"]) {
    const header = element("th", label);
    header.scope = "col";
    headers.append(header);
  }
  byId("columns").replaceChildren(headers);
  byId("rows").replaceChildren(...rows.map(({offer, estimate}) => {
    const row = element("tr");
    row.append(providerCell(offer));
    for (const [field, , kind] of config.columns) {
      const value = field === "estimate" ? estimate : offer.terms[field];
      const label = format(value, kind, field);
      const cell = element("td");
      if ((field === "fee" || field === "annual_fee") && value === 0) {
        cell.append(element("span", label, "good"));
      } else {
        cell.textContent = label;
      }
      row.append(cell);
    }
    const cell = element("td");
    const button = element("button", "View details", "plain");
    button.type = "button";
    button.setAttribute("aria-label", `View details for ${offer.bank} ${offer.name}`);
    button.addEventListener("click", () => showOffer(offer, estimate));
    cell.append(button);
    row.append(cell);
    return row;
  }));
  byId("table-scroll").hidden = !rows.length;
  const empty = byId("empty");
  empty.hidden = !!rows.length;
  empty.textContent = loading ? "Loading offers…" : error || (offers.length
    ? "No offers match your filters."
    : "No reviewed offers are available for this market and category yet.");
  byId("count").textContent = loading ? "Loading…" : error ? "Offers unavailable" : `${rows.length} ${rows.length === 1 ? "offer" : "offers"}`;
  const note = category === "savings" ? "Estimated interest before tax" : "All fees in local currency";
  byId("table-note").textContent = rows.length ? note : "";
}

const reviewMessage = "Reviewed offers. Open an offer for its provider terms and verification date.";
let refreshPoll;

async function update(resetRefresh = true) {
  if (resetRefresh) clearTimeout(refreshPoll);
  const currentRequest = ++requestVersion;
  const config = categories[category];
  const country = markets[market.value];
  byId("comparison-title").textContent = config.heading;
  byId("comparison-description").textContent = config.description;
  byId("currency").textContent = country.currency;
  byId("country-name").textContent = country.name;
  byId("market-flag").textContent = country.flag;
  byId("country-flag").textContent = country.flag;
  byId("fee-control").hidden = category !== "checking";
  byId("type-control").hidden = category !== "cards";
  byId("savings-controls").hidden = category !== "savings";
  byId("balance-label").textContent = `Balance (${country.currency})`;
  document.querySelectorAll(".tab").forEach(tab => tab.setAttribute("aria-pressed", tab.dataset.category === category));
  if (resetRefresh) byId("refresh-status").textContent = reviewMessage;
  if (sort.dataset.category !== category) {
    sort.replaceChildren(...config.sorts.map(([value, label]) => new Option(label, value)));
    sort.dataset.category = category;
  }
  const query = new URLSearchParams({country: market.value, category});
  history.replaceState(null, "", `?${query}`);
  loading = true;
  error = "";
  offers = [];
  renderRows();
  try {
    const data = await getJSON(`/api/offers?${query}`);
    if (currentRequest !== requestVersion) return;
    offers = data.offers;
  } catch (exception) {
    if (currentRequest !== requestVersion) return;
    error = exception.message;
  }
  loading = false;
  renderRows();
}

async function refreshSources(enqueue) {
  clearTimeout(refreshPoll);
  const selectedMarket = market.value;
  const selectedCategory = category;
  const query = new URLSearchParams({country: selectedMarket, category: selectedCategory});
  const status = byId("refresh-status");
  if (enqueue) status.textContent = "Requesting a source check…";
  try {
    const response = await fetch(`/api/refresh?${query}`, enqueue
      ? {method: "POST", headers: {"X-Bank-Flux": "refresh"}}
      : {});
    if (!response.ok) throw new Error("Source check request failed.");
    const data = await response.json();
    if (market.value !== selectedMarket || category !== selectedCategory) return;
    if (!data.completed_at) {
      status.textContent = "Source check queued. The AI updater processes requests when running.";
      refreshPoll = setTimeout(() => refreshSources(false), 10000);
      return;
    }
    const results = JSON.parse(data.result);
    if (results.pending) status.textContent = "Source check finished. Proposed changes are awaiting review.";
    else if (results.error) status.textContent = "Some provider terms could not be confirmed. See offer details and provider links.";
    else if (results.rejected) status.textContent = "Source check finished. Some proposals were rejected.";
    else status.textContent = "Source check finished. No new changes are awaiting review.";
    update(false);
  } catch {
    if (market.value === selectedMarket && category === selectedCategory) {
      status.textContent = "Could not load the source check status.";
    }
  }
}

try {
  markets = await getJSON("/api/markets");
  market.replaceChildren(...Object.entries(markets).map(([code, country]) => new Option(country.name, code)));
  market.value = Object.hasOwn(markets, params.get("country")) ? params.get("country") : "DE";
  market.addEventListener("change", () => update());
  document.querySelectorAll(".tab").forEach(tab => tab.addEventListener("click", () => {
    category = tab.dataset.category;
    update();
  }));
  byId("refresh").addEventListener("click", () => refreshSources(true));
  for (const id of ["search", "sort", "account-fee", "card-type", "balance", "period"]) {
    byId(id).addEventListener("input", renderRows);
  }
  update();
} catch (exception) {
  error = exception.message;
  loading = false;
  renderRows();
}
