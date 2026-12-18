"""Produce a self-contained, inert UI catalogue from two synthetic pytest runs."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECTIONS = {
    "Главное меню": ("menu", "home"),
    "Поддержка": ("support",),
    "Мои подписки": ("subscriptions", "access"),
    "Профиль": ("account", "invites"),
    "Оплата и выдача": ("payment", "fulfillment", "checkout"),
    "Тарифы и продажи": ("catalog", "sales", "renewal_window"),
    "Пробный доступ": ("trial",),
    "Клиенты": ("customer.", "users", "direct_message"),
    "Справка": ("faq", "information"),
    "Тексты": ("texts",),
    "Рассылки": ("broadcast",),
    "Напоминания": ("reminders",),
    "Прокси": ("prox",),
    "Источники и приглашения": ("source", "referrals"),
    "Мониторинг": ("monitoring",),
    "Уведомления": ("telegram.",),
}
ORDER = tuple(SECTIONS)
BLOCKED = re.compile(
    r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.|(?:t|telegram)\.me/|tskey-|BEGIN [A-Z ]*PRIVATE KEY|"
    r"\d{6,}:[\w-]{15,}|[\w.+-]+@[\w-]+\.[\w-]+|(?<!\w)@[a-zA-Z0-9_]{5,32}\b)"
)
STORY = "test_support_journey::"


def section(route):
    key = route.split(".", 1)[1] if route.startswith(("admin.", "customer.")) else route
    for name, prefix in SECTIONS.items():
        if key.startswith(prefix):
            return name
    raise ValueError(f"Unclassified route {route}")


def kind(route, text):
    if "notice" in route or route == "telegram.message":
        return "Уведомление"
    if re.search(
        r"⚠|ошиб|не удалось|не найден|не принято|недоступ|ист[её]к|попробуйте ещё"
        r"|не отправлено|пока выключен|не запущена",
        text,
        re.I,
    ):
        return "Ошибка или предупреждение"
    if route == "telegram.alert":
        return "Уведомление"
    if re.search(
        r"\b(?:пока нет|пусто|список пуст|здесь пока|не добавлен|нет активных|нет доступных)",
        text,
        re.I,
    ):
        return "Пустое состояние"
    if len(text) > 640 or any(len(w) > 40 for w in text.split()):
        return "Длинное значение"
    if re.search("confirm|verify|lifecycle|review|remove|abandon|archive", route):
        return "Подтверждение"
    if route.endswith(("edit", "input", "form", "search", "draft")):
        return "Ввод"
    if route.endswith(("menu", "reply", "home", "directory", "groups")):
        return "Меню и списки"
    return "Карточка"


def check(block):
    text = block["text"]
    if BLOCKED.search(text):
        raise ValueError("A link or credential pattern survived redaction")
    edges = {0}
    n = 0
    for ch in text:
        n += 2 if ord(ch) > 65535 else 1
        edges.add(n)
    for _, start, length in block["entities"]:
        if start not in edges or start + length not in edges or length < 1:
            raise ValueError("Invalid UTF-16 formatting range")


def label(raw):
    route = raw["route"]
    staff = route.startswith("admin.") or raw.get("operator", False)
    for b in raw["blocks"]:
        check(b)
    labels = [s for row in raw["rows"] for s, _ in row]
    if any(BLOCKED.search(s) for s in labels):
        raise ValueError("A button contains a link or credential pattern")
    text = "\n".join(b["text"] for b in raw["blocks"])
    title = next((x.strip() for x in text.splitlines() if x.strip()), "")
    if raw.get("inline") and labels:
        # The transport only edits the keyboard, without publishing a new prompt.
        title = labels[0]
        raw = {**raw, "blocks": []}
    return {
        **raw,
        "role": "staff" if staff else "user",
        "section": section(route),
        "kind": kind(route, text),
        "title": title[:86] or "Клавиатура",
    }


def read(path):
    capture = json.loads(path.read_bytes())
    if capture["exit"] != 0:
        raise ValueError("Capture suite failed")
    events = capture["records"]
    rendered = {x["blocks"][0]["text"] for x in events if x["rows"]}
    return [
        label(x)
        for x in events
        if x["route"] != "telegram.message" or x["blocks"][0]["text"] not in rendered
    ]


def compare(records, before):
    cases = defaultdict(list)
    for old in before:
        cases[old["route"]].append(old)
    compared = set()
    for item in records:
        route = item["route"]
        if item.get("step") or route in compared or route.startswith("telegram."):
            continue
        candidates = cases[route]
        if not candidates:
            continue
        old = next((x for x in candidates if x["case"] == item["case"]), None)
        if not old and route in {"support.directory", "support.input", "support.history"}:
            old = candidates[-1] if route == "support.input" else candidates[0]
        if not old or old["role"] != item["role"]:
            continue
        if old["blocks"] != item["blocks"] or old["rows"] != item["rows"]:
            item["before"] = old
            compared.add(route)


def assemble(records, before, revision):
    step = 0
    for item in records:
        if item["case"].startswith(STORY):
            step += 1
            item["step"] = step
    compare(records, before)
    records.sort(
        key=lambda x: (
            bool(x.get("step")),
            x.get("step", 0),
            ORDER.index(x["section"]),
            x["route"] != "menu.reply",
            "before" not in x,
        )
    )
    routes = sorted({x["route"] for x in records})
    return {"revision": revision, "routes": len(routes), "records": records}


def build(data, out):
    content = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = HERE.joinpath("catalog.html").read_text(encoding="utf-8")
    if html.count("__DATA__") != 1:
        raise ValueError("Missing HTML placeholder")
    out.mkdir(exist_ok=False, parents=True)
    (out / "index.html").write_text(html.replace("__DATA__", content), encoding="utf-8")
    cases = data["records"]
    stats = {
        "commit": data["revision"],
        "screens": len(cases),
        "routes": sorted({x["route"] for x in cases}),
        "states": sorted({x["kind"] for x in cases}),
        "comparisons": sum("before" in x for x in cases),
        "support_steps": sum("step" in x for x in cases),
    }
    (out / "catalog.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(stats, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    for arg in ("after", "before", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    data = assemble(read(args.after), read(args.before), args.revision)
    build(data, args.output)


if __name__ == "__main__":
    main()
