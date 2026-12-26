// Портал приёма и ИИ-разбора заявок — клиентская логика.

const MAX_TEXT_LENGTH = 1500;

// Безопасные демо-примеры: только вымышленные данные.
const DEMO_EXAMPLES = [
  {
    contact: "petrov@example.com",
    text: "Здравствуйте! У нас вчера вечером перестал открываться личный кабинет: " +
      "при входе появляется ошибка 500. Работаем над заказами, простоять больше дня не " +
      "можем. Помогите, пожалуйста, восстановить доступ как можно скорее.",
  },
  {
    contact: "sidorova@example.com",
    text: "Добрый день! Подскажите, пожалуйста, когда придёт счёт за декабрь и можно ли " +
      "оплатить его по QR-коду? Также интересует, есть ли скидка при оплате за два месяца " +
      "вперёд. Заранее спасибо за ответ.",
  },
  {
    contact: "kuznecova@example.com",
    text: "Здравствуйте! Мы небольшая кофейня и хотим подключить вашу систему учёта. " +
      "Хотели бы получить консультацию: подойдёт ли тариф для двух точек, как проходит " +
      "перенос данных из таблицы Excel и можно ли созвониться на этой неделе?",
  },
];

const form = document.getElementById("intake-form");
const contactInput = document.getElementById("contact");
const textInput = document.getElementById("text");
const counter = document.getElementById("counter");
const submitBtn = document.getElementById("submit-btn");
const clearBtn = document.getElementById("clear-btn");
const formError = document.getElementById("form-error");

const resultCard = document.getElementById("result-card");
const resultCategory = document.getElementById("result-category");
const resultPriority = document.getElementById("result-priority");
const resultSummary = document.getElementById("result-summary");
const resultDraft = document.getElementById("result-draft");
const copyBtn = document.getElementById("copy-btn");
const copyStatus = document.getElementById("copy-status");

// --- Счётчик символов ---
function updateCounter() {
  const length = textInput.value.length;
  counter.textContent = `${length} / ${MAX_TEXT_LENGTH}`;
  counter.classList.toggle("limit", length >= MAX_TEXT_LENGTH);
}
textInput.addEventListener("input", updateCounter);
updateCounter();

// --- Демо-примеры ---
document.querySelectorAll(".demo-btn").forEach((button) => {
  button.addEventListener("click", () => {
    const example = DEMO_EXAMPLES[Number(button.dataset.demo)];
    contactInput.value = example.contact;
    textInput.value = example.text;
    updateCounter();
    hideError();
    contactInput.focus();
  });
});

// --- Ошибки ---
function showError(message) {
  formError.textContent = message;
  formError.hidden = false;
}

function hideError() {
  formError.hidden = true;
  formError.textContent = "";
}

// --- Очистка формы ---
clearBtn.addEventListener("click", () => {
  contactInput.value = "";
  textInput.value = "";
  updateCounter();
  hideError();
  resultCard.hidden = true;
  copyStatus.textContent = "";
  contactInput.focus();
});

// --- Клиентская валидация (до вызова API) ---
function validateForm() {
  const contact = contactInput.value.trim();
  const text = textInput.value.trim();

  if (!contact) {
    return "Укажите контакт клиента.";
  }
  if (!text) {
    return "Введите текст обращения.";
  }
  if (text.length > MAX_TEXT_LENGTH) {
    return `Текст обращения длиннее ${MAX_TEXT_LENGTH} символов (получено ${text.length}).`;
  }
  return null;
}

// --- Отправка на сервер ---
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideError();

  const validationError = validateForm();
  if (validationError) {
    showError(validationError);
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Разбираем…";
  resultCard.hidden = true;

  try {
    const response = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        contact: contactInput.value.trim(),
        text: textInput.value.trim(),
      }),
    });

    const data = await response.json();

    if (!response.ok) {
      showError(data.error || "Не удалось разобрать обращение. Попробуйте ещё раз.");
      return;
    }

    renderResult(data);
  } catch (error) {
    showError("Сервер недоступен. Проверьте, что сервер запущен, и повторите.");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Разобрать";
  }
});

// --- Карточка результата ---
function renderResult(data) {
  resultCategory.textContent = data.category || "—";

  const priority = data.priority || "—";
  const badge = document.createElement("span");
  badge.className = "badge";
  if (priority === "Высокий") badge.classList.add("priority-high");
  else if (priority === "Средний") badge.classList.add("priority-medium");
  else if (priority === "Низкий") badge.classList.add("priority-low");
  badge.textContent = priority;
  resultPriority.replaceChildren(badge);

  resultSummary.textContent = data.summary || "—";
  resultDraft.textContent = data.draft_reply || "—";
  copyStatus.textContent = "";

  resultCard.hidden = false;
  resultCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

// --- Копирование черновика ---
copyBtn.addEventListener("click", async () => {
  const text = resultDraft.textContent;
  if (!text || text === "—") return;

  try {
    await navigator.clipboard.writeText(text);
    copyStatus.textContent = "Черновик скопирован в буфер обмена.";
  } catch (error) {
    // Запасной способ без Clipboard API.
    const helper = document.createElement("textarea");
    helper.value = text;
    document.body.appendChild(helper);
    helper.select();
    try {
      document.execCommand("copy");
      copyStatus.textContent = "Черновик скопирован в буфер обмена.";
    } catch (fallbackError) {
      copyStatus.textContent = "Не удалось скопировать. Выделите текст вручную.";
    }
    helper.remove();
  }
});
