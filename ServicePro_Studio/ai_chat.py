
import json
import os
import urllib.request
import urllib.error


class AIError(Exception):
    pass


def respond(history, device, services, parts):

    key = os.getenv("OPENROUTER_API_KEY", "").strip()

    if not key:
        raise AIError(
            "OpenRouter API кілті бапталмаған."
        )

    model = os.getenv(
        "OPENROUTER_MODEL",
        "openai/gpt-4.1-mini"
    )

    prompt = (
        "Сен ServicePro сервис орталығының ИИ көмекшісісің. "
        "Қазақша немесе орысша жауап бер. "
        "Құрылғының ықтимал ақауларын түсіндір. "
        "Қажет болса нақтылау сұрақтарын қой. "
        "Қауіпті жөндеу нұсқауларын берме. "
        "Қауіпті ақаулар кезінде маманға жүгінуді ұсын. "
        "Жас ерекшелігіне сай қауіпсіз жауап бер. "
        "Тек берілген қызметтер мен бөлшектердің бағаларын қолдан. "
        "Жөндеудің болжамды жалпы бағасын есепте. "
        "Қоймада жоқ бөлшектерді ойдан шығарма. "
        "Тапсырыстарды өзгертпе.\n"
        "Құрылғы: " + json.dumps(device, ensure_ascii=False) +
        "\nҚызметтер: " + json.dumps(services, ensure_ascii=False) +
        "\nБөлшектер: " + json.dumps(parts, ensure_ascii=False)
    )

    messages = [
        {"role": "system", "content": prompt}
    ]

    for m in history[-16:]:
        messages.append({
            "role": "assistant" if m["role"] == "assistant" else "user",
            "content": m["content"]
        })

    payload = {
        "model": model,
        "messages": messages,
        "max_completion_tokens": 2048,
        "temperature": 0.7
    }

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
            "X-Title": "ServicePro"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)

    except urllib.error.HTTPError as e:
        errors = {
            400: "Сұраныс форматы қате.",
            401: "OpenRouter API кілті жарамсыз.",
            402: "OpenRouter балансында қаражат жеткіліксіз.",
            403: "OpenRouter API рұқсаты жоқ.",
            404: "OpenRouter моделі табылмады.",
            429: "API лимиті асып кетті.",
            502: "ИИ моделінің серверінде қате.",
            503: "ИИ моделі уақытша қолжетімсіз."
        }

        raise AIError(
            errors.get(e.code, "OpenRouter серверінде қате.")
        ) from None

    except (OSError, ValueError):
        raise AIError(
            "OpenRouter серверіне қосылу мүмкін болмады."
        ) from None

    if data.get("error"):
        raise AIError("OpenRouter сұранысты орындай алмады.")

    try:
        answer = data["choices"][0]["message"]["content"].strip()

    except (KeyError, IndexError, AttributeError, TypeError):
        raise AIError("OpenRouter жауап бермеді.") from None

    if not answer:
        raise AIError("Сұрақты өзгертіп көріңіз.")

    return answer


