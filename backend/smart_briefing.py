
import os
import re
import sys
from pathlib import Path
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import psutil
from dotenv import load_dotenv

from intelligence import weather, web_search

load_dotenv(Path(__file__).parent / ".env")

CITY = "Jaipur, India"
NEWS_REGION = "India and worldwide"


def greeting():
    now = datetime.now()

    config = (
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "JARVIS"
        / "StartupGreeting"
        / "timezone.txt"
    )

    try:
        if config.read_text().strip() == "India Standard Time":
            now = datetime.now(ZoneInfo("Asia/Kolkata"))
    except (OSError, ValueError, KeyError):
        pass

    hour = now.hour

    if 5 <= hour < 12:
        period = "morning"
    elif 12 <= hour < 17:
        period = "afternoon"
    elif 17 <= hour < 22:
        period = "evening"
    else:
        period = "night"

    return f"Good {period}, sir. Welcome back."


def system_diagnostics():
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage(Path.home().anchor)
    battery = psutil.sensors_battery()

    lines = [
        f"CPU usage is {cpu:.0f} percent.",
        f"Memory usage is {ram.percent:.0f} percent.",
        f"Disk usage is {disk.percent:.0f} percent."
    ]

    if battery:
        lines.append(
            f"Your battery is at {battery.percent:.0f} percent."
        )

        if battery.power_plugged:
            lines.append("Your charger is connected.")
        elif battery.percent < 20:
            lines.append("Battery is low. Please connect your charger.")

    return "\n".join(lines)


def weather_briefing():
    try:
        answer, sources = weather("weather today", CITY)

        if not sources:
            return "Current weather could not be verified."

        return answer.replace("**", "").replace("°C", "degrees Celsius")

    except Exception:
        return "Current weather service is unavailable."


def news_briefing():
    try:
        results = web_search(
            f"Today's major news headlines in {NEWS_REGION}",
            "news"
        )

        if not results:
            return "No recent news headlines could be retrieved."

        lines = ["Here are some recent news headlines."]

        for index, item in enumerate(results[:3], start=1):
            source = urlsplit(item["url"]).hostname
            title = item["title"]
            date = item.get("published", "")

            lines.append(
                f"Headline {index}. {title}. Source: {source}."
            )

            if date:
                lines.append(f"Published: {date}.")

        return "\n".join(lines)

    except Exception:
        return "Live news is currently unavailable."


def main():
    print(system_diagnostics())

    if "--diagnostics" in sys.argv:
        return

    print()
    print(weather_briefing())
    print()
    print(news_briefing())
    print()
    print("JARVIS is ready to assist you, sir.")


if __name__ == "__main__":
    if "--diagnostics" not in sys.argv:
        print(greeting())

    main()
