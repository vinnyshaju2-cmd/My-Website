
import os
import re
import json
import time
import fitz

from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
from google import genai


# ==================================================
# 1. CONFIGURATION
# ==================================================

load_dotenv()

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

MODEL_NAME = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.5-flash"
).replace("models/", "").strip()

# Optional fallback models can be added to .env,
# separated by commas.
FALLBACK_MODELS = [
    model.strip().replace("models/", "")
    for model in os.getenv(
        "GEMINI_FALLBACK_MODELS", ""
    ).split(",")
    if model.strip()
]

MODEL_LIST = list(dict.fromkeys(
    [MODEL_NAME] + FALLBACK_MODELS
))

client = None

if GEMINI_API_KEY:
    client = genai.Client(api_key=GEMINI_API_KEY)
    print("Gemini API initialized.")
else:
    print("ERROR: GEMINI_API_KEY is missing.")

document_text = ""
document_pages = []
uploaded_filename = ""


# ==================================================
# 2. GEMINI ERROR DETECTION
# ==================================================

def get_error_code(error):

    code = getattr(error, "code", None)

    if code is None:
        code = getattr(error, "status_code", None)

    try:
        if code is not None:
            return int(code)
    except (ValueError, TypeError):
        pass

    message = str(error)

    match = re.search(
        r"\b(400|401|403|404|408|429|500|502|503|504)\b",
        message
    )

    if match:
        return int(match.group(1))

    return None


# ==================================================
# 3. GEMINI REQUEST WITH RETRIES AND FALLBACK
# ==================================================

def ask_gemini(prompt):

    if client is None:
        raise RuntimeError(
            "Gemini API key is missing. Check your .env file."
        )

    retryable_codes = [408, 429, 500, 502, 503, 504]

    last_error = None

    for model in MODEL_LIST:

        print("\nTrying Gemini model:", model)

        for attempt in range(3):

            try:

                print(
                    f"Request attempt {attempt + 1}/3"
                )

                response = client.models.generate_content(
                    model=model,
                    contents=prompt
                )

                answer = response.text

                if not answer or not answer.strip():
                    raise RuntimeError(
                        "Gemini returned an empty response."
                    )

                print("Gemini request successful:", model)

                return answer.strip()

            except Exception as error:

                last_error = error

                code = get_error_code(error)

                print(
                    "Gemini request failed:",
                    "HTTP", code,
                    repr(error)
                )

                if code in [401, 403]:
                    raise RuntimeError(
                        "API authentication failed. "
                        "Check your Gemini API key."
                    ) from error

                if code == 404:
                    print("Model not found. Trying another model.")
                    break

                if code not in retryable_codes:
                    raise

                if attempt < 2:

                    wait_time = 3 * (2 ** attempt)

                    print(
                        f"Waiting {wait_time} seconds before retry..."
                    )

                    time.sleep(wait_time)

                else:

                    print(
                        "All retries failed for model:",
                        model
                    )

    if last_error:

        code = get_error_code(last_error)

        if code == 503:
            raise RuntimeError(
                "Gemini is still overloaded after retries. "
                "All configured models failed. "
                "Please try again later or configure another "
                "available model."
            ) from last_error

        if code == 429:
            raise RuntimeError(
                "Gemini API quota or rate limit reached. "
                "Check your Google AI Studio usage and billing."
            ) from last_error

        raise RuntimeError(
            "Gemini request failed: " + str(last_error)
        ) from last_error

    raise RuntimeError("No Gemini model was available.")


# ==================================================
# 4. PDF TEXT UTILITIES
# ==================================================

def make_page_groups(pages, max_chars=12000):

    groups = []
    current_group = []
    current_length = 0

    for page in pages:

        page_length = len(page)

        if current_group and (
            current_length + page_length > max_chars
        ):

            groups.append("\n\n".join(current_group))

            current_group = []
            current_length = 0

        current_group.append(page)
        current_length += page_length

    if current_group:
        groups.append("\n\n".join(current_group))

    return groups


def get_relevant_pages(question, max_pages=8):

    if not document_pages:
        return document_text[:18000]

    words = set(
        re.findall(
            r"[a-zA-Z0-9]+",
            question.lower()
        )
    )

    stop_words = {
        "what", "when", "where", "which", "who",
        "why", "how", "the", "and", "are", "is",
        "was", "were", "for", "from", "with",
        "this", "that", "explain", "describe",
        "give", "tell", "about"
    }

    words = words - stop_words

    if not words:
        return "\n\n".join(document_pages[:max_pages])[:18000]

    scored_pages = []

    for index, page in enumerate(document_pages):

        page_words = set(
            re.findall(
                r"[a-zA-Z0-9]+",
                page.lower()
            )
        )

        score = len(words.intersection(page_words))

        scored_pages.append(
            (score, index, page)
        )

    scored_pages.sort(
        key=lambda item: item[0],
        reverse=True
    )

    selected = scored_pages[:max_pages]

    selected.sort(
        key=lambda item: item[1]
    )

    result = []

    for score, index, page in selected:

        result.append(
            f"PDF Page {index + 1}\n{page}"
        )

    return "\n\n".join(result)[:18000]


# ==================================================
# 5. HOME PAGE
# ==================================================

@app.route("/")
def home():

    return render_template("index.html")


# ==================================================
# 6. PDF UPLOAD
# ==================================================

@app.route("/upload", methods=["POST"])
def upload_pdf():

    global document_text
    global document_pages
    global uploaded_filename

    try:

        pdf_file = (
            request.files.get("file")
            or request.files.get("pdf")
            or request.files.get("pdfFile")
        )

        if pdf_file is None or not pdf_file.filename:

            return jsonify({
                "success": False,
                "message": "Please select a PDF file."
            }), 400

        if not pdf_file.filename.lower().endswith(".pdf"):

            return jsonify({
                "success": False,
                "message": "Only PDF files are allowed."
            }), 400

        pdf_bytes = pdf_file.read()

        if not pdf_bytes:

            return jsonify({
                "success": False,
                "message": "The PDF file is empty."
            }), 400

        pdf = fitz.open(
            stream=pdf_bytes,
            filetype="pdf"
        )

        try:

            if pdf.is_encrypted:

                return jsonify({
                    "success": False,
                    "message": (
                        "Password-protected PDFs are not supported."
                    )
                }), 400

            pages = []

            for page_number, page in enumerate(pdf):

                extracted = page.get_text("text").strip()

                if extracted:

                    pages.append(
                        f"Page {page_number + 1}\n{extracted}"
                    )

            extracted_text = "\n\n".join(pages).strip()

        finally:

            pdf.close()

        if not extracted_text:

            return jsonify({
                "success": False,
                "message": (
                    "No readable text found. "
                    "This may be a scanned PDF."
                )
            }), 400

        document_text = extracted_text[:100000]

        # Keep page information for relevant-page retrieval.
        document_pages = []

        for page in document_text.split("\n\nPage "):

            page = page.strip()

            if page:
                document_pages.append(page)

        uploaded_filename = pdf_file.filename

        print("\nPDF uploaded:", uploaded_filename)
        print("Characters:", len(document_text))
        print("Pages extracted:", len(document_pages))

        return jsonify({

            "success": True,

            "message": "PDF uploaded successfully!",

            "filename": uploaded_filename,

            "text_length": len(document_text),

            "pages_text_length": len(document_text)

        })

    except Exception as error:

        print("PDF UPLOAD ERROR:", repr(error))

        return jsonify({

            "success": False,

            "message": str(error)

        }), 500


# ==================================================
# 7. ASK QUESTIONS ABOUT PDF
# ==================================================

@app.route("/ask", methods=["POST"])
def ask_question():

    try:

        data = request.get_json(silent=True) or {}

        question = (

            data.get("question")
            or data.get("message")
            or data.get("query")
            or ""

        ).strip()

        if not question:

            return jsonify({

                "success": False,

                "answer": "Please enter a question."

            }), 400

        if not document_text:

            return jsonify({

                "success": False,

                "answer": "Please upload a PDF first."

            }), 400

        relevant_text = get_relevant_pages(question)

        prompt = f"""
You are StudyMate AI, a helpful study assistant.

Answer the student's question using the uploaded PDF.

RULES:

1. Use the PDF as your main source.
2. Explain in simple English.
3. Use headings and bullet points.
4. Give examples when useful.
5. Do not invent facts.
6. If the answer is not available in the supplied PDF sections,
   clearly mention that.

PDF CONTENT:

{relevant_text}

STUDENT QUESTION:

{question}

Give a clear and helpful answer.
"""

        answer = ask_gemini(prompt)

        return jsonify({

            "success": True,

            "answer": answer,

            "response": answer

        })

    except Exception as error:

        print("QUESTION ANSWERING ERROR:", repr(error))

        return jsonify({

            "success": False,

            "answer": "Gemini error: " + str(error)

        }), 500


# ==================================================
# 8. GENERATE SUMMARY
# ==================================================

@app.route("/summary", methods=["GET", "POST"])
def generate_summary():

    try:

        if not document_text:

            return jsonify({

                "success": False,

                "summary": "Please upload a PDF first."

            }), 400

        groups = make_page_groups(
            document_pages,
            max_chars=12000
        )

        if not groups:

            return jsonify({

                "success": False,

                "summary": "No readable PDF content found."

            }), 400

        partial_summaries = []

        # Summarize each section of the PDF.
        for index, group in enumerate(groups):

            prompt = f"""
You are StudyMate AI.

Create a simple study summary of this section
of an uploaded educational PDF.

Include:
1. Important topics.
2. Important definitions.
3. Main concepts.
4. Important formulas.
5. Short bullet points.

Use simple English.
Do not invent information.

PDF SECTION {index + 1}:

{group}

Write a clear and useful section summary.
"""

            section_summary = ask_gemini(prompt)

            partial_summaries.append(
                f"SECTION {index + 1}\n{section_summary}"
            )

        # If only one section, return its summary.
        if len(partial_summaries) == 1:

            summary = partial_summaries[0]

        else:

            combined = "\n\n".join(partial_summaries)

            final_prompt = f"""
You are StudyMate AI.

Combine the following section summaries
into one organized study summary.

Requirements:
1. Give a suitable title.
2. Organize topics with headings.
3. Keep important definitions.
4. Include important formulas.
5. Avoid unnecessary repetition.
6. Use simple English.
7. Do not add facts that are not in the summaries.

SECTION SUMMARIES:

{combined}

Create the final study summary.
"""

            summary = ask_gemini(final_prompt)

        return jsonify({

            "success": True,

            "summary": summary,

            "answer": summary

        })

    except Exception as error:

        print("SUMMARY ERROR:", repr(error))

        return jsonify({

            "success": False,

            "summary": "Gemini error: " + str(error)

        }), 500


# ==================================================
# 9. GENERATE QUIZ
# ==================================================

@app.route("/quiz", methods=["GET", "POST"])
def generate_quiz():

    try:

        if not document_text:

            return jsonify({

                "success": False,

                "quiz": [],

                "message": "Please upload a PDF first."

            }), 400

        data = request.get_json(silent=True) or {}

        try:

            count = int(data.get("count", 5))

        except (ValueError, TypeError):

            count = 5

        count = max(1, min(count, 15))

        # Use PDF sections rather than sending the entire document.
        pdf_content = get_relevant_pages(
            data.get("topic", "important concepts and definitions"),
            max_pages=10
        )

        prompt = f"""
Create exactly {count} multiple-choice questions
based only on the uploaded PDF content.

Return ONLY valid JSON.
Do not use Markdown code fences.

Required format:

{{
    "questions": [
        {{
            "question": "Question text",
            "options": [
                "Option A",
                "Option B",
                "Option C",
                "Option D"
            ],
            "answer": "Option A",
            "explanation": "Short explanation"
        }}
    ]
}}

RULES:

1. Generate exactly {count} questions.
2. Each question must have exactly four options.
3. Only one option must be correct.
4. The answer must exactly match one option.
5. Include a short explanation.
6. Use only the supplied PDF content.

PDF CONTENT:

{pdf_content}
"""

        raw_response = ask_gemini(prompt)

        # Remove Markdown code fences.
        cleaned = re.sub(
            r"```(?:json)?",
            "",
            raw_response,
            flags=re.IGNORECASE
        ).replace("```", "").strip()

        # Extract JSON.
        start = cleaned.find("{")
        end = cleaned.rfind("}")

        if start == -1 or end == -1:

            raise ValueError(
                "Gemini did not return valid JSON."
            )

        quiz_data = json.loads(
            cleaned[start:end + 1]
        )

        questions = quiz_data.get("questions", [])

        if not isinstance(questions, list) or not questions:

            raise ValueError(
                "No quiz questions were generated."
            )

        validated_questions = []

        for question in questions:

            if not isinstance(question, dict):

                continue

            question_text = question.get("question", "")

            options = question.get("options", [])

            answer = question.get("answer", "")

            explanation = question.get("explanation", "")

            if not isinstance(question_text, str) or not question_text.strip():
                continue

            if not isinstance(options, list) or len(options) != 4:
                continue

            if not all(isinstance(option, str) for option in options):
                continue

            if answer not in options:
                continue

            validated_questions.append({

                "question": question_text,

                "options": options,

                "answer": answer,

                "explanation": explanation

            })

        if not validated_questions:

            raise ValueError(
                "Gemini returned no valid quiz questions."
            )

        return jsonify({

            "success": True,

            "quiz": validated_questions,

            "questions": validated_questions

        })

    except Exception as error:

        print("QUIZ ERROR:", repr(error))

        return jsonify({

            "success": False,

            "quiz": [],

            "message": "Quiz generation error: " + str(error)

        }), 500


# ==================================================
# 10. HEALTH CHECK
# ==================================================

@app.route("/health", methods=["GET"])
def health():

    return jsonify({

        "success": True,

        "application": "StudyMate AI",

        "model": MODEL_NAME,

        "fallback_models": FALLBACK_MODELS,

        "api_key_configured": bool(GEMINI_API_KEY),

        "pdf_uploaded": bool(document_text),

        "filename": uploaded_filename,

        "extracted_characters": len(document_text),

        "extracted_pages": len(document_pages)

    })


# ==================================================
# 11. ERROR HANDLERS
# ==================================================

@app.errorhandler(413)
def file_too_large(error):

    return jsonify({

        "success": False,

        "message": "PDF is too large. Maximum size is 25 MB."

    }), 413


# ==================================================
# 12. RUN APPLICATION
# ==================================================

if __name__ == "__main__":

    print("\n===================================")
    print("       STUDYMATE AI STARTED")
    print("===================================")

    print("Gemini Model:", MODEL_NAME)

    print("Fallback Models:", FALLBACK_MODELS)

    print(
        "API Key Configured:",
        bool(GEMINI_API_KEY)
    )

    print("Open: http://127.0.0.1:5000")

    print("===================================\n")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
