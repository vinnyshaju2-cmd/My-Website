
import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("ERROR: API key not found in .env")
    raise SystemExit

client = genai.Client(api_key=api_key)

print("\nChecking available Gemini models...\n")

try:
    models = list(client.models.list())

    available = []

    for model in models:
        name = model.name.replace("models/", "")

        methods = getattr(
            model,
            "supported_actions",
            []
        )

        if "generateContent" in methods:
            available.append(name)
            print("Available:", name)

    if not available:
        print("No generateContent models found.")
        raise SystemExit

    print("\nTesting Gemini models...\n")

    for name in available:

        try:
            print("Testing:", name)

            response = client.models.generate_content(
                model=name,
                contents="Reply with only the word OK."
            )

            if response.text:
                print("\nSUCCESS!")
                print("Working model:", name)
                print("Response:", response.text)
                print("\nUse this model in your .env file:")
                print("GEMINI_MODEL=" + name)
                break

        except Exception as error:
            print("FAILED:", str(error)[:300])

    else:
        print("\nNo tested model responded successfully.")

except Exception as error:
    print("MODEL CHECK ERROR:", repr(error))
