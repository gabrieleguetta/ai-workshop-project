"use strict";
const $ = (id) => document.getElementById(id);
const app = {
  data: null,
  tab: "menu",
  generation: 0,
  signature: "",
  chatCount: 0,
  busySince: 0,
  timer: null,
  renewing: false,
  nextMode: null,
  checked: new Set(),
};
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}
function append(parent, ...children) {
  children.forEach((child) => parent.append(child));
  return parent;
}
function number(value, digits = 0) {
  return new Intl.NumberFormat("en", { maximumFractionDigits: digits }).format(
    value,
  );
}
function money(value, currency) {
  try {
    return new Intl.NumberFormat("en", {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${number(value, 2)} ${currency || ""}`;
  }
}
function button(text, handler, cls = "button outline") {
  const node = el("button", cls, text);
  node.type = "button";
  node.disabled = Boolean(app.data?.busy);
  node.addEventListener("click", handler);
  return node;
}
function sourceLink(source) {
  const link = el("a", "source-link", `Recipe source: ${source.name}`);
  try {
    const url = new URL(source.reference);
    if (!["http:", "https:"].includes(url.protocol)) throw new Error();
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  } catch {
    link.removeAttribute("href");
  }
  return link;
}
async function api(path, payload) {
  const response = await fetch(
    path,
    payload === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            ...sessionHeaders(),
            "Content-Type": "application/json",
            "X-Planner-Request": "1",
          },
          body: JSON.stringify(payload),
        },
  );
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.error || "The request could not be completed.");
  return data;
}
function sessionHeaders() {
  const id = app.data?.recording?.session_id;
  return id ? { "X-Planner-Session": id } : {};
}
function showError(message) {
  $("error").textContent = message || "";
  $("error").hidden = !message;
}
function blocked() {
  if (app.data?.accepted) return true;
  return (
    !app.data || app.renewing || app.data.busy || app.data.recording?.failed
  );
}
function renderIdentity(data) {
  const plain = data.mode === "plain";
  const name = plain ? "Plain chat" : "table";
  $("brand-symbol").textContent = plain ? "⋯" : "t";
  $("brand-word").textContent = name;
  $("brand-period").hidden = plain;
  $("brand").setAttribute("aria-label", `${name} home`);
  $("header-description").hidden = plain;
  $("app-layout").classList.toggle("plain-mode", plain);
  $("conversation").setAttribute("role", plain ? "main" : "complementary");
  $("workspace").hidden = plain;
  $("chat-eyebrow").hidden = plain;
  $("chat-subtitle").hidden = plain;
  $("chat-title").textContent = plain
    ? "How can I help?"
    : "Let’s make a plan.";
  $("composer").placeholder = plain
    ? "Message…"
    : "Tell me what you have in mind…";
  $("chat-mode").value = data.mode;
  $("chat-mode").disabled = data.busy || app.renewing;
  $("export").textContent = plain ? "Download chat" : "Download plan";
  $("demo-toggle").hidden = plain;
  $("download-recording").disabled =
    data.busy || app.renewing || !data.recording?.enabled;
  document.title = plain ? name : "Table — meal planning, together";
}
function updateComposer() {
  $("character-count").textContent = `${$("composer").value.length} / 4000`;
  $("send").disabled = blocked() || !$("composer").value.trim();
  $("composer").disabled = Boolean(blocked());
}
async function acceptMenu() {
  const data = app.data;
  if (!data?.can_accept || app.renewing) return;
  const plain = data.mode === "plain";
  if (plain && !window.confirm("Does the current menu contain two days of lunch and dinner?")) return;
  const generation = app.generation;
  $("accept-menu").disabled = true;
  try {
    const result = await api("/api/accept", {
      revision: plain ? data.metrics.messages_sent : data.plan.revision,
      confirmed_four_meals: plain,
    });
    if (generation === app.generation) apply(result);
  } catch (error) {
    if (generation === app.generation) {
      $("accept-menu").disabled = false;
      showError(error.message);
    }
  }
}
function useMessage(text) {
  $("composer").value = text;
  updateComposer();
  $("composer").focus();
  if (window.innerWidth < 781)
    $("composer").scrollIntoView({ block: "center", behavior: "smooth" });
}
async function send(text, expected) {
  if (!text.trim() || blocked()) return;
  const generation = app.generation,
    previous = $("composer").value;
  $("send").disabled = true;
  $("composer").disabled = true;
  showError("");
  try {
    const payload = { message: text.trim(), request_id: crypto.randomUUID() };
    if (expected) payload.expected_pending = expected;
    const data = await api("/api/message", payload);
    if (generation !== app.generation) return;
    $("composer").value = "";
    apply(data);
  } catch (error) {
    if (generation !== app.generation) return;
    showError(
      error instanceof TypeError
        ? "The local planner is unavailable. Check that it is running, then retry."
        : error.message,
    );
    $("composer").value = previous;
  } finally {
    if (generation === app.generation) {
      $("composer").disabled = Boolean(app.data?.busy);
      updateComposer();
    }
  }
}
function showTab(name, recipeId, record = true) {
  app.tab = name;
  ["menu", "recipes", "shopping"].forEach((tab) => {
    const selected = tab === name;
    $(`tab-${tab}`).classList.toggle("active", selected);
    $(`tab-${tab}`).setAttribute("aria-selected", String(selected));
    $(`tab-${tab}`).tabIndex = selected ? 0 : -1;
    $(`panel-${tab}`).hidden = !selected;
  });
  if (recipeId)
    requestAnimationFrame(() =>
      document
        .getElementById(`recipe-${recipeId}`)
        ?.scrollIntoView({ block: "start", behavior: "smooth" }),
    );
  if (record && app.data?.recording?.enabled && !app.data.recording.ended) {
    const generation = app.generation;
    api("/api/view", { view: name, revision: app.data.plan.revision })
      .then((data) => {
        if (generation === app.generation) apply(data);
      })
      .catch((error) => {
        if (generation === app.generation) showError(error.message);
      });
  }
}
async function downloadRecording() {
  const generation = app.generation;
  const filename = app.data.recording.file;
  try {
    const response = await fetch("/api/recording", {
      headers: sessionHeaders(),
    });
    if (response.status === 409) throw new Error((await response.json()).error);
    if (!response.ok)
      throw new Error(
        "The recording is not available yet. Wait for the current reply.",
      );
    const content = await response.blob();
    if (generation !== app.generation) return;
    const url = URL.createObjectURL(content),
      link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  } catch (error) {
    if (generation === app.generation) showError(error.message);
  }
}
function renderChat(messages) {
  const fragment = document.createDocumentFragment();
  messages.forEach((message) => {
    const item = el("article", `message ${message.role}`);
    append(
      item,
      el(
        "div",
        "message-label",
        message.role === "user"
          ? "YOU"
          : app.data?.mode === "plain"
            ? "ASSISTANT"
            : "TABLE PLANNER",
      ),
      Object.assign(el("div", "message-body", message.brief), { dir: "auto" }),
    );
    if (message.text !== message.brief) {
      const details = el("details", "message-full");
      append(
        details,
        el("summary", "", "Full planner response"),
        Object.assign(el("pre", "", message.text), { dir: "auto" }),
      );
      item.append(details);
    }
    fragment.append(item);
  });
  $("chat").replaceChildren(fragment);
  if (messages.length !== app.chatCount) {
    $("chat").scrollTop = $("chat").scrollHeight;
    app.chatCount = messages.length;
  }
}
function renderPreferences(plan) {
  $("preferences").hidden = !plan.slots.length;
  $("preference-status").textContent = plan.summary_approved
    ? "Confirmed by you"
    : "Awaiting confirmation";
  if (plan.pending?.kind === "summary") $("preferences-details").open = true;
  const grid = el("div", "preference-grid"),
    req = plan.requirements;
  const add = (label, value) =>
    append(
      grid,
      append(
        el("div"),
        el("span", "preference-label", label),
        el("span", "preference-value", value),
      ),
    );
  add(
    "Days & diners",
    [...new Set(plan.slots.map((s) => `${s.day} · ${s.diners} people`))].join(
      " / ",
    ),
  );
  [
    ["Allergies", "allergies"],
    ["Dietary needs", "dietary"],
    ["Dislikes", "dislikes"],
    ["Exclusions", "exclusions"],
    ["Cuisines", "cuisines"],
    ["Favorites", "favorites"],
    ["Priorities", "priorities"],
  ].forEach(([label, key]) =>
    add(
      label,
      req[key] === null
        ? "Not answered yet"
        : req[key].length
          ? req[key].join(", ")
          : "None specified",
    ),
  );
  add(
    "Repeated dishes",
    req.repeat_dishes === null
      ? "Not specified"
      : req.repeat_dishes
        ? "Allowed"
        : "Avoid repeats",
  );
  if (req.max_occurrences_per_dish !== null)
    add("Maximum occurrences per dish", req.max_occurrences_per_dish);
  const container = el("div", "preferences-content"),
    targets = el("div", "targets");
  container.append(grid);
  plan.targets.forEach((target) =>
    targets.append(
      el("p", "", target.replace(/consumption/g, "ingredients used")),
    ),
  );
  [
    ["Calories", "calories"],
    ["Budget", "budget"],
    ["Cooking time", "time"],
  ].forEach(([label, kind]) => {
    if (!req.targets.some((t) => t.kind === kind))
      targets.append(
        el(
          "p",
          "",
          `${label}: ${req[`${kind}_answered`] ? "no target" : "not answered yet"}`,
        ),
      );
  });
  plan.preferences.forEach((pref) =>
    targets.append(el("p", "", `${pref.text} · ${pref.scope}`)),
  );
  container.append(targets);
  $("preferences-content").replaceChildren(container);
}
function renderCheckpoint(plan) {
  const node = $("checkpoint"),
    pending = plan.pending;
  const say = (en, he) => (plan.language === "he" ? he : en);
  node.replaceChildren();
  node.className = "checkpoint";
  node.hidden = !pending && !plan.complete && plan.stage !== "continuation";
  if (node.hidden) return;
  const conflicts = plan.meals
    .flatMap((m) => m.checks)
    .filter((c) => c.hard && c.outcome === "fails");
  const unavailable = plan.meals.some(
    (m) =>
      m.calories === null ||
      m.cost === null ||
      (m.active_minutes === null && m.total_minutes === null) ||
      m.checks.some((c) => c.outcome === "cannot_verify"),
  );
  let title, description;
  const actions = [];
  if (pending?.kind === "summary") {
    title = "Does this look right?";
    description =
      "Review your preferences above. We’ll suggest meals after you confirm them.";
    actions.push(
      button(
        "Confirm preferences",
        () =>
          send(
            say("Yes, the requirements summary is correct. I approve it.", "כן, הסיכום נכון. אני מאשר את הסיכום."),
            pending,
          ),
        "button primary",
      ),
      button("Make a correction", () =>
        useMessage(say("Please change the summary: ", "אני רוצה לשנות בסיכום: ")),
      ),
    );
  } else if (pending?.kind === "menu") {
    title = conflicts.length
      ? "A preference needs attention"
      : "Your proposal is ready to review";
    description = conflicts.length
      ? "A meal conflicts with a stated requirement. Ask the planner to revise it before approving."
      : "Choose what suits you, or ask for a change to any meal.";
    if (conflicts.length) node.classList.add("danger");
    else if (unavailable) node.classList.add("warning");
    if (!conflicts.length)
      actions.push(
        button(
          unavailable
            ? "Approve with noted data gaps"
            : "Approve this proposal",
          () =>
            send(
              say("I approve this meal proposal. I understand that marked missing data remains unverified.", "אני מאשר את הצעת הארוחות ויודע שהנתונים החסרים טרם אומתו."),
              pending,
            ),
          "button primary",
        ),
      );
    actions.push(
      button("Request a change", () => useMessage(say("Please change ", "אני רוצה לשנות "))),
    );
  } else if (pending?.kind === "revisit") {
    title = "Review earlier meals too?";
    description =
      "Your preference changed. The affected meals have not been replaced.";
    actions.push(
      button(
        "Review affected meals",
        () => send(say("Yes, revisit exactly the listed earlier meals.", "כן, בוא נבדוק שוב רק את הארוחות שברשימה."), pending),
        "button primary",
      ),
      button("Keep those meals", () =>
        send(say("No, keep the earlier meals unchanged.", "לא, השאר את הארוחות הקודמות כפי שהן."), pending),
      ),
    );
  } else if (pending?.kind === "replacement") {
    title = "You choose what changes";
    description =
      "Name replacements in the conversation, or let the planner choose for the listed meals only.";
    actions.push(
      button(
        "Let the planner choose",
        () =>
          send(
            say("You may choose replacements for exactly the listed meals.", "אפשר לבחור תחליפים רק לארוחות שברשימה."),
            pending,
          ),
        "button primary",
      ),
      button("Choose replacements myself", () =>
        useMessage(say("For the listed meals, replace ", "בארוחות שברשימה, החלף ")),
      ),
    );
  } else if (plan.stage === "continuation") {
    title = "How would you like to continue?";
    description =
      "Your first day is approved. Choose the pace for the remaining days.";
    actions.push(
      button(
        "All remaining days together",
        () =>
          send(
            say("Show all the remaining days together. Please propose them now.", "הצע את כל הימים הנותרים יחד."),
          ),
        "button primary",
      ),
      button("One day at a time", () =>
        send(say("Continue one day at a time. Please propose the next day.", "נמשיך יום אחר יום. הצע את היום הבא.")),
      ),
    );
  } else {
    title = "Your menu is approved";
    description =
      "Explore the recipes and shopping list. You can still ask for changes to individual meals.";
    if (unavailable || conflicts.length)
      node.classList.add(conflicts.length ? "danger" : "warning");
  }
  append(node, el("h3", "", title), el("p", "", description), ...actions);
  if (unavailable && pending?.kind !== "summary")
    node.append(
      el(
        "p",
        "checkpoint-note",
        "Approval accepts the meal choices. It does not verify unavailable calories, costs, preparation times, or allergy safety.",
      ),
    );
}
function stat(label, value, caption) {
  return append(
    el("div"),
    el("span", "stat-label", label),
    el(
      "span",
      `stat-value${value === null ? " missing" : ""}`,
      value === null ? "Unavailable" : value,
    ),
    el("span", "stat-caption", caption),
  );
}
function mealCard(meal) {
  const card = el("article", "meal-card");
  append(
    card,
    append(
      el("div", "meal-meta"),
      el("span", "meal-label", meal.label),
      el(
        "span",
        `badge ${meal.approved ? "approved" : "draft"}`,
        meal.approved ? "Approved by you" : "For your review",
      ),
    ),
    el("h4", "", meal.name),
    el(
      "p",
      "meal-subtitle",
      `${meal.diners} servings · ${meal.recipe ? "Retrieved recipe" : "Provisional suggestion"}`,
    ),
  );
  if (meal.description)
    card.append(el("p", "meal-description", meal.description));
  const estimate = meal.model_estimate;
  const calories =
    meal.calories_per_person ??
    (estimate?.total_kcal != null ? estimate.total_kcal / meal.diners : null);
  const cost = meal.cost ?? estimate?.price?.amount ?? null;
  const activeMinutes = meal.active_minutes ?? estimate?.active_minutes ?? null;
  const minutes =
    activeMinutes ?? meal.total_minutes ?? estimate?.total_minutes ?? null;
  const calorieLabel =
    meal.calories_per_person === null && calories !== null
      ? "AI estimate"
      : "estimate";
  const costLabel =
    meal.cost === null && cost !== null ? "AI estimate" : "estimate";
  const sourceMinutes =
    activeMinutes !== null ? meal.active_minutes : meal.total_minutes;
  const timeLabel =
    (activeMinutes !== null ? "active time" : "total time") +
    (sourceMinutes === null ? " · AI estimate" : "");
  append(
    card,
    append(
      el("div", "meal-stats"),
      stat(
        "Calories",
        calories === null ? null : `~${number(calories)} kcal`,
        `per person · ${calorieLabel}`,
      ),
      stat(
        "Cost",
        cost === null
          ? null
          : money(cost, meal.currency ?? estimate?.price?.currency),
        `all ${meal.diners} servings · ${costLabel}`,
      ),
      stat(
        "Prep time",
        minutes === null
          ? null
          : `${sourceMinutes === null ? "~" : ""}${number(minutes)} min`,
        minutes === null ? "not supplied by source" : timeLabel,
      ),
    ),
  );
  const conflicts = meal.checks.filter((c) => c.outcome === "fails");
  if (conflicts.length)
    card.append(
      el(
        "div",
        "meal-notice conflict",
        conflicts.map((c) => `${c.name}: ${c.detail}`).join(" · "),
      ),
    );
  if (estimate)
    card.append(
      el(
        "div",
        "meal-notice",
        "AI estimates fill some gaps in the recipe. Budget, time, and calorie checks still use source evidence.",
      ),
    );
  if (calories === null || cost === null)
    card.append(
      el(
        "div",
        "meal-notice",
        "Some ingredient data is missing. The unavailable totals are not treated as zero.",
      ),
    );
  if (meal.checks.some((c) => c.name === "package_allergy_safety"))
    card.append(
      el(
        "div",
        "meal-notice",
        "Check product labels and allergy suitability. Recipe data cannot verify package safety.",
      ),
    );
  const actions = append(
    el("div", "meal-actions"),
    button("View recipe", () => showTab("recipes", meal.id)),
  );
  if (!app.data?.recording?.failed)
    actions.append(
      button(
        "Change meal",
        () =>
          useMessage(
            `For ${meal.day} ${meal.label}, replace ${meal.name} with `,
          ),
        "text-button",
      ),
    );
  card.append(actions);
  return card;
}
function renderMeals(plan) {
  $("empty-menu").hidden = plan.slots.length > 0;
  const container = $("meal-days");
  container.replaceChildren();
  for (const day of new Set(plan.slots.map((s) => s.day))) {
    const section = el("section", "day-section"),
      meals = plan.meals.filter((m) => m.day === day),
      slots = plan.slots.filter((s) => s.day === day);
    append(
      section,
      append(
        el("div", "day-heading"),
        el("h3", "", day),
        el("span", "", `${meals.length} of ${slots.length} meals planned`),
      ),
    );
    if (meals.length) {
      const grid = el("div", "meal-grid");
      meals.forEach((meal) => grid.append(mealCard(meal)));
      section.append(grid);
      (plan.daily_checks[day] || []).forEach((check) => {
        const outcome =
          check.outcome === "passes"
            ? "Within your target"
            : check.outcome === "fails"
              ? "Outside your target"
              : "Not yet verified";
        section.append(
          el(
            "p",
            `day-budget${check.outcome !== "passes" ? " warning" : ""}`,
            `${check.name}: ${outcome} · ${check.outcome === "cannot_verify" ? "A complete set of values is needed to check this day." : check.detail}`,
          ),
        );
      });
    } else
      section.append(
        el(
          "div",
          "not-planned",
          "We’ll plan these meals after you review the first day and choose how to continue.",
        ),
      );
    container.append(section);
  }
}
function emptyView(title, description) {
  return append(
    el("div", "view-empty"),
    el("h3", "", title),
    el("p", "", description),
  );
}
function renderRecipes(plan) {
  const container = $("recipes-content");
  container.replaceChildren();
  if (!plan.meals.length) {
    container.append(
      emptyView(
        "Your recipes will live here",
        "First, tell the planner what you’d like to plan. Each retrieved recipe will include ingredients, instructions, and its source.",
      ),
    );
    return;
  }
  plan.meals.forEach((meal) => {
    const card = el("article", "recipe");
    card.id = `recipe-${meal.id}`;
    append(
      card,
      el("p", "eyebrow", `${meal.day} · ${meal.label}`),
      el("h3", "", meal.name),
    );
    if (!meal.recipe) {
      card.append(
        el(
          "p",
          "meal-notice",
          "A recipe has not been retrieved for this suggestion. Ingredients and instructions are unavailable.",
        ),
      );
      container.append(card);
      return;
    }
    const recipe = meal.recipe;
    append(
      card,
      el(
        "p",
        "recipe-meta",
        `${meal.diners} servings · Quantities scaled from an assumed recipe size of 4 servings.`,
      ),
      sourceLink(recipe.source),
    );
    const columns = el("div", "recipe-columns"),
      ingredients = append(el("div"), el("h4", "", "Ingredients")),
      list = el("ul", "ingredients");
    recipe.ingredients.forEach((ingredient, index) => {
      const grams = meal.model_estimate?.ingredient_grams[index];
      const amount =
        grams != null
          ? `~${number(grams, 1)} g · AI estimate`
          : ingredient.quantity === null
            ? "Amount unknown"
            : `${number(ingredient.quantity, 2)} ${ingredient.unit || ""}`;
      list.append(
        append(
          el("li"),
          el("span", "", ingredient.name),
          el("span", "", amount),
        ),
      );
    });
    ingredients.append(list);
    const method = append(el("div"), el("h4", "", "Method")),
      steps = el("ol", "instructions");
    recipe.instructions.forEach((step) => steps.append(el("li", "", step)));
    if (!recipe.instructions.length)
      method.append(el("p", "meal-notice", "Instructions are unavailable."));
    method.append(steps);
    append(columns, ingredients, method);
    card.append(columns);
    const details = el("details", "data-details");
    details.append(el("summary", "", "Estimates, sources & verification"));
    const checks = el("ul");
    checks.append(
      el(
        "li",
        "",
        "Nutrition uses the local USDA-based ingredient table. Prices estimate the ingredients used, not full supermarket packages.",
      ),
      el(
        "li",
        "",
        "Volume conversions and original serving counts may be assumptions. AI estimates are shown separately from the source values.",
      ),
    );
    meal.checks
      .filter((c) => c.outcome !== "passes")
      .forEach((c) =>
        checks.append(
          el(
            "li",
            "",
            `${c.name.replaceAll("_", " ")}: ${c.outcome.replaceAll("_", " ")} — ${c.detail}`,
          ),
        ),
      );
    [...new Set(meal.missing)].forEach((missing) =>
      checks.append(el("li", "", missing)),
    );
    details.append(checks);
    card.append(details);
    container.append(card);
  });
}
function renderShopping(plan) {
  const container = $("shopping-content");
  container.replaceChildren();
  if (!plan.meals.length) {
    container.append(
      emptyView(
        "One list for the whole plan",
        "As recipes are retrieved, their ingredients will be combined here. Missing quantities will remain clearly marked.",
      ),
    );
    return;
  }
  const shopping = plan.shopping,
    card = el("section", "shopping-card");
  append(
    card,
    el("h3", "", "Everything on your list"),
    el(
      "p",
      "shopping-intro",
      shopping.complete
        ? "Combined quantities across your current recipes. Check items off as you go."
        : "This list is partial. Some meals, recipes, or quantities are still missing.",
    ),
  );
  if (!shopping.complete)
    card.append(
      el(
        "p",
        "meal-notice",
        "Partial list — don’t treat this as all the ingredients you will need.",
      ),
    );
  shopping.items.forEach(([name, amount, unit, basis], index) => {
    const row = el("label", "shopping-item"),
      key = `${name}|${amount}|${unit}|${basis}|${index}`,
      checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = app.checked.has(key);
    checkbox.setAttribute("aria-label", `Mark ${name} as collected`);
    checkbox.addEventListener("change", () =>
      checkbox.checked ? app.checked.add(key) : app.checked.delete(key),
    );
    append(
      row,
      checkbox,
      el("span", "", name),
      el("span", "", `${number(amount, 2)} ${unit}`),
    );
    card.append(row);
  });
  if (shopping.missing.length)
    card.append(
      el(
        "p",
        "shopping-note",
        `Missing recipe or quantity information: ${[...new Set(shopping.missing)].join(", ")}`,
      ),
    );
  card.append(
    el(
      "p",
      "shopping-note",
      "Quantities reflect the current plan, including drafts. Check meal approvals before shopping. Checkmarks stay only in this open page.",
    ),
  );
  container.append(card);
}
function apply(data) {
  app.data = data;
  renderIdentity(data);
  const signature = JSON.stringify({
    mode: data.mode,
    messages: data.messages,
    plan: data.plan,
    busy: data.busy,
    error: data.error,
    recording: data.recording,
    accepted: data.accepted,
    can_accept: data.can_accept,
  });
  if (signature !== app.signature) {
    app.signature = signature;
    renderChat(data.messages);
    const plan = data.plan;
    if (plan) {
      renderPreferences(plan);
      renderCheckpoint(plan);
      renderMeals(plan);
      renderRecipes(plan);
      renderShopping(plan);
      const approved = plan.meals.filter((m) => m.approved).length;
      $("approval-status").textContent = plan.slots.length
        ? `${approved} / ${plan.slots.length} approved`
        : "Nothing planned yet";
      $("meal-count").textContent = plan.meals.length;
      const phase = plan.complete ? 2 : plan.summary_approved ? 1 : 0;
      ["collect", "plan", "complete"].forEach((key, index) => {
        const node = $(`progress-${key}`);
        node.classList.toggle("current", index === phase);
        node.classList.toggle("done", index < phase);
      });
    }
    $("suggestions").hidden = !plan || data.messages.length > 1;
    $("accept-menu").hidden = !data.can_accept && !data.accepted;
    $("accept-menu").disabled = !data.can_accept;
    $("accept-menu").textContent = data.plan?.language === "he"
      ? (data.accepted ? "התפריט אושר" : "אישור התפריט")
      : (data.accepted ? "Menu accepted" : "Accept menu");
    $("export").disabled =
      data.busy || !(plan ? plan.meals.length : data.messages.length);
    document
      .querySelectorAll(".demo-step button")
      .forEach((b) => (b.disabled = data.busy));
    showError(data.error);
  }
  if (data.busy && !app.busySince) app.busySince = Date.now();
  if (!data.busy) app.busySince = 0;
  $("working").hidden = !data.busy;
  $("working-text").textContent =
    app.busySince && Date.now() - app.busySince > 30000
      ? "Still waiting for a reply…"
      : "Working on a reply…";
  updateComposer();
}
async function refresh() {
  if (app.renewing) return;
  const generation = app.generation;
  try {
    const data = await api("/api/state");
    if (generation !== app.generation) return;
    if (app.data && data.recording.session_id !== app.data.recording.session_id) {
      replaceSession(data);
    } else {
      apply(data);
    }
  } catch (error) {
    if (generation === app.generation)
      showError(
        error instanceof TypeError
          ? "The local planner is unavailable. Check that it is running, then refresh the page."
          : error.message,
      );
  }
}
function replaceSession(data) {
  app.generation++;
  app.signature = "";
  app.chatCount = 0;
  app.checked.clear();
  app.busySince = 0;
  $("composer").value = "";
  apply(data);
  showTab("menu", null, false);
  $("preferences-details").open = false;
}
async function reset(mode) {
  if (!app.data || app.renewing) return;
  app.generation++;
  app.renewing = true;
  $("chat-mode").disabled = true;
  updateComposer();
  try {
    replaceSession(await api("/api/reset", mode ? { mode } : {}));
  } catch (error) {
    showError(error.message);
  } finally {
    app.renewing = false;
    renderIdentity(app.data);
    updateComposer();
  }
}
function renderDemo(steps) {
  steps.forEach((step) => {
    const label = append(
      el("div"),
      el(
        "span",
        "",
        `${Math.floor(step.at / 60)}:${String(step.at % 60).padStart(2, "0")}`,
      ),
      document.createTextNode(step.title),
    );
    $("demo-steps").append(
      append(
        el("div", "demo-step"),
        label,
        button("Use message", () => useMessage(step.text)),
      ),
    );
  });
}
function startTimer() {
  if (app.timer) {
    clearInterval(app.timer);
    app.timer = null;
    $("demo-clock").textContent = "5:00";
    $("demo-start").textContent = "Start timer";
    return;
  }
  const start = Date.now();
  $("demo-start").textContent = "Reset timer";
  app.timer = setInterval(() => {
    const left = Math.max(0, 300 - Math.floor((Date.now() - start) / 1000));
    $("demo-clock").textContent =
      `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  }, 250);
}
$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  send($("composer").value);
});
$("composer").addEventListener("input", updateComposer);
$("composer").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send($("composer").value);
  }
});
document
  .querySelectorAll("[data-starter]")
  .forEach((node) =>
    node.addEventListener("click", () => useMessage(node.dataset.starter)),
  );
document.querySelectorAll("[data-tab]").forEach((node) => {
  node.addEventListener("click", () => showTab(node.dataset.tab));
  node.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const tabs = ["menu", "recipes", "shopping"],
      index =
        (tabs.indexOf(app.tab) + (event.key === "ArrowRight" ? 1 : 2)) % 3;
    showTab(tabs[index]);
    $(`tab-${tabs[index]}`).focus();
  });
});
$("privacy-toggle").addEventListener("click", () =>
  $("privacy-dialog").showModal(),
);
$("privacy-close").addEventListener("click", () => $("privacy-dialog").close());
function confirmReset(mode = null) {
  app.nextMode = mode;
  $("reset-heading").textContent = mode
    ? "Switch chat modes?"
    : "Start a fresh session?";
  $("reset-description").textContent = mode
    ? "This starts a fresh conversation in the selected mode. Download your current chat or plan first if you need it."
    : "This clears the current conversation and plan. The recording stays on disk.";
  $("reset-confirm").textContent = mode ? "Switch mode" : "Start new session";
  $("reset-dialog").showModal();
}
$("chat-mode").addEventListener("change", (event) => {
  const mode = event.target.value;
  event.target.value = app.data.mode;
  const hasMessages = app.data.messages.length > (app.data.plan ? 1 : 0);
  if (hasMessages || $("composer").value.trim()) confirmReset(mode);
  else reset(mode);
});
$("new-session").addEventListener("click", () => confirmReset());
$("accept-menu").addEventListener("click", acceptMenu);
$("reset-cancel").addEventListener("click", () => $("reset-dialog").close());
$("reset-confirm").addEventListener("click", () => {
  $("reset-dialog").close();
  reset(app.nextMode);
});
$("demo-toggle").addEventListener("click", () => {
  $("demo-guide").hidden = !$("demo-guide").hidden;
  $("demo-toggle").setAttribute(
    "aria-expanded",
    String(!$("demo-guide").hidden),
  );
});
$("demo-start").addEventListener("click", startTimer);
$("download-recording").addEventListener("click", downloadRecording);
$("export").addEventListener("click", async () => {
  const generation = app.generation;
  const filename =
    app.data.mode === "plain" ? "plain-chat.txt" : "table-meal-plan.txt";
  try {
    const response = await fetch("/api/export", { headers: sessionHeaders() });
    if (response.status === 409) throw new Error((await response.json()).error);
    if (!response.ok) throw new Error("Wait for the reply before downloading.");
    const content = await response.blob();
    if (generation !== app.generation) return;
    const url = URL.createObjectURL(content),
      link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  } catch (error) {
    if (generation === app.generation) showError(error.message);
  }
});
(async () => {
  showTab("menu", null, false);
  await refresh();
  try {
    const health = await api("/api/health");
    app.providerLabel = health.provider.replace(/;.*\)/, ")");
    $("model-label").textContent = app.providerLabel;
    $("connection-dot").classList.add("ready");
    renderDemo((await api("/api/demo")).steps);
  } catch {
    showError("The planner is not ready. Check the server, then refresh.");
  }
  setInterval(() => {
    if (app.data?.busy) refresh();
  }, 1200);
})();
