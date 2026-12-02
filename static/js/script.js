
let uploadedFile = false;
let quizQuestions = [];
let currentQuestion = 0;
let userAnswers = {};

const API = "";

function getElement(id) {
    return document.getElementById(id);
}

function showMessage(id, message, type = "info") {
    const element = getElement(id);
    if (!element) return;

    element.textContent = message;
    element.className = `file-status ${type}`;
}

function displayText(id, text) {
    const element = getElement(id);
    if (!element) return;

    element.textContent = text;
    element.style.whiteSpace = "pre-wrap";
}

// ==========================================
// API REQUEST
// ==========================================

async function apiRequest(endpoint, options = {}) {
    let response;

    try {
        response = await fetch(API + endpoint, options);
    } catch (error) {
        throw new Error(
            "Cannot connect to Flask. Run python app.py first."
        );
    }

    let data;

    try {
        data = await response.json();
    } catch (error) {
        throw new Error(
            `Invalid server response. HTTP ${response.status}`
        );
    }

    if (!response.ok || data.success === false) {
        throw new Error(
            data.answer ||
            data.message ||
            data.summary ||
            data.error ||
            `Request failed. HTTP ${response.status}`
        );
    }

    return data;
}

// ==========================================
// NAVIGATION
// ==========================================

function initializeNavigation() {
    document.querySelectorAll("[data-view]").forEach(button => {
        button.addEventListener("click", () => {
            const viewName = button.dataset.view;

            document.querySelectorAll(".view").forEach(view => {
                view.classList.remove("active");
            });

            const selectedView = getElement(viewName + "-view");

            if (selectedView) {
                selectedView.classList.add("active");
            }

            document.querySelectorAll(".nav-btn").forEach(nav => {
                nav.classList.toggle(
                    "active",
                    nav.dataset.view === viewName
                );
            });

            const breadcrumb = getElement("breadcrumb");

            if (breadcrumb) {
                const names = {
                    home: "Dashboard",
                    chat: "Ask AI",
                    summary: "Summarize Notes",
                    quiz: "Quiz Generator"
                };

                breadcrumb.textContent = names[viewName] || "Dashboard";
            }
        });
    });
}

// ==========================================
// PDF UPLOAD
// ==========================================

async function uploadPDF(file) {
    if (!file) {
        showMessage("fileStatus", "Please select a PDF.", "error");
        return;
    }

    if (!file.name.toLowerCase().endsWith(".pdf")) {
        showMessage("fileStatus", "Only PDF files are allowed.", "error");
        return;
    }

    if (file.size > 25 * 1024 * 1024) {
        showMessage("fileStatus", "Maximum PDF size is 25 MB.", "error");
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    uploadedFile = false;

    showMessage(
        "fileStatus",
        "Uploading PDF. Please wait...",
        "info"
    );

    try {
        const data = await apiRequest("/upload", {
            method: "POST",
            body: formData
        });

        uploadedFile = true;

        showMessage(
            "fileStatus",
            "PDF uploaded successfully!\n" +
            "File: " + data.filename +
            "\nExtracted characters: " + data.text_length,
            "success"
        );

        displayText("summaryResult", "Your summary will appear here.");
        displayText("quizResult", "Your quiz will appear here.");

        const chat = getElement("chatMessages");
        if (chat) chat.innerHTML = "";

        quizQuestions = [];
        currentQuestion = 0;
        userAnswers = {};

    } catch (error) {
        showMessage(
            "fileStatus",
            "Upload error: " + error.message,
            "error"
        );

        console.error(error);
    }
}

function initializeUpload() {
    const fileInput = getElement("pdfInput");
    const dropZone = getElement("dropZone");

    if (!fileInput) {
        console.error("Element pdfInput was not found.");
        return;
    }

    fileInput.addEventListener("change", () => {
        uploadPDF(fileInput.files[0]);
    });

    if (dropZone) {
        dropZone.addEventListener("dragover", event => {
            event.preventDefault();
            dropZone.classList.add("drag-over");
        });

        dropZone.addEventListener("dragleave", () => {
            dropZone.classList.remove("drag-over");
        });

        dropZone.addEventListener("drop", event => {
            event.preventDefault();
            dropZone.classList.remove("drag-over");

            const file = event.dataTransfer.files[0];

            if (file) uploadPDF(file);
        });
    }
}

// ==========================================
// CHAT MESSAGE
// ==========================================

function addChatMessage(message, sender) {
    const chat = getElement("chatMessages");
    if (!chat) return null;

    const container = document.createElement("div");
    container.className =
        sender === "user"
            ? "message user-message"
            : "message ai-message";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = sender === "user" ? "S" : "✦";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    bubble.textContent = message;

    container.appendChild(avatar);
    container.appendChild(bubble);
    chat.appendChild(container);

    chat.scrollTop = chat.scrollHeight;

    return container;
}

// ==========================================
// ASK QUESTION ABOUT UPLOADED PDF
// ==========================================

async function askQuestion(event) {
    if (event) event.preventDefault();

    const input = getElement("questionInput");

    if (!input) return;

    if (!uploadedFile) {
        addChatMessage("Please upload a PDF first.", "ai");
        return;
    }

    const question = input.value.trim();

    if (!question) return;

    addChatMessage(question, "user");
    input.value = "";

    const button = document.querySelector(
        "#chatForm button[type='submit']"
    );

    let loadingMessage = addChatMessage(
        "Reading your PDF and preparing an answer...",
        "ai"
    );

    try {
        if (button) button.disabled = true;

        const data = await apiRequest("/ask", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                question: question
            })
        });

        const bubble = loadingMessage.querySelector(".message-bubble");

        if (bubble) {
            bubble.textContent = data.answer || data.response;
        }

    } catch (error) {
        const bubble = loadingMessage.querySelector(".message-bubble");

        if (bubble) {
            bubble.textContent = "Error: " + error.message;
        }

        console.error("Chat error:", error);

    } finally {
        if (button) button.disabled = false;
        input.focus();
    }
}

// ==========================================
// GENERATE SUMMARY
// ==========================================

async function generateSummary() {
    if (!uploadedFile) {
        displayText("summaryResult", "Please upload a PDF first.");
        return;
    }

    const button = getElement("summaryBtn");

    try {
        if (button) {
            button.disabled = true;
            button.textContent = "Generating...";
        }

        displayText("summaryResult", "Preparing your summary...");

        const data = await apiRequest("/summary", {
            method: "POST"
        });

        displayText("summaryResult", data.summary);

    } catch (error) {
        displayText(
            "summaryResult",
            "Summary error: " + error.message
        );

        console.error(error);

    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = "✦ Generate Summary";
        }
    }
}

// ==========================================
// GENERATE QUIZ
// ==========================================

async function generateQuiz() {
    if (!uploadedFile) {
        displayText("quizResult", "Please upload a PDF first.");
        return;
    }

    const button = getElement("quizBtn");

    try {
        if (button) {
            button.disabled = true;
            button.textContent = "Generating Quiz...";
        }

        displayText("quizResult", "Preparing your questions...");

        const data = await apiRequest("/quiz", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                count: 5
            })
        });

        quizQuestions = data.questions || data.quiz || [];
        currentQuestion = 0;
        userAnswers = {};

        if (!quizQuestions.length) {
            throw new Error("No quiz questions received.");
        }

        displayQuizQuestion();

    } catch (error) {
        displayText(
            "quizResult",
            "Quiz error: " + error.message
        );

        console.error(error);

    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = "✦ Generate Quiz";
        }
    }
}

// ==========================================
// DISPLAY QUIZ QUESTIONS
// ==========================================

function displayQuizQuestion() {
    const container = getElement("quizResult");
    if (!container) return;

    if (currentQuestion >= quizQuestions.length) {
        showQuizResult();
        return;
    }

    const question = quizQuestions[currentQuestion];
    const options = question.options || [];

    container.innerHTML = "";

    const heading = document.createElement("h3");
    heading.textContent =
        `Question ${currentQuestion + 1} of ${quizQuestions.length}`;

    const questionText = document.createElement("p");
    questionText.textContent = question.question;

    container.appendChild(heading);
    container.appendChild(questionText);

    options.forEach((option, index) => {
        const label = document.createElement("label");
        label.className = "quiz-option";

        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "quizAnswer";
        radio.value = option;

        radio.checked = userAnswers[currentQuestion] === option;

        radio.addEventListener("change", () => {
            userAnswers[currentQuestion] = option;
        });

        label.appendChild(radio);
        label.appendChild(
            document.createTextNode(
                ` ${String.fromCharCode(65 + index)}. ${option}`
            )
        );

        container.appendChild(label);
        container.appendChild(document.createElement("br"));
    });

    const navigation = document.createElement("div");
    navigation.className = "quiz-navigation";

    if (currentQuestion > 0) {
        const previous = document.createElement("button");
        previous.type = "button";
        previous.textContent = "Previous";

        previous.addEventListener("click", () => {
            currentQuestion--;
            displayQuizQuestion();
        });

        navigation.appendChild(previous);
    }

    const next = document.createElement("button");
    next.type = "button";

    next.textContent =
        currentQuestion === quizQuestions.length - 1
            ? "Submit Quiz"
            : "Next";

    next.addEventListener("click", () => {
        if (!userAnswers[currentQuestion]) {
            alert("Please select an answer.");
            return;
        }

        currentQuestion++;
        displayQuizQuestion();
    });

    navigation.appendChild(next);
    container.appendChild(navigation);
}

// ==========================================
// QUIZ RESULTS
// ==========================================

function showQuizResult() {
    const container = getElement("quizResult");
    if (!container) return;

    container.innerHTML = "";

    let score = 0;

    const heading = document.createElement("h2");
    heading.textContent = "Your Quiz Results";
    container.appendChild(heading);

    quizQuestions.forEach((question, index) => {
        const selected = userAnswers[index];
        const correct = question.answer;

        if (selected === correct) score++;

        const card = document.createElement("div");
        card.className = "quiz-question";

        const title = document.createElement("h3");
        title.textContent = `Question ${index + 1}: ${question.question}`;

        const answer = document.createElement("p");
        answer.textContent =
            `Your answer: ${selected || "Not answered"} | Correct answer: ${correct}`;

        const explanation = document.createElement("p");
        explanation.textContent = question.explanation || "";

        card.appendChild(title);
        card.appendChild(answer);
        card.appendChild(explanation);

        container.appendChild(card);
    });

    const scoreText = document.createElement("h2");
    scoreText.textContent =
        `Your Score: ${score} / ${quizQuestions.length}`;

    container.appendChild(scoreText);

    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "Try Again";

    retry.addEventListener("click", () => {
        currentQuestion = 0;
        userAnswers = {};
        displayQuizQuestion();
    });

    container.appendChild(retry);
}

// ==========================================
// INITIALIZE
// ==========================================

document.addEventListener("DOMContentLoaded", () => {
    console.log("StudyMate AI JavaScript loaded.");

    initializeNavigation();
    initializeUpload();

    const summaryButton = getElement("summaryBtn");
    if (summaryButton) {
        summaryButton.addEventListener("click", generateSummary);
    }

    const quizButton = getElement("quizBtn");
    if (quizButton) {
        quizButton.addEventListener("click", generateQuiz);
    }

    const chatForm = getElement("chatForm");
    if (chatForm) {
        chatForm.addEventListener("submit", askQuestion);
    }

    console.log("StudyMate AI is ready.");
});
