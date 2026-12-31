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
  demoSteps: [],
};
function isHebrew() {
  return app.data?.plan?.language === "he";
}
function say(en, he) {
  return isHebrew() ? he : en;
}
function renderLanguage() {
  const root = document.documentElement;
  const language = say("en", "he");
  if (root.lang === language) return;
  root.lang = language;
  root.dir = say("ltr", "rtl");
  // Cache the original English so the same page can switch back after a reset.
  document.querySelectorAll("[data-he]").forEach((node) => {
    node.dataset.en ??= node.textContent;
    node.textContent = say(node.dataset.en, node.dataset.he);
  });
  document.querySelectorAll("[data-he-label]").forEach((node) => {
    node.dataset.enLabel ??= node.getAttribute("aria-label");
    node.setAttribute("aria-label", say(node.dataset.enLabel, node.dataset.heLabel));
  });
  if (!app.providerLabel)
    $("model-label").textContent = say("Connecting to your planner", "מתבצע חיבור למתכנן הארוחות");
  $("demo-start").textContent = app.timer
    ? say("Reset timer", "איפוס הטיימר")
    : say("Start timer", "הפעלת טיימר");
  renderDemo(app.demoSteps);
}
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
  return new Intl.NumberFormat(say("en", "he-IL"), { maximumFractionDigits: digits }).format(
    value,
  );
}
function money(value, currency) {
  try {
    return new Intl.NumberFormat(say("en", "he-IL"), {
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
  if (!source?.name)
    return el("span", "source-link", say("Source unavailable", "מקור המתכון אינו זמין"));
  const link = el("a", "source-link",
    say(`Recipe source: ${source.name}`, `מקור המתכון: ${source.name}`),
  );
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
// Keep provider diagnostics intact when they don't match a known planner notice.
const plannerErrors = new Map([
  ["The request could not be completed.", "לא ניתן להשלים את הבקשה."],
  ["The request could not be completed. Please try again.", "לא ניתן להשלים את הבקשה. כדאי לנסות שוב."],
  ["The request could not be read. Refresh and try again.", "הבקשה לא נקראה. יש לרענן את הדף ולנסות שוב."],
  ["Please send a shorter message.", "יש לקצר את ההודעה."],
  ["Enter a message of up to 4,000 characters.", "יש להזין הודעה באורך של עד 4,000 תווים."],
  ["This session has changed. Refresh the page to continue.", "השיחה השתנתה. יש לרענן את הדף כדי להמשיך."],
  ["This session has ended. Refresh to continue.", "השיחה הסתיימה. יש לרענן את הדף כדי להמשיך."],
  ["This session is not being recorded.", "השיחה הזאת אינה מוקלטת."],
  ["Wait for the current reply before downloading the recording.", "יש להמתין לתשובה הנוכחית לפני הורדת ההקלטה."],
  ["Wait for the current reply before exporting.", "יש להמתין לתשובה הנוכחית לפני הייצוא."],
  ["The previous recording may be incomplete. Check disk access.", "ייתכן שההקלטה הקודמת חלקית. יש לבדוק את הגישה לדיסק."],
  ["Session recording failed. The recording may be incomplete.", "הקלטת השיחה נכשלה. ייתכן שההקלטה חלקית."],
  ["Session recording failed. Check disk access before starting a new conversation.", "הקלטת השיחה נכשלה. יש לבדוק את הגישה לדיסק לפני פתיחת שיחה חדשה."],
  ["This recording has ended. Start a new session before continuing.", "ההקלטה הסתיימה. יש לפתוח שיחה חדשה כדי להמשיך."],
  ["Review the current four-meal menu before accepting.", "יש לבדוק את ארבע הארוחות בתפריט הנוכחי לפני האישור."],
  ["The plan changed. Open the current view again.", "התוכנית השתנתה. יש לפתוח שוב את התצוגה הנוכחית."],
  ["Refresh the page before sending this message.", "יש לרענן את הדף לפני שליחת ההודעה."],
  ["This session has ended or recording failed. Start a new session.", "השיחה הסתיימה או שההקלטה נכשלה. יש לפתוח שיחה חדשה."],
  ["This message identifier was already used.", "הודעה עם מזהה זה כבר נשלחה."],
  ["Wait for the current reply before sending another message.", "יש להמתין לתשובה הנוכחית לפני שליחת הודעה נוספת."],
  ["The proposal changed. Review the current version first.", "ההצעה השתנתה. יש לבדוק את הגרסה הנוכחית תחילה."],
  ["This session is full. Export the plan and start a new session.", "השיחה הגיעה למגבלת האורך. יש לייצא את התוכנית ולפתוח שיחה חדשה."],
  ["The recording could not be closed safely. It may be incomplete.", "סגירת ההקלטה נכשלה. ייתכן שההקלטה חלקית."],
  ["This planner is available only on this computer.", "מתכנן הארוחות זמין רק במחשב הזה."],
  ["Cross-origin requests are not allowed.", "אין אפשרות לשלוח בקשות מאתר אחר."],
  ["Open the planner page before sending messages.", "יש לפתוח את דף התכנון לפני שליחת הודעות."],
  ["Send a JSON request body.", "יש לשלוח את הבקשה בפורמט JSON."],
  ["Choose Planner or Plain chat.", "יש לבחור בתכנון ארוחות או בשיחה רגילה."],
  ["Confirm the plain chat menu contains four meals.", "יש לאשר שהתפריט בשיחה הרגילה מכיל ארבע ארוחות."],
  ["Unknown plan view.", "תצוגת תוכנית לא מוכרת."],
  ["Plan views are available in Planner mode.", "תצוגות התוכנית זמינות במצב תכנון ארוחות."],
  ["The recording could not be closed safely. It may be incomplete.", "סגירת ההקלטה נכשלה. ייתכן שההקלטה חלקית."],
  ["Failed to fetch", "לא ניתן להתחבר לשרת המקומי."],
]);
function showError(message) {
  $("error").textContent = (isHebrew() && plannerErrors.get(message)) || message || "";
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
  $("brand").setAttribute("aria-label", say(`${name} home`, "דף הבית של Table"));
  $("header-description").hidden = plain;
  $("app-layout").classList.toggle("plain-mode", plain);
  $("conversation").setAttribute("role", plain ? "main" : "complementary");
  $("workspace").hidden = plain;
  $("chat-eyebrow").hidden = plain;
  $("chat-subtitle").hidden = plain;
  $("chat-title").textContent = plain
    ? say("How can I help?", "איך אפשר לעזור?")
    : say("Let’s make a plan.", "בואו נתכנן יחד");
  $("composer").placeholder = plain
    ? say("Message…", "הודעה…")
    : say("Tell me what you have in mind…", "מה נרצה לתכנן?");
  $("chat-mode").value = data.mode;
  $("chat-mode").disabled = data.busy || app.renewing;
  $("export").textContent = plain ? say("Download chat", "הורדת השיחה") : say("Download plan", "הורדת התוכנית");
  $("demo-toggle").hidden = plain;
  $("download-recording").disabled =
    data.busy || app.renewing || !data.recording?.enabled;
  document.title = plain ? name : say("Table — meal planning, together", "Table — מתכננים ארוחות יחד");
}
function updateComposer() {
  $("character-count").textContent = `${$("composer").value.length} / 4000`;
  $("send").disabled = blocked() || !$("composer").value.trim();
  $("composer").disabled = Boolean(blocked());
  document.querySelectorAll(".meal-approval").forEach((control) => {
    control.disabled = Boolean(blocked() || $("composer").value.trim());
  });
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
  editMeal();
}
function editMeal() {
  $("composer").focus();
  if (window.innerWidth < 781)
    $("composer").scrollIntoView({ block: "center", behavior: "smooth" });
}
function approveMeal(plan, message, label) {
  return button(
    label,
    () => send(message, plan.pending),
    "button primary meal-approval",
  );
}
function renderMealReview(plan) {
  const box = $("meal-review");
  box.replaceChildren();
  box.hidden = !plan?.approval_message || blocked();
  if (box.hidden) return;
  const meals = plan.meals.filter((meal) => Object.hasOwn(plan.pending.meals, meal.id));
  const heading = plan.suggested_change || (meals.length === 1
    ? `${meals[0].day} / ${meals[0].label} — ${meals[0].name}`
    : say(`All ${meals.length} proposed meals`, `כל ${meals.length} הארוחות המוצעות`));
  append(
    box,
    el("strong", "", heading),
    approveMeal(plan, plan.approval_message, meals.length === 1
      ? say("Approve meal", "אישור הארוחה")
      : say("Approve all meals", "אישור כל הארוחות")),
    button(say("Type changes", "כתיבת שינויים"), editMeal),
  );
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
    if (!expected) $("composer").value = "";
    apply(data);
  } catch (error) {
    if (generation !== app.generation) return;
    showError(
      error instanceof TypeError
        ? say(
          "The local planner is unavailable. Check that it is running, then retry.",
          "מתכנן הארוחות המקומי אינו זמין. יש לוודא שהוא פועל ולנסות שוב.",
        )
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
        say(
          "The recording is not available yet. Wait for the current reply.",
          "ההקלטה עדיין לא זמינה. יש להמתין לתשובה הנוכחית.",
        ),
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
const plannerNotices = new Map([
  ["What days and meals would you like to plan, and for how many diners?", "לאילו ימים וארוחות נרצה לתכנן תפריט, ולכמה סועדים?"],
  ["Here’s what I understood. Review your preferences, then confirm them or tell me what to change.", "זה הסיכום שהכנתי. אפשר לעבור על ההעדפות, לאשר אותן או לכתוב מה לשנות."],
  ["Your approved plan is up to date. Open Recipes or Shopping list to see the details.", "התוכנית שאישרת מעודכנת. אפשר לעיין בפרטים בלשוניות המתכונים ורשימת הקניות."],
  ["Your meal proposal is ready. Review the meals and any marked data gaps, then tell me what suits you.", "הצעת הארוחות מוכנה. כדאי לבדוק את הארוחות ואת הנתונים שסומנו כחסרים ולכתוב מה מתאים לך."],
]);
function renderChat(messages) {
  const fragment = document.createDocumentFragment();
  messages.forEach((message) => {
    const item = el("article", `message ${message.role}`);
    const brief = isHebrew() && message.role === "assistant" && message.brief
      ? message.brief.split("\n").map((line) => plannerNotices.get(line) ?? line).join("\n")
      : message.brief;
    append(
      item,
      el(
        "div",
        "message-label",
        message.role === "user"
          ? say("YOU", "אני")
          : app.data?.mode === "plain"
            ? say("ASSISTANT", "עוזר")
            : say("TABLE PLANNER", "מתכנן הארוחות"),
      ),
      Object.assign(el("div", "message-body", brief), { dir: "auto" }),
    );
    if (message.text !== message.brief) {
      const details = el("details", "message-full");
      append(
        details,
        el("summary", "", say("Full planner response", "התשובה המלאה")),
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
    ? say("Confirmed by you", "אישרת את ההעדפות")
    : say("Awaiting confirmation", "ממתין לאישור");
  if (plan.pending?.kind === "summary") $("preferences-details").open = true;
  // The summary includes localized targets, scopes and free-form preferences.
  if (isHebrew() && plan.summary?.trim()) {
    $("preferences-content").replaceChildren(el("div", "plan-summary", plan.summary));
    return;
  }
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
    say("Days & diners", "ימים וסועדים"),
    [...new Set(plan.slots.map((s) => say(`${s.day} · ${s.diners} people`, `${s.day} · ${s.diners} סועדים`)))].join(
      " / ",
    ),
  );
  [
    [say("Allergies", "אלרגיות"), "allergies"],
    [say("Dietary needs", "דרישות תזונתיות"), "dietary"],
    [say("Dislikes", "מאכלים לא אהובים"), "dislikes"],
    [say("Exclusions", "מרכיבים שיש להימנע מהם"), "exclusions"],
    [say("Cuisines", "מטבחים מועדפים"), "cuisines"],
    [say("Favorites", "מאכלים מועדפים"), "favorites"],
    [say("Priorities", "סדר עדיפויות"), "priorities"],
  ].forEach(([label, key]) =>
    add(
      label,
      req[key] == null
        ? say("Not answered yet", "טרם התקבלה תשובה")
        : req[key].length
          ? req[key].join(", ")
          : say("None specified", "אין"),
    ),
  );
  add(
    say("Repeated dishes", "חזרה על מנות"),
    req.repeat_dishes == null
      ? say("Not specified", "לא צוין")
      : req.repeat_dishes
        ? say("Allowed", "מותרת")
        : say("Avoid repeats", "להימנע מחזרות"),
  );
  if (req.max_occurrences_per_dish != null)
    add(say("Maximum occurrences per dish", "מספר מרבי של חזרות על מנה"), req.max_occurrences_per_dish);
  const container = el("div", "preferences-content"),
    targets = el("div", "targets");
  container.append(grid);
  plan.targets.forEach((target) =>
    targets.append(
      el("p", "", isHebrew() ? target : target.replace(/consumption/g, "ingredients used")),
    ),
  );
  [
    [say("Calories", "קלוריות"), "calories"],
    [say("Budget", "תקציב"), "budget"],
    [say("Cooking time", "זמן בישול"), "time"],
  ].forEach(([label, kind]) => {
    if (!req.targets.some((t) => t.kind === kind))
      targets.append(
        el(
          "p",
          "",
          `${label}: ${req[`${kind}_answered`] ? say("no target", "ללא יעד") : say("not answered yet", "טרם התקבלה תשובה")}`,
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
    title = say("Does this look right?", "האם הסיכום נכון?");
    description =
      say(
        "Review your preferences above. We’ll suggest meals after you confirm them.",
        "כדאי לבדוק את ההעדפות למעלה. לאחר האישור נציע ארוחות.",
      );
    actions.push(
      button(
        say("Confirm preferences", "אישור ההעדפות"),
        () =>
          send(
            say("Yes, the requirements summary is correct. I approve it.", "כן, הסיכום נכון. אני מאשר את הסיכום."),
            pending,
          ),
        "button primary",
      ),
      button(say("Make a correction", "תיקון הסיכום"), () =>
        useMessage(say("Please change the summary: ", "אני רוצה לשנות בסיכום: ")),
      ),
    );
  } else if (pending?.kind === "meal_change") {
    title = say("Review this change", "אישור שינוי בארוחה");
    description = plan.suggested_change;
    if (plan.approval_message)
      actions.push(approveMeal(plan, plan.approval_message, say("Approve meal", "אישור הארוחה")));
    actions.push(button(say("Type changes", "כתיבת שינויים"), editMeal));
  } else if (pending?.kind === "menu") {
    title = conflicts.length
      ? say("A preference needs attention", "נדרשת בדיקה של אחת ההעדפות")
      : say("Your proposal is ready to review", "הצעת התפריט מוכנה לבדיקה");
    description = conflicts.length
      ? say(
        "A meal conflicts with a stated requirement. Ask the planner to revise it before approving.",
        "אחת הארוחות סותרת דרישה שציינת. יש לבקש שינוי לפני האישור.",
      )
      : say(
        "Choose what suits you, or ask for a change to any meal.",
        "אפשר לאשר את מה שמתאים לך או לבקש שינוי בכל ארוחה.",
      );
    if (conflicts.length) node.classList.add("danger");
    else if (unavailable) node.classList.add("warning");
    if (plan.approval_message)
      actions.push(
        approveMeal(
          plan,
          plan.approval_message,
          Object.keys(pending.meals).length === 1
            ? say("Approve meal", "אישור הארוחה")
            : say("Approve all proposed meals", "אישור כל הארוחות המוצעות"),
        ),
      );
    actions.push(
      button(say("Type changes", "כתיבת שינויים"), editMeal),
    );
  } else if (pending?.kind === "revisit") {
    title = say("Review earlier meals too?", "לבדוק גם ארוחות קודמות?");
    description =
      say(
        "Your preference changed. The affected meals have not been replaced.",
        "ההעדפה שלך השתנתה. הארוחות המושפעות מהשינוי עדיין לא הוחלפו.",
      );
    actions.push(
      button(
        say("Review affected meals", "בדיקת הארוחות המושפעות"),
        () => send(say("Yes, revisit exactly the listed earlier meals.", "כן, בוא נבדוק שוב רק את הארוחות שברשימה."), pending),
        "button primary",
      ),
      button(say("Keep those meals", "השארת הארוחות כפי שהן"), () =>
        send(say("No, keep the earlier meals unchanged.", "לא, השאר את הארוחות הקודמות כפי שהן."), pending),
      ),
    );
  } else if (pending?.kind === "replacement") {
    title = say("You choose what changes", "מה נרצה לשנות?");
    description =
      say(
        "Name replacements in the conversation, or let the planner choose for the listed meals only.",
        "אפשר לכתוב בשיחה אילו מנות להציע במקום, או לתת למתכנן לבחור חלופות רק לארוחות שברשימה.",
      );
    actions.push(
      button(
        say("Let the planner choose", "לתת למתכנן לבחור"),
        () =>
          send(
            say("You may choose replacements for exactly the listed meals.", "אפשר לבחור תחליפים רק לארוחות שברשימה."),
            pending,
          ),
        "button primary",
      ),
      button(say("Choose replacements myself", "בחירה עצמאית של חלופות"), () =>
        useMessage(say("For the listed meals, replace ", "בארוחות שברשימה, החלף ")),
      ),
    );
  } else if (pending?.kind === "recipe_options") {
    title = say("Choose an available recipe", "בחירת מתכון זמין");
    description = say(
      "No matching recipe was found. These are different dishes. Choose any that suit you, or keep your request.",
      "לא נמצא מתכון תואם. אלה מנות אחרות. אפשר לבחור מהן או להשאיר את הבקשה שלך.",
    );
    plan.meals
      .filter((meal) => Object.hasOwn(pending.meals, meal.id))
      .forEach((meal) => {
        const groups = [
          { component: "main", label: say("the main dish", "המנה העיקרית"), options: meal.recipe_options },
          ...(meal.sides ?? []).map((side) => ({
            component: side.id,
            label: say("side ", "התוספת ") + side.name,
            options: side.recipe_options,
          })),
        ];
        groups.forEach((group) =>
          (group.options ?? []).forEach((option, index) =>
            actions.push(
              button(
                optionLabel(meal, group, option),
                () =>
                  send(
                    say(
                      "Choose option " + (index + 1) + " for " + group.label + " with " + meal.label + ": " + option.name + ".",
                      `בחרו אפשרות ${index + 1} עבור ${group.label}, ${meal.day} / ${meal.label}: ${option.name}.`,
                    ),
                    pending,
                  ),
              ),
            ),
          ),
        );
      });
    actions.push(
      button(
        say("Keep my requested dish", "השאירו את המנה שביקשתי"),
        () =>
          send(
            say(
              "Keep my requested dish. None of these alternatives suit me.",
              "השאירו את המנה שביקשתי. אף אחת מהחלופות לא מתאימה לי.",
            ),
            pending,
          ),
      ),
    );
  } else if (plan.stage === "continuation") {
    title = say("How would you like to continue?", "איך נמשיך?");
    description =
      say(
        "Your first day is approved. Choose the pace for the remaining days.",
        "התפריט ליום הראשון אושר. אפשר לבחור באיזה קצב לתכנן את שאר הימים.",
      );
    actions.push(
      button(
        say("All remaining days together", "כל הימים הנותרים יחד"),
        () =>
          send(
            say("Show all the remaining days together. Please propose them now.", "הצע את כל הימים הנותרים יחד."),
          ),
        "button primary",
      ),
      button(say("One day at a time", "יום אחד בכל פעם"), () =>
        send(say("Continue one day at a time. Please propose the next day.", "נמשיך יום אחר יום. הצע את היום הבא.")),
      ),
    );
  } else {
    title = say("Your menu is approved", "התפריט שלך אושר");
    description =
      say(
        "Explore the recipes and shopping list. You can still ask for changes to individual meals.",
        "אפשר לעיין במתכונים וברשימת הקניות וגם לבקש שינויים בארוחות בודדות.",
      );
    if (unavailable || conflicts.length)
      node.classList.add(conflicts.length ? "danger" : "warning");
  }
  append(node, el("h3", "", title), el("p", "", description), ...actions);
  if (unavailable && pending?.kind !== "summary")
    node.append(
      el(
        "p",
        "checkpoint-note",
        say(
          "Approval accepts the meal choices. It does not verify unavailable calories, costs, preparation times, or allergy safety.",
          "האישור חל על בחירת הארוחות בלבד. ערכים קלוריים, עלויות וזמני הכנה חסרים וכן בטיחות במקרה של אלרגיה נשארים ללא אימות.",
        ),
      ),
    );
}
const checkLabels = {
  calories: "קלוריות",
  budget: "תקציב",
  time: "זמן הכנה",
  exclusions: "מרכיבים שיש להימנע מהם",
  dislikes: "מאכלים לא אהובים",
  allergens: "אלרגנים",
  allergy_answer: "מידע על אלרגיות",
  package_allergy_safety: "בטיחות מוצרים ארוזים במקרה של אלרגיה",
  dietary: "דרישות תזונתיות",
  variety: "גיוון",
  recipe: "מתכון",
  nutrition: "ערכים תזונתיים",
  price: "מחיר",
};
function checkLabel(check) {
  return isHebrew() && Object.hasOwn(checkLabels, check.name)
    ? checkLabels[check.name]
    : check.name.replaceAll("_", " ");
}
function checkOutcome(outcome) {
  const labels = { passes: "תקין", fails: "חריגה", cannot_verify: "אין אפשרות לאמת" };
  return say(outcome.replaceAll("_", " "), labels[outcome] ?? outcome);
}
const units = {
  g: "גרם", kg: "ק״ג", mg: "מ״ג", ml: "מ״ל", l: "ליטר", each: "יח׳",
  tsp: "כפיות", tbsp: "כפות", cup: "כוסות", lb: "ליברות", oz: "אונקיות",
  quart: "קווארט", can: "פחיות", pot: "גביעים", pinch: "קורט", dash: "מעט",
  splash: "מעט", drizzle: "זליפה", sprinkling: "פיזור קל", handful: "חופן",
  bunch: "צרור", sprig: "ענפים", knob: "חתיכה", clove: "שיניים", slice: "פרוסות",
  unspecified: "יחידה לא ידועה", piece: "יח׳", pieces: "יח׳",
};
function unitLabel(unit) {
  if (!unit) return "";
  const key = unit.toLowerCase();
  return isHebrew() && Object.hasOwn(units, key) ? units[key] : unit;
}
function servings(count) {
  return say(`${count} servings`, count === 1 ? "מנה אחת" : `${count} מנות`);
}
function optionLabel(meal, group, option) {
  if (!isHebrew()) return "Choose " + option.name;
  const warning = option.ingredients_complete === false ? " (רשימת מצרכים חלקית)" : "";
  return `${meal.day} · ${meal.label} · ${group.label} — בחירה במנה ${option.name}${warning}`;
}
function stat(label, value, caption) {
  return append(
    el("div"),
    el("span", "stat-label", label),
    el(
      "span",
      `stat-value${value === null ? " missing" : ""}`,
      value === null ? say("Unavailable", "אין נתונים") : value,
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
        meal.approved ? say("Approved by you", "באישורך") : say("For your review", "לבדיקה"),
      ),
    ),
    el("h4", "", meal.name),
    el(
      "p",
      "meal-subtitle",
      `${servings(meal.diners)} · ${meal.recipe ? say("Retrieved recipe", "נמצא מתכון") : say("Provisional suggestion", "הצעה ראשונית")}`,
    ),
  );
  if (meal.description)
    card.append(el("p", "meal-description", meal.description));
  (meal.sides ?? []).forEach((side) =>
    card.append(
      el(
        "div",
        "meal-notice",
        side.available
          ? say("Side included: ", "תוספת כלולה: ") + side.name
          : side.has_options
            ? say("Side not added yet; choose an alternative or leave it empty: ", "התוספת טרם נוספה. אפשר לבחור חלופה או לוותר עליה: ") + side.name
            : say("Side unavailable; left empty: ", "התוספת אינה זמינה ולכן לא נוספה: ") + side.name,
      ),
    ),
  );
  const estimate = meal.model_estimate;
  const kitchen = estimate?.from_local_table;
  const calories =
    meal.calories_per_person ??
    (estimate?.total_kcal != null ? estimate.total_kcal / meal.diners : null);
  const cost = meal.cost ?? estimate?.price?.amount ?? null;
  const activeMinutes = meal.active_minutes ?? estimate?.active_minutes ?? null;
  const minutes =
    activeMinutes ?? meal.total_minutes ?? estimate?.total_minutes ?? null;
  const calorieLabel =
    !kitchen && meal.calories_per_person === null && calories !== null
      ? say("AI estimate", "אומדן בינה מלאכותית")
      : say("estimate", "אומדן");
  const costLabel =
    meal.cost === null && cost !== null ? say("AI estimate", "אומדן בינה מלאכותית") : say("estimate", "אומדן");
  const sourceMinutes =
    activeMinutes !== null ? meal.active_minutes : meal.total_minutes;
  const timeLabel =
    (activeMinutes !== null ? say("active time", "זמן עבודה") : say("total time", "זמן כולל")) +
    (kitchen
      ? say(" · kitchen estimate", " · זמן משוער")
      : sourceMinutes === null ? say(" · AI estimate", " · אומדן בינה מלאכותית") : "");
  append(
    card,
    append(
      el("div", "meal-stats"),
      stat(
        say("Calories", "קלוריות"),
        calories === null ? null : say(`~${number(calories)} kcal`, `כ־${number(calories)} קק״ל`),
        `${say("per person", "לאדם")} · ${calorieLabel}`,
      ),
      stat(
        say("Cost", "עלות"),
        cost === null
          ? null
          : money(cost, meal.currency ?? estimate?.price?.currency),
        say(`all ${meal.diners} servings · ${costLabel}`, `עבור ${servings(meal.diners)} · ${costLabel}`),
      ),
      stat(
        say("Prep time", "זמן הכנה"),
        minutes === null
          ? null
          : `${sourceMinutes === null ? say("~", "כ־") : ""}${number(minutes)} ${say("min", "דק׳")}`,
        minutes === null ? say("not supplied by source", "חסר במקור") : timeLabel,
      ),
    ),
  );
  const conflicts = meal.checks.filter((c) => c.outcome === "fails");
  if (conflicts.length)
    card.append(
      el(
        "div",
        "meal-notice conflict",
        conflicts.map((c) => `${isHebrew() ? checkLabel(c) : c.name}: ${c.detail}`).join(" · "),
      ),
    );
  if (estimate && !kitchen)
    card.append(
      el(
        "div",
        "meal-notice",
        say(
          "AI estimates fill some gaps in the recipe. Budget, time, and calorie checks still use source evidence.",
          "חלק מהנתונים החסרים במתכון הושלמו בעזרת אומדני בינה מלאכותית. בדיקות התקציב, הזמן והקלוריות מבוססות על נתוני המקור.",
        ),
      ),
    );
  if (kitchen)
    card.append(el("div", "meal-notice", say(
      "Times are recipe estimates. Nutrition and cost reflect the amounts used.",
      "זמני ההכנה משוערים. הערכים התזונתיים והעלות חושבו לפי כמויות המצרכים."
    )));
  if (calories === null || cost === null)
    card.append(
      el(
        "div",
        "meal-notice",
        say(
          "Some ingredient data is missing. The unavailable totals are not treated as zero.",
          "חלק מנתוני המרכיבים חסרים. ערכים חסרים אינם נחשבים לאפס.",
        ),
      ),
    );
  if (meal.checks.some((c) => c.name === "package_allergy_safety"))
    card.append(
      el(
        "div",
        "meal-notice",
        say(
          "Check product labels and allergy suitability. Recipe data cannot verify package safety.",
          "יש לבדוק את תוויות המוצרים ואת התאמתם לאלרגיות. נתוני המתכון אינם מספיקים לקביעת הבטיחות של מזון ארוז.",
        ),
      ),
    );
  const actions = append(
    el("div", "meal-actions"),
    button(say("View recipe", "למתכון"), () => showTab("recipes", meal.id)),
  );
  const plan = app.data.plan;
  if (meal.approval_message)
    actions.prepend(
      approveMeal(plan, meal.approval_message, say("Approve meal", "אישור הארוחה")),
    );
  if (!app.data?.recording?.failed)
    actions.append(
      button(
        say("Change meal", "שינוי ארוחה"),
        () =>
          useMessage(
            $("composer").value || (isHebrew()
              ? `בארוחה ${meal.day} / ${meal.label} אני רוצה להחליף את ${meal.name} במנה הבאה: `
              : `For ${meal.day} ${meal.label}, replace ${meal.name} with `),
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
        el("span", "", say(`${meals.length} of ${slots.length} meals planned`, `תוכננו ${meals.length} מתוך ${slots.length} ארוחות`)),
      ),
    );
    if (meals.length) {
      const grid = el("div", "meal-grid");
      meals.forEach((meal) => grid.append(mealCard(meal)));
      section.append(grid);
      (plan.daily_checks[day] || []).forEach((check) => {
        const outcome =
          check.outcome === "passes"
            ? say("Within your target", "בטווח היעד")
            : check.outcome === "fails"
              ? say("Outside your target", "מחוץ לטווח היעד")
              : say("Not yet verified", "טרם אומת");
        const detail = check.outcome === "cannot_verify"
          ? say("A complete set of values is needed to check this day.", "נדרשים נתונים מלאים לבדיקת היום הזה.")
          : check.detail;
        section.append(
          el(
            "p",
            `day-budget${check.outcome !== "passes" ? " warning" : ""}`,
            `${isHebrew() ? checkLabel(check) : check.name}: ${outcome} · ${detail}`,
          ),
        );
      });
    } else
      section.append(
        el(
          "div",
          "not-planned",
          say(
            "We’ll plan these meals after you review the first day and choose how to continue.",
            "נתכנן את הארוחות האלה אחרי בדיקת היום הראשון ובחירת אופן ההמשך.",
          ),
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
        say("Your recipes will live here", "המתכונים שלך יופיעו כאן"),
        say(
          "First, tell the planner what you’d like to plan. Each retrieved recipe will include ingredients, instructions, and its source.",
          "נתחיל בבחירת הארוחות לתכנון. כל מתכון שיימצא יכלול מצרכים, הוראות הכנה וקישור למקור.",
        ),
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
      el("h3", "", isHebrew() ? meal.recipe?.name || meal.name : meal.name),
    );
    if (!meal.recipe) {
      card.append(
        el(
          "p",
          "meal-notice",
          say(
            "A recipe has not been retrieved for this suggestion. Ingredients and instructions are unavailable.",
            "טרם נמצא מתכון להצעה הזאת. אין כרגע רשימת מצרכים או הוראות הכנה.",
          ),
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
        servings(meal.diners) + " · " +
          (recipe.id.startsWith("local:")
            ? say("Quantities scaled from a two-serving recipe.", "הכמויות הותאמו ממתכון לשתי מנות.")
            : say("Original recipe assumed to serve four.", "הכמויות חושבו בהנחה שהמתכון המקורי מיועד לארבע מנות.")),
      ),
      sourceLink(recipe.source),
    );
    if (isHebrew() && recipe.ingredients?.length && recipe.ingredients_complete === false)
      card.append(el("p", "meal-notice", "ייתכן שרשימת המצרכים חלקית. יש לבדוק אותה במקור המתכון."));
    const columns = el("div", "recipe-columns"),
      ingredients = append(el("div"), el("h4", "", say("Ingredients", "מצרכים"))),
      list = el("ul", "ingredients");
    if (!recipe.ingredients?.length)
      ingredients.append(el("p", "meal-notice", say("Ingredients are unavailable.", "רשימת המצרכים אינה זמינה.")));
    recipe.ingredients?.forEach((ingredient, index) => {
      const grams = meal.model_estimate?.ingredient_grams?.[index];
      const amount =
        grams != null
          ? say(`~${number(grams, 1)} g · AI estimate`, `כ־${number(grams, 1)} גרם · אומדן בינה מלאכותית`)
          : ingredient.quantity == null
            ? say("Amount unknown", "כמות לא ידועה")
            : `${number(ingredient.quantity, 2)} ${unitLabel(ingredient.unit)}`;
      list.append(
        append(
          el("li"),
          el("span", "", ingredient.name),
          el("span", "", amount),
        ),
      );
    });
    ingredients.append(list);
    const method = append(el("div"), el("h4", "", say("Method", "אופן ההכנה"))),
      steps = el("ol", "instructions");
    recipe.instructions?.forEach((step) => steps.append(el("li", "", step)));
    if (!recipe.instructions?.length)
      method.append(el("p", "meal-notice", say("Instructions are unavailable.", "הוראות ההכנה אינן זמינות.")));
    method.append(steps);
    append(columns, ingredients, method);
    card.append(columns);
    const details = el("details", "data-details");
    details.append(el("summary", "", say("Estimates, sources & verification", "אומדנים, מקורות ובדיקת הנתונים")));
    const checks = el("ul");
    checks.append(
      el(
        "li",
        "",
        say(
          "Nutrition uses the local USDA-based ingredient table. Prices estimate the ingredients used, not full supermarket packages.",
          "הערכים התזונתיים מבוססים על טבלת מצרכים מקומית לפי נתוני USDA. אומדן המחיר מתייחס לכמויות שבמתכון בלבד, ללא עלות רכישת אריזות שלמות.",
        ),
      ),
      el(
        "li",
        "",
        say(
          "Volume conversions and original serving counts may be assumptions. AI estimates are shown separately from the source values.",
          "המרות נפח ומספר המנות המקורי עשויים להתבסס על הנחות. אומדני הבינה המלאכותית מוצגים בנפרד מנתוני המקור.",
        ),
      ),
    );
    meal.checks
      .filter((c) => c.outcome !== "passes")
      .forEach((c) =>
        checks.append(
          el(
            "li",
            "",
            `${checkLabel(c)}: ${checkOutcome(c.outcome)} — ${c.detail}`,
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
        say("One list for the whole plan", "רשימה אחת לכל התפריט"),
        say(
          "As recipes are retrieved, their ingredients will be combined here. Missing quantities will remain clearly marked.",
          "המצרכים מכל המתכונים שיימצאו ירוכזו כאן. כמויות חסרות יסומנו בבירור.",
        ),
      ),
    );
    return;
  }
  const shopping = plan.shopping,
    card = el("section", "shopping-card");
  append(
    card,
    el("h3", "", say("Everything on your list", "כל הפריטים ברשימה שלך")),
    el(
      "p",
      "shopping-intro",
      shopping.complete
        ? say(
          "Combined quantities across your current recipes. Check items off as you go.",
          "הכמויות מסוכמות לכל המתכונים בתפריט הנוכחי. אפשר לסמן פריטים שכבר נאספו.",
        )
        : say(
          "This list is partial. Some meals, recipes, or quantities are still missing.",
          "הרשימה חלקית. עדיין חסרים ארוחות, מתכונים או כמויות.",
        ),
    ),
  );
  if (!shopping.complete)
    card.append(
      el(
        "p",
        "meal-notice",
        say(
          "Partial list — don’t treat this as all the ingredients you will need.",
          "זוהי רשימה חלקית. ייתכן שיידרשו מצרכים נוספים.",
        ),
      ),
    );
  shopping.items.forEach(([name, amount, unit, basis], index) => {
    const row = el("label", "shopping-item"),
      key = `${name}|${amount}|${unit}|${basis}|${index}`,
      checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = app.checked.has(key);
    checkbox.setAttribute("aria-label", say(`Mark ${name} as collected`, `סימון הפריט ${name} כנאסף`));
    checkbox.addEventListener("change", () =>
      checkbox.checked ? app.checked.add(key) : app.checked.delete(key),
    );
    append(
      row,
      checkbox,
      el("span", "", name),
      el("span", "", amount == null
        ? say("Amount unknown", "כמות לא ידועה")
        : `${number(amount, 2)} ${unitLabel(unit)}`),
    );
    card.append(row);
  });
  if (shopping.missing.length)
    card.append(
      el(
        "p",
        "shopping-note",
        say("Missing recipe or quantity information: ", "חסרים מתכון או פרטי כמות עבור: ") + [...new Set(shopping.missing)].join(", "),
      ),
    );
  card.append(
    el(
      "p",
      "shopping-note",
      say(
        "Quantities reflect the current plan, including drafts. Check meal approvals before shopping. Checkmarks stay only in this open page.",
        "הכמויות מבוססות על התוכנית הנוכחית, כולל טיוטות. לפני הקנייה כדאי לבדוק אילו ארוחות אושרו. הסימונים נשמרים רק כל עוד הדף הזה פתוח.",
      ),
    ),
  );
  container.append(card);
}
function apply(data) {
  app.data = data;
  renderLanguage();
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
    renderMealReview(plan);
    if (plan) {
      renderPreferences(plan);
      renderCheckpoint(plan);
      renderMeals(plan);
      renderRecipes(plan);
      renderShopping(plan);
      const approved = plan.meals.filter((m) => m.approved).length;
      $("approval-status").textContent = plan.slots.length
        ? say(`${approved} / ${plan.slots.length} approved`, `אושרו ${approved} מתוך ${plan.slots.length} ארוחות`)
        : say("Nothing planned yet", "עדיין לא תוכננו ארוחות");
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
    $("accept-menu").textContent = isHebrew()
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
      ? say("Still waiting for a reply…", "עדיין בהמתנה לתשובה…")
      : say("Working on a reply…", "התשובה בהכנה…");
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
          ? say(
            "The local planner is unavailable. Check that it is running, then refresh the page.",
            "מתכנן הארוחות המקומי אינו זמין. יש לוודא שהוא פועל ולרענן את הדף.",
          )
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
const hebrewDemo = {
  "Describe the plan": {
    title: "תיאור התוכנית",
    text: "תכנן לימים שני ושלישי ארוחות צהריים וערב לשני מבוגרים בכל ארוחה. אין אלרגיות, מגבלות תזונה, מרכיבים שיש להימנע מהם או מאכלים לא אהובים. אנחנו אוהבים אוכל ים תיכוני, שקשוקה וסלט עוף. אין יעד לזמן בישול או לקלוריות. התקציב הוא עד 100 ש״ח ליום לשני הסועדים יחד, לצהריים ולערב יחד, לפי עלות המרכיבים שבשימוש. התקציב היומי מכסה בדיוק את שתי הארוחות המתוכננות. אפשר לחזור על מנות. אין צורך בשאריות או בבישול מראש. בשני הימים אני רוצה שקשוקה לצהריים וסלט יווני עם עוף וקינואה לערב. הצג קודם את יום שני למשוב, ואחרי שאאשר אותו הצג את כל יום שלישי יחד. קודם הצג את סיכום הדרישות לאישור שלי.",
  },
  "Confirm the requirements": {
    title: "אישור הדרישות",
    text: "כן, סיכום הדרישות נכון ואני מאשר אותו. הצע ארוחות ליום שני.",
  },
  "Approve the first day": {
    title: "אישור היום הראשון",
    text: "אני מאשר את ארוחות הצהריים והערב של יום שני.",
  },
  "Choose how to continue": {
    title: "בחירת אופן ההמשך",
    text: "הצג את כל הימים הנותרים יחד. הצע ארוחות צהריים וערב ליום שלישי.",
  },
  "Finish the initial plan": {
    title: "השלמת התכנון הראשוני",
    text: "אני מאשר את ארוחות הצהריים והערב של יום שלישי. הצג את המתכונים הסופיים ואת רשימת הקניות.",
  },
  "Make one controlled change": {
    title: "שינוי ארוחה אחת",
    text: "החלף רק את ארוחת הערב ביום שני בדאל פריי. אני בוחר במפורש בדאל פריי לארוחה הזאת. השאר את ארוחת הצהריים ביום שני ואת כל הארוחות ביום שלישי כפי שהן.",
  },
};
function renderDemo(steps) {
  $("demo-steps").replaceChildren();
  steps.forEach((step) => {
    const message = isHebrew() && Object.hasOwn(hebrewDemo, step.title)
      ? hebrewDemo[step.title]
      : step;
    const label = append(
      el("div"),
      el(
        "span",
        "",
        `${Math.floor(step.at / 60)}:${String(step.at % 60).padStart(2, "0")}`,
      ),
      document.createTextNode(message.title),
    );
    $("demo-steps").append(
      append(
        el("div", "demo-step"),
        label,
        button(say("Use message", "טעינת הודעה"), () => useMessage(message.text)),
      ),
    );
  });
}
function startTimer() {
  if (app.timer) {
    clearInterval(app.timer);
    app.timer = null;
    $("demo-clock").textContent = "5:00";
    $("demo-start").textContent = say("Start timer", "הפעלת טיימר");
    return;
  }
  const start = Date.now();
  $("demo-start").textContent = say("Reset timer", "איפוס הטיימר");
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
    node.addEventListener("click", () =>
      useMessage(say(node.dataset.starter, node.dataset.heStarter)),
    ),
  );
document.querySelectorAll("[data-tab]").forEach((node) => {
  node.addEventListener("click", () => showTab(node.dataset.tab));
  node.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const tabs = ["menu", "recipes", "shopping"];
    const forward = (event.key === "ArrowRight") !== isHebrew();
    const index = (tabs.indexOf(app.tab) + (forward ? 1 : -1) + tabs.length) % tabs.length;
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
    ? say("Switch chat modes?", "לעבור למצב שיחה אחר?")
    : say("Start a fresh session?", "להתחיל שיחה חדשה?");
  $("reset-description").textContent = mode
    ? say(
      "This starts a fresh conversation in the selected mode. Download your current chat or plan first if you need it.",
      "תיפתח שיחה חדשה במצב שנבחר. במידת הצורך כדאי להוריד קודם את השיחה או את התוכנית הנוכחית.",
    )
    : say(
      "This clears the current conversation and plan. The recording stays on disk.",
      "השיחה והתוכנית הנוכחיות יימחקו. ההקלטה תישמר במחשב.",
    );
  $("reset-confirm").textContent = mode ? say("Switch mode", "מעבר למצב אחר") : say("Start new session", "פתיחת שיחה חדשה");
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
    if (!response.ok) throw new Error(say("Wait for the reply before downloading.", "יש להמתין לתשובה לפני ההורדה."));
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
    app.demoSteps = (await api("/api/demo")).steps;
    renderDemo(app.demoSteps);
  } catch {
    showError(say("The planner is not ready. Check the server, then refresh.", "מתכנן הארוחות עדיין לא מוכן. יש לבדוק את השרת ולרענן את הדף."));
  }
  setInterval(() => {
    if (app.data?.busy) refresh();
  }, 1200);
})();
